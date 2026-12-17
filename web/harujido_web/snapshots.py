"""Offline operator snapshots; restoring aggregates never revives browser access."""
import base64
import binascii
from contextlib import closing, contextmanager
from datetime import date
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time

from .metrics import CLIENT_EVENTS, RETIRED_EVENT_VIEWS, SERVER_EVENTS
from .storage import SCHEMA_VERSION, WebStore


INVITE_COLUMNS_BEFORE_READ_CAP = (
    ("token_hash", "TEXT", 0, None, 1), ("session_id", "TEXT", 1, None, 0),
    ("expires_at", "INTEGER", 1, None, 0),
)
COLUMNS = {
    "web_sessions": (("id", "TEXT", 0, None, 1), ("expires", "INTEGER", 1, None, 0), ("profile", "TEXT", 0, None, 0)),
    "metric_receipts": (("session_id", "TEXT", 1, None, 1), ("day", "TEXT", 1, None, 2),
                        ("event", "TEXT", 1, None, 3), ("view", "TEXT", 1, None, 4)),
    "metric_counts": (("day", "TEXT", 1, None, 1), ("event", "TEXT", 1, None, 2),
                      ("view", "TEXT", 1, None, 3), ("count", "INTEGER", 1, None, 0)),
    "compat_invites": (*INVITE_COLUMNS_BEFORE_READ_CAP, ("read_count", "INTEGER", 1, "0", 0)),
    "campaign_feedback": (("day", "TEXT", 1, None, 0), ("campaign", "TEXT", 1, None, 0),
                          ("text", "TEXT", 1, None, 0)),
    "feedback_receipts": (("session_id", "TEXT", 1, None, 1), ("day", "TEXT", 1, None, 2),
                          ("campaign", "TEXT", 1, None, 3)),
}
EVENTS = {**CLIENT_EVENTS, **SERVER_EVENTS}
# A backup taken before a label was retired must stay restorable.
EVENTS = {event: views | RETIRED_EVENT_VIEWS.get(event, set()) for event, views in EVENTS.items()}
SOURCE_ROOT = Path(__file__).resolve().parents[2]


class PublicationUncertainError(RuntimeError):
    """The new destination could not be safely removed after publication failed."""


def _path(value):
    path = Path(value)
    if ".." in path.parts:
        raise ValueError("Parent traversal is not supported")
    path = path.absolute()
    if path.is_relative_to(SOURCE_ROOT) or ".git" in path.parts:
        raise ValueError("Database files must stay outside this source checkout")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError("Symbolic links are not supported")
    return path


def _deadline(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("Timeout must be between zero and sixty seconds")
    end = time.monotonic() + timeout

    def check(*_):
        if time.monotonic() >= end:
            raise TimeoutError("Snapshot operation exceeded its time budget")

    return check, end


def _private_file(path):
    path = _path(path)
    _private_directory(path.parent)
    info = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Source must be an owner-only regular file")
    return path, info


@contextmanager
def _source(path, end):
    path, _ = _private_file(path)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)
    try:
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        db.set_progress_handler(lambda: int(time.monotonic() >= end), 1000)
        yield db
    finally:
        db.close()


def _validate(db):
    objects = dict(db.execute("SELECT name, type FROM sqlite_master WHERE type != 'index'"))
    # Backups from before compatibility invites or campaign feedback remain restorable.
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= SCHEMA_VERSION:
        raise ValueError("Unsupported database schema")
    tables = set(COLUMNS)
    if version < 2:
        tables.difference_update({"campaign_feedback", "feedback_receipts"})
    if version == 0 and "compat_invites" not in objects:
        tables.remove("compat_invites")
    if objects != dict.fromkeys(tables, "table"):
        raise ValueError("Unsupported database schema")
    if version >= 2 and not db.execute(
        "SELECT wr FROM pragma_table_list WHERE schema = 'main' AND name = 'feedback_receipts'"
    ).fetchone()[0]:
        raise ValueError("Unsupported database receipt layout")
    for table in tables:
        # Table names are constants, never database-provided SQL.
        columns = tuple(tuple(row)[1:] for row in db.execute(f"PRAGMA table_info({table})"))
        legacy_invites = version == 0 and table == "compat_invites" and columns == INVITE_COLUMNS_BEFORE_READ_CAP
        if columns != COLUMNS[table] and not legacy_invites:
            raise ValueError("Unsupported database columns")
        expected_keys = ([(0, 0, "web_sessions", "session_id", "id", "NO ACTION", "CASCADE", "NONE")]
                         if table in {"metric_receipts", "compat_invites", "feedback_receipts"} else [])
        if [tuple(row) for row in db.execute(f"PRAGMA foreign_key_list({table})")] != expected_keys:
            raise ValueError("Unsupported database foreign keys")
    if tuple(db.execute("PRAGMA integrity_check(1)").fetchone()) != ("ok",):
        raise ValueError("Database integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Database foreign keys are inconsistent")


def _private_directory(path):
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Directory must exist and be owner-only")


def _unused_destination(destination):
    # A stale WAL/journal beside an absent main DB is not a fresh database path.
    if any(os.path.lexists(str(destination) + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError("Destination already exists")


@contextmanager
def _destination(value, *, filename="data.sqlite3"):
    destination = _path(value)
    parent = destination.parent
    _private_directory(parent)
    _unused_destination(destination)
    linked = False
    try:
        with tempfile.TemporaryDirectory(prefix=".harujido-snapshot-", dir=parent) as temporary:
            stage = Path(temporary) / filename
            _create_private_file(stage)
            yield stage
            # Publish only a completed file, atomically and without replacing any path.
            with stage.open("rb") as stream:
                os.fsync(stream.fileno())
            _unused_destination(destination)
            os.link(stage, destination, follow_symlinks=False)
            linked = True
            try:
                directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except OSError:
                try:
                    published = destination.stat(follow_symlinks=False)
                    staged = stage.stat()
                    if (published.st_dev, published.st_ino) != (staged.st_dev, staged.st_ino):
                        raise PublicationUncertainError("Published file was replaced")
                    destination.unlink()
                    linked = False
                except OSError:
                    raise PublicationUncertainError("Publication rollback failed") from None
                raise
    except OSError:
        if linked:
            # Even a staging-directory cleanup failure must not imply no output
            # exists. A private completed destination may already be durable.
            raise PublicationUncertainError("Output published but final cleanup failed") from None
        raise


def _run_openssl(openssl, end, *args, input_bytes=None):
    remaining = end - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Snapshot operation exceeded its time budget")
    input_options = {"stdin": subprocess.DEVNULL} if input_bytes is None else {"input": input_bytes}
    try:
        result = subprocess.run(
            [openssl, *args], capture_output=True, **input_options,
            env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "LANG": "C"},
            timeout=remaining,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError("Snapshot operation exceeded its time budget") from None
    if result.returncode:
        raise ValueError("OpenSSL snapshot command failed")
    return result.stdout


def _openssl_3(end):
    openssl = shutil.which("openssl")
    if not openssl or not re.match(rb"^OpenSSL ([3-9]|[1-9][0-9]+)\.", _run_openssl(openssl, end, "version")):
        raise ValueError("OpenSSL 3 or later is required")
    return openssl


def _validate_recipient_cert(cert_path, openssl, end) -> tuple[bytes, tuple[str, ...]]:
    path = _path(cert_path)
    parent = path.parent.stat()
    info = path.stat(follow_symlinks=False)
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o022
            or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022 or not 0 < info.st_size <= 65536):
        raise ValueError("Unsafe recipient certificate permissions or size")
    stripped = path.read_bytes().strip()
    match = re.fullmatch(
        rb"-----BEGIN CERTIFICATE-----\r?\n([A-Za-z0-9+/=]+(?:\r?\n[A-Za-z0-9+/=]+)*)"
        rb"\r?\n-----END CERTIFICATE-----", stripped,
    )
    if not match:
        raise ValueError("Expected a single public recipient certificate")
    try:
        decoded = base64.b64decode(b"".join(match[1].splitlines()), validate=True)
    except binascii.Error:
        raise ValueError("Expected a single public recipient certificate") from None
    cert_pem = stripped + b"\n"
    canonical_der = _run_openssl(openssl, end, "x509", "-inform", "PEM", "-outform", "DER",
                                 input_bytes=cert_pem)
    if decoded != canonical_der:
        raise ValueError("Expected a single public recipient certificate")
    spki = _run_openssl(
        openssl, end, "x509", "-noout", "-text", "-certopt",
        "no_header,no_version,no_serial,no_signame,no_validity,no_subject,no_issuer,no_extensions,no_sigdump",
        input_bytes=cert_pem,
    )
    algorithm = re.search(rb"Public Key Algorithm: ([^\r\n]+)", spki)
    if algorithm and algorithm[1] == b"rsaEncryption":
        bits = re.search(rb"(?:RSA )?Public-Key: \((\d+) bit\)", spki)
        if bits and int(bits[1]) >= 2048:
            return cert_pem, ("-keyopt", "rsa_padding_mode:oaep", "-keyopt", "rsa_oaep_md:sha256")
    if algorithm and algorithm[1] == b"id-ecPublicKey":
        curve = re.search(rb"ASN1 OID: (\S+)", spki)
        if curve and curve[1] in {b"prime256v1", b"secp384r1", b"secp521r1"}:
            return cert_pem, ("-keyopt", "ecdh_kdf_md:sha256")
    raise ValueError("Unsupported recipient certificate public key")


def _validate_private_key(key_path) -> Path:
    path, info = _private_file(key_path)
    if not 0 < info.st_size <= 65536:
        raise ValueError("Invalid private key size")
    return path


def _create_private_file(path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


def backup(source, destination, *, recipient_cert, timeout=10):
    """Create an encrypted full snapshot from a consistent SQLite backup."""
    check, end = _deadline(timeout)
    openssl = _openssl_3(end)
    cert_pem, keyopts = _validate_recipient_cert(recipient_cert, openssl, end)
    with _source(source, end) as src, _destination(destination, filename="data.cms") as stage:
        with closing(sqlite3.connect(":memory:", isolation_level=None)) as mem:
            mem.execute("PRAGMA temp_store = MEMORY")
            src.backup(mem, pages=128, progress=check, sleep=0.02)
            mem.set_progress_handler(lambda: int(time.monotonic() >= end), 1000)
            _validate(mem)
            # Rebuild the memory image with a standalone rollback-mode header.
            mem.execute("VACUUM")
            _validate(mem)
            plaintext = mem.serialize()
        check()
        cert_stage = stage.parent / "recipient.crt"
        _create_private_file(cert_stage)
        try:
            cert_stage.write_bytes(cert_pem)
            _run_openssl(openssl, end, "cms", "-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER",
                         "-out", str(stage), "-recip", str(cert_stage), *keyopts, input_bytes=plaintext)
            with stage.open("rb") as stream:
                header = stream.read(16)
                if not header or header == b"SQLite format 3\x00":
                    raise ValueError("Invalid encrypted snapshot")
        finally:
            cert_stage.unlink(missing_ok=True)
    return {"ok": True, "operation": "backup", "contains_private_session_data": True,
            "encrypted": True, "encryption": "cms-aes-256-gcm"}


def _copy_aggregates(src, stage, check, end):
    count = 0
    src.execute("BEGIN")
    _validate(src)
    store = WebStore(stage)
    with store.connect() as dst:
        dst.set_progress_handler(lambda: int(time.monotonic() >= end), 1000)
        for day, event, view, total in src.execute("SELECT day, event, view, count FROM metric_counts"):
            check()
            if (not isinstance(day, str) or date.fromisoformat(day).isoformat() != day
                    or not isinstance(event, str) or not isinstance(view, str)
                    or view not in EVENTS.get(event, set()) or type(total) is not int or total < 0):
                raise ValueError("Unsupported daily aggregate")
            dst.execute("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", (day, event, view, total))
            count += 1
        _validate(dst)
        check()
    return count


def _read_authenticated_snapshot(source_path, openssl, end):
    raw = source_path.read_bytes()
    command = ("cms", "-cmsout", "-inform", "DER")
    canonical = _run_openssl(openssl, end, *command, "-outform", "DER", input_bytes=raw)
    if canonical != raw:
        raise ValueError("Unsupported encrypted snapshot format")
    del canonical
    printed = _run_openssl(openssl, end, *command, "-noout", "-print", input_bytes=raw)
    auth_envelope = re.match(
        rb"CMS_ContentInfo:[ \t]*\r?\n"
        rb"  contentType: id-smime-ct-authEnvelopedData \(1\.2\.840\.113549\.1\.9\.16\.1\.23\)[ \t]*\r?\n"
        rb"  d\.authEnvelopedData:[ \t]*\r?\n",
        printed,
    )
    aes_gcm = re.search(
        rb"\r?\n    authEncryptedContentInfo:[ \t]*\r?\n"
        rb"      contentType: pkcs7-data \(1\.2\.840\.113549\.1\.7\.1\)[ \t]*\r?\n"
        rb"      contentEncryptionAlgorithm:[ \t]*\r?\n"
        rb"        algorithm: aes-256-gcm \(2\.16\.840\.1\.101\.3\.4\.1\.46\)[ \t]*\r?\n",
        printed,
    )
    if not auth_envelope or not aes_gcm:
        raise ValueError("Unsupported encrypted snapshot cipher")
    return raw


def restore_aggregates(source, destination, *, private_key=None, timeout=10):
    """Create a new store with daily counts only; all users must register again."""
    check, end = _deadline(timeout)
    if private_key is None:
        with _source(source, end) as src, _destination(destination) as stage:
            count = _copy_aggregates(src, stage, check, end)
    else:
        openssl = _openssl_3(end)
        key = _validate_private_key(private_key)
        source_path, _ = _private_file(source)
        raw = _read_authenticated_snapshot(source_path, openssl, end)
        plaintext = _run_openssl(openssl, end, "cms", "-decrypt", "-binary", "-inform", "DER",
                                 "-inkey", str(key), input_bytes=raw)
        check()
        with closing(sqlite3.connect(":memory:", isolation_level=None)) as src:
            try:
                src.deserialize(plaintext)
            except (sqlite3.DatabaseError, ValueError):
                raise ValueError("Invalid decrypted database") from None
            src.execute("PRAGMA temp_store = MEMORY")
            src.execute("PRAGMA query_only = ON")
            src.execute("PRAGMA trusted_schema = OFF")
            src.set_progress_handler(lambda: int(time.monotonic() >= end), 1000)
            with _destination(destination) as stage:
                count = _copy_aggregates(src, stage, check, end)
    return {"ok": True, "operation": "restore-aggregates", "aggregate_rows": count,
            "sessions_restored": 0, "profiles_restored": 0, "receipts_restored": 0}
