#!/usr/bin/env python3
"""Pull-host CLI for encrypted Harujido backups, independent prune, and health checks.

Uses Python 3 standard library only (plus openssl 3+ and ssh). Keeps decryption
keys offline, validates CMS AES-256-GCM DER envelopes in memory before writing
anything to disk, separates pull and archive locks so prune/check never wait on
SSH, and emits safe JSON summaries without absolute paths, remote stderr, or PII.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import errno
import fcntl
import grp
import hashlib
import json
import math
import os
from pathlib import Path
import pwd
import re
import secrets
import selectors
import shutil
import stat
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
STREAM_FORMAT = "harujido-backup-stream-v1"
SSH_REMOTE_COMMAND = "harujido-backup-pull-v1"
SNAPSHOT_RE = re.compile(r"^harujido-web-(\d{8}T\d{6}Z)-([0-9a-f]{8})\.cms$")
PULL_STAGE_RE = re.compile(r"^\.pull-[0-9a-f]{16}\.tmp$")
TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9._:-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$")
AUTH_ENVELOPE_RE = re.compile(
    rb"CMS_ContentInfo:[ \t]*\r?\n"
    rb"  contentType: id-smime-ct-authEnvelopedData \(1\.2\.840\.113549\.1\.9\.16\.1\.23\)[ \t]*\r?\n"
    rb"  d\.authEnvelopedData:[ \t]*\r?\n"
)
AES_GCM_RE = re.compile(
    rb"\r?\n    authEncryptedContentInfo:[ \t]*\r?\n"
    rb"      contentType: pkcs7-data \(1\.2\.840\.113549\.1\.7\.1\)[ \t]*\r?\n"
    rb"      contentEncryptionAlgorithm:[ \t]*\r?\n"
    rb"        algorithm: aes-256-gcm \(2\.16\.840\.1\.101\.3\.4\.1\.46\)[ \t]*\r?\n"
)
SQLITE_MAGIC = b"SQLite format 3\x00"

HEADER_MAX_BYTES = 4096
STDERR_MAX_BYTES = 4096
PRINT_HEAD_LIMIT = 131072
CHUNK_SIZE = 65536
LOCK_POLL_SECONDS = 0.05
TIMESTAMP_DRIFT_SECONDS = 300.0
STATUS_MAX_BYTES = 65536

DEFAULT_PORT = 22
DEFAULT_CONNECT_TIMEOUT = 15
DEFAULT_TRANSFER_TIMEOUT = 120.0
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
MAX_ALLOWED_BYTES = 128 * 1024 * 1024
DEFAULT_LOCK_TIMEOUT = 15.0
DEFAULT_CHECK_LOCK_TIMEOUT = 15.0
DEFAULT_PULL_LOCK_TIMEOUT = 5.0
DEFAULT_RETENTION_DAYS = 21
MAX_POLICY_RETENTION_DAYS = 28
DEFAULT_MAX_AGE_HOURS = 48.0
MAX_ALLOWED_AGE_HOURS = 168.0
DEFAULT_MAX_RETENTION_DAYS = 25.0
MAX_CHECK_RETENTION_DAYS = 29.0
DEFAULT_ALERT_TIMEOUT = 30.0


class BackupError(RuntimeError):
    """Controlled failure carrying a safe error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class PullArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        print(json.dumps({"ok": False, "error": "invalid_args"}, ensure_ascii=True))
        self.exit(2)


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return None
    return value


def _parse_int(value: object, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise BackupError("invalid_args")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str):
        if not re.fullmatch(r"-?\d+", value.strip()):
            raise BackupError("invalid_args")
        parsed = int(value.strip())
    else:
        raise BackupError("invalid_args")
    if not minimum <= parsed <= maximum:
        raise BackupError("invalid_args")
    return parsed


def _parse_float(value: object, *, minimum: float, maximum: float, inclusive_min: bool = False) -> float:
    if isinstance(value, bool):
        raise BackupError("invalid_args")
    if isinstance(value, (int, float)):
        parsed = float(value)
    elif isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            raise BackupError("invalid_args") from None
    else:
        raise BackupError("invalid_args")
    if not math.isfinite(parsed):
        raise BackupError("invalid_args")
    if (parsed < minimum if inclusive_min else parsed <= minimum) or parsed > maximum:
        raise BackupError("invalid_args")
    return parsed


def _utc_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise BackupError("invalid_args")
    return now.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not UTC_ISO_RE.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _safe_path(value: str | Path) -> Path:
    if not isinstance(value, (str, Path)):
        raise BackupError("unsafe_path")
    text = str(value)
    if not text or "\0" in text:
        raise BackupError("unsafe_path")
    path = Path(text)
    if ".." in path.parts:
        raise BackupError("unsafe_path")
    path = path.absolute()
    if path.is_relative_to(REPO_ROOT) or ".git" in path.parts:
        raise BackupError("unsafe_path")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise BackupError("unsafe_path")
    return path


def _is_private_user_group(gid: int, uid: int) -> bool:
    if gid != os.getgid():
        return False
    try:
        user_name = pwd.getpwuid(uid).pw_name
        group = grp.getgrgid(gid)
        if any(member != user_name for member in group.gr_mem):
            return False
        return all(entry.pw_uid == uid for entry in pwd.getpwall() if entry.pw_gid == gid)
    except (KeyError, OSError):
        return False


ASCII_UINT_RE = re.compile(r"^[0-9]+$")
MAX_UID = 0xFFFFFFFF
SYSTEM_PREFIX_PATHS = frozenset({
    "/", "/home", "/var", "/var/lib", "/var/local", "/var/backups",
    "/srv", "/opt", "/mnt", "/media", "/tmp", "/var/tmp", "/run",
})


def _unmapped_root_overflow_uid(uid: int) -> int | None:
    """Return kernel overflowuid only inside a single-UID unprivileged userns."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        overflow_raw = Path("/proc/sys/kernel/overflowuid").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        raise BackupError("unsafe_path") from None
    if not ASCII_UINT_RE.fullmatch(overflow_raw):
        raise BackupError("unsafe_path")
    overflow = int(overflow_raw)
    if not 0 < overflow <= MAX_UID or uid == overflow:
        raise BackupError("unsafe_path")
    try:
        uid_map = Path("/proc/self/uid_map").read_text(encoding="ascii")
    except (OSError, ValueError):
        raise BackupError("unsafe_path") from None
    lines = uid_map.splitlines()
    if len(lines) != 1:
        return None
    parts = lines[0].split()
    if len(parts) != 3 or not all(ASCII_UINT_RE.fullmatch(part) for part in parts):
        return None
    inside, outside, length = (int(part) for part in parts)
    if (
        not 0 <= inside <= MAX_UID
        or not 0 <= outside <= MAX_UID
        or not 1 <= length <= MAX_UID + 1
        or inside + length > MAX_UID + 1
        or outside + length > MAX_UID + 1
    ):
        return None
    if uid > 0 and inside == uid and outside == uid and length == 1:
        return overflow
    return None


def _is_trusted_ancestor(info: os.stat_result, uid: int, *, overflow_uid: int | None = None) -> bool:
    if not stat.S_ISDIR(info.st_mode):
        return False
    if info.st_uid == 0 or (overflow_uid is not None and info.st_uid == overflow_uid):
        return (info.st_mode & 0o022) == 0 or bool(info.st_mode & stat.S_ISVTX)
    if info.st_uid == uid:
        return (info.st_mode & 0o002) == 0 and (
            (info.st_mode & 0o020) == 0 or _is_private_user_group(info.st_gid, uid)
        )
    return False


def _open_dir_chain_fd(path: str | Path, *, require_owner_only_leaf: bool) -> tuple[Path, int]:
    safe = _safe_path(path)
    uid = os.getuid()
    overflow_uid = _unmapped_root_overflow_uid(uid)
    entered_user_tree = False
    cur_path = Path("/")
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        cur_fd = os.open("/", dir_flags)
    except OSError:
        raise BackupError("unsafe_path") from None
    try:
        parts = safe.parts[1:]
        if not parts:
            raise BackupError("unsafe_path")
        for index, part in enumerate(parts):
            info = os.fstat(cur_fd)
            allow_overflow = not entered_user_tree and str(cur_path) in SYSTEM_PREFIX_PATHS
            prefix_overflow = overflow_uid if allow_overflow else None
            if not _is_trusted_ancestor(info, uid, overflow_uid=prefix_overflow):
                raise BackupError("unsafe_path")
            if info.st_uid == uid:
                entered_user_tree = True
            try:
                next_fd = os.open(part, dir_flags | nofollow, dir_fd=cur_fd)
            except OSError:
                raise BackupError("unsafe_path") from None
            os.close(cur_fd)
            cur_fd = next_fd
            cur_path = cur_path / part
        leaf_info = os.fstat(cur_fd)
        if not stat.S_ISDIR(leaf_info.st_mode) or leaf_info.st_uid != uid:
            raise BackupError("unsafe_path")
        if require_owner_only_leaf:
            if stat.S_IMODE(leaf_info.st_mode) != 0o700:
                raise BackupError("unsafe_path")
        elif leaf_info.st_mode & 0o022:
            raise BackupError("unsafe_path")
        return safe, cur_fd
    except BaseException:
        os.close(cur_fd)
        raise


def _open_owner_only_dir_fd(path: str | Path) -> tuple[Path, int]:
    return _open_dir_chain_fd(path, require_owner_only_leaf=True)


def _open_snapshots_dir_fd(backup_fd: int, *, create: bool) -> int:
    if create:
        created = False
        try:
            os.mkdir("snapshots", 0o700, dir_fd=backup_fd)
            created = True
        except FileExistsError:
            pass
        except OSError:
            raise BackupError("unsafe_path") from None
        if created:
            os.fsync(backup_fd)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open("snapshots", flags, dir_fd=backup_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise BackupError("unsafe_path")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _require_owner_only_file(path: Path) -> tuple[Path, os.stat_result]:
    safe = _safe_path(path)
    _, parent_fd = _open_owner_only_dir_fd(safe.parent)
    try:
        info = os.stat(safe.name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError:
        raise BackupError("unsafe_path") from None
    finally:
        os.close(parent_fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise BackupError("unsafe_path")
    return safe, info


def _open_owner_non_writable_file_fd(path: Path, *, require_exec: bool = False) -> tuple[Path, int, os.stat_result]:
    safe = _safe_path(path)
    _, parent_fd = _open_dir_chain_fd(safe.parent, require_owner_only_leaf=False)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(safe.name, os.O_RDONLY | nofollow | nonblock, dir_fd=parent_fd)
    except OSError:
        raise BackupError("unsafe_path") from None
    finally:
        os.close(parent_fd)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or (info.st_mode & 0o022)
            or (require_exec and not (info.st_mode & 0o100))
        ):
            raise BackupError("unsafe_path")
        return safe, fd, info
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def _dir_lock(backup_fd: int, lock_name: str, *, exclusive: bool, timeout: float, busy_code: str):
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    if exclusive:
        try:
            fd = os.open(lock_name, os.O_CREAT | os.O_RDWR | nofollow | nonblock, 0o600, dir_fd=backup_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise BackupError("unsafe_path") from None
            raise BackupError("lock_failed") from None
    else:
        try:
            fd = os.open(lock_name, os.O_RDONLY | nofollow | nonblock, dir_fd=backup_fd)
        except FileNotFoundError:
            yield None
            return
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise BackupError("unsafe_path") from None
            raise BackupError("lock_failed") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise BackupError("unsafe_path")
        mode = (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, mode)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise BackupError(busy_code) from None
                time.sleep(min(LOCK_POLL_SECONDS, remaining))
        yield fd
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def _sweep_pull_orphans(snapshots_fd: int) -> bool:
    removed_any = False
    for name in os.listdir(snapshots_fd):
        if not PULL_STAGE_RE.fullmatch(name):
            continue
        try:
            info = os.stat(name, dir_fd=snapshots_fd, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode):
                os.unlink(name, dir_fd=snapshots_fd)
                removed_any = True
        except OSError:
            pass
    return removed_any


def _reap_process(proc: subprocess.Popen[bytes], *, kill: bool, timeout: float = 5.0) -> None:
    if kill and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    if proc.poll() is None:
        try:
            proc.wait(timeout=max(0.1, timeout))
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except OSError:
                pass
            proc.wait(timeout=5.0)


def _openssl_3(deadline: float) -> str:
    openssl = shutil.which("openssl")
    if not openssl:
        raise BackupError("openssl_unavailable")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise BackupError("openssl_unavailable")
    try:
        result = subprocess.run(
            [openssl, "version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "LANG": "C"},
            timeout=remaining,
        )
    except (subprocess.TimeoutExpired, OSError):
        raise BackupError("openssl_unavailable") from None
    if result.returncode != 0 or not re.match(rb"^OpenSSL ([3-9]|[1-9][0-9]+)\.", result.stdout):
        raise BackupError("openssl_unavailable")
    return openssl


def _stream_openssl_verify(
    openssl: str,
    args: tuple[str, ...],
    raw_bytes: bytes,
    deadline: float,
    *,
    compare_exact: bool,
    check_print: bool,
) -> None:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise BackupError("transfer_timeout")
    try:
        proc = subprocess.Popen(
            [openssl, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "LANG": "C"},
            shell=False,
        )
    except OSError:
        raise BackupError("openssl_unavailable") from None

    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    in_view = memoryview(raw_bytes)
    in_pos = 0
    out_pos = 0
    head = bytearray()
    head_matched = False
    stderr_kept = 0
    success = False

    try:
        os.set_blocking(proc.stdin.fileno(), False)
        os.set_blocking(proc.stdout.fileno(), False)
        os.set_blocking(proc.stderr.fileno(), False)
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
            sel.register(proc.stdout, selectors.EVENT_READ, "stdout")
            sel.register(proc.stderr, selectors.EVENT_READ, "stderr")
            while sel.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise BackupError("transfer_timeout")
                events = sel.select(timeout=remaining)
                if not events:
                    raise BackupError("transfer_timeout")
                for key, _mask in events:
                    stream = key.fileobj
                    tag = key.data
                    if tag == "stdin":
                        if in_pos >= len(in_view):
                            sel.unregister(stream)
                            stream.close()
                            continue
                        try:
                            written = os.write(stream.fileno(), in_view[in_pos : in_pos + CHUNK_SIZE])
                        except BlockingIOError:
                            continue
                        except (BrokenPipeError, OSError):
                            sel.unregister(stream)
                            try:
                                stream.close()
                            except OSError:
                                pass
                            continue
                        in_pos += written
                        if in_pos >= len(in_view):
                            sel.unregister(stream)
                            stream.close()
                        continue

                    try:
                        chunk = os.read(stream.fileno(), CHUNK_SIZE)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(stream)
                        continue
                    if tag == "stderr":
                        if stderr_kept < STDERR_MAX_BYTES:
                            stderr_kept += len(chunk)
                        continue
                    if compare_exact:
                        end = out_pos + len(chunk)
                        if end > len(in_view) or chunk != in_view[out_pos:end]:
                            raise BackupError("invalid_cms")
                        out_pos = end
                    elif check_print and not head_matched and len(head) < PRINT_HEAD_LIMIT:
                        room = PRINT_HEAD_LIMIT - len(head)
                        head.extend(chunk[:room])
                        if AUTH_ENVELOPE_RE.match(head) and AES_GCM_RE.search(head):
                            head_matched = True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BackupError("transfer_timeout")
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise BackupError("transfer_timeout") from None

        if proc.returncode != 0:
            raise BackupError("invalid_cms")
        if compare_exact and out_pos != len(in_view):
            raise BackupError("invalid_cms")
        if check_print and not head_matched:
            raise BackupError("invalid_cms")
        success = True
    finally:
        _reap_process(proc, kill=not success)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if not pipe.closed:
                    pipe.close()
            except OSError:
                pass


def _verify_cms_der(raw_bytes: bytes, openssl: str, deadline: float) -> None:
    if not raw_bytes or raw_bytes.startswith(SQLITE_MAGIC):
        raise BackupError("invalid_cms")
    _stream_openssl_verify(
        openssl,
        ("cms", "-cmsout", "-inform", "DER", "-outform", "DER"),
        raw_bytes,
        deadline,
        compare_exact=True,
        check_print=False,
    )
    _stream_openssl_verify(
        openssl,
        ("cms", "-cmsout", "-inform", "DER", "-noout", "-print"),
        raw_bytes,
        deadline,
        compare_exact=False,
        check_print=True,
    )


def _parse_snapshot_name_time(name: str) -> datetime | None:
    match = SNAPSHOT_RE.fullmatch(name)
    if not match:
        return None
    stamp = match.group(1)
    try:
        parsed = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    if parsed.strftime("%Y%m%dT%H%M%SZ") != stamp:
        return None
    return parsed


def _snapshot_effective_time(name: str, info: os.stat_result) -> datetime:
    mtime_dt = datetime.fromtimestamp(info.st_mtime, tz=timezone.utc)
    name_dt = _parse_snapshot_name_time(name)
    if name_dt is not None:
        return min(name_dt, mtime_dt)
    return mtime_dt


def _read_status(
    backup_fd: int,
    *,
    allow_missing: bool = True,
    allow_corrupt: bool = False,
) -> tuple[dict[str, object] | None, str | None]:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open("status.json", os.O_RDONLY | nofollow | nonblock, dir_fd=backup_fd)
    except FileNotFoundError:
        if allow_missing:
            return None, None
        return None, "no_successful_backup"
    except OSError:
        if allow_corrupt:
            return None, None
        return None, "status_invalid"
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            return None, None if allow_corrupt else "status_invalid"
        if info.st_size > STATUS_MAX_BYTES:
            return None, None if allow_corrupt else "status_invalid"
        with os.fdopen(fd, "rb", closefd=False) as reader:
            raw = reader.read(STATUS_MAX_BYTES + 1)
        if len(raw) > STATUS_MAX_BYTES:
            return None, None if allow_corrupt else "status_invalid"
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None, None if allow_corrupt else "status_invalid"
        return data, None
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        if allow_corrupt:
            return None, None
        return None, "status_invalid"
    finally:
        os.close(fd)


def _write_status(backup_fd: int, status: dict[str, object]) -> None:
    payload = (json.dumps(status, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    tmp_name = f".status-{secrets.token_hex(8)}.tmp"
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp_name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | nofollow, 0o600, dir_fd=backup_fd)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, "status.json", src_dir_fd=backup_fd, dst_dir_fd=backup_fd)
        os.fsync(backup_fd)
    except BaseException:
        try:
            os.unlink(tmp_name, dir_fd=backup_fd)
        except OSError:
            pass
        raise


def _validate_known_hosts(path: Path) -> Path:
    safe, fd, _info = _open_owner_non_writable_file_fd(path)
    try:
        has_entry = False
        with os.fdopen(fd, "r", encoding="utf-8", closefd=False) as reader:
            for line in reader:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    has_entry = True
                    break
        if not has_entry:
            raise BackupError("unsafe_known_hosts")
    except (OSError, UnicodeDecodeError):
        raise BackupError("unsafe_known_hosts") from None
    finally:
        os.close(fd)
    return safe


def _resolve_ssh_bin(ssh_bin: str | Path | None) -> str:
    candidate = shutil.which("ssh") if ssh_bin is None else str(ssh_bin)
    if not candidate:
        raise BackupError("ssh_unavailable")
    path = Path(candidate)
    if not path.is_absolute():
        resolved = shutil.which(candidate)
        if not resolved:
            raise BackupError("ssh_unavailable")
        path = Path(resolved)
    if path.absolute().is_relative_to(REPO_ROOT):
        raise BackupError("unsafe_path")
    if not path.is_file() or not os.access(path, os.X_OK):
        raise BackupError("ssh_unavailable")
    return str(path)


def _validate_header(line: bytes, max_bytes: int) -> tuple[int, str]:
    try:
        data = json.loads(line.decode("ascii"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise BackupError("invalid_header") from None
    if not isinstance(data, dict):
        raise BackupError("invalid_header")
    if data.get("format") != STREAM_FORMAT or data.get("encoding") != "cms-aes-256-gcm":
        raise BackupError("invalid_header")
    size = data.get("size")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= max_bytes:
        raise BackupError("invalid_header")
    digest = data.get("sha256")
    if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
        raise BackupError("invalid_header")
    if _parse_utc_iso(data.get("created_at")) is None:
        raise BackupError("invalid_header")
    return size, digest


def _stream_ssh_backup(
    command: list[str],
    *,
    max_bytes: int,
    deadline: float,
) -> tuple[bytes, int, str]:
    """Receive and hash the encrypted backup strictly in memory (zero disk writes)."""
    env = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "LANG": "C"}
    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            shell=False,
        )
    except OSError:
        raise BackupError("ssh_unavailable") from None

    assert proc.stdout is not None and proc.stderr is not None
    header_buf = bytearray()
    header_done = False
    expected_size = 0
    expected_digest = ""
    payload = bytearray()
    hasher = hashlib.sha256()
    stderr_kept = 0
    success = False

    def _append_payload(data: bytes) -> None:
        if len(payload) + len(data) > expected_size:
            raise BackupError("payload_size_mismatch")
        payload.extend(data)
        hasher.update(data)

    try:
        os.set_blocking(proc.stdout.fileno(), False)
        os.set_blocking(proc.stderr.fileno(), False)
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ, "stdout")
            sel.register(proc.stderr, selectors.EVENT_READ, "stderr")
            while sel.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise BackupError("transfer_timeout")
                events = sel.select(timeout=remaining)
                if not events:
                    raise BackupError("transfer_timeout")
                for key, _mask in events:
                    stream = key.fileobj
                    tag = key.data
                    try:
                        chunk = os.read(stream.fileno(), CHUNK_SIZE)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(stream)
                        continue
                    if tag == "stderr":
                        if stderr_kept < STDERR_MAX_BYTES:
                            stderr_kept += len(chunk)
                        continue
                    if not header_done:
                        newline = chunk.find(b"\n")
                        if newline == -1:
                            header_buf.extend(chunk)
                            if len(header_buf) > HEADER_MAX_BYTES:
                                raise BackupError("invalid_header")
                            continue
                        header_buf.extend(chunk[:newline])
                        if len(header_buf) > HEADER_MAX_BYTES:
                            raise BackupError("invalid_header")
                        expected_size, expected_digest = _validate_header(bytes(header_buf), max_bytes)
                        header_done = True
                        remainder = chunk[newline + 1 :]
                        if remainder:
                            _append_payload(remainder)
                    else:
                        _append_payload(chunk)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BackupError("transfer_timeout")
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise BackupError("transfer_timeout") from None

        if proc.returncode != 0:
            raise BackupError("ssh_failed")
        if not header_done:
            raise BackupError("invalid_header")
        if len(payload) != expected_size:
            raise BackupError("payload_size_mismatch")
        actual_digest = hasher.hexdigest()
        if actual_digest != expected_digest:
            raise BackupError("sha256_mismatch")
        if payload.startswith(SQLITE_MAGIC):
            raise BackupError("invalid_cms")

        success = True
        return bytes(payload), expected_size, actual_digest
    finally:
        _reap_process(proc, kill=not success)
        for pipe in (proc.stdout, proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass


def _publish_snapshot_bytes(
    snapshots_fd: int,
    raw_bytes: bytes,
    digest: str,
    published_at: datetime,
) -> str:
    stage_name = f".pull-{secrets.token_hex(8)}.tmp"
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(stage_name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | nofollow, 0o600, dir_fd=snapshots_fd)
    dest_name: str | None = None
    linked = False
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw_bytes)
            stream.flush()
            os.fsync(stream.fileno())
            staged_info = os.fstat(stream.fileno())

        stamp = published_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        suffix = digest[:8]
        for attempt in range(9):
            candidate = f"harujido-web-{stamp}-{suffix}.cms"
            try:
                os.link(stage_name, candidate, src_dir_fd=snapshots_fd, dst_dir_fd=snapshots_fd, follow_symlinks=False)
                dest_name = candidate
                linked = True
                break
            except FileExistsError:
                if attempt == 8:
                    raise BackupError("publish_failed") from None
                suffix = secrets.token_hex(4)

        assert dest_name is not None
        try:
            os.fsync(snapshots_fd)
            published_info = os.stat(dest_name, dir_fd=snapshots_fd, follow_symlinks=False)
            if (
                (published_info.st_dev, published_info.st_ino) != (staged_info.st_dev, staged_info.st_ino)
                or stat.S_IMODE(published_info.st_mode) != 0o600
            ):
                raise BackupError("publish_failed")
        except (OSError, BackupError):
            if linked:
                try:
                    published = os.stat(dest_name, dir_fd=snapshots_fd, follow_symlinks=False)
                    if (published.st_dev, published.st_ino) == (staged_info.st_dev, staged_info.st_ino):
                        os.unlink(dest_name, dir_fd=snapshots_fd)
                except OSError:
                    pass
            raise BackupError("publish_failed") from None
        os.unlink(stage_name, dir_fd=snapshots_fd)
        return dest_name
    except BackupError:
        try:
            os.unlink(stage_name, dir_fd=snapshots_fd)
        except OSError:
            pass
        raise
    except OSError:
        try:
            os.unlink(stage_name, dir_fd=snapshots_fd)
        except OSError:
            pass
        raise BackupError("publish_failed") from None


def _record_pull_failure(backup_fd: int, lock_timeout: float, attempt_dt: datetime, code: str) -> None:
    try:
        with _dir_lock(backup_fd, ".archive.lock", exclusive=True, timeout=lock_timeout, busy_code="lock_busy"):
            prev_status, _ = _read_status(backup_fd, allow_missing=True, allow_corrupt=True)
            status: dict[str, object] = dict(prev_status) if prev_status else {}
            prev_failures = status.get("consecutive_failures")
            failures = (
                prev_failures
                if isinstance(prev_failures, int) and not isinstance(prev_failures, bool) and prev_failures >= 0
                else 0
            )
            status["last_attempt_at"] = _format_utc(attempt_dt)
            status["last_result"] = "failed"
            status["last_error"] = code
            status["consecutive_failures"] = failures + 1
            _write_status(backup_fd, status)
    except (BackupError, OSError):
        pass


def pull_backup(
    backup_dir: str | Path,
    target: str,
    identity_file: str | Path,
    known_hosts: str | Path,
    *,
    port: int = DEFAULT_PORT,
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
    transfer_timeout: float = DEFAULT_TRANSFER_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT,
    pull_lock_timeout: float = DEFAULT_PULL_LOCK_TIMEOUT,
    ssh_bin: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Pull over isolated SSH, verify CMS in memory, then briefly lock to publish."""
    port_val = _parse_int(port, minimum=1, maximum=65535)
    connect_val = _parse_int(connect_timeout, minimum=1, maximum=120)
    transfer_val = _parse_float(transfer_timeout, minimum=0.0, maximum=600.0)
    max_bytes_val = _parse_int(max_bytes, minimum=1, maximum=MAX_ALLOWED_BYTES)
    lock_timeout_val = _parse_float(lock_timeout, minimum=0.0, maximum=600.0)
    pull_lock_val = _parse_float(pull_lock_timeout, minimum=0.0, maximum=600.0)
    if not isinstance(target, str) or not TARGET_RE.fullmatch(target):
        raise BackupError("invalid_args")

    _, backup_fd = _open_owner_only_dir_fd(backup_dir)
    try:
        identity_path, _ = _require_owner_only_file(Path(identity_file))
        known_hosts_path = _validate_known_hosts(Path(known_hosts))
        ssh_path = _resolve_ssh_bin(ssh_bin)
        openssl = _openssl_3(time.monotonic() + 10.0)
        attempt_dt = _utc_now(now)

        command = [
            ssh_path,
            "-F", "/dev/null",
            "-T",
            "-n",
            "-o", "BatchMode=yes",
            "-o", "ControlMaster=no",
            "-o", "ControlPath=none",
            "-o", "ControlPersist=no",
            "-o", "IdentitiesOnly=yes",
            "-o", "IdentityAgent=none",
            "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={known_hosts_path}",
            "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", "ForwardAgent=no",
            "-o", "ForwardX11=no",
            "-o", "ClearAllForwardings=yes",
            "-o", "PermitLocalCommand=no",
            "-o", "RequestTTY=no",
            "-o", f"ConnectTimeout={connect_val}",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            "-i", str(identity_path),
            "-p", str(port_val),
            "--",
            target,
            SSH_REMOTE_COMMAND,
        ]

        # Hold only .pull.lock across SSH and in-memory CMS verification so prune/check stay unblocked.
        with _dir_lock(backup_fd, ".pull.lock", exclusive=True, timeout=pull_lock_val, busy_code="pull_busy"):
            try:
                deadline = time.monotonic() + transfer_val
                raw_bytes, size, digest = _stream_ssh_backup(
                    command, max_bytes=max_bytes_val, deadline=deadline
                )
                _verify_cms_der(raw_bytes, openssl, deadline)
            except Exception as exc:
                code = exc.code if isinstance(exc, BackupError) else "pull_failed"
                _record_pull_failure(backup_fd, lock_timeout_val, attempt_dt, code)
                raise BackupError(code) from None

            published_dt = _utc_now(now)
            try:
                with _dir_lock(backup_fd, ".archive.lock", exclusive=True, timeout=lock_timeout_val, busy_code="lock_busy"):
                    snapshots_fd = _open_snapshots_dir_fd(backup_fd, create=True)
                    try:
                        if _sweep_pull_orphans(snapshots_fd):
                            os.fsync(snapshots_fd)
                        snapshot_name = _publish_snapshot_bytes(snapshots_fd, raw_bytes, digest, published_dt)
                    finally:
                        os.close(snapshots_fd)
                    prev_status, _ = _read_status(backup_fd, allow_missing=True, allow_corrupt=True)
                    status: dict[str, object] = dict(prev_status) if prev_status else {}
                    status["last_attempt_at"] = _format_utc(attempt_dt)
                    status["last_result"] = "ok"
                    status["last_error"] = None
                    status["last_success_at"] = _format_utc(published_dt)
                    status["last_snapshot_name"] = snapshot_name
                    status["last_snapshot_bytes"] = size
                    status["last_snapshot_sha256"] = digest
                    status["consecutive_failures"] = 0
                    _write_status(backup_fd, status)
            except Exception as exc:
                code = exc.code if isinstance(exc, BackupError) else "publish_failed"
                if code != "lock_busy":
                    _record_pull_failure(backup_fd, lock_timeout_val, attempt_dt, code)
                raise BackupError(code) from None

            return {
                "ok": True,
                "operation": "pull",
                "snapshot_name": snapshot_name,
                "bytes": size,
                "sha256": digest,
                "last_success_at": status["last_success_at"],
            }
    finally:
        os.close(backup_fd)


def prune_backups(
    backup_dir: str | Path,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT,
    now: datetime | None = None,
) -> dict[str, object]:
    """Delete expired snapshots independently of SSH, pull status, or status.json health."""
    retention_val = _parse_int(retention_days, minimum=1, maximum=MAX_POLICY_RETENTION_DAYS)
    lock_timeout_val = _parse_float(lock_timeout, minimum=0.0, maximum=600.0)
    _, backup_fd = _open_owner_only_dir_fd(backup_dir)
    current_dt = _utc_now(now)
    cutoff = current_dt - timedelta(days=retention_val)

    try:
        with _dir_lock(backup_fd, ".archive.lock", exclusive=True, timeout=lock_timeout_val, busy_code="lock_busy"):
            deleted = 0
            remaining = 0
            unexpected = 0
            errors = 0

            # Always execute retention cleanup BEFORE reading status.json.
            try:
                snapshots_fd = _open_snapshots_dir_fd(backup_fd, create=False)
            except FileNotFoundError:
                snapshots_fd = None
            except (BackupError, OSError):
                snapshots_fd = None
                errors += 1

            if snapshots_fd is not None:
                try:
                    swept = _sweep_pull_orphans(snapshots_fd)
                    for name in os.listdir(snapshots_fd):
                        try:
                            info = os.stat(name, dir_fd=snapshots_fd, follow_symlinks=False)
                        except OSError:
                            errors += 1
                            continue
                        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or not name.endswith(".cms"):
                            unexpected += 1
                            continue
                        effective_dt = _snapshot_effective_time(name, info)
                        if effective_dt <= cutoff:
                            try:
                                os.unlink(name, dir_fd=snapshots_fd)
                                deleted += 1
                            except OSError:
                                errors += 1
                        else:
                            remaining += 1
                    if deleted > 0 or swept:
                        os.fsync(snapshots_fd)
                finally:
                    os.close(snapshots_fd)

            prev_status, _ = _read_status(backup_fd, allow_missing=True, allow_corrupt=True)
            status: dict[str, object] = dict(prev_status) if prev_status else {}
            status["last_prune_at"] = _format_utc(current_dt)
            status["last_prune_deleted"] = deleted
            status["last_prune_remaining"] = remaining
            status["last_prune_unexpected"] = unexpected
            status["last_prune_errors"] = errors
            status["last_prune_error"] = (
                "prune_partial_error" if errors else ("unexpected_entries" if unexpected else None)
            )
            try:
                _write_status(backup_fd, status)
            except OSError:
                errors += 1

            result: dict[str, object] = {
                "ok": not errors and not unexpected,
                "operation": "prune",
                "deleted": deleted,
                "remaining": remaining,
                "unexpected": unexpected,
                "errors": errors,
                "retention_days": retention_val,
            }
            if errors:
                result["error"] = "prune_partial_error"
            elif unexpected:
                result["error"] = "unexpected_entries"
            return result
    finally:
        os.close(backup_fd)


def _add_reason(reasons: list[str], reason: str) -> None:
    if reason not in reasons:
        reasons.append(reason)


def _verify_latest_snapshot(
    snapshots_fd: int,
    last_name: object,
    last_bytes: object,
    last_sha256: object,
) -> tuple[os.stat_result | None, datetime | None]:
    if (
        not isinstance(last_name, str)
        or not SNAPSHOT_RE.fullmatch(last_name)
        or isinstance(last_bytes, bool)
        or not isinstance(last_bytes, int)
        or last_bytes <= 0
        or not isinstance(last_sha256, str)
        or not SHA256_RE.fullmatch(last_sha256)
    ):
        return None, None
    name_dt = _parse_snapshot_name_time(last_name)
    if name_dt is None:
        return None, None
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(last_name, os.O_RDONLY | nofollow | nonblock, dir_fd=snapshots_fd)
    except OSError:
        return None, None
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_size <= 0
            or info.st_size != last_bytes
        ):
            return None, None
        hasher = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "rb", closefd=False) as reader:
            while True:
                chunk = reader.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > last_bytes:
                    return None, None
                hasher.update(chunk)
        if total != last_bytes or hasher.hexdigest() != last_sha256:
            return None, None
        return info, name_dt
    except OSError:
        return None, None
    finally:
        os.close(fd)


def _invoke_alert_hook(
    report: dict[str, object],
    alert_hook: str | Path | None,
    alert_timeout: float,
    age_hours: float | None,
) -> None:
    if alert_hook is None or str(alert_hook) == "":
        return
    try:
        hook_path, hook_fd, _ = _open_owner_non_writable_file_fd(Path(alert_hook), require_exec=True)
    except BackupError:
        report["alert_hook_failed"] = True
        return
    try:
        os.set_blocking(hook_fd, True)
        use_proc_fd = Path("/proc/self/fd").is_dir()
        exec_target = f"/proc/self/fd/{hook_fd}" if use_proc_fd else str(hook_path)
        run_kwargs: dict[str, object] = {"pass_fds": (hook_fd,)} if use_proc_fd else {}
        report["alert_hook_invoked"] = True
        reasons = report["reasons"]
        hook_env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "LC_ALL": "C",
            "LANG": "C",
            "HARUJIDO_BACKUP_STATUS": "alert",
            "HARUJIDO_BACKUP_REASONS": ",".join(reasons) if isinstance(reasons, list) else "",
            "HARUJIDO_BACKUP_AGE_HOURS": "" if age_hours is None else f"{age_hours:.2f}",
        }
        payload = (json.dumps(report, ensure_ascii=True) + "\n").encode("utf-8")
        try:
            hook_result = subprocess.run(
                [exec_target],
                input=payload,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=hook_env,
                shell=False,
                timeout=alert_timeout,
                **run_kwargs,
            )
            if hook_result.returncode != 0:
                report["alert_hook_failed"] = True
        except (subprocess.TimeoutExpired, OSError):
            report["alert_hook_failed"] = True
    finally:
        os.close(hook_fd)


def check_backups(
    backup_dir: str | Path,
    *,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    max_retention_days: float = DEFAULT_MAX_RETENTION_DAYS,
    alert_hook: str | Path | None = None,
    alert_timeout: float = DEFAULT_ALERT_TIMEOUT,
    lock_timeout: float = DEFAULT_CHECK_LOCK_TIMEOUT,
    now: datetime | None = None,
) -> dict[str, object]:
    """Read-only check of freshness, checksum/permissions, consistency, and retention ceiling."""
    reasons: list[str] = []
    max_age_val: float | None = None
    max_retention_val: float | None = None
    alert_timeout_val = DEFAULT_ALERT_TIMEOUT
    lock_timeout_val: float | None = None
    current_dt = datetime.now(timezone.utc)

    try:
        alert_timeout_val = _parse_float(alert_timeout, minimum=1.0, maximum=120.0)
    except BackupError:
        _add_reason(reasons, "invalid_args")
    try:
        max_age_val = _parse_float(max_age_hours, minimum=0.0, maximum=MAX_ALLOWED_AGE_HOURS)
    except BackupError:
        _add_reason(reasons, "invalid_args")
    try:
        max_retention_val = _parse_float(
            max_retention_days, minimum=1.0, maximum=MAX_CHECK_RETENTION_DAYS, inclusive_min=True
        )
    except BackupError:
        _add_reason(reasons, "invalid_args")
    try:
        lock_timeout_val = _parse_float(lock_timeout, minimum=0.0, maximum=600.0)
    except BackupError:
        _add_reason(reasons, "invalid_args")
    try:
        current_dt = _utc_now(now)
    except BackupError:
        _add_reason(reasons, "invalid_args")

    age_hours: float | None = None
    snapshot_count = 0
    oldest_age_days: float | None = None
    consecutive_failures = 0
    backup_fd: int | None = None

    if "invalid_args" not in reasons:
        try:
            _, backup_fd = _open_owner_only_dir_fd(backup_dir)
        except (BackupError, OSError):
            _add_reason(reasons, "backup_dir_invalid")

    if backup_fd is not None and lock_timeout_val is not None and max_age_val is not None and max_retention_val is not None:
        try:
            with _dir_lock(backup_fd, ".archive.lock", exclusive=False, timeout=lock_timeout_val, busy_code="lock_busy"):
                status, status_err = _read_status(backup_fd, allow_missing=False, allow_corrupt=False)
                snapshots_fd: int | None = None
                try:
                    snapshots_fd = _open_snapshots_dir_fd(backup_fd, create=False)
                except FileNotFoundError:
                    snapshots_fd = None
                except (BackupError, OSError):
                    _add_reason(reasons, "snapshot_permission_or_type_error")

                try:
                    if status_err is not None:
                        _add_reason(reasons, status_err)
                    elif status is not None:
                        raw_failures = status.get("consecutive_failures")
                        if isinstance(raw_failures, int) and not isinstance(raw_failures, bool) and raw_failures >= 0:
                            consecutive_failures = raw_failures
                        raw_success = status.get("last_success_at")
                        if raw_success is None:
                            _add_reason(reasons, "no_successful_backup")
                        else:
                            last_success_dt = _parse_utc_iso(raw_success)
                            if last_success_dt is None:
                                _add_reason(reasons, "status_invalid")
                            latest_info: os.stat_result | None = None
                            name_dt: datetime | None = None
                            if snapshots_fd is None:
                                _add_reason(reasons, "latest_snapshot_missing_or_invalid")
                            else:
                                latest_info, name_dt = _verify_latest_snapshot(
                                    snapshots_fd,
                                    status.get("last_snapshot_name"),
                                    status.get("last_snapshot_bytes"),
                                    status.get("last_snapshot_sha256"),
                                )
                                if latest_info is None or name_dt is None:
                                    _add_reason(reasons, "latest_snapshot_missing_or_invalid")
                            if last_success_dt is not None:
                                effective_dt = last_success_dt
                                if (current_dt - last_success_dt).total_seconds() / 3600.0 < -0.5:
                                    _add_reason(reasons, "clock_skew")
                                if latest_info is not None and name_dt is not None:
                                    latest_eff_dt = _snapshot_effective_time(str(status["last_snapshot_name"]), latest_info)
                                    if (current_dt - latest_eff_dt).total_seconds() / 3600.0 < -0.5:
                                        _add_reason(reasons, "clock_skew")
                                    if abs((last_success_dt - name_dt).total_seconds()) > TIMESTAMP_DRIFT_SECONDS:
                                        _add_reason(reasons, "status_inconsistent")
                                    effective_dt = min(last_success_dt, latest_eff_dt)
                                age_hours = (current_dt - effective_dt).total_seconds() / 3600.0
                                if age_hours > max_age_val:
                                    _add_reason(reasons, "backup_stale")

                    if snapshots_fd is not None:
                        try:
                            entries = os.listdir(snapshots_fd)
                        except OSError:
                            _add_reason(reasons, "snapshot_permission_or_type_error")
                        else:
                            for name in entries:
                                try:
                                    info = os.stat(name, dir_fd=snapshots_fd, follow_symlinks=False)
                                except OSError:
                                    _add_reason(reasons, "snapshot_permission_or_type_error")
                                    continue
                                if (
                                    stat.S_ISLNK(info.st_mode)
                                    or not stat.S_ISREG(info.st_mode)
                                    or not name.endswith(".cms")
                                ):
                                    _add_reason(reasons, "snapshot_permission_or_type_error")
                                    continue
                                if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                                    _add_reason(reasons, "snapshot_permission_or_type_error")
                                snapshot_count += 1
                                eff_age_days = (current_dt - _snapshot_effective_time(name, info)).total_seconds() / 86400.0
                                if oldest_age_days is None or eff_age_days > oldest_age_days:
                                    oldest_age_days = eff_age_days
                                if eff_age_days > max_retention_val:
                                    _add_reason(reasons, "retention_overdue")
                finally:
                    if snapshots_fd is not None:
                        os.close(snapshots_fd)
        except BackupError as exc:
            _add_reason(reasons, exc.code if exc.code == "lock_busy" else "check_failed")
        except OSError:
            _add_reason(reasons, "check_failed")
        finally:
            os.close(backup_fd)

    report: dict[str, object] = {
        "ok": not reasons,
        "operation": "check",
        "reasons": reasons,
        "age_hours": None if age_hours is None else round(age_hours, 3),
        "max_age_hours": max_age_val,
        "snapshot_count": snapshot_count,
        "oldest_age_days": None if oldest_age_days is None else round(oldest_age_days, 3),
        "max_retention_days": max_retention_val,
        "consecutive_failures": consecutive_failures,
        "alert_hook_invoked": False,
        "alert_hook_failed": False,
    }

    if reasons:
        _invoke_alert_hook(report, alert_hook, alert_timeout_val, age_hours)
    return report


def _opt_value(cli_value: object, env_name: str) -> object | None:
    if cli_value is not None:
        return cli_value
    return _env(env_name)


def _req_value(cli_value: object, env_name: str) -> str:
    value = _opt_value(cli_value, env_name)
    if value is None or str(value) == "":
        raise BackupError("invalid_args")
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = PullArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)

    pull_p = sub.add_parser("pull", allow_abbrev=False)
    pull_p.add_argument("--backup-dir")
    pull_p.add_argument("--target")
    pull_p.add_argument("--identity-file")
    pull_p.add_argument("--known-hosts")
    pull_p.add_argument("--port")
    pull_p.add_argument("--connect-timeout")
    pull_p.add_argument("--transfer-timeout")
    pull_p.add_argument("--max-bytes")
    pull_p.add_argument("--lock-timeout")
    pull_p.add_argument("--pull-lock-timeout")
    pull_p.add_argument("--ssh-bin")

    prune_p = sub.add_parser("prune", allow_abbrev=False)
    prune_p.add_argument("--backup-dir")
    prune_p.add_argument("--retention-days")
    prune_p.add_argument("--lock-timeout")

    check_p = sub.add_parser("check", allow_abbrev=False)
    check_p.add_argument("--backup-dir")
    check_p.add_argument("--max-age-hours")
    check_p.add_argument("--max-retention-days")
    check_p.add_argument("--alert-hook")
    check_p.add_argument("--alert-timeout")
    check_p.add_argument("--lock-timeout")

    args = parser.parse_args(argv)
    try:
        if args.command == "pull":
            result = pull_backup(
                _req_value(args.backup_dir, "HARUJIDO_BACKUP_DIR"),
                _req_value(args.target, "HARUJIDO_BACKUP_SSH_TARGET"),
                _req_value(args.identity_file, "HARUJIDO_BACKUP_SSH_IDENTITY"),
                _req_value(args.known_hosts, "HARUJIDO_BACKUP_SSH_KNOWN_HOSTS"),
                port=_opt_value(args.port, "HARUJIDO_BACKUP_SSH_PORT") or DEFAULT_PORT,
                connect_timeout=_opt_value(args.connect_timeout, "HARUJIDO_BACKUP_CONNECT_TIMEOUT") or DEFAULT_CONNECT_TIMEOUT,
                transfer_timeout=_opt_value(args.transfer_timeout, "HARUJIDO_BACKUP_TRANSFER_TIMEOUT") or DEFAULT_TRANSFER_TIMEOUT,
                max_bytes=_opt_value(args.max_bytes, "HARUJIDO_BACKUP_MAX_BYTES") or DEFAULT_MAX_BYTES,
                lock_timeout=_opt_value(args.lock_timeout, "HARUJIDO_BACKUP_LOCK_TIMEOUT") or DEFAULT_LOCK_TIMEOUT,
                pull_lock_timeout=_opt_value(args.pull_lock_timeout, "HARUJIDO_BACKUP_PULL_LOCK_TIMEOUT") or DEFAULT_PULL_LOCK_TIMEOUT,
                ssh_bin=args.ssh_bin,
            )
        elif args.command == "prune":
            result = prune_backups(
                _req_value(args.backup_dir, "HARUJIDO_BACKUP_DIR"),
                retention_days=_opt_value(args.retention_days, "HARUJIDO_BACKUP_RETENTION_DAYS") or DEFAULT_RETENTION_DAYS,
                lock_timeout=_opt_value(args.lock_timeout, "HARUJIDO_BACKUP_LOCK_TIMEOUT") or DEFAULT_LOCK_TIMEOUT,
            )
        else:
            result = check_backups(
                _opt_value(args.backup_dir, "HARUJIDO_BACKUP_DIR") or "",
                max_age_hours=_opt_value(args.max_age_hours, "HARUJIDO_BACKUP_MAX_AGE_HOURS") or DEFAULT_MAX_AGE_HOURS,
                max_retention_days=_opt_value(args.max_retention_days, "HARUJIDO_BACKUP_MAX_RETENTION_DAYS") or DEFAULT_MAX_RETENTION_DAYS,
                alert_hook=_opt_value(args.alert_hook, "HARUJIDO_BACKUP_ALERT_HOOK"),
                alert_timeout=_opt_value(args.alert_timeout, "HARUJIDO_BACKUP_ALERT_TIMEOUT") or DEFAULT_ALERT_TIMEOUT,
                lock_timeout=_opt_value(args.lock_timeout, "HARUJIDO_BACKUP_LOCK_TIMEOUT") or DEFAULT_CHECK_LOCK_TIMEOUT,
            )
    except BackupError as exc:
        print(json.dumps({"ok": False, "operation": args.command, "error": exc.code}, ensure_ascii=True))
        return 1
    except Exception:
        print(json.dumps({"ok": False, "operation": args.command, "error": "backup_failed"}, ensure_ascii=True))
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
