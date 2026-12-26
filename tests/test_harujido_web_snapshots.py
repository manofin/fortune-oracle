"""Synthetic recovery regressions; never use operator stores or credentials."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from random import Random
import secrets
import sqlite3
import subprocess
import sys
import textwrap
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web.app import create_app
from harujido_web import snapshots
from harujido_web.snapshots import backup, restore_aggregates
from harujido_web.storage import WebStore


@pytest.fixture
def state(tmp_path):
    store = WebStore(tmp_path / "live.sqlite3")
    token = store.create(600)
    profile = {"display_name": "synthetic_snapshot_person", "birth_date": "1990-04-16"}
    store.save(token, profile)
    store.record_event(token, "2026-01-02", "visit", "entry")
    return store, token, profile


def backup_options(operation, credentials):
    return {"recipient_cert": credentials[0]} if operation is backup else {}


def read(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


@pytest.mark.parametrize("algorithm, option", [("ec", "ec_paramgen_curve:prime256v1"), ("rsa:2048", None)])
def test_full_backup_is_consistent_private_and_does_not_modify_source(
    state, tmp_path, make_snapshot_credentials, decrypt_snapshot, algorithm, option,
):
    cert, key = make_snapshot_credentials(algorithm, option)
    store, token, profile = state
    before = store.path.read_bytes()
    snapshot = tmp_path / "snapshot.cms"
    assert backup(store.path, snapshot, recipient_cert=cert) == {
        "ok": True, "operation": "backup", "contains_private_session_data": True,
        "encrypted": True, "encryption": "cms-aes-256-gcm",
    }
    assert not snapshot.read_bytes().startswith(b"SQLite format 3\x00")
    assert b"display_name" not in snapshot.read_bytes()
    plain = decrypt_snapshot(snapshot, key)
    assert store.path.read_bytes() == before
    assert WebStore(plain).find(token)["profile"] == profile
    assert read(plain, "PRAGMA integrity_check") == [("ok",)]
    assert snapshot.stat().st_mode & 0o777 == 0o600
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


def test_wal_commits_are_included_in_standalone_snapshot(state, tmp_path, snapshot_credentials, decrypt_snapshot):
    cert, key = snapshot_credentials
    store, token, _ = state
    with sqlite3.connect(store.path) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("UPDATE web_sessions SET profile=?", (json.dumps({"display_name": "WAL synthetic person"}),))
        writer.commit()
        assert Path(str(store.path) + "-wal").stat().st_size > 0
        snapshot = tmp_path / "standalone.cms"
        backup(store.path, snapshot, recipient_cert=cert)
        plain = decrypt_snapshot(snapshot, key)
        assert read(plain, "PRAGMA journal_mode") == [("delete",)]
        assert WebStore(plain).find(token)["profile"]["display_name"] == "WAL synthetic person"
        assert not Path(str(plain) + "-wal").exists()


@pytest.mark.parametrize("schema", ["with-read-cap", "before-read-cap", "before-invites"])
def test_aggregate_recovery_does_not_revive_deleted_cookie_even_with_new_secret(state, tmp_path, schema, snapshot_credentials, decrypt_snapshot):
    cert, key = snapshot_credentials
    store, token, profile = state
    snapshot, restored = tmp_path / "old.cms", tmp_path / "recovered.sqlite3"
    with store.connect() as db:
        # Exercise actual pre-feedback snapshots, including the unversioned invite layouts.
        db.execute("DROP TABLE campaign_feedback")
        db.execute("DROP TABLE feedback_receipts")
        db.execute("PRAGMA user_version = 1" if schema == "with-read-cap" else "PRAGMA user_version = 0")
        if schema == "before-invites":
            db.execute("DROP TABLE compat_invites")
        else:
            if schema == "before-read-cap":
                db.execute("ALTER TABLE compat_invites DROP COLUMN read_count")
            db.execute("INSERT INTO compat_invites(token_hash, session_id, expires_at) VALUES (?, ?, ?)",
                       (store.key("synthetic invite"), store.key(token), int(time.time()) + 600))
    backup(store.path, snapshot, recipient_cert=cert)
    store.delete(token)
    result = restore_aggregates(snapshot, restored, private_key=key)
    assert result == {"ok": True, "operation": "restore-aggregates", "aggregate_rows": 1,
                      "sessions_restored": 0, "profiles_restored": 0, "receipts_restored": 0}
    assert read(restored, "SELECT * FROM web_sessions") == []
    assert read(restored, "SELECT * FROM metric_receipts") == []
    assert read(restored, "SELECT * FROM compat_invites") == []
    assert read(restored, "SELECT * FROM metric_counts") == [("2026-01-02", "visit", "entry", 1)]
    # Personal strings are never copied into restored pages/freelists.
    assert profile["display_name"].encode() not in restored.read_bytes()
    app = create_app({"TESTING": True, "SECRET_KEY": "placeholder" * 4,
                      "WEB_STORE": str(restored), "COOKIE_SECURE": False, "START_CLEANUP": False})
    client = app.test_client()
    client.set_cookie("harujido_session", token)
    response = client.get("/api/session")
    assert response.status_code == 200 and response.json["profile"] is None
    assert profile["display_name"] not in response.get_data(as_text=True)
    assert client.get_cookie("harujido_session").value != token
    assert WebStore(decrypt_snapshot(snapshot, key)).find(token)["profile"] == profile


@pytest.mark.parametrize("operation", [backup, restore_aggregates])
def test_existing_target_and_source_cannot_be_overwritten(operation, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    before = store.path.read_bytes()
    with pytest.raises(FileExistsError):
        operation(store.path, store.path, **backup_options(operation, snapshot_credentials))
    destination = tmp_path / "existing.sqlite3"
    destination.write_bytes(b"synthetic existing file")
    with pytest.raises(FileExistsError):
        operation(store.path, destination, **backup_options(operation, snapshot_credentials))
    assert store.path.read_bytes() == before
    assert destination.read_bytes() == b"synthetic existing file"


@pytest.mark.parametrize("kind", ["source-link", "target-link", "parent-link", "public-source", "public-source-parent", "public-parent", "git-source", "git-target"])
def test_unsafe_locations_are_rejected_before_publication(kind, state, tmp_path, monkeypatch, snapshot_credentials):
    store, _, _ = state
    source, destination = store.path, tmp_path / "output.sqlite3"
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    if kind == "source-link":
        source = tmp_path / "link.sqlite3"
        source.symlink_to(store.path)
    elif kind == "target-link":
        destination.symlink_to(tmp_path / "absent.sqlite3")
    elif kind == "parent-link":
        link = tmp_path / "link"
        link.symlink_to(private, target_is_directory=True)
        destination = link / "new.sqlite3"
    elif kind == "public-source":
        store.path.chmod(0o644)
    elif kind == "public-source-parent":
        tmp_path.chmod(0o777)
    elif kind == "public-parent":
        private.chmod(0o755)
        destination = private / "new.sqlite3"
    elif kind == "git-source":
        monkeypatch.setattr(snapshots, "SOURCE_ROOT", tmp_path)
    else:
        monkeypatch.setattr(snapshots, "SOURCE_ROOT", private)
        destination = private / "new.sqlite3"
    with pytest.raises(ValueError):
        backup(source, destination, recipient_cert=snapshot_credentials[0])
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("mutation", ["corrupt", "foreign-key", "extra-table", "trigger", "columns"])
def test_invalid_snapshot_never_leaves_partial_destination(mutation, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    if mutation == "corrupt":
        store.path.write_bytes(b"not a database")
    else:
        with sqlite3.connect(store.path) as db:
            if mutation == "foreign-key":
                db.execute("DELETE FROM web_sessions")
            elif mutation == "extra-table":
                db.execute("CREATE TABLE surprise(value)")
            elif mutation == "trigger":
                db.execute("CREATE TRIGGER surprise AFTER DELETE ON metric_counts BEGIN SELECT 1; END")
            else:
                db.execute("ALTER TABLE metric_counts ADD COLUMN surprise TEXT")
    for operation in (backup, restore_aggregates):
        destination = tmp_path / (operation.__name__ + ".sqlite3")
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            operation(store.path, destination, **backup_options(operation, snapshot_credentials))
        assert not destination.exists()
        assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("row", [("private arbitrary text", "visit", "entry", 1), ("2026-01-02", "arbitrary", "entry", 1),
                                  ("2026-01-02", "anonymous_page_view", "/2027?query=private", 1),
                                  ("2026-01-02", "visit", "arbitrary", 1), ("2026-01-02", "visit", "entry", -1)])
def test_restore_accepts_only_fixed_anonymous_aggregate_labels(row, state, tmp_path):
    store, _, _ = state
    with store.connect() as db:
        db.execute("DELETE FROM metric_counts")
        db.execute("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", row)
    destination = tmp_path / "restored.sqlite3"
    with pytest.raises(ValueError):
        restore_aggregates(store.path, destination)
    assert not destination.exists()


def test_historical_counts_survive_repeated_aggregate_only_restores(state, tmp_path):
    # Pin the historical labels independently of the current collection and restore policies.
    store, _, _ = state
    labels = [("premium_interest", view) for view in ("western", "ziwei")]
    labels.extend((event, view)
                  for event in ("product_sample_viewed", "product_sample_interest")
                  for view in ("self_manual_v1", "conversation_guide_v1", "four_perspectives_v1"))
    rng = Random(20)
    rows = []
    for event, view in labels:
        totals = [0, 1, 2**63 - 1, rng.randrange(2, 2**63 - 1)]
        rows.extend((f"2026-11-{day:02d}", event, view, total)
                    for day, total in enumerate(totals, start=1))
    rng.shuffle(rows)
    with store.connect() as db:
        db.executemany("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", rows)
    expected = sorted([("2026-01-02", "visit", "entry", 1), *rows])
    source = store.path
    for generation in range(2):
        restored = tmp_path / f"restored-{generation}.sqlite3"
        assert restore_aggregates(source, restored)["aggregate_rows"] == len(expected)
        assert sorted(read(restored, "SELECT * FROM metric_counts")) == expected
        assert read(restored, "SELECT * FROM metric_receipts") == []
        assert read(restored, "SELECT * FROM web_sessions") == []
        source = restored


def test_busy_source_has_bounded_backup_and_no_published_partial_file(state, tmp_path, snapshot_credentials):
    store, _, _ = state
    destination = tmp_path / "timeout.sqlite3"
    with sqlite3.connect(store.path) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            backup(store.path, destination, recipient_cert=snapshot_credentials[0], timeout=0.15)
        assert time.monotonic() - start < 1.5
    assert not destination.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("option, expected", [("--source", 1), ("--private-keey", 2), ("--timeout", 2)])
def test_cli_errors_never_echo_private_path_or_sqlite_detail(tmp_path, snapshot_credentials, option, expected):
    path = Path(__file__).resolve().parents[1] / "scripts/harujido_web_snapshot.py"
    marker = "synthetic_private_filename"
    cert, _ = snapshot_credentials
    command = [sys.executable, "-B", str(path), "backup", "--recipient-cert", str(cert),
               "--destination", str(tmp_path / "new.sqlite3")]
    if option != "--source":
        command.extend(["--source", str(tmp_path / "absent.sqlite3")])
    result = subprocess.run([*command, option, str(tmp_path / marker)], capture_output=True, text=True, timeout=10)
    assert result.returncode == expected
    assert json.loads(result.stdout)["error"] == "snapshot_failed"
    assert marker not in result.stdout
    assert result.stderr == ""


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
@pytest.mark.parametrize("operation", [backup, restore_aggregates])
def test_absent_destination_with_old_sidecars_is_not_a_fresh_target(operation, suffix, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    destination = tmp_path / "new.sqlite3"
    sidecar = Path(str(destination) + suffix)
    sidecar.write_bytes(b"synthetic stale bookkeeping")
    with pytest.raises(FileExistsError):
        operation(store.path, destination, **backup_options(operation, snapshot_credentials))
    assert not destination.exists()
    assert sidecar.read_bytes() == b"synthetic stale bookkeeping"


@pytest.mark.parametrize("table", ["metric_receipts", "feedback_receipts"])
def test_weakened_schema_with_same_column_names_is_rejected(state, tmp_path, snapshot_credentials, table):
    store, _, _ = state
    with sqlite3.connect(store.path) as db:
        if table == "metric_receipts":
            db.execute("DROP TABLE metric_receipts")
            db.execute("CREATE TABLE metric_receipts(session_id TEXT, day TEXT, event TEXT, view TEXT)")
        else:
            # Same columns, foreign key and primary key, but leaks insertion order.
            db.execute("DROP TABLE feedback_receipts")
            db.execute("""CREATE TABLE feedback_receipts (
                session_id TEXT NOT NULL REFERENCES web_sessions(id) ON DELETE CASCADE,
                day TEXT NOT NULL, campaign TEXT NOT NULL, PRIMARY KEY(session_id, day, campaign))""")
    for operation in (backup, restore_aggregates):
        destination = tmp_path / (operation.__name__ + ".sqlite3")
        with pytest.raises(ValueError, match="Unsupported database"):
            operation(store.path, destination, **backup_options(operation, snapshot_credentials))
        assert not destination.exists()


@pytest.mark.parametrize("operation", [backup, restore_aggregates])
def test_directory_fsync_failure_rolls_back_our_new_destination(operation, state, tmp_path, monkeypatch, snapshot_credentials):
    store, _, _ = state
    destination = tmp_path / "failed.sqlite3"
    calls = []
    original = os.fsync
    def failing_directory_fsync(fd):
        calls.append(fd)
        if len(calls) == 2:
            raise OSError("synthetic directory sync failure")
        return original(fd)
    monkeypatch.setattr(snapshots.os, "fsync", failing_directory_fsync)
    with pytest.raises(OSError, match="synthetic directory sync failure"):
        operation(store.path, destination, **backup_options(operation, snapshot_credentials))
    assert not destination.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


def test_cleanup_failure_after_publication_is_reported_as_uncertain(
    state, tmp_path, monkeypatch, snapshot_credentials, decrypt_snapshot,
):
    cert, key = snapshot_credentials
    store, _, _ = state
    destination = tmp_path / "published.sqlite3"
    original = os.rmdir
    def fail_staging_cleanup(path, *args, **kwargs):
        if ".harujido-snapshot-" in str(path):
            raise OSError("synthetic cleanup failure")
        return original(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(snapshots.os, "rmdir", fail_staging_cleanup)
        with pytest.raises(snapshots.PublicationUncertainError):
            backup(store.path, destination, recipient_cert=cert)
    assert read(decrypt_snapshot(destination, key), "PRAGMA integrity_check") == [("ok",)]
    assert destination.stat().st_mode & 0o777 == 0o600


def test_page_totals_restore_without_session_data(tmp_path):
    live, restored = tmp_path / "pages.sqlite3", tmp_path / "restored.sqlite3"
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32), "WEB_STORE": str(live),
                      "START_CLEANUP": False, "NOW": datetime(2026, 10, 28, 15, tzinfo=timezone.utc)})
    client = app.test_client()
    for path in ("/", "/2027", "/2027/"):
        assert client.get(path).status_code == 200
    assert restore_aggregates(live, restored)["aggregate_rows"] == 2
    assert read(restored, "SELECT day, event, view, count FROM metric_counts ORDER BY view") == [
        ("2026-10-29", "anonymous_page_view", "home", 1),
        ("2026-10-29", "anonymous_page_view", "new_year_2027_v1", 2)]
    assert not read(restored, "SELECT * FROM web_sessions")
    assert not read(restored, "SELECT * FROM metric_receipts")


def test_restore_allowlist_covers_every_current_metric_label():
    from harujido_web.metrics import CLIENT_EVENTS, SERVER_EVENTS

    assert SERVER_EVENTS == {
        "anonymous_page_view": {"home", "new_year_2027_v1", "sundial_v1", "yut_v1",
                                "stars_v1"},
        "visit": {"entry"}, "profile_saved": {"entry"}, "invite_created": {"invite"},
        "invite_friend_read": {"invite"}, "invite_read": {"invite"}, "invite_profile_saved": {"invite"},
        "today_invite_created": {"narrow_evidence_first", "narrow_invite_first", "wide_evidence_first"},
    }
    for event, views in (CLIENT_EVENTS | SERVER_EVENTS).items():
        assert views <= snapshots.EVENTS[event]


def test_invite_funnel_counts_survive_backup_and_aggregate_restore(tmp_path, snapshot_credentials):
    from test_harujido_web import PROFILE, session

    live, snapshot, restored = [tmp_path / (name + ".sqlite3") for name in ("live", "snapshot", "restored")]
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32), "WEB_STORE": str(live),
                      "COOKIE_SECURE": False, "START_CLEANUP": False})
    owner, recipient = app.test_client(), app.test_client()
    owner_auth, recipient_auth = session(owner), session(recipient)
    assert owner.put("/api/profile", json=PROFILE, headers=owner_auth).status_code == 200
    creation = owner.post("/api/compat/invite", json={}, headers=owner_auth)
    assert creation.status_code == 201
    token = creation.json["url"].split("#")[1]
    birth = {"birth_date": "1998-07-24", "timezone": "Asia/Seoul"}
    for _ in range(2):
        assert recipient.post("/api/compat/invite/read", json={"token": token, "partner": birth}).status_code == 200
    assert recipient.post("/api/events", json={"event": "invite_reading_viewed", "view": "invite"},
                          headers=recipient_auth).status_code == 202
    assert recipient.put("/api/profile", json=birth, headers={
        **recipient_auth, "X-Harujido-Profile-Source": "invite_recipient",
    }).status_code == 200
    cert, key = snapshot_credentials
    backup(live, snapshot, recipient_cert=cert)
    restore_aggregates(snapshot, restored, private_key=key)
    counts = "SELECT event, count FROM metric_counts WHERE view = 'invite' ORDER BY event"
    assert read(restored, counts) == read(live, counts) == [
        ("invite_created", 1), ("invite_friend_read", 1), ("invite_profile_saved", 1),
        ("invite_read", 2), ("invite_reading_viewed", 1),
    ]
    assert read(restored, "SELECT * FROM metric_receipts") == []


@pytest.mark.parametrize("kind", ["private-key", "combined", "weak-rsa", "ed25519", "writable", "writable-parent"])
def test_invalid_recipient_fails_before_touching_sqlite(kind, tmp_path, make_snapshot_credentials, monkeypatch):
    algorithm = {"weak-rsa": "rsa:1024", "ed25519": "ed25519"}.get(kind, "ec")
    cert, key = make_snapshot_credentials(algorithm, "ec_paramgen_curve:prime256v1" if algorithm == "ec" else None)
    if kind == "private-key":
        cert = key
    elif kind == "combined":
        cert.write_bytes(cert.read_bytes() + key.read_bytes())
    elif kind == "writable":
        cert.chmod(0o666)
    elif kind == "writable-parent":
        cert.parent.chmod(0o770)

    def unexpected_source(*args):
        pytest.fail("SQLite must not open before recipient validation")

    monkeypatch.setattr(snapshots, "_source", unexpected_source)
    destination = tmp_path / "snapshot.cms"
    with pytest.raises(ValueError):
        backup(tmp_path / "absent.sqlite3", destination, recipient_cert=cert)
    assert not destination.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("kind", ["tampered", "wrong-key", "readable-key", "unkeyed"])
def test_invalid_encrypted_restore_never_publishes(kind, state, tmp_path, make_snapshot_credentials):
    store, _, _ = state
    cert, key = make_snapshot_credentials()
    encrypted = tmp_path / "snapshot.cms"
    backup(store.path, encrypted, recipient_cert=cert)
    if kind == "wrong-key":
        _, key = make_snapshot_credentials(name="wrong")
    elif kind == "tampered":
        raw = bytearray(encrypted.read_bytes())
        raw[len(raw) // 2] ^= 1
        encrypted.write_bytes(raw)
    elif kind == "readable-key":
        key.chmod(0o644)
    elif kind == "unkeyed":
        key = None
    restored = tmp_path / "restored.sqlite3"
    error = sqlite3.DatabaseError if kind == "unkeyed" else ValueError
    with pytest.raises(error):
        restore_aggregates(encrypted, restored, private_key=key)
    assert not restored.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("operation,options", [
    ("backup", []),
    ("backup", ["--recipient-cert", "--private-key"]),
    ("restore-aggregates", ["--recipient-cert"]),
])
def test_cli_rejects_invalid_credential_options(operation, options, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    cert, key = snapshot_credentials
    paths = {"--recipient-cert": cert, "--private-key": key}
    script = Path(__file__).resolve().parents[1] / "scripts/harujido_web_snapshot.py"
    destination = tmp_path / "new-output"
    result = subprocess.run(
        [sys.executable, "-B", str(script), operation, "--source", str(store.path),
         "--destination", str(destination), *(str(arg) for opt in options for arg in (opt, paths[opt]))],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"] == "snapshot_failed"
    assert result.stderr == ""
    assert str(tmp_path) not in result.stdout
    assert not destination.exists()


@pytest.mark.parametrize("kind", ["trusted", "x509", "double", "trailing"])
def test_recipient_must_be_exactly_one_conventional_pem(kind, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    cert, _ = snapshot_credentials
    pem = cert.read_bytes()
    content = {
        "trusted": pem.replace(b"CERTIFICATE", b"TRUSTED CERTIFICATE") + pem,
        "x509": pem.replace(b"CERTIFICATE", b"X509 CERTIFICATE") + pem,
        "double": pem + pem,
        "trailing": pem + b"Unexpected trailing text",
    }[kind]
    cert.write_bytes(content)
    destination = tmp_path / "snapshot.cms"
    with pytest.raises(ValueError, match="Expected a single public recipient certificate"):
        backup(store.path, destination, recipient_cert=cert)
    assert not destination.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


def test_encryption_uses_validated_cert_even_if_input_path_changes(
    state, tmp_path, make_snapshot_credentials, decrypt_snapshot, monkeypatch,
):
    store, token, profile = state
    cert, key = make_snapshot_credentials()
    replacement, _ = make_snapshot_credentials(name="replacement")
    run = snapshots._run_openssl

    def replace_after_inspection(openssl, end, *args, **kwargs):
        result = run(openssl, end, *args, **kwargs)
        if args[0] == "x509" and "-text" in args:
            cert.write_bytes(replacement.read_bytes())
        return result

    monkeypatch.setattr(snapshots, "_run_openssl", replace_after_inspection)
    destination = tmp_path / "snapshot.cms"
    backup(store.path, destination, recipient_cert=cert)
    assert WebStore(decrypt_snapshot(destination, key)).find(token)["profile"] == profile



@pytest.mark.parametrize("kind", ["second-certificate", "arbitrary", "private-key"])
def test_recipient_rejects_trailing_decoded_bytes(kind, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    cert, key = snapshot_credentials
    der = subprocess.check_output(["openssl", "x509", "-in", str(cert), "-outform", "DER"], timeout=10)
    trailing = b"unexpected bytes"
    if kind == "second-certificate":
        trailing = der
    elif kind == "private-key":
        trailing = subprocess.check_output(["openssl", "pkey", "-in", str(key), "-outform", "DER"], timeout=10)
    encoded = base64.b64encode(der + trailing).decode("ascii")
    cert.write_text("-----BEGIN CERTIFICATE-----\n" + textwrap.fill(encoded, width=64)
                    + "\n-----END CERTIFICATE-----\n", encoding="ascii")
    destination = tmp_path / "snapshot.cms"
    with pytest.raises(ValueError, match="Expected a single public recipient certificate"):
        backup(store.path, destination, recipient_cert=cert)
    assert not destination.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


@pytest.mark.parametrize("cipher", ["aes-256-cbc", "aes-128-gcm"])
def test_restore_rejects_unsupported_cms_cipher(cipher, state, tmp_path, snapshot_credentials):
    store, _, _ = state
    cert, key = snapshot_credentials
    encrypted, restored = tmp_path / "input.cms", tmp_path / "restored.sqlite3"
    subprocess.run(
        ["openssl", "cms", "-encrypt", "-binary", f"-{cipher}", "-outform", "DER",
         "-in", str(store.path), "-out", str(encrypted), "-recip", str(cert)],
        capture_output=True, stdin=subprocess.DEVNULL, check=True, timeout=10,
    )
    encrypted.chmod(0o600)
    with pytest.raises(ValueError, match="Unsupported encrypted snapshot cipher"):
        restore_aggregates(encrypted, restored, private_key=key)
    assert not restored.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


def test_restore_rejects_bytes_appended_to_cms(state, tmp_path, snapshot_credentials):
    store, _, _ = state
    cert, key = snapshot_credentials
    encrypted, restored = tmp_path / "input.cms", tmp_path / "restored.sqlite3"
    backup(store.path, encrypted, recipient_cert=cert)
    with encrypted.open("ab") as stream:
        stream.write(b"unexpected bytes")
    with pytest.raises(ValueError, match="Unsupported encrypted snapshot format"):
        restore_aggregates(encrypted, restored, private_key=key)
    assert not restored.exists()
    assert not list(tmp_path.glob(".harujido-snapshot-*"))


def test_restore_decrypts_validated_bytes_even_if_input_path_changes(state, tmp_path, snapshot_credentials, monkeypatch):
    store, _, _ = state
    cert, key = snapshot_credentials
    encrypted, restored = tmp_path / "input.cms", tmp_path / "restored.sqlite3"
    backup(store.path, encrypted, recipient_cert=cert)
    run = snapshots._run_openssl

    def replace_after_inspection(openssl, end, *args, **kwargs):
        result = run(openssl, end, *args, **kwargs)
        if args[:2] == ("cms", "-cmsout") and "-print" in args:
            encrypted.write_bytes(b"unexpected replacement")
        return result

    monkeypatch.setattr(snapshots, "_run_openssl", replace_after_inspection)
    assert restore_aggregates(encrypted, restored, private_key=key)["aggregate_rows"] == 1
