"""Narrow today layout metrics, with synthetic browser sessions only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import json
import sqlite3
import subprocess
import sys

import pytest

from test_harujido_web import PROFILE, app, session
from harujido_web import metrics, snapshots
from harujido_web.storage import WebStore
import today_layout_report


BASE = "narrow_evidence_first"
NEXT = "narrow_invite_first"
WIDE = "wide_evidence_first"
VIEW = "today_layout_viewed"
OPEN = "today_evidence_opened"
CREATE = "today_invite_created"
ORIGIN = "http://localhost"


def registered(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    assert client.put("/api/profile", json=PROFILE, headers=headers).status_code == 200
    return client, headers


def event(client, headers, name, view=BASE, **extra):
    return client.post("/api/events", headers=headers, json={"event": name, "view": view, **extra})


def totals(store):
    with store.connect() as db:
        return {(r["day"], r["event"], r["view"]): r["count"] for r in db.execute(
            "SELECT day,event,view,count FROM metric_counts WHERE event LIKE 'today_%'")}


@pytest.mark.parametrize("name", [VIEW, OPEN])
def test_layout_metrics_require_origin_csrf_and_live_profile_and_fixed_labels(app, name):
    client = app.test_client()
    assert event(client, {}, name).status_code == 401
    auth = session(client)
    headers = {**auth, "Origin": ORIGIN}
    assert event(client, {"Origin": ORIGIN}, name).status_code == 403
    assert event(client, auth, name).status_code == 403
    assert event(client, {**headers, "Origin": "https://elsewhere.test"}, name).status_code == 403
    assert event(client, headers, name).status_code == 409
    assert client.put("/api/profile", json=PROFILE, headers=headers).status_code == 200
    for view in ("today", "tomorrow", "dday", "360x740", NEXT, "PRIVATE_CANARY"):
        assert event(client, headers, name, view).status_code == 400
    assert event(client, headers, name, width=360).status_code == 400
    assert event(client, headers, name, birth_date=PROFILE["birth_date"]).status_code == 400
    assert event(client, headers, CREATE).status_code == 400
    assert not totals(app.extensions["harujido_store"])


def test_layout_matching_is_same_day_session_and_layout_even_when_actions_arrive_first(app):
    store = app.extensions["harujido_store"]
    first, headers = registered(app)
    second, other = registered(app)
    day = "2026-10-28"
    app.config["NOW"] = datetime(2026, 10, 28, 14, 59, tzinfo=timezone.utc)
    for _ in range(2):
        assert event(first, headers, OPEN).status_code == 202
        created = first.post("/api/compat/invite", headers={**headers, "X-Harujido-Today-Layout": BASE})
        assert created.status_code == 201
    assert not totals(store)
    assert event(first, headers, VIEW, WIDE).status_code == 202
    assert event(second, other, VIEW).status_code == 202
    assert totals(store) == {(day, VIEW, WIDE): 1, (day, VIEW, BASE): 1}
    for _ in range(2):
        assert event(first, headers, VIEW).status_code == 202
        assert event(first, headers, OPEN).status_code == 202
    assert totals(store) == {(day, VIEW, WIDE): 1, (day, VIEW, BASE): 2,
                             (day, OPEN, BASE): 1, (day, CREATE, BASE): 1}
    app.config["NOW"] = datetime(2026, 10, 28, 15, tzinfo=timezone.utc)
    assert event(first, headers, OPEN).status_code == 202
    assert len(totals(store)) == 4
    assert event(first, headers, VIEW).status_code == 202
    assert totals(store)[("2026-10-29", OPEN, BASE)] == 1
    assert ("2026-10-29", CREATE, BASE) not in totals(store)
    before = totals(store)
    for client, auth in ((first, headers), (second, other)):
        assert client.delete("/api/profile", headers=auth).status_code == 200
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
    assert totals(store) == before


def test_invite_needs_successful_server_creation_in_current_layout(app):
    client, headers = registered(app)
    store = app.extensions["harujido_store"]
    assert event(client, headers, VIEW, NEXT).status_code == 400
    assert event(client, headers, VIEW, BASE).status_code == 202
    for marker in (None, NEXT, "PRIVATE_CANARY"):
        request_headers = dict(headers)
        if marker:
            request_headers["X-Harujido-Today-Layout"] = marker
        assert client.post("/api/compat/invite", headers=request_headers).status_code == 201
    marked = {**headers, "X-Harujido-Today-Layout": BASE}
    assert client.post("/api/compat/invite", headers=marked, json={"value": 1}).status_code == 400
    assert client.get("/api/compat/invite", headers=marked).status_code == 200
    assert client.delete("/api/compat/invite", headers=marked).status_code == 200
    assert totals(store) == {("2026-10-28", VIEW, BASE): 1}
    for _ in range(2):
        assert client.post("/api/compat/invite", headers=marked).status_code == 201
    assert totals(store)[("2026-10-28", CREATE, BASE)] == 1
    with store.connect() as db:
        assert db.execute("SELECT count FROM metric_counts WHERE event='invite_created'").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM metric_receipts WHERE view=?", (BASE,)).fetchone()[0] == 2
    assert b"PRIVATE_CANARY" not in store.path.read_bytes()


def test_concurrent_pairing_and_backup_keep_counts_without_restoring_sessions(
    tmp_path, snapshot_credentials, decrypt_snapshot,
):
    cert, key = snapshot_credentials
    store = WebStore(tmp_path / "live.sqlite3")
    token = store.create(3600)
    store.save(token, PROFILE)
    assert metrics.TODAY_LAYOUTS == {BASE, NEXT, WIDE}
    day = "2026-12-10"
    for layout in (BASE, NEXT, WIDE):
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(lambda name: store.record_event(token, day, name, layout),
                                       [OPEN, VIEW, CREATE, VIEW, OPEN, CREATE] * 3))
        assert sum(results) == 3
    expected = {(day, action, layout): 1 for action in (VIEW, OPEN, CREATE) for layout in (BASE, NEXT, WIDE)}
    assert totals(store) == expected
    snapshot, restored = tmp_path / "snapshot.cms", tmp_path / "restored.sqlite3"
    snapshots.backup(store.path, snapshot, recipient_cert=cert)
    assert totals(WebStore(decrypt_snapshot(snapshot, key))) == expected
    snapshots.restore_aggregates(snapshot, restored, private_key=key)
    recovered = WebStore(restored)
    assert not recovered.find(token)
    assert totals(recovered) == expected


def test_layout_measurement_failure_never_blocks_invites_or_logs_contents(app, monkeypatch, caplog):
    client, headers = registered(app)

    def unavailable(*args):
        raise sqlite3.OperationalError("PRIVATE_CANARY")

    monkeypatch.setattr(app.extensions["harujido_store"], "record_event", unavailable)
    assert event(client, headers, VIEW).status_code == 202
    assert event(client, headers, OPEN).status_code == 202
    headers["X-Harujido-Today-Layout"] = BASE
    assert client.post("/api/compat/invite", headers=headers).status_code == 201
    assert "PRIVATE_CANARY" not in caplog.text
    assert not totals(app.extensions["harujido_store"])


@pytest.fixture
def daily_counts(tmp_path):
    path = tmp_path / "aggregates only.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE metric_counts(day,event,view,count,PRIMARY KEY(day,event,view))")
        db.executemany("INSERT INTO metric_counts VALUES (?,?,?,?)", [
            ("2024-10-01", VIEW, BASE, 990),  # Internal traffic
            ("2024-10-02", VIEW, BASE, 8), ("2024-10-02", OPEN, BASE, 4),
            ("2024-10-08", VIEW, BASE, 2), ("2024-10-08", CREATE, BASE, 1),
            ("2024-10-08", "invite_created", "invite", 200), ("2024-10-08", VIEW, WIDE, 999),
            ("2024-10-09", VIEW, NEXT, 300), ("2024-10-09", VIEW, BASE, 300),  # Mixed day
            ("2024-10-10", VIEW, NEXT, 20), ("2024-10-10", OPEN, NEXT, 5),
            ("2024-10-10", CREATE, NEXT, 6), ("2024-10-17", VIEW, NEXT, 900),
        ])
    return path


def test_report_uses_seven_complete_kst_days_and_weighted_rates_only(daily_counts):
    before = daily_counts.read_bytes()
    command = [sys.executable, today_layout_report.__file__, "--database", str(daily_counts),
               "--baseline-start", "2024-10-02"]
    report = json.loads(subprocess.check_output(command))
    assert "invite_first" not in report
    baseline = report["baseline"]
    assert (baseline["views"], baseline["evidence_opened"], baseline["invites_created"]) == (10, 4, 1)
    assert len(baseline["daily"]) == 7 and len(baseline["days_without_views"]) == 5
    assert baseline["evidence_rate"] == 0.4 and baseline["invite_rate"] == 0.1
    both = json.loads(subprocess.check_output(command + ["--invite-start", "2024-10-10"]))
    assert both["baseline"] == baseline and both["invite_first"]["views"] == 20
    assert both["change_percentage_points"] == {"evidence_rate": -15, "invite_rate": 20}
    assert daily_counts.read_bytes() == before


@pytest.mark.parametrize("start,next_start", [
    ("20241002", None), ("2024-10-02", "2024-10-08"), ("2024-10-02", "2024-10-09"),
    ("2024-10-02", "2024-10-11"), ("2024-10-10", None),
])
def test_report_refuses_mixed_reversed_overlapping_and_incomplete_weeks(daily_counts, start, next_start):
    with pytest.raises(ValueError):
        today_layout_report.compare_layouts(daily_counts, start, next_start, today=date(2024, 10, 17))


def test_no_traffic_is_not_zero_conversion_and_orphan_totals_are_invalid(daily_counts):
    report = today_layout_report.compare_layouts(daily_counts, "2024-09-01", "2024-10-10",
                                                   today=date(2024, 10, 17))
    assert report["baseline"]["evidence_rate"] is None
    assert report["baseline"]["invite_rate"] is None
    assert set(report["change_percentage_points"].values()) == {None}
    with sqlite3.connect(daily_counts) as db:
        db.execute("INSERT INTO metric_counts VALUES ('2024-09-02',?,?,1)", (CREATE, BASE))
    with pytest.raises(ValueError):
        today_layout_report.compare_layouts(daily_counts, "2024-09-01")
