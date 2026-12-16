"""Tests for D-day copy separation, PII-safe engine logging, and store versioning."""
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import concern_preview, dday_copy, service
from harujido_web.snapshots import backup, restore_aggregates
from harujido_web.storage import SCHEMA_VERSION, WebStore


TEN_GODS = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")
SYNTHETIC_PROFILE = {
    "birth_date": "1990-05-17",
    "birth_time": "12:30",
    "timezone": "Asia/Seoul",
    "gender": "male",
    "display_name": "synthetic_log_guard",
}
PRIVATE_CANARY = "PRIVATE_CANARY_1990-05-17"


def _assert_no_canary(caplog, result, *, allow_owner_clock=False):
    records = repr([vars(record) for record in caplog.records])
    for text in (caplog.text, records):
        assert PRIVATE_CANARY not in text
        assert "/private/path" not in text
        assert SYNTHETIC_PROFILE["birth_date"] not in text
        assert SYNTHETIC_PROFILE["birth_time"] not in text
        assert SYNTHETIC_PROFILE["display_name"] not in text
    body = json.dumps(result, ensure_ascii=False)
    assert PRIVATE_CANARY not in body
    assert "/private/path" not in body
    assert SYNTHETIC_PROFILE["display_name"] not in body
    if not allow_owner_clock:
        assert SYNTHETIC_PROFILE["birth_date"] not in body
        assert SYNTHETIC_PROFILE["birth_time"] not in body


def test_dday_copy_reexport_and_ten_god_completeness():
    assert service.SCENARIO_PRACTICES is dday_copy.SCENARIO_PRACTICES
    assert service.SCENARIO_CAUTIONS is dday_copy.SCENARIO_CAUTIONS
    assert set(dday_copy.SCENARIO_PRACTICES) == {"meeting", "exam"}
    assert set(dday_copy.SCENARIO_CAUTIONS) == {"meeting", "exam"}
    for scenario, by_god in dday_copy.SCENARIO_PRACTICES.items():
        assert set(by_god) == set(TEN_GODS), scenario
        for god, pair in by_god.items():
            assert isinstance(pair, dday_copy.ScenarioPractice)
            theme, action = pair
            assert theme == pair.theme and action == pair.action
            assert theme.strip() and action.strip(), (scenario, god)


def test_service_exception_paths_log_class_without_pii(monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    profile = service.validate_birth(SYNTHETIC_PROFILE)
    canary = f"{PRIVATE_CANARY} /private/path"

    def raise_canary(*_args, **_kwargs):
        raise RuntimeError(canary)

    monkeypatch.setattr(service, "calculate_ziwei_chart", raise_canary)
    chart = service.chart(profile)
    assert chart["ok"] is True and chart["ziwei"]["status"] != "ready"
    _assert_no_canary(caplog, chart, allow_owner_clock=True)
    assert any(r.levelno == logging.WARNING and "ziwei" in r.message and "RuntimeError" in r.message
               for r in caplog.records)

    caplog.clear()
    monkeypatch.setattr(service, "build_personalized_daily", raise_canary)
    dated = service.dated_reading(profile, {"date": service.reading_window(profile)["min"], "scenario": "meeting"})
    assert dated["ok"] is False and dated["error"] == "calculation_unavailable"
    _assert_no_canary(caplog, dated)
    assert any(r.levelno == logging.WARNING and "dated reading" in r.message and "RuntimeError" in r.message
               for r in caplog.records)

    caplog.clear()
    monkeypatch.setattr(service, "build_compatibility", raise_canary)
    compat = service.compatibility(profile, {"partner": {
        "birth_date": "1991-06-08", "birth_time": "09:15", "timezone": "Asia/Seoul", "gender": "female",
    }})
    assert compat["ok"] is False and compat["error"] == "calculation_unavailable"
    _assert_no_canary(caplog, compat)
    assert any(r.levelno == logging.WARNING and "compatibility" in r.message and "RuntimeError" in r.message
               for r in caplog.records)

    caplog.clear()
    monkeypatch.setattr(concern_preview, "_calculate", raise_canary)
    preview = service.concern_preview(profile, {"concern": "money"})
    assert preview["ok"] is False and preview["error"] == "calculation_unavailable"
    _assert_no_canary(caplog, preview)
    assert any(r.levelno == logging.WARNING and "concern preview" in r.message and "RuntimeError" in r.message
               for r in caplog.records)


def test_store_sets_schema_version_and_works_with_snapshots(tmp_path, snapshot_credentials, decrypt_snapshot):
    cert, key = snapshot_credentials
    store = WebStore(tmp_path / "fresh.sqlite3")
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    token = store.create(600)
    store.save(token, {"display_name": "synthetic_person", "birth_date": "1990-05-17"})
    store.record_event(token, "2026-12-15", "visit", "entry")

    snap = tmp_path / "backup.cms"
    restored = tmp_path / "restored.sqlite3"
    assert backup(store.path, snap, recipient_cert=cert)["ok"] is True
    assert restore_aggregates(snap, restored, private_key=key)["aggregate_rows"] == 1
    assert WebStore(decrypt_snapshot(snap, key)).find(token)["profile"]["display_name"] == "synthetic_person"
    with sqlite3.connect(restored) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_legacy_unversioned_stores_upgrade_cleanly(tmp_path):
    # Legacy v0 DB with pre-read_count compat_invites
    legacy_path = tmp_path / "legacy-invites.sqlite3"
    token = secrets.token_hex(32)
    session_key = WebStore.key(token)
    expires = int(time.time()) + 3600
    with sqlite3.connect(legacy_path) as db:
        db.execute("CREATE TABLE web_sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL, profile TEXT)")
        db.execute("INSERT INTO web_sessions VALUES (?, ?, ?)",
                   (session_key, expires, json.dumps({"birth_date": "1990-05-17"})))
        db.execute("""CREATE TABLE compat_invites (
            token_hash TEXT PRIMARY KEY,
            session_id TEXT NOT NULL UNIQUE REFERENCES web_sessions(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL)""")
        db.execute("INSERT INTO compat_invites VALUES (?, ?, ?)", ("old-hash", session_key, expires))
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0

    upgraded = WebStore(legacy_path)
    with upgraded.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        cols = {row["name"] for row in db.execute("PRAGMA table_info(compat_invites)")}
        assert "read_count" in cols
        assert db.execute("SELECT count(*) FROM compat_invites").fetchone()[0] == 0
    assert upgraded.find(token)["profile"] == {"birth_date": "1990-05-17"}


def test_store_rejects_future_schema_version_without_modifying_data(tmp_path):
    store = WebStore(tmp_path / "future.sqlite3")
    token = store.create(600)
    store.save(token, {"display_name": "synthetic_future", "birth_date": "1990-05-17"})
    with store.connect() as db:
        db.execute("PRAGMA user_version = 99")
    before = store.path.read_bytes()

    with pytest.raises(RuntimeError, match="Unsupported web store schema version 99"):
        WebStore(store.path)
    assert store.path.read_bytes() == before


def _create_operational_v0_db(path):
    """Build an unversioned (user_version=0) DB matching current production 4-table DDL."""
    session_token = secrets.token_hex(32)
    session_key = WebStore.key(session_token)
    invite_token = secrets.token_urlsafe(24)
    invite_key = WebStore.key(invite_token)
    expires = int(time.time()) + 3600
    profile = {"birth_date": "1990-05-17", "birth_time": "12:30", "display_name": "synthetic_v0"}
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("CREATE TABLE web_sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL, profile TEXT)")
        db.execute("""CREATE TABLE metric_receipts (
            session_id TEXT NOT NULL REFERENCES web_sessions(id) ON DELETE CASCADE,
            day TEXT NOT NULL, event TEXT NOT NULL, view TEXT NOT NULL,
            PRIMARY KEY (session_id, day, event, view))""")
        db.execute("""CREATE TABLE metric_counts (
            day TEXT NOT NULL, event TEXT NOT NULL, view TEXT NOT NULL, count INTEGER NOT NULL,
            PRIMARY KEY (day, event, view))""")
        db.execute("""CREATE TABLE compat_invites (
            token_hash TEXT PRIMARY KEY,
            session_id TEXT NOT NULL UNIQUE REFERENCES web_sessions(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL,
            read_count INTEGER NOT NULL DEFAULT 0)""")
        db.execute("INSERT INTO web_sessions VALUES (?, ?, ?)",
                   (session_key, expires, json.dumps(profile, ensure_ascii=False)))
        db.execute("INSERT INTO metric_receipts VALUES (?, ?, ?, ?)",
                   (session_key, "2026-12-15", "premium_interest", "career"))
        db.execute("INSERT INTO metric_counts VALUES (?, ?, ?, ?)",
                   ("2026-12-15", "premium_interest", "career", 3))
        db.execute("INSERT INTO compat_invites VALUES (?, ?, ?, ?)",
                   (invite_key, session_key, expires, 2))
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    os.chmod(path, 0o600)
    return session_token, invite_token, profile


def test_operational_v0_store_upgrades_zero_to_one_preserving_all_data(tmp_path):
    db_path = tmp_path / "live-v0.sqlite3"
    session_token, invite_token, profile = _create_operational_v0_db(db_path)

    upgraded = WebStore(db_path)
    with upgraded.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [(r["event"], r["view"]) for r in db.execute("SELECT event, view FROM metric_receipts")] == [
            ("premium_interest", "career")
        ]
        assert [(r["day"], r["event"], r["view"], r["count"]) for r in db.execute("SELECT * FROM metric_counts")] == [
            ("2026-12-15", "premium_interest", "career", 3)
        ]
        invites = [(r["token_hash"], r["read_count"]) for r in db.execute("SELECT token_hash, read_count FROM compat_invites")]
        assert invites == [(WebStore.key(invite_token), 2)]
    assert upgraded.find(session_token)["profile"] == profile


def test_v0_backup_snapshot_upgrades_zero_to_one_and_restores_aggregates(tmp_path, snapshot_credentials, decrypt_snapshot):
    cert, key = snapshot_credentials
    v0_path = tmp_path / "live-v0.sqlite3"
    session_token, invite_token, profile = _create_operational_v0_db(v0_path)

    encrypted = tmp_path / "full-v0-snapshot.cms"
    assert backup(v0_path, encrypted, recipient_cert=cert)["ok"] is True
    full_snap = decrypt_snapshot(encrypted, key)
    with sqlite3.connect(full_snap) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0

    restored_live = WebStore(full_snap)
    with restored_live.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [(r["token_hash"], r["read_count"]) for r in db.execute("SELECT token_hash, read_count FROM compat_invites")] == [
            (WebStore.key(invite_token), 2)
        ]
        assert [(r["event"], r["view"], r["count"]) for r in db.execute("SELECT event, view, count FROM metric_counts")] == [
            ("premium_interest", "career", 3)
        ]
    assert restored_live.find(session_token)["profile"] == profile

    agg_snap = tmp_path / "aggregates-from-v0.sqlite3"
    result = restore_aggregates(encrypted, agg_snap, private_key=key)
    assert result == {
        "ok": True, "operation": "restore-aggregates", "aggregate_rows": 1,
        "sessions_restored": 0, "profiles_restored": 0, "receipts_restored": 0,
    }
    with sqlite3.connect(agg_snap) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert db.execute("SELECT day, event, view, count FROM metric_counts").fetchall() == [
            ("2026-12-15", "premium_interest", "career", 3)
        ]
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compat_invites").fetchone()[0] == 0
