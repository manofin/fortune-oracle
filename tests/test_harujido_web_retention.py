"""D7 uses the first visit and counts only still-live sessions."""
from datetime import date, timedelta
import time

import pytest

from harujido_web.storage import WebStore
from retention_report import read_retention


@pytest.mark.parametrize("through_day, expected", [
    ("2026-10-13", []),
    ("2026-10-14", [{"day": "2026-10-01", "sessions": 5, "returned": 2, "rate": 0.4}]),
    ("2026-10-15", [{"day": "2026-10-01", "sessions": 5, "returned": 2, "rate": 0.4},
                    {"day": "2026-10-02", "sessions": 1, "returned": 1, "rate": 1.0}]),
])
def test_d7_counts_inclusive_window_once_per_live_session(tmp_path, through_day, expected):
    store = WebStore(tmp_path / "retention.sqlite3")
    first = date(2026, 10, 1)

    def add_visits(*offsets):
        token = store.create(86400)
        for offset in offsets:
            store.record_event(token, (first + timedelta(days=offset)).isoformat(), "visit", "entry")
        return token

    add_visits(0, 7, 8)  # Multiple qualifying visits count once.
    add_visits(0, 13)
    add_visits(0, 6, 14)
    add_visits(0, 2, 15)  # Later activity must not create a new cohort.
    other_event = add_visits(0)
    store.record_event(other_event, "2026-10-08", "reading_viewed", "today")
    add_visits(1, 8)
    store.delete(add_visits(0, 7))
    expired = add_visits(0, 7)
    now = int(time.time())
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = ? WHERE id = ?", (now, store.key(expired)))
    before = store.path.read_bytes()
    assert read_retention(store.path, through_day=through_day, now=now) == expected
    assert store.path.read_bytes() == before


def test_d7_source_uses_reading_receipt_on_first_visit_day(tmp_path):
    store = WebStore(tmp_path / "retention.sqlite3")
    invite = store.create(86400)
    entry = store.create(86400)
    for token in (invite, entry):
        store.record_event(token, "2026-10-01", "visit", "entry")
    store.record_event(invite, "2026-10-01", "invite_reading_viewed", "invite")
    store.record_event(invite, "2026-10-08", "visit", "entry")
    store.record_event(entry, "2026-10-02", "invite_reading_viewed", "invite")

    options = {"through_day": "2026-10-14", "now": int(time.time())}
    assert read_retention(store.path, source="invite", **options) == [
        {"day": "2026-10-01", "sessions": 1, "returned": 1, "rate": 1.0},
    ]
    assert read_retention(store.path, source="entry", **options) == [
        {"day": "2026-10-01", "sessions": 1, "returned": 0, "rate": 0.0},
    ]


def test_retention_cli_outputs_only_aggregate_counts(tmp_path, capsys, monkeypatch):
    import json
    import sys
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from retention_report import main

    store = WebStore(tmp_path / "retention.sqlite3")
    token = store.create(86400)
    first = datetime.now(ZoneInfo("Asia/Seoul")).date() - timedelta(days=14)
    store.record_event(token, first.isoformat(), "visit", "entry")
    store.record_event(token, (first + timedelta(days=7)).isoformat(), "visit", "entry")
    monkeypatch.setattr(sys, "argv", ["retention_report.py", "--database", str(store.path)])
    main()
    output = capsys.readouterr().out
    assert token not in output and store.key(token) not in output
    assert json.loads(output) == [{"day": first.isoformat(), "sessions": 1, "returned": 1, "rate": 1.0}]
