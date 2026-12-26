#!/usr/bin/env python3
"""Forced-command backup emitter: encrypts SQLite in memory and streams CMS DER.

Designed for SSH authorized_keys forced execution. Plaintext SQLite never
touches disk, temporary CMS staging is unlinked before streaming begins and
verified gone before exit, stdout writes enforce a monotonic deadline, and
error output omits paths, SQL errors, OpenSSL stderr, and private values.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import signal
import stat
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "web"), str(ROOT / "plugins")]
try:
    from harujido_web import snapshots
except Exception:
    snapshots = None

STREAM_FORMAT = "harujido-backup-stream-v1"
EXPECTED_SSH_COMMAND = "harujido-backup-pull-v1"
EMIT_STAGE_RE = re.compile(r"^emit-[0-9a-f]{16}$")
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
MAX_ALLOWED_BYTES = 128 * 1024 * 1024
CHUNK_SIZE = 65536
SQLITE_MAGIC = b"SQLite format 3\x00"


class EmitError(RuntimeError):
    """Controlled failure with a safe machine-readable code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _EmitInterrupted(BaseException):
    """Raised on SIGTERM/SIGINT/SIGHUP so staging cleanup runs deterministically."""


class EmitArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        _write_error("emit_invalid_args")
        self.exit(2)


def _write_error(code: str) -> None:
    try:
        sys.stderr.write(json.dumps({"ok": False, "error": code}, ensure_ascii=True) + "\n")
        sys.stderr.flush()
    except OSError:
        pass


def _validate_timeout(timeout: object) -> float:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or not 0 < timeout <= 60
    ):
        raise EmitError("emit_invalid_args")
    return float(timeout)


def _validate_max_bytes(max_bytes: object) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= MAX_ALLOWED_BYTES:
        raise EmitError("emit_invalid_args")
    return max_bytes


def _format_utc(now: datetime | None) -> str:
    if now is None:
        current = datetime.now(timezone.utc)
    else:
        if now.tzinfo is None or now.utcoffset() is None:
            raise EmitError("emit_invalid_args")
        current = now.astimezone(timezone.utc)
    return current.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sweep_orphans(staging_path: Path) -> None:
    for entry in os.scandir(staging_path):
        if not EMIT_STAGE_RE.fullmatch(entry.name):
            continue
        info = os.lstat(entry.path)
        if stat.S_ISLNK(info.st_mode):
            os.unlink(entry.path)
        elif stat.S_ISDIR(info.st_mode):
            shutil.rmtree(entry.path)
        else:
            os.unlink(entry.path)


def _acquire_lock(staging_path: Path) -> int:
    lock_path = staging_path / ".emit.lock"
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise EmitError("emit_unsafe_path") from None
        raise EmitError("emit_failed") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise EmitError("emit_unsafe_path")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise EmitError("emit_busy") from None
    except BaseException:
        os.close(fd)
        raise
    return fd


def _write_all_bounded(stream, data: bytes, deadline: float) -> None:
    view = memoryview(data)
    written = 0
    out_fd: int | None = None
    try:
        out_fd = stream.fileno()
    except (AttributeError, OSError, io.UnsupportedOperation, ValueError):
        out_fd = None

    if out_fd is None:
        while written < len(view):
            if time.monotonic() >= deadline:
                raise EmitError("emit_timeout")
            try:
                count = stream.write(view[written:])
            except BrokenPipeError:
                raise EmitError("emit_broken_pipe") from None
            except OSError as exc:
                if exc.errno == errno.EPIPE:
                    raise EmitError("emit_broken_pipe") from None
                raise EmitError("emit_failed") from None
            if count is None:
                written = len(view)
            elif count == 0:
                raise EmitError("emit_failed")
            else:
                written += count
        return

    try:
        stream.flush()
    except BrokenPipeError:
        raise EmitError("emit_broken_pipe") from None
    except OSError as exc:
        if exc.errno == errno.EPIPE:
            raise EmitError("emit_broken_pipe") from None
        raise EmitError("emit_failed") from None

    prev_blocking = os.get_blocking(out_fd)
    try:
        os.set_blocking(out_fd, False)
        with selectors.DefaultSelector() as sel:
            sel.register(out_fd, selectors.EVENT_WRITE)
            while written < len(view):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise EmitError("emit_timeout")
                events = sel.select(timeout=remaining)
                if not events:
                    raise EmitError("emit_timeout")
                chunk = view[written : written + CHUNK_SIZE]
                try:
                    count = os.write(out_fd, chunk)
                except BlockingIOError:
                    continue
                except BrokenPipeError:
                    raise EmitError("emit_broken_pipe") from None
                except OSError as exc:
                    if exc.errno == errno.EPIPE:
                        raise EmitError("emit_broken_pipe") from None
                    if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                        continue
                    raise EmitError("emit_failed") from None
                if count == 0:
                    raise EmitError("emit_failed")
                written += count
    finally:
        try:
            os.set_blocking(out_fd, prev_blocking)
        except OSError:
            pass


def _remove_run_dir_strict(run_dir: Path | None) -> None:
    if run_dir is None or not os.path.lexists(run_dir):
        return
    info = os.lstat(run_dir)
    if stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode):
        shutil.rmtree(run_dir)
    else:
        os.unlink(run_dir)


def emit_backup(
    source: str | Path,
    recipient_cert: str | Path,
    staging_dir: str | Path,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    stream=None,
    ssh_original_command: str | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Create an encrypted snapshot in staging, unlink it, stream it bounded on stdout."""
    if snapshots is None:
        raise EmitError("emit_env_error")

    command = os.environ.get("SSH_ORIGINAL_COMMAND") if ssh_original_command is None else ssh_original_command
    if command not in (None, "", EXPECTED_SSH_COMMAND):
        raise EmitError("emit_rejected")

    target_stream = sys.stdout.buffer if stream is None else stream
    if hasattr(target_stream, "isatty") and target_stream.isatty():
        raise EmitError("emit_rejected")

    timeout_val = _validate_timeout(timeout)
    max_bytes_val = _validate_max_bytes(max_bytes)
    created_at = _format_utc(now)
    deadline = time.monotonic() + timeout_val

    try:
        source_path = snapshots._path(source)
        cert_path = snapshots._path(recipient_cert)
        staging_path = snapshots._path(staging_dir)
        snapshots._private_directory(staging_path)
    except (ValueError, OSError):
        raise EmitError("emit_unsafe_path") from None

    for other in (source_path.parent, cert_path.parent):
        if staging_path.is_relative_to(other) or other.is_relative_to(staging_path):
            raise EmitError("emit_unsafe_path")

    lock_fd = _acquire_lock(staging_path)
    installed_handlers: dict[int, object] = {}
    run_dir: Path | None = None
    in_main = threading.current_thread() is threading.main_thread()
    cleanup_failed = False

    def _on_signal(_signum: int, _frame: object) -> None:
        raise _EmitInterrupted()

    try:
        if in_main:
            for sig_name in ("SIGTERM", "SIGINT", "SIGHUP"):
                sig = getattr(signal, sig_name, None)
                if sig is not None:
                    installed_handlers[sig] = signal.getsignal(sig)
                    signal.signal(sig, _on_signal)

        try:
            _sweep_orphans(staging_path)
            run_dir = staging_path / f"emit-{secrets.token_hex(8)}"
            os.mkdir(run_dir, 0o700)
            os.chmod(run_dir, 0o700)
            cms_path = run_dir / "snapshot.cms"

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise EmitError("emit_timeout")
            snapshots.backup(source_path, cms_path, recipient_cert=cert_path, timeout=min(60.0, remaining))

            info = os.lstat(cms_path)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                raise EmitError("emit_failed")
            size = info.st_size
            if not 0 < size <= max_bytes_val:
                raise EmitError("emit_size_exceeded")

            fd = os.open(cms_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                opened = os.fstat(fd)
                if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino) or opened.st_size != size:
                    raise EmitError("emit_failed")

                # Unlink ciphertext and remove staging directory before emitting any bytes.
                try:
                    os.unlink(cms_path)
                    os.rmdir(run_dir)
                except OSError:
                    raise EmitError("emit_cleanup_failed") from None
                run_dir = None

                hasher = hashlib.sha256()
                prefix = b""
                hashed = 0
                with os.fdopen(fd, "rb", closefd=False) as reader:
                    while True:
                        if time.monotonic() >= deadline:
                            raise EmitError("emit_timeout")
                        chunk = reader.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        if len(prefix) < len(SQLITE_MAGIC):
                            prefix += chunk[: len(SQLITE_MAGIC) - len(prefix)]
                        hasher.update(chunk)
                        hashed += len(chunk)
                    if hashed != size or prefix == SQLITE_MAGIC:
                        raise EmitError("emit_failed")
                    digest = hasher.hexdigest()

                    header = {
                        "format": STREAM_FORMAT,
                        "encoding": "cms-aes-256-gcm",
                        "created_at": created_at,
                        "size": size,
                        "sha256": digest,
                    }
                    header_bytes = (
                        json.dumps(header, separators=(",", ":"), ensure_ascii=True) + "\n"
                    ).encode("ascii")
                    _write_all_bounded(target_stream, header_bytes, deadline)

                    reader.seek(0)
                    sent = 0
                    while True:
                        chunk = reader.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        _write_all_bounded(target_stream, chunk, deadline)
                        sent += len(chunk)
                    if sent != size:
                        raise EmitError("emit_failed")
                    if not hasattr(target_stream, "fileno"):
                        try:
                            target_stream.flush()
                        except BrokenPipeError:
                            raise EmitError("emit_broken_pipe") from None
                        except OSError as exc:
                            if exc.errno == errno.EPIPE:
                                raise EmitError("emit_broken_pipe") from None
                            raise EmitError("emit_failed") from None
            finally:
                os.close(fd)
            return header
        except _EmitInterrupted:
            raise EmitError("emit_interrupted") from None
        except EmitError:
            raise
        except TimeoutError:
            raise EmitError("emit_timeout") from None
        except BrokenPipeError:
            raise EmitError("emit_broken_pipe") from None
        except Exception:
            raise EmitError("emit_failed") from None
    finally:
        if in_main and installed_handlers:
            for sig in installed_handlers:
                signal.signal(sig, signal.SIG_IGN)
        try:
            try:
                _remove_run_dir_strict(run_dir)
            except OSError:
                cleanup_failed = True
        finally:
            if in_main and installed_handlers:
                for sig, prev in installed_handlers.items():
                    signal.signal(sig, prev)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(lock_fd)
        if cleanup_failed:
            raise EmitError("emit_cleanup_failed")


def main(argv: list[str] | None = None) -> int:
    parser = EmitArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check-env", action="store_true", help="Verify snapshot dependencies and OpenSSL 3+")
    parser.add_argument("--source")
    parser.add_argument("--recipient-cert")
    parser.add_argument("--staging-dir")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    args = parser.parse_args(argv)
    if args.check_env:
        if snapshots is None:
            _write_error("emit_env_error")
            return 1
        try:
            snapshots._openssl_3(time.monotonic() + 10.0)
        except Exception:
            _write_error("emit_env_error")
            return 1
        print(json.dumps({"ok": True, "operation": "check-env"}, ensure_ascii=True))
        return 0
    if snapshots is None:
        _write_error("emit_env_error")
        return 1
    if not args.source or not args.recipient_cert or not args.staging_dir:
        _write_error("emit_invalid_args")
        return 2
    try:
        emit_backup(
            args.source,
            args.recipient_cert,
            args.staging_dir,
            timeout=args.timeout,
            max_bytes=args.max_bytes,
        )
    except EmitError as exc:
        _write_error(exc.code)
        return 1
    except Exception:
        _write_error("emit_failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
