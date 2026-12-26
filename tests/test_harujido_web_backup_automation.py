"""Synthetic tests for forced-command backup emit, pull, prune, and health checks."""
from __future__ import annotations

import ast
import configparser
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
DEPLOY = REPO / "web" / "deploy"
EMIT_SCRIPT = SCRIPTS / "harujido_web_backup_emit.py"
PULL_SCRIPT = SCRIPTS / "harujido_web_backup_pull.py"
SNAPSHOT_SCRIPT = SCRIPTS / "harujido_web_snapshot.py"

sys.path[:0] = [str(SCRIPTS), str(REPO / "web"), str(REPO / "plugins")]
import harujido_web_backup_emit as emit_mod
import harujido_web_backup_pull as pull_mod
from harujido_web import feedback, snapshots
from harujido_web.storage import WebStore


def _make_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.chmod(0o700)
    return path


def _write_exec(path: Path, body: str, mode: int = 0o700) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(mode)
    return path


def _make_wal_db(db_dir: Path, *, extra_rows: int = 0) -> tuple[WebStore, str, dict[str, str]]:
    store = WebStore(db_dir / "web.sqlite3")
    token = store.create(3600)
    profile = {"display_name": "synthetic_backup_person", "birth_date": "1991-02-03"}
    store.save(token, profile)
    store.record_event(token, "2026-12-20", "visit", "entry")
    assert store.record_sample_event(token, "2026-12-20", "product_sample_viewed", "new_year_2027_v1") == "inserted"
    assert (
        store.record_sample_event(
            token, "2026-12-20", feedback.RECEIPT, "new_year_2027_v1",
            feedback_text="synthetic feedback text",
        )
        == "inserted"
    )
    if extra_rows:
        with store.connect() as db:
            db.executemany(
                "INSERT INTO campaign_feedback(day, campaign, text) VALUES (?, ?, ?)",
                [("2026-12-20", "new_year_2027_v1", f"synthetic-pad-{i}-" + ("x" * 200)) for i in range(extra_rows)],
            )
    with sqlite3.connect(store.path) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute(
            "UPDATE web_sessions SET profile = ?",
            (json.dumps({"display_name": "synthetic_wal_person", "birth_date": "1991-02-03"}),),
        )
        writer.commit()
    assert Path(str(store.path) + "-wal").stat().st_size > 0
    return store, token, profile


def _make_pull_env(tmp_path: Path, make_snapshot_credentials) -> dict[str, Path]:
    cert, key = make_snapshot_credentials(name="creds")
    cert.chmod(0o600)
    base = _make_private_dir(tmp_path / "env")
    db_dir = _make_private_dir(base / "db")
    staging_dir = _make_private_dir(base / "staging")
    backup_dir = _make_private_dir(base / "backup")
    ssh_dir = _make_private_dir(base / "ssh")
    identity = ssh_dir / "backup_ed25519"
    identity.write_text("synthetic-ssh-identity\n", encoding="ascii")
    identity.chmod(0o600)
    known_hosts = ssh_dir / "known_hosts"
    known_hosts.write_text("# pinned host\nexample.invalid ssh-ed25519 AAAAsynthetic\n", encoding="ascii")
    known_hosts.chmod(0o600)
    return {
        "base": base,
        "db_dir": db_dir,
        "cert": cert,
        "key": key,
        "staging_dir": staging_dir,
        "backup_dir": backup_dir,
        "identity": identity,
        "known_hosts": known_hosts,
    }


def _make_emit_fake_ssh(path: Path, env: dict[str, Path], source_db: Path, argv_log: Path) -> Path:
    return _write_exec(
        path,
        textwrap.dedent(
            f"""\
            #!{sys.executable}
            import json, os, subprocess, sys
            from pathlib import Path
            Path({str(argv_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
            remote_cmd = sys.argv[-1]
            child_env = dict(os.environ)
            child_env["SSH_ORIGINAL_COMMAND"] = remote_cmd
            proc = subprocess.run(
                [{sys.executable!r}, "-B", {str(EMIT_SCRIPT)!r},
                 "--source", {str(source_db)!r},
                 "--recipient-cert", {str(env["cert"])!r},
                 "--staging-dir", {str(env["staging_dir"])!r}],
                env=child_env,
            )
            raise SystemExit(proc.returncode)
            """
        ),
    )


def _make_payload_fake_ssh(path: Path, script_body: str) -> Path:
    return _write_exec(path, f"#!{sys.executable}\n{textwrap.dedent(script_body)}")


def _header(payload: bytes, *, created_at: str = "2026-12-26T00:00:00Z", sha256: str | None = None, size: int | None = None) -> bytes:
    obj = {
        "format": "harujido-backup-stream-v1",
        "encoding": "cms-aes-256-gcm",
        "created_at": created_at,
        "size": len(payload) if size is None else size,
        "sha256": hashlib.sha256(payload).hexdigest() if sha256 is None else sha256,
    }
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode("ascii")


def _set_mtime(path: Path, dt: datetime) -> None:
    ts = dt.timestamp()
    os.utime(path, (ts, ts))


def _make_cms_bytes(source: Path, cert: Path, tmp_path: Path, name: str = "sample.cms") -> bytes:
    out = tmp_path / name
    snapshots.backup(source, out, recipient_cert=cert)
    return out.read_bytes()


def test_e2e_wal_emit_pull_verify_and_aggregate_only_restore(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, token, _ = _make_wal_db(env["db_dir"])
    _, wrong_key = make_snapshot_credentials(name="wrong_creds")
    argv_log = env["base"] / "ssh-argv.json"
    fake_ssh = _make_emit_fake_ssh(env["base"] / "fake-ssh", env, store.path, argv_log)
    now = datetime(2026, 12, 26, 3, 15, 0, tzinfo=timezone.utc)

    result = pull_mod.pull_backup(
        env["backup_dir"],
        "backup@example.invalid",
        env["identity"],
        env["known_hosts"],
        ssh_bin=fake_ssh,
        now=now,
    )
    assert result["ok"] is True
    assert result["operation"] == "pull"
    assert pull_mod.SNAPSHOT_RE.fullmatch(result["snapshot_name"])

    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    for required in (
        "-F",
        "/dev/null",
        "-T",
        "-n",
        "BatchMode=yes",
        "ControlMaster=no",
        "ControlPath=none",
        "ControlPersist=no",
        "IdentitiesOnly=yes",
        "IdentityAgent=none",
        "StrictHostKeyChecking=yes",
        f"UserKnownHostsFile={env['known_hosts']}",
        "GlobalKnownHostsFile=/dev/null",
        "ForwardAgent=no",
        "ForwardX11=no",
        "ClearAllForwardings=yes",
        "PermitLocalCommand=no",
        "RequestTTY=no",
        "--",
        "backup@example.invalid",
        "harujido-backup-pull-v1",
    ):
        assert required in argv

    # Server staging directory must have no leftover temporary snapshots.
    assert sorted(p.name for p in env["staging_dir"].iterdir()) == [".emit.lock"]

    cms_path = env["backup_dir"] / "snapshots" / result["snapshot_name"]
    assert cms_path.stat().st_mode & 0o777 == 0o600
    raw = cms_path.read_bytes()
    assert not raw.startswith(b"SQLite format 3\x00")
    for needle in (b"synthetic_wal_person", b"synthetic_backup_person", b"synthetic feedback text"):
        assert needle not in raw

    # Wrong key fails aggregate restore.
    wrong_out = env["base"] / "wrong-restored.sqlite3"
    wrong_proc = subprocess.run(
        [
            sys.executable, "-B", str(SNAPSHOT_SCRIPT), "restore-aggregates",
            "--source", str(cms_path), "--destination", str(wrong_out), "--private-key", str(wrong_key),
        ],
        capture_output=True, text=True, timeout=15,
    )
    assert wrong_proc.returncode == 1
    assert not wrong_out.exists()

    # Right key restores daily aggregates only, with zero sessions/profiles/receipts/feedback.
    restored = env["base"] / "restored.sqlite3"
    ok_proc = subprocess.run(
        [
            sys.executable, "-B", str(SNAPSHOT_SCRIPT), "restore-aggregates",
            "--source", str(cms_path), "--destination", str(restored), "--private-key", str(env["key"]),
        ],
        capture_output=True, text=True, timeout=15,
    )
    assert ok_proc.returncode == 0
    payload = json.loads(ok_proc.stdout)
    assert payload["aggregate_rows"] == 2
    assert payload["sessions_restored"] == 0
    assert payload["profiles_restored"] == 0
    assert payload["receipts_restored"] == 0
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT day, event, view, count FROM metric_counts ORDER BY event").fetchall() == [
            ("2026-12-20", "product_sample_viewed", "new_year_2027_v1", 1),
            ("2026-12-20", "visit", "entry", 1),
        ]
        assert db.execute("SELECT * FROM web_sessions").fetchall() == []
        assert db.execute("SELECT * FROM metric_receipts").fetchall() == []
        assert db.execute("SELECT * FROM campaign_feedback").fetchall() == []
        assert db.execute("SELECT * FROM feedback_receipts").fetchall() == []

    # Health check immediately passes.
    health = pull_mod.check_backups(env["backup_dir"], now=now + timedelta(minutes=5))
    assert health["ok"] is True
    assert health["reasons"] == []
    assert health["snapshot_count"] == 1
    assert token not in json.dumps(result)


def test_emitter_rejects_unauthorized_command_tty_and_missing_deps(tmp_path, make_snapshot_credentials, monkeypatch):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])

    def unexpected_backup(*_args, **_kwargs):
        pytest.fail("backup must not run for rejected SSH_ORIGINAL_COMMAND")

    monkeypatch.setattr(snapshots, "backup", unexpected_backup)
    out = io.BytesIO()
    with pytest.raises(emit_mod.EmitError, match="emit_rejected"):
        emit_mod.emit_backup(
            store.path, env["cert"], env["staging_dir"],
            stream=out, ssh_original_command="sh -c id",
        )
    assert list(env["staging_dir"].iterdir()) == []
    assert out.getvalue() == b""

    class FakeTTY(io.BytesIO):
        def isatty(self):
            return True

    with pytest.raises(emit_mod.EmitError, match="emit_rejected"):
        emit_mod.emit_backup(
            store.path, env["cert"], env["staging_dir"],
            stream=FakeTTY(), ssh_original_command="harujido-backup-pull-v1",
        )
    assert list(env["staging_dir"].iterdir()) == []

    # L2: missing runtime dependencies must emit safe JSON without traceback or paths.
    proc = subprocess.run(
        [
            sys.executable, "-S", "-B", str(EMIT_SCRIPT),
            "--source", str(store.path),
            "--recipient-cert", str(env["cert"]),
            "--staging-dir", str(env["staging_dir"]),
        ],
        capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert json.loads(proc.stderr) == {"ok": False, "error": "emit_env_error"}
    assert str(REPO) not in proc.stderr
    assert "Traceback" not in proc.stderr

    # --check-env succeeds with dependencies and fails cleanly without them.
    ok_env = subprocess.run(
        [sys.executable, "-B", str(EMIT_SCRIPT), "--check-env"],
        capture_output=True, text=True, timeout=10,
    )
    assert ok_env.returncode == 0
    assert json.loads(ok_env.stdout) == {"ok": True, "operation": "check-env"}
    assert ok_env.stderr == ""

    bad_env = subprocess.run(
        [sys.executable, "-S", "-B", str(EMIT_SCRIPT), "--check-env"],
        capture_output=True, text=True, timeout=10,
    )
    assert bad_env.returncode == 1
    assert bad_env.stdout == ""
    assert json.loads(bad_env.stderr) == {"ok": False, "error": "emit_env_error"}


@pytest.mark.parametrize("sig_name", ["SIGTERM", "SIGINT", "SIGHUP"])
def test_emitter_early_unlink_signals_cleanup_failure_and_orphan_sweep(tmp_path, make_snapshot_credentials, sig_name):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])

    # Real signal during emit pause: staging dir is ALREADY unlinked before stdout write starts.
    barrier_script = env["base"] / f"sig_{sig_name}.py"
    barrier_script.write_text(
        textwrap.dedent(
            f"""\
            import sys, time
            sys.path[:0] = [{str(SCRIPTS)!r}, {str(REPO / "web")!r}, {str(REPO / "plugins")!r}]
            import harujido_web_backup_emit as emit_mod
            orig = emit_mod._write_all_bounded
            def pause_once(stream, data, deadline):
                print("READY", file=sys.stderr, flush=True)
                time.sleep(10)
                return orig(stream, data, deadline)
            emit_mod._write_all_bounded = pause_once
            raise SystemExit(emit_mod.main([
                "--source", {str(store.path)!r},
                "--recipient-cert", {str(env["cert"])!r},
                "--staging-dir", {str(env["staging_dir"])!r},
            ]))
            """
        ),
        encoding="utf-8",
    )
    proc = subprocess.Popen(
        [sys.executable, "-u", "-B", str(barrier_script)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ready = proc.stderr.readline()
        assert "READY" in ready
        # H1: ciphertext directory entry must already be gone before streaming begins.
        assert sorted(p.name for p in env["staging_dir"].iterdir()) == [".emit.lock"]
        proc.send_signal(getattr(signal, sig_name))
        out, err = proc.communicate(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate(timeout=5)
    assert proc.returncode == 1
    assert out == ""
    assert json.loads(err) == {"ok": False, "error": "emit_interrupted"}
    assert sorted(p.name for p in env["staging_dir"].iterdir()) == [".emit.lock"]


def test_emitter_broken_pipe_cleanup_failure_stalled_pipe_and_strict_orphans(tmp_path, make_snapshot_credentials, monkeypatch):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"], extra_rows=1500)

    # BrokenPipeError midway through body write must still leave staging clean.
    class BreakingStream(io.BytesIO):
        def __init__(self):
            super().__init__()
            self.writes = 0

        def write(self, b):
            self.writes += 1
            if self.writes >= 2:
                raise BrokenPipeError("synthetic broken pipe")
            return super().write(b)

    with pytest.raises(emit_mod.EmitError, match="emit_broken_pipe"):
        emit_mod.emit_backup(
            store.path, env["cert"], env["staging_dir"],
            stream=BreakingStream(), ssh_original_command="harujido-backup-pull-v1",
        )
    assert sorted(p.name for p in env["staging_dir"].iterdir()) == [".emit.lock"]

    # H1: cleanup PermissionError must fail emit with exit 1 and emit_cleanup_failed.
    fail_unlink_script = env["base"] / "fail_unlink.py"
    fail_unlink_script.write_text(
        textwrap.dedent(
            f"""\
            import os, sys
            sys.path[:0] = [{str(SCRIPTS)!r}, {str(REPO / "web")!r}, {str(REPO / "plugins")!r}]
            import harujido_web_backup_emit as emit_mod
            def deny_unlink(path, *a, **kw):
                if "emit-" in str(path):
                    raise PermissionError("synthetic deny unlink")
                return os.unlink.__wrapped__(path, *a, **kw)
            orig_unlink = os.unlink
            def deny_only_emit(path, *a, **kw):
                if "snapshot.cms" in str(path):
                    raise PermissionError("synthetic deny unlink")
                return orig_unlink(path, *a, **kw)
            emit_mod.os.unlink = deny_only_emit
            raise SystemExit(emit_mod.main([
                "--source", {str(store.path)!r},
                "--recipient-cert", {str(env["cert"])!r},
                "--staging-dir", {str(env["staging_dir"])!r},
            ]))
            """
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-B", str(fail_unlink_script)],
        capture_output=True, text=True, timeout=15,
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert json.loads(proc.stderr) == {"ok": False, "error": "emit_cleanup_failed"}
    # Clean up the synthetic leftover created by deny_only_emit before next check.
    for entry in env["staging_dir"].iterdir():
        if entry.name.startswith("emit-"):
            shutil.rmtree(entry)

    # H2: real stalled os.pipe() reader must time out cleanly and release .emit.lock.
    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(write_fd, "wb") as writer:
            start = time.monotonic()
            with pytest.raises(emit_mod.EmitError, match="emit_timeout"):
                emit_mod.emit_backup(
                    store.path, env["cert"], env["staging_dir"],
                    timeout=0.5, stream=writer, ssh_original_command="harujido-backup-pull-v1",
                )
            assert time.monotonic() - start < 4.0
    finally:
        os.close(read_fd)
    assert sorted(p.name for p in env["staging_dir"].iterdir()) == [".emit.lock"]

    # M4: only exact emit-<16hex> orphans are swept; unrelated emit-* entries stay untouched.
    orphan_match = env["staging_dir"] / "emit-0123456789abcdef"
    orphan_match.mkdir(mode=0o700)
    (orphan_match / "leftover.cms").write_bytes(b"stale")
    unrelated = env["staging_dir"] / "emit-keep"
    unrelated.mkdir(mode=0o700)
    outside_target = env["base"] / "keep-me.txt"
    outside_target.write_text("do not delete", encoding="utf-8")
    (env["staging_dir"] / "emit-fedcba9876543210").symlink_to(outside_target)
    emit_mod.emit_backup(
        store.path, env["cert"], env["staging_dir"],
        stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
    )
    assert not orphan_match.exists()
    assert not (env["staging_dir"] / "emit-fedcba9876543210").exists()
    assert unrelated.exists()
    assert outside_target.read_text(encoding="utf-8") == "do not delete"


def test_emitter_busy_overlap_and_path_redaction(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])

    # Lock contention reports emit_busy.
    lock_path = env["staging_dir"] / ".emit.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(emit_mod.EmitError, match="emit_busy"):
            emit_mod.emit_backup(
                store.path, env["cert"], env["staging_dir"],
                stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
            )
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    # Overlapping, symlink, and group-readable staging directories are rejected.
    with pytest.raises(emit_mod.EmitError, match="emit_unsafe_path"):
        emit_mod.emit_backup(
            store.path, env["cert"], env["db_dir"],
            stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
        )
    nested = _make_private_dir(env["cert"].parent / "nested-stage")
    with pytest.raises(emit_mod.EmitError, match="emit_unsafe_path"):
        emit_mod.emit_backup(
            store.path, env["cert"], nested,
            stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
        )
    link_stage = env["base"] / "link-stage"
    link_stage.symlink_to(env["staging_dir"])
    with pytest.raises(emit_mod.EmitError, match="emit_unsafe_path"):
        emit_mod.emit_backup(
            store.path, env["cert"], link_stage,
            stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
        )
    env["staging_dir"].chmod(0o750)
    with pytest.raises(emit_mod.EmitError, match="emit_unsafe_path"):
        emit_mod.emit_backup(
            store.path, env["cert"], env["staging_dir"],
            stream=io.BytesIO(), ssh_original_command="harujido-backup-pull-v1",
        )

    # CLI error output must never echo private paths.
    marker = "synthetic_secret_stage_name"
    proc = subprocess.run(
        [
            sys.executable, "-B", str(EMIT_SCRIPT),
            "--source", str(store.path),
            "--recipient-cert", str(env["cert"]),
            "--staging-dir", str(env["base"] / marker),
        ],
        capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert json.loads(proc.stderr) == {"ok": False, "error": "emit_unsafe_path"}
    assert marker not in proc.stderr


def test_pull_never_writes_unverified_plaintext_to_disk(tmp_path, make_snapshot_credentials, monkeypatch):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])
    plain = store.path.read_bytes()
    fake_ssh = _make_payload_fake_ssh(
        env["base"] / "plain-ssh",
        f"""\
        import sys
        sys.stdout.buffer.write({_header(plain)!r})
        sys.stdout.buffer.write({plain!r})
        sys.stdout.buffer.flush()
        """,
    )
    orig_open = os.open
    opened_in_snapshots: list[str] = []

    def spy_open(path, flags, *args, **kwargs):
        if "snapshots" in str(path) or ".pull-" in str(path):
            opened_in_snapshots.append(str(path))
        return orig_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(pull_mod.os, "open", spy_open)
    with pytest.raises(pull_mod.BackupError, match="invalid_cms"):
        pull_mod.pull_backup(
            env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
            ssh_bin=fake_ssh,
        )
    # B1: zero snapshot files, zero temp writes, snapshots/ never even created.
    assert not (env["backup_dir"] / "snapshots").exists()
    assert opened_in_snapshots == []


@pytest.mark.parametrize("case, expected_error", [
    ("truncated", "payload_size_mismatch"),
    ("trailing", "payload_size_mismatch"),
    ("bad_sha", "sha256_mismatch"),
    ("ssh_nonzero", "ssh_failed"),
    ("plaintext_sqlite", "invalid_cms"),
    ("aes_cbc", "invalid_cms"),
    ("oversized_header", "invalid_header"),
    ("bad_format", "invalid_header"),
])
def test_pull_rejects_corrupted_or_unauthenticated_streams(tmp_path, make_snapshot_credentials, case, expected_error):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])
    valid_cms = _make_cms_bytes(store.path, env["cert"], env["base"])
    stderr_sentinel = "SENSITIVE_REMOTE_PATH_MARKER"

    t0 = datetime(2026, 12, 25, 3, 15, 0, tzinfo=timezone.utc)
    good_ssh = _make_payload_fake_ssh(
        env["base"] / "good-ssh",
        f"""\
        import sys
        data = {valid_cms!r}
        sys.stdout.buffer.write({_header(valid_cms)!r})
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        """,
    )
    seeded = pull_mod.pull_backup(
        env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
        ssh_bin=good_ssh, now=t0,
    )

    if case == "truncated":
        body = _header(valid_cms) + valid_cms[:-5]
        rc = 0
    elif case == "trailing":
        body = _header(valid_cms) + valid_cms + b"extra"
        rc = 0
    elif case == "bad_sha":
        body = _header(valid_cms, sha256="0" * 64) + valid_cms
        rc = 0
    elif case == "ssh_nonzero":
        body = b""
        rc = 255
    elif case == "plaintext_sqlite":
        plain = store.path.read_bytes()
        body = _header(plain) + plain
        rc = 0
    elif case == "aes_cbc":
        cbc_path = env["base"] / "cbc.cms"
        subprocess.run(
            [
                "openssl", "cms", "-encrypt", "-binary", "-aes-256-cbc", "-outform", "DER",
                "-in", str(store.path), "-out", str(cbc_path), "-recip", str(env["cert"]),
            ],
            check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=10,
        )
        cbc_bytes = cbc_path.read_bytes()
        body = _header(cbc_bytes) + cbc_bytes
        rc = 0
    elif case == "oversized_header":
        body = b'{"pad":"' + b"a" * 5000 + b'"}\n'
        rc = 0
    else:
        body = (json.dumps({"format": "wrong", "encoding": "cms-aes-256-gcm",
                            "created_at": "2026-12-26T00:00:00Z", "size": 1, "sha256": "a" * 64}) + "\n").encode()
        rc = 0

    bad_ssh = _make_payload_fake_ssh(
        env["base"] / "bad-ssh",
        f"""\
        import sys
        sys.stderr.write({stderr_sentinel!r} + "\\n")
        sys.stderr.flush()
        sys.stdout.buffer.write({body!r})
        sys.stdout.buffer.flush()
        raise SystemExit({rc})
        """,
    )
    proc = subprocess.run(
        [
            sys.executable, "-B", str(PULL_SCRIPT), "pull",
            "--backup-dir", str(env["backup_dir"]),
            "--target", "backup@example.invalid",
            "--identity-file", str(env["identity"]),
            "--known-hosts", str(env["known_hosts"]),
            "--ssh-bin", str(bad_ssh),
        ],
        capture_output=True, text=True, timeout=15,
    )
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    assert out == {"ok": False, "operation": "pull", "error": expected_error}
    assert stderr_sentinel not in proc.stdout
    assert str(env["base"]) not in proc.stdout

    snaps = sorted(p.name for p in (env["backup_dir"] / "snapshots").iterdir())
    assert snaps == [seeded["snapshot_name"]]
    status = json.loads((env["backup_dir"] / "status.json").read_text(encoding="utf-8"))
    assert status["last_success_at"] == seeded["last_success_at"]
    assert status["last_snapshot_name"] == seeded["snapshot_name"]
    assert status["last_result"] == "failed"
    assert status["last_error"] == expected_error
    assert status["consecutive_failures"] == 1


def test_pull_streaming_verify_large_cms_and_concurrent_prune_check(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"], extra_rows=2000)
    large_cms = _make_cms_bytes(store.path, env["cert"], env["base"], name="large.cms")
    assert len(large_cms) > 256 * 1024

    # M5: streaming OpenSSL verification handles >256KB CMS (>1MB hex dump) and detects tampering.
    openssl = pull_mod._openssl_3(time.monotonic() + 10.0)
    pull_mod._verify_cms_der(large_cms, openssl, time.monotonic() + 15.0)
    with pytest.raises(pull_mod.BackupError, match="invalid_cms"):
        pull_mod._verify_cms_der(large_cms + b"\x00", openssl, time.monotonic() + 15.0)

    # B2: seed an expired snapshot and a fresh snapshot; stall pull on SSH and prove prune+check run immediately.
    now = datetime(2026, 12, 26, 4, 0, 0, tzinfo=timezone.utc)
    snaps = _make_private_dir(env["backup_dir"] / "snapshots")
    old_dt = now - timedelta(days=22)
    expired = snaps / f"harujido-web-{old_dt.strftime('%Y%m%dT%H%M%SZ')}-11111111.cms"
    expired.write_bytes(b"old-expired")
    expired.chmod(0o600)
    _set_mtime(expired, old_dt)

    fresh_dt = now - timedelta(hours=1)
    fresh_data = b"fresh-cms-bytes"
    fresh = snaps / f"harujido-web-{fresh_dt.strftime('%Y%m%dT%H%M%SZ')}-22222222.cms"
    fresh.write_bytes(fresh_data)
    fresh.chmod(0o600)
    _set_mtime(fresh, fresh_dt)
    status_path = env["backup_dir"] / "status.json"
    status_path.write_text(
        json.dumps({
            "last_success_at": fresh_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_snapshot_name": fresh.name,
            "last_snapshot_bytes": len(fresh_data),
            "last_snapshot_sha256": hashlib.sha256(fresh_data).hexdigest(),
            "consecutive_failures": 0,
        }),
        encoding="utf-8",
    )
    status_path.chmod(0o600)

    started_flag = env["base"] / "ssh-started"
    release_flag = env["base"] / "ssh-release"
    slow_ssh = _make_payload_fake_ssh(
        env["base"] / "slow-ssh",
        f"""\
        import time
        from pathlib import Path
        Path({str(started_flag)!r}).write_text("1", encoding="ascii")
        deadline = time.monotonic() + 10
        while not Path({str(release_flag)!r}).exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        raise SystemExit(1)
        """,
    )
    pull_errors: list[str] = []

    def run_slow_pull():
        try:
            pull_mod.pull_backup(
                env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
                transfer_timeout=15.0, ssh_bin=slow_ssh, now=now,
            )
        except pull_mod.BackupError as exc:
            pull_errors.append(exc.code)

    thread = threading.Thread(target=run_slow_pull)
    thread.start()
    try:
        wait_deadline = time.monotonic() + 5.0
        while not started_flag.exists() and time.monotonic() < wait_deadline:
            time.sleep(0.02)
        assert started_flag.exists()

        # Concurrent second pull fails fast with pull_busy.
        with pytest.raises(pull_mod.BackupError, match="pull_busy"):
            pull_mod.pull_backup(
                env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
                pull_lock_timeout=0.2, ssh_bin=slow_ssh, now=now,
            )

        # Prune and check complete immediately without waiting for SSH!
        t0 = time.monotonic()
        prune_res = pull_mod.prune_backups(env["backup_dir"], retention_days=21, lock_timeout=1.0, now=now)
        check_res = pull_mod.check_backups(env["backup_dir"], lock_timeout=1.0, now=now)
        assert time.monotonic() - t0 < 2.0
        assert prune_res["ok"] is True and prune_res["deleted"] == 1
        assert not expired.exists()
        assert check_res["ok"] is True
    finally:
        release_flag.write_text("1", encoding="ascii")
        thread.join(timeout=10.0)
    assert pull_errors == ["ssh_failed"]


def test_pull_timeout_kills_and_reaps_hung_ssh_child(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    pid_file = env["base"] / "hung.pid"
    hung_ssh = _make_payload_fake_ssh(
        env["base"] / "hung-ssh",
        f"""\
        import os, time
        from pathlib import Path
        Path({str(pid_file)!r}).write_text(str(os.getpid()), encoding="ascii")
        time.sleep(30)
        """,
    )
    start = time.monotonic()
    with pytest.raises(pull_mod.BackupError, match="transfer_timeout"):
        pull_mod.pull_backup(
            env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
            transfer_timeout=0.5, ssh_bin=hung_ssh,
        )
    assert time.monotonic() - start < 5.0
    pid = int(pid_file.read_text(encoding="ascii"))
    assert not Path(f"/proc/{pid}").exists()
    with pytest.raises(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)


def test_pull_uses_local_clock_handles_collisions_and_corrupt_status(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    store, _, _ = _make_wal_db(env["db_dir"])
    valid_cms = _make_cms_bytes(store.path, env["cert"], env["base"])
    future_hdr = _header(valid_cms, created_at="2099-01-01T00:00:00Z")
    fake_ssh = _make_payload_fake_ssh(
        env["base"] / "fake-ssh",
        f"""\
        import sys
        sys.stdout.buffer.write({future_hdr!r})
        sys.stdout.buffer.write({valid_cms!r})
        sys.stdout.buffer.flush()
        """,
    )
    corrupt_status = env["backup_dir"] / "status.json"
    corrupt_status.write_text("{corrupt", encoding="utf-8")
    corrupt_status.chmod(0o600)

    now = datetime(2026, 12, 26, 3, 15, 0, tzinfo=timezone.utc)
    first = pull_mod.pull_backup(
        env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
        ssh_bin=fake_ssh, now=now,
    )
    second = pull_mod.pull_backup(
        env["backup_dir"], "backup@example.invalid", env["identity"], env["known_hosts"],
        ssh_bin=fake_ssh, now=now,
    )
    assert first["snapshot_name"].startswith("harujido-web-20261226T031500Z-")
    assert second["snapshot_name"].startswith("harujido-web-20261226T031500Z-")
    assert first["snapshot_name"] != second["snapshot_name"]
    assert len(list((env["backup_dir"] / "snapshots").iterdir())) == 2

    status = json.loads((env["backup_dir"] / "status.json").read_text(encoding="utf-8"))
    assert status["consecutive_failures"] == 0
    assert status["last_result"] == "ok"


@pytest.mark.parametrize("bad_kind", ["target_flag", "target_semi", "target_no_at", "identity_perm", "known_hosts_perm", "known_hosts_empty", "backup_dir_perm", "backup_dir_link"])
def test_pull_rejects_unsafe_inputs(tmp_path, make_snapshot_credentials, bad_kind):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    target = "backup@example.invalid"
    backup_dir = env["backup_dir"]
    if bad_kind == "target_flag":
        target = "-oProxyCommand=id"
    elif bad_kind == "target_semi":
        target = "backup@example.invalid;id"
    elif bad_kind == "target_no_at":
        target = "example.invalid"
    elif bad_kind == "identity_perm":
        env["identity"].chmod(0o644)
    elif bad_kind == "known_hosts_perm":
        env["known_hosts"].chmod(0o666)
    elif bad_kind == "known_hosts_empty":
        env["known_hosts"].write_text("# comment only\n\n", encoding="ascii")
    elif bad_kind == "backup_dir_perm":
        backup_dir.chmod(0o755)
    elif bad_kind == "backup_dir_link":
        backup_dir = env["base"] / "backup-link"
        backup_dir.symlink_to(env["backup_dir"])
    with pytest.raises(pull_mod.BackupError):
        pull_mod.pull_backup(backup_dir, target, env["identity"], env["known_hosts"])


def test_prune_resilience_boundaries_cap_fifo_and_strict_sweep(tmp_path, make_snapshot_credentials, monkeypatch):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    snaps = _make_private_dir(env["backup_dir"] / "snapshots")
    now = datetime(2026, 12, 26, 4, 0, 0, tzinfo=timezone.utc)

    def place(dt: datetime, suffix: str, *, mtime: datetime | None = None) -> Path:
        name = f"harujido-web-{dt.strftime('%Y%m%dT%H%M%SZ')}-{suffix}.cms"
        p = snaps / name
        p.write_bytes(b"synthetic-cms")
        p.chmod(0o600)
        _set_mtime(p, dt if mtime is None else mtime)
        return p

    keep_border = place(now - timedelta(days=20, hours=23, minutes=59), "11111111")
    del_border = place(now - timedelta(days=21, minutes=1), "22222222")
    del_exact = place(now - timedelta(days=21), "33333333")
    del_bumped = place(now - timedelta(days=22), "44444444", mtime=now)
    stray_old = snaps / "manual-extra.cms"
    stray_old.write_bytes(b"stray")
    stray_old.chmod(0o600)
    _set_mtime(stray_old, now - timedelta(days=21, seconds=1))

    # M4: valid .pull-<16hex>.tmp is swept; unrelated .pull-keep.cms and .pull-dir/ are NOT deleted.
    orphan_pull = snaps / ".pull-0123456789abcdef.tmp"
    orphan_pull.write_bytes(b"partial")
    orphan_pull.chmod(0o600)
    unrelated_pull_cms = snaps / ".pull-keep.cms"
    unrelated_pull_cms.write_bytes(b"keep-recent")
    unrelated_pull_cms.chmod(0o600)
    _set_mtime(unrelated_pull_cms, now)
    unrelated_pull_dir = snaps / ".pull-subdir"
    unrelated_pull_dir.mkdir(mode=0o700)

    # H3: FIFO status.json must never block prune.
    status_path = env["backup_dir"] / "status.json"
    os.mkfifo(status_path, 0o600)

    res = pull_mod.prune_backups(env["backup_dir"], retention_days=21, now=now)
    assert res["ok"] is False
    assert res["error"] == "unexpected_entries"
    assert res["deleted"] == 4
    assert res["remaining"] == 2
    assert res["unexpected"] == 1
    assert keep_border.exists()
    assert unrelated_pull_cms.exists()
    assert unrelated_pull_dir.exists()
    for removed in (del_border, del_exact, del_bumped, stray_old, orphan_pull):
        assert not removed.exists()

    # Deeply nested JSON status.json must also not crash prune.
    unrelated_pull_dir.rmdir()
    unrelated_pull_cms.unlink()
    status_path.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    status_path.chmod(0o600)

    # H3: PermissionError on first expired file must still unlink the second expired file.
    exp1 = place(now - timedelta(days=25), "aaaaaaaa")
    exp2 = place(now - timedelta(days=25), "bbbbbbbb")
    orig_unlink = os.unlink
    failed_once = {"done": False}

    def deny_first(path, *args, **kwargs):
        if path in (exp1.name, exp2.name) and not failed_once["done"]:
            failed_once["done"] = True
            raise PermissionError("synthetic deny")
        return orig_unlink(path, *args, **kwargs)

    monkeypatch.setattr(pull_mod.os, "unlink", deny_first)
    partial = pull_mod.prune_backups(env["backup_dir"], retention_days=21, now=now)
    monkeypatch.setattr(pull_mod.os, "unlink", orig_unlink)
    assert partial["ok"] is False
    assert partial["error"] == "prune_partial_error"
    assert partial["errors"] == 1
    assert partial["deleted"] == 1
    assert exp1.exists() != exp2.exists()

    # Delete the remaining expired files including the last one.
    res_last = pull_mod.prune_backups(env["backup_dir"], retention_days=21, now=now + timedelta(minutes=2))
    assert res_last == {
        "ok": True, "operation": "prune", "deleted": 2, "remaining": 0, "unexpected": 0, "errors": 0, "retention_days": 21
    }
    assert list(snaps.iterdir()) == []

    # H6: hard cap is 28 days so daily prune stays strictly within the 30-day policy ceiling.
    assert pull_mod.prune_backups(env["backup_dir"], retention_days=28, now=now)["ok"] is True
    for bad in (0, -1, 29, 30, 31, True):
        with pytest.raises(pull_mod.BackupError, match="invalid_args"):
            pull_mod.prune_backups(env["backup_dir"], retention_days=bad, now=now)


def test_prune_does_not_follow_symlinks_and_handles_missing_snapshots(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    now = datetime(2026, 12, 26, 4, 0, 0, tzinfo=timezone.utc)
    assert pull_mod.prune_backups(env["backup_dir"], now=now) == {
        "ok": True, "operation": "prune", "deleted": 0, "remaining": 0, "unexpected": 0, "errors": 0, "retention_days": 21
    }
    snaps = _make_private_dir(env["backup_dir"] / "snapshots")
    outside = env["base"] / "outside.cms"
    outside.write_bytes(b"keep-outside")
    outside.chmod(0o600)
    (snaps / "harujido-web-20261101T000000Z-aaaaaaaa.cms").symlink_to(outside)
    expired = snaps / "harujido-web-20261101T000000Z-bbbbbbbb.cms"
    expired.write_bytes(b"delete-me")
    expired.chmod(0o600)
    _set_mtime(expired, now - timedelta(days=30))

    res = pull_mod.prune_backups(env["backup_dir"], retention_days=21, now=now)
    assert res["ok"] is False
    assert res["error"] == "unexpected_entries"
    assert res["deleted"] == 1
    assert res["unexpected"] == 1
    assert not expired.exists()
    assert outside.read_bytes() == b"keep-outside"


def test_check_strict_perms_sha256_consistency_and_hook_on_runtime_failures(tmp_path, make_snapshot_credentials):
    env = _make_pull_env(tmp_path, make_snapshot_credentials)
    now = datetime(2026, 12, 26, 4, 30, 0, tzinfo=timezone.utc)

    # Fresh empty backup dir fails read-only without creating any files.
    empty = pull_mod.check_backups(env["backup_dir"], now=now)
    assert empty["ok"] is False
    assert "no_successful_backup" in empty["reasons"]
    assert list(env["backup_dir"].iterdir()) == []

    hook_log = env["base"] / "hook-invoked.json"
    hook = _write_exec(
        env["base"] / "alert-hook.py",
        textwrap.dedent(
            f"""\
            #!{sys.executable}
            import json, os, sys
            from pathlib import Path
            data = {{
                "stdin": json.loads(sys.stdin.read()),
                "status": os.environ.get("HARUJIDO_BACKUP_STATUS"),
                "reasons": os.environ.get("HARUJIDO_BACKUP_REASONS"),
                "age": os.environ.get("HARUJIDO_BACKUP_AGE_HOURS"),
            }}
            Path({str(hook_log)!r}).write_text(json.dumps(data), encoding="utf-8")
            """
        ),
    )

    # H4: missing backup_dir, bad permissions, and lock_busy MUST still invoke alert hook.
    missing_res = pull_mod.check_backups(env["base"] / "does-not-exist", alert_hook=hook, now=now)
    assert missing_res["ok"] is False and "backup_dir_invalid" in missing_res["reasons"]
    assert missing_res["alert_hook_invoked"] is True and hook_log.exists()
    hook_log.unlink()

    env["backup_dir"].chmod(0o755)
    bad_dir_res = pull_mod.check_backups(env["backup_dir"], alert_hook=hook, now=now)
    assert bad_dir_res["ok"] is False and "backup_dir_invalid" in bad_dir_res["reasons"]
    assert bad_dir_res["alert_hook_invoked"] is True and hook_log.exists()
    env["backup_dir"].chmod(0o700)
    hook_log.unlink()

    lock_path = env["backup_dir"] / ".archive.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        busy_res = pull_mod.check_backups(env["backup_dir"], lock_timeout=0.1, alert_hook=hook, now=now)
        assert busy_res["ok"] is False and "lock_busy" in busy_res["reasons"]
        assert busy_res["alert_hook_invoked"] is True and hook_log.exists()
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    hook_log.unlink()

    # Prepare a valid snapshot and status.
    snaps = _make_private_dir(env["backup_dir"] / "snapshots")
    latest_dt = now - timedelta(hours=47, minutes=59)
    latest_bytes = b"synthetic-cms-payload"
    latest_sha = hashlib.sha256(latest_bytes).hexdigest()
    latest_name = f"harujido-web-{latest_dt.strftime('%Y%m%dT%H%M%SZ')}-abcdef01.cms"
    latest = snaps / latest_name
    latest.write_bytes(latest_bytes)
    latest.chmod(0o600)
    _set_mtime(latest, latest_dt)
    status_path = env["backup_dir"] / "status.json"
    status_path.write_text(
        json.dumps({
            "last_success_at": latest_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_snapshot_name": latest_name,
            "last_snapshot_bytes": len(latest_bytes),
            "last_snapshot_sha256": latest_sha,
            "consecutive_failures": 0,
        }),
        encoding="utf-8",
    )
    status_path.chmod(0o600)

    # 47h59m is healthy and must NOT invoke the alert hook.
    ok_res = pull_mod.check_backups(env["backup_dir"], alert_hook=hook, now=now)
    assert ok_res["ok"] is True
    assert ok_res["alert_hook_invoked"] is False
    assert not hook_log.exists()

    # 48h01m is stale and MUST invoke the alert hook with JSON + env vars.
    stale_res = pull_mod.check_backups(env["backup_dir"], alert_hook=hook, now=now + timedelta(minutes=2))
    assert stale_res["ok"] is False and "backup_stale" in stale_res["reasons"]
    assert stale_res["alert_hook_invoked"] is True and stale_res["alert_hook_failed"] is False
    recorded = json.loads(hook_log.read_text(encoding="utf-8"))
    assert recorded["status"] == "alert" and "backup_stale" in recorded["reasons"]
    assert str(env["base"]) not in json.dumps(stale_res)

    # M1: exact 0o600 enforcement (0o000, 0o200, 0o700, 0o644 all fail).
    for bad_mode in (0o000, 0o200, 0o700, 0o644):
        latest.chmod(bad_mode)
        perm_res = pull_mod.check_backups(env["backup_dir"], now=now)
        assert perm_res["ok"] is False
        assert "latest_snapshot_missing_or_invalid" in perm_res["reasons"]
        assert "snapshot_permission_or_type_error" in perm_res["reasons"]
    latest.chmod(0o600)

    # M1: same-size 1-byte corruption fails SHA-256 verification.
    latest.write_bytes(b"X" + latest_bytes[1:])
    corrupt_bytes_res = pull_mod.check_backups(env["backup_dir"], now=now)
    assert corrupt_bytes_res["ok"] is False
    assert "latest_snapshot_missing_or_invalid" in corrupt_bytes_res["reasons"]
    latest.write_bytes(latest_bytes)
    _set_mtime(latest, latest_dt)

    # M2: fresh status.json pointing to 6-day-old snapshot triggers status_inconsistent and backup_stale.
    old6_dt = now - timedelta(days=6)
    old6_name = f"harujido-web-{old6_dt.strftime('%Y%m%dT%H%M%SZ')}-abcdef02.cms"
    old6 = snaps / old6_name
    old6.write_bytes(latest_bytes)
    old6.chmod(0o600)
    _set_mtime(old6, old6_dt)
    status_path.write_text(
        json.dumps({
            "last_success_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_snapshot_name": old6_name,
            "last_snapshot_bytes": len(latest_bytes),
            "last_snapshot_sha256": latest_sha,
        }),
        encoding="utf-8",
    )
    inconsistent_res = pull_mod.check_backups(env["backup_dir"], now=now)
    assert inconsistent_res["ok"] is False
    assert "status_inconsistent" in inconsistent_res["reasons"]
    assert "backup_stale" in inconsistent_res["reasons"]
    old6.unlink()

    # Restore matching status, then test 26-day-old retention_overdue.
    status_path.write_text(
        json.dumps({
            "last_success_at": latest_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_snapshot_name": latest_name,
            "last_snapshot_bytes": len(latest_bytes),
            "last_snapshot_sha256": latest_sha,
        }),
        encoding="utf-8",
    )
    old_dt = now - timedelta(days=26)
    old_snap = snaps / f"harujido-web-{old_dt.strftime('%Y%m%dT%H%M%SZ')}-12345678.cms"
    old_snap.write_bytes(b"old-cms")
    old_snap.chmod(0o600)
    _set_mtime(old_snap, old_dt)
    overdue = pull_mod.check_backups(env["backup_dir"], now=now)
    assert overdue["ok"] is False and "retention_overdue" in overdue["reasons"]
    old_snap.unlink()

    # Clock skew, invalid config invoking hook, bad-mode retention check, untrusted ancestor, and rollback.
    status_path.write_text(
        json.dumps({
            "last_success_at": (now + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_snapshot_name": latest_name,
            "last_snapshot_bytes": len(latest_bytes),
            "last_snapshot_sha256": latest_sha,
        }),
        encoding="utf-8",
    )
    assert "clock_skew" in pull_mod.check_backups(env["backup_dir"], now=now)["reasons"]

    # Regular 26-day-old .cms with bad mode MUST report BOTH permission error AND retention_overdue.
    old_bad_dt = now - timedelta(days=26)
    old_bad_snap = snaps / f"harujido-web-{old_bad_dt.strftime('%Y%m%dT%H%M%SZ')}-12345679.cms"
    old_bad_snap.write_bytes(b"old-bad-mode")
    old_bad_snap.chmod(0o644)
    _set_mtime(old_bad_snap, old_bad_dt)
    both_res = pull_mod.check_backups(env["backup_dir"], now=now)
    assert "snapshot_permission_or_type_error" in both_res["reasons"]
    assert "retention_overdue" in both_res["reasons"]
    assert both_res["oldest_age_days"] is not None and both_res["oldest_age_days"] >= 26.0
    old_bad_snap.unlink()

    # Invalid check configuration MUST still invoke alert hook (both API and CLI).
    bad_cfg_res = pull_mod.check_backups(env["backup_dir"], max_retention_days=30, alert_hook=hook, now=now)
    assert bad_cfg_res["ok"] is False and "invalid_args" in bad_cfg_res["reasons"]
    assert bad_cfg_res["alert_hook_invoked"] is True and hook_log.exists()
    hook_log.unlink()
    bad_cfg_cli = subprocess.run(
        [
            sys.executable, "-B", str(PULL_SCRIPT), "check",
            "--backup-dir", str(env["backup_dir"]),
            "--max-retention-days", "30",
            "--alert-hook", str(hook),
        ],
        capture_output=True, text=True, timeout=10,
    )
    assert bad_cfg_cli.returncode == 1
    assert "invalid_args" in json.loads(bad_cfg_cli.stdout)["reasons"]
    assert hook_log.exists()
    hook_log.unlink()

    # World-writable non-sticky ancestor must be rejected for backup_dir and alert_hook.
    unsafe_parent = env["base"] / "world-writable"
    unsafe_parent.mkdir(mode=0o777)
    unsafe_parent.chmod(0o777)
    nested_backup = _make_private_dir(unsafe_parent / "backup")
    nested_hook_dir = _make_private_dir(unsafe_parent / "hooks")
    nested_hook = _write_exec(nested_hook_dir / "hook.sh", "#!/bin/sh\nexit 0\n", mode=0o700)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod.prune_backups(nested_backup, now=now)
    untrusted_res = pull_mod.check_backups(nested_backup, alert_hook=nested_hook, now=now)
    assert untrusted_res["ok"] is False and "backup_dir_invalid" in untrusted_res["reasons"]
    assert untrusted_res["alert_hook_invoked"] is False and untrusted_res["alert_hook_failed"] is True
    unsafe_parent.chmod(0o700)

    writable_hook = _write_exec(env["base"] / "writable.sh", "#!/bin/sh\nexit 0\n", mode=0o775)
    nonexec_hook = _write_exec(env["base"] / "nonexec.sh", "#!/bin/sh\nexit 0\n", mode=0o600)
    symlink_hook = env["base"] / "link-hook"
    symlink_hook.symlink_to(hook)
    failing_hook = _write_exec(env["base"] / "fail.sh", "#!/bin/sh\nexit 1\n", mode=0o700)
    for bad_hook, expected_invoked in (
        (writable_hook, False),
        (nonexec_hook, False),
        (symlink_hook, False),
        (failing_hook, True),
    ):
        res = pull_mod.check_backups(env["backup_dir"], alert_hook=bad_hook, now=now)
        assert res["ok"] is False
        assert res["alert_hook_invoked"] is expected_invoked
        assert res["alert_hook_failed"] is True


def test_publish_snapshot_bytes_rolls_back_on_post_link_mode_mismatch(tmp_path, monkeypatch):
    base = _make_private_dir(tmp_path / "pub")
    snaps = _make_private_dir(base / "snapshots")
    _, snaps_fd = pull_mod._open_owner_only_dir_fd(snaps)
    orig_stat = os.stat

    def bad_mode_stat(path, *args, **kwargs):
        info = orig_stat(path, *args, **kwargs)
        if str(path).endswith(".cms"):
            # Return the same inode/dev with a widened mode to trigger BackupError rollback.
            return os.stat_result((
                (info.st_mode & ~0o777) | 0o644,
                info.st_ino, info.st_dev, info.st_nlink, info.st_uid, info.st_gid,
                info.st_size, info.st_atime, info.st_mtime, info.st_ctime,
            ))
        return info

    monkeypatch.setattr(pull_mod.os, "stat", bad_mode_stat)
    try:
        data = b"synthetic-ciphertext"
        with pytest.raises(pull_mod.BackupError, match="publish_failed"):
            pull_mod._publish_snapshot_bytes(
                snaps_fd, data, hashlib.sha256(data).hexdigest(),
                datetime(2026, 12, 26, 3, 15, 0, tzinfo=timezone.utc),
            )
    finally:
        os.close(snaps_fd)
    assert list(snaps.iterdir()) == []


def test_pull_cli_invalid_args_redact_paths_and_stdlib_only():
    marker = "synthetic_cli_marker_path"
    proc = subprocess.run(
        [sys.executable, "-B", str(PULL_SCRIPT), "pull", "--bogus-opt", marker],
        capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode == 2
    assert json.loads(proc.stdout) == {"ok": False, "error": "invalid_args"}
    assert marker not in proc.stdout
    assert proc.stderr == ""

    tree = ast.parse(PULL_SCRIPT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in sys.stdlib_module_names
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            assert node.level == 0
            assert node.module.split(".")[0] in sys.stdlib_module_names


def test_systemd_units_and_env_template_contracts():
    roles = ("pull", "prune", "check")
    calendar_specs = []
    unit_timeouts: dict[str, int] = {}
    for role in roles:
        service_path = DEPLOY / f"harujido-web-backup-{role}.service"
        timer_path = DEPLOY / f"harujido-web-backup-{role}.timer"
        assert service_path.is_file() and timer_path.is_file()

        svc = configparser.ConfigParser(interpolation=None, strict=True)
        svc.optionxform = str
        svc.read(service_path, encoding="utf-8")
        service = svc["Service"]
        assert service["Type"] == "oneshot"
        assert service["EnvironmentFile"] == "@BACKUP_ENV@"
        assert service["Environment"] == "PYTHONDONTWRITEBYTECODE=1"
        assert service["ExecStart"] == f"/usr/bin/python3 -B @REPO@/scripts/harujido_web_backup_pull.py {role}"
        assert service["UMask"] == "0077"
        assert service["NoNewPrivileges"] == "true"
        assert service["PrivateTmp"] == "true"
        assert service["ProtectSystem"] == "strict"
        unit_timeouts[role] = int(service["TimeoutStartSec"])
        if role in ("pull", "prune"):
            assert service["ReadWritePaths"] == "@BACKUP_DIR@"
        else:
            assert "ReadWritePaths" not in service

        tmr = configparser.ConfigParser(interpolation=None, strict=True)
        tmr.optionxform = str
        tmr.read(timer_path, encoding="utf-8")
        timer = tmr["Timer"]
        assert timer["Persistent"] == "true"
        assert tmr["Install"]["WantedBy"] == "timers.target"
        calendar_specs.append(timer["OnCalendar"])

    if shutil.which("systemd-analyze"):
        for spec in calendar_specs:
            res = subprocess.run(
                ["systemd-analyze", "calendar", spec],
                capture_output=True, text=True, timeout=10,
            )
            assert res.returncode == 0, res.stderr

    env_example = DEPLOY / "harujido-web-backup.env.example"
    env_values = {}
    for line in env_example.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, val = line.split("=", 1)
            env_values[key.strip()] = val.strip()

    source = PULL_SCRIPT.read_text(encoding="utf-8")
    consumed_keys = set(re.findall(r'_(?:req|opt)_value\([^,]+,\s*"(HARUJIDO_BACKUP_[A-Z0-9_]+)"\)', source))
    assert set(env_values) == consumed_keys

    # B2/H6 timeout hierarchy invariants.
    transfer = int(env_values["HARUJIDO_BACKUP_TRANSFER_TIMEOUT"])
    lock = int(env_values["HARUJIDO_BACKUP_LOCK_TIMEOUT"])
    pull_lock = int(env_values["HARUJIDO_BACKUP_PULL_LOCK_TIMEOUT"])
    alert = int(env_values["HARUJIDO_BACKUP_ALERT_TIMEOUT"])
    assert unit_timeouts["pull"] > transfer + lock + pull_lock
    assert unit_timeouts["prune"] > lock
    assert unit_timeouts["check"] > lock + alert
    assert int(env_values["HARUJIDO_BACKUP_RETENTION_DAYS"]) <= 28
    assert int(env_values["HARUJIDO_BACKUP_MAX_RETENTION_DAYS"]) <= 29


def test_unmapped_root_overflow_uid_and_userns_prefix_trust(tmp_path, monkeypatch):
    import stat as stat_mod

    orig_read_text = Path.read_text

    def fake_read(mapping: str, overflow: str = "65534\n"):
        def read_text(self, *args, **kwargs):
            if str(self) == "/proc/self/uid_map":
                return mapping
            if str(self) == "/proc/sys/kernel/overflowuid":
                return overflow
            return orig_read_text(self, *args, **kwargs)
        return read_text

    # Only exact single-UID mapping (uid uid 1) for uid != overflowuid returns overflow.
    for rejected_map in (
        "         0          0 4294967295\n",
        "         0     100000      65536\n",
        "      1000       1000          1\n     65534      65534          1\n",
        "         1          1      65534\n",
        "     1_000       1000          1\n",
        "4294967296       1000          1\n",
        "      1000       1000          0\n",
    ):
        monkeypatch.setattr(Path, "read_text", fake_read(rejected_map))
        assert pull_mod._unmapped_root_overflow_uid(1000) is None

    monkeypatch.setattr(Path, "read_text", fake_read("      1000       1000          1\n"))
    assert pull_mod._unmapped_root_overflow_uid(1000) == 65534

    # High #2: uid == overflowuid must hard-fail path validation, not fall back to regular uid match.
    orig_getuid = os.getuid
    monkeypatch.setattr(Path, "read_text", fake_read("     65534      65534          1\n", "65534\n"))
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(65534)
    monkeypatch.setattr(pull_mod.os, "getuid", lambda: 65534)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/nobody/backup"), require_owner_only_leaf=False)
    monkeypatch.setattr(pull_mod.os, "getuid", orig_getuid)

    # Medium: partial root map with uid == overflowuid or unreadable uid_map must fail closed.
    monkeypatch.setattr(Path, "read_text", fake_read("         0          0          1\n     65534       1000          1\n", "65534\n"))
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(65534)
    monkeypatch.setattr(pull_mod.os, "getuid", lambda: 65534)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/nobody/backup"), require_owner_only_leaf=False)
    monkeypatch.setattr(pull_mod.os, "getuid", orig_getuid)

    def unreadable_uid_map(self, *args, **kwargs):
        if str(self) == "/proc/sys/kernel/overflowuid":
            return "65534\n"
        if str(self) == "/proc/self/uid_map":
            raise PermissionError("synthetic unreadable uid_map")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable_uid_map)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(1000)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/backup"), require_owner_only_leaf=False)

    def missing_overflow_file(self, *args, **kwargs):
        if str(self) == "/proc/sys/kernel/overflowuid":
            raise FileNotFoundError("synthetic missing overflowuid")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", missing_overflow_file)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(1000)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/backup"), require_owner_only_leaf=False)

    def missing_uid_map_file(self, *args, **kwargs):
        if str(self) == "/proc/sys/kernel/overflowuid":
            return "65534\n"
        if str(self) == "/proc/self/uid_map":
            raise FileNotFoundError("synthetic missing uid_map")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", missing_uid_map_file)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(1000)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/backup"), require_owner_only_leaf=False)

    # Medium: root-unmapped userns with overflowuid=0 or unreadable overflowuid must fail closed.
    monkeypatch.setattr(Path, "read_text", fake_read("      1000       1000          1\n", "0\n"))
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(1000)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/backup"), require_owner_only_leaf=False)

    def unreadable_overflow(self, *args, **kwargs):
        if str(self) == "/proc/self/uid_map":
            return "      1000       1000          1\n"
        if str(self) == "/proc/sys/kernel/overflowuid":
            raise OSError("synthetic unreadable sysctl")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable_overflow)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._unmapped_root_overflow_uid(1000)
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/backup"), require_owner_only_leaf=False)
    monkeypatch.setattr(Path, "read_text", orig_read_text)

    def stat_with(mode: int, uid: int, gid: int = 0) -> os.stat_result:
        return os.stat_result((mode, 1, 1, 1, uid, gid, 4096, 0, 0, 0))

    assert pull_mod._is_trusted_ancestor(stat_with(stat_mod.S_IFDIR | 0o755, 65534), 1000, overflow_uid=None) is False
    assert pull_mod._is_trusted_ancestor(stat_with(stat_mod.S_IFDIR | 0o755, 65534), 1000, overflow_uid=65534) is True
    assert pull_mod._is_trusted_ancestor(stat_with(stat_mod.S_IFDIR | 0o1777, 65534), 1000, overflow_uid=65534) is True
    assert pull_mod._is_trusted_ancestor(stat_with(stat_mod.S_IFDIR | 0o777, 65534), 1000, overflow_uid=65534) is False

    base = _make_private_dir(tmp_path / "userns")
    leaf = _make_private_dir(base / "leaf")
    monkeypatch.setattr(pull_mod, "_unmapped_root_overflow_uid", lambda _uid: 65534)
    uid = os.getuid()
    orig_fstat = os.fstat
    orig_open = os.open
    orig_close = os.close
    fake_fds: dict[int, os.stat_result] = {}

    def make_chain_scenario(owner_by_name: dict[str, tuple[int, int]]):
        fake_fds.clear()
        seq = iter(range(10000, 10030))

        def fake_open(path, flags, *args, **kwargs):
            name = str(path)
            fd = next(seq)
            mode, owner = owner_by_name.get(name, (stat_mod.S_IFDIR | 0o700, uid))
            fake_fds[fd] = stat_with(mode, owner, os.getgid() if owner == uid else 65534)
            return fd

        def fake_fstat(fd):
            if fd in fake_fds:
                return fake_fds[fd]
            return orig_fstat(fd)

        def fake_close(fd):
            if fd in fake_fds:
                fake_fds.pop(fd, None)
                return None
            return orig_close(fd)

        monkeypatch.setattr(pull_mod.os, "open", fake_open)
        monkeypatch.setattr(pull_mod.os, "fstat", fake_fstat)
        monkeypatch.setattr(pull_mod.os, "close", fake_close)

    # Allowed: system prefix / and /home owned by 65534, user tree owned by uid.
    make_chain_scenario({"/": (stat_mod.S_IFDIR | 0o755, 65534), "home": (stat_mod.S_IFDIR | 0o755, 65534)})
    safe, fd = pull_mod._open_dir_chain_fd(Path("/home/user/sub/backup"), require_owner_only_leaf=True)
    pull_mod.os.close(fd)
    assert safe == Path("/home/user/sub/backup")

    # Rejected (High #1): non-allowlisted /tmp/attacker owned by 65534.
    make_chain_scenario({
        "/": (stat_mod.S_IFDIR | 0o755, 65534),
        "tmp": (stat_mod.S_IFDIR | 0o1777, 65534),
        "attacker": (stat_mod.S_IFDIR | 0o755, 65534),
    })
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/tmp/attacker/backup"), require_owner_only_leaf=True)

    # Rejected (High #1): non-allowlisted /home/otheruser owned by 65534.
    make_chain_scenario({
        "/": (stat_mod.S_IFDIR | 0o755, 65534),
        "home": (stat_mod.S_IFDIR | 0o755, 65534),
        "otheruser": (stat_mod.S_IFDIR | 0o755, 65534),
    })
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/otheruser/backup"), require_owner_only_leaf=True)

    # Rejected: overflow directory nested below user-owned directory.
    make_chain_scenario({
        "/": (stat_mod.S_IFDIR | 0o755, 65534),
        "home": (stat_mod.S_IFDIR | 0o755, 65534),
        "sub": (stat_mod.S_IFDIR | 0o755, 65534),
    })
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/user/sub/backup"), require_owner_only_leaf=True)

    # Rejected: overflow-owned leaf directory even with mode 0o700.
    make_chain_scenario({
        "/": (stat_mod.S_IFDIR | 0o755, 65534),
        "home": (stat_mod.S_IFDIR | 0o755, 65534),
        "backup": (stat_mod.S_IFDIR | 0o700, 65534),
    })
    with pytest.raises(pull_mod.BackupError, match="unsafe_path"):
        pull_mod._open_dir_chain_fd(Path("/home/backup"), require_owner_only_leaf=True)

    monkeypatch.setattr(pull_mod.os, "open", orig_open)
    monkeypatch.setattr(pull_mod.os, "fstat", orig_fstat)
    monkeypatch.setattr(pull_mod.os, "close", orig_close)
    assert leaf.is_dir()
