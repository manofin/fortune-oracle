"""Public editorial samples and anonymous, receipt-backed interest contracts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sqlite3

import pytest

from test_harujido_web import app, session
from metrics_report import read_counts


SAMPLES = ("precise_topic_v1", "single_question_v1")
# Earlier sample ids stay retired.
RETIRED = ("self_manual_v1", "conversation_guide_v1", "four_perspectives_v1")
EVENTS = ("product_sample_viewed", "product_sample_interest")


def payload(event=EVENTS[0], view=SAMPLES[0]):
    return {"event": event, "view": view}


def anonymous(app):
    client = app.test_client()
    return client, {**session(client), "Origin": "http://localhost"}


def counts(app):
    return [row for row in read_counts(app.config["WEB_STORE"]) if row["event"] in EVENTS]


def post(client, headers, event=EVENTS[0], view=SAMPLES[0]):
    return client.post("/api/events", headers=headers, json=payload(event, view))


@pytest.mark.parametrize("path", ["/samples", "/samples/", "/2027", "/2027/"])
def test_public_samples_use_only_the_2027_page_counter_without_sessions_or_calculation(app, monkeypatch, path):
    from harujido_web import service
    store = app.extensions["harujido_store"]

    def forbidden(*_args, **_kwargs):
        pytest.fail("Public samples must not access sessions or run calculations")

    # Isolate the only allowed write and keep every other DB access forbidden.
    page_counts = []
    monkeypatch.setattr(store, "record_page_view", lambda day, view: page_counts.append((day, view)))
    monkeypatch.setattr(store, "connect", forbidden)
    monkeypatch.setattr(store, "reserve", forbidden)
    for name in ("new_year_keyword", "daily", "chart", "kline", "dated_reading", "compatibility", "reading_window"):
        monkeypatch.setattr(service, name, forbidden)
    client = app.test_client()
    response = client.get(path)
    expected = [("2026-10-28", "new_year_2027_v1")] if path.startswith("/2027") else []
    assert page_counts == expected
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert "Set-Cookie" not in response.headers
    assert client.get_cookie("harujido_session") is None
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]


@pytest.mark.parametrize("view", (*SAMPLES, "new_year_2027_v1"))
def test_anonymous_view_then_interest_and_duplicates_are_acknowledged_once(app, view):
    client, headers = anonymous(app)
    for event in EVENTS:
        for _ in range(2):
            response = post(client, headers, event, view)
            assert response.status_code == 202 and response.json == {"ok": True}
    assert [(r["event"], r["view"], r["count"]) for r in counts(app)] == [
        ("product_sample_interest", view, 1), ("product_sample_viewed", view, 1)]
    store = app.extensions["harujido_store"]
    token = client.get_cookie("harujido_session").value
    with store.connect() as db:
        receipts = db.execute("SELECT * FROM metric_receipts WHERE event IN (?, ?)", EVENTS)
        assert {tuple(row) for row in receipts} == {
            (store.key(token), "2026-10-28", event, view) for event in EVENTS}
    assert client.get("/api/session").json["profile"] is None
    assert client.post("/api/events", headers=headers,
                       json={"event": "premium_interest", "view": "career"}).json["error"] == "profile_required"
    assert client.get("/api/readings/today").json["error"] == "profile_required"


@pytest.mark.parametrize("event", EVENTS)
def test_new_events_require_live_browser_session_csrf_and_explicit_same_origin(app, event):
    client = app.test_client()
    assert post(client, {}, event).status_code == 401
    headers = session(client)
    assert post(client, {"Origin": "http://localhost"}, event).status_code == 403
    assert post(client, headers, event).json["error"] == "origin_invalid"
    assert post(client, {**headers, "Origin": "https://other.example"}, event).status_code == 403
    assert counts(app) == []


@pytest.mark.parametrize("bad", [
    payload(view="self_manual"), payload(view="self_manual_v2"), payload(view="career"),
    payload(view="self_manual_v1"), payload(view="four_perspectives_v1"), payload(view="precise_topic_v2"),
    payload(view="single_question_v2"), {"event": "premium_interest", "view": SAMPLES[1]},
    payload(view="today"), payload(view=None), payload(view=[]), payload(view={}),
    {**payload(), "email": "synthetic@example.test"},
    {**payload(), "birth_date": "1990-05-17"}, {**payload(), "text": "free text"},
    {**payload(), "price": 9900}, {**payload(), "version": "v1"},
    payload(event="product_sample_purchase"),
    {"event": "premium_interest", "view": SAMPLES[0]},
])
def test_fixed_allowlist_rejects_unknown_versions_cross_event_ids_and_extra_input(app, bad):
    client, headers = anonymous(app)
    response = client.post("/api/events", headers=headers, json=bad)
    assert response.status_code == 400 and response.json["error"] == "invalid_event"
    assert not counts(app)


def test_interest_needs_same_product_and_same_browser_receipt(app):
    precise, question = SAMPLES
    viewed, interest = EVENTS
    first, headers = anonymous(app)
    response = post(first, headers, interest, precise)
    assert response.status_code == 409 and response.json["error"] == "sample_not_viewed"
    assert post(first, headers, viewed, precise).status_code == 202
    response = post(first, headers, interest, question)
    assert response.status_code == 409 and response.json["error"] == "sample_not_viewed"
    for retired in RETIRED:
        assert post(first, headers, interest, retired).status_code == 400
    assert post(first, headers, viewed, question).status_code == 202
    other, other_headers = anonymous(app)
    for product in SAMPLES:
        assert post(other, other_headers, interest, product).status_code == 409
        assert post(first, headers, interest, product).status_code == 202
    assert {(r["event"], r["view"], r["count"]) for r in counts(app)} == {
        (event, product, 1) for event in EVENTS for product in SAMPLES}


@pytest.mark.parametrize("view", (*SAMPLES, "new_year_2027_v1"))
def test_kst_boundary_requires_fresh_view_and_separates_daily_counts(app, view):
    client, headers = anonymous(app)
    app.config["NOW"] = datetime(2026, 11, 7, 14, 59, tzinfo=timezone.utc)
    assert post(client, headers, EVENTS[0], view).status_code == 202
    assert post(client, headers, EVENTS[1], view).status_code == 202
    app.config["NOW"] = datetime(2026, 11, 7, 15, 0, tzinfo=timezone.utc)
    assert post(client, headers, EVENTS[1], view).status_code == 409
    assert post(client, headers, EVENTS[0], view).status_code == 202
    assert post(client, headers, EVENTS[1], view).status_code == 202
    assert {(r["day"], r["event"], r["view"], r["count"]) for r in counts(app)} == {
        (day, event, view, 1) for day in ("2026-11-07", "2026-11-08") for event in EVENTS}


@pytest.mark.parametrize("event", EVENTS)
def test_concurrent_retries_insert_one_receipt_and_count(app, event):
    client, headers = anonymous(app)
    token = client.get_cookie("harujido_session").value
    if event == EVENTS[1]:
        assert post(client, headers).status_code == 202

    def retry(_):
        with app.test_client() as browser:
            browser.set_cookie("harujido_session", token)
            response = post(browser, headers, event)
            return response.status_code, response.json

    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(retry, range(12)))
    assert results == [(202, {"ok": True})] * 12
    assert [r["count"] for r in counts(app) if r["event"] == event] == [1]


@pytest.mark.parametrize("event", EVENTS)
@pytest.mark.parametrize("revoke", ["delete", "expire"])
def test_revocation_between_authentication_and_transaction_cannot_acknowledge(app, monkeypatch, event, revoke):
    client, headers = anonymous(app)
    store = app.extensions["harujido_store"]
    if event == EVENTS[1]:
        assert post(client, headers).status_code == 202
    before = counts(app)
    original = store.record_sample_event

    def revoke_then_record(token, *args):
        if revoke == "delete":
            store.delete(token)
        else:
            with store.connect() as db:
                db.execute("UPDATE web_sessions SET expires = 0")
        return original(token, *args)

    monkeypatch.setattr(store, "record_sample_event", revoke_then_record)
    response = post(client, headers, event)
    assert response.status_code == 401 and response.json["error"] == "session_expired"
    assert counts(app) == before


@pytest.mark.parametrize("event", EVENTS)
@pytest.mark.parametrize("failure", ["find", "record_sample_event"])
def test_database_failure_returns_retry_without_private_exception(app, monkeypatch, caplog, event, failure):
    client, headers = anonymous(app)
    if event == EVENTS[1]:
        assert post(client, headers).status_code == 202
    before = counts(app)
    marker = "SYNTHETIC_PRIVATE /private/db/path birth_date=1990-05-17"

    def broken(*_args):
        raise sqlite3.OperationalError(marker)

    monkeypatch.setattr(app.extensions["harujido_store"], failure, broken)
    response = post(client, headers, event)
    assert response.status_code == 503 and not response.json["ok"]
    assert "다시" in response.json["text"]
    assert marker not in response.text and marker not in caplog.text
    assert counts(app) == before


def test_receipt_and_aggregate_rollback_together_on_write_failure(app):
    client, headers = anonymous(app)
    store = app.extensions["harujido_store"]
    with store.connect() as db:
        db.execute("""CREATE TRIGGER fail_sample_count BEFORE INSERT ON metric_counts
            WHEN NEW.event = 'product_sample_viewed'
            BEGIN SELECT RAISE(ABORT, 'synthetic transaction failure'); END""")
    assert post(client, headers).status_code == 503
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts WHERE event = ?", (EVENTS[0],)).fetchone()[0] == 0
        db.execute("DROP TRIGGER fail_sample_count")
    assert post(client, headers, EVENTS[1]).status_code == 409
    assert post(client, headers).status_code == 202
    assert counts(app)[0]["count"] == 1


@pytest.mark.parametrize("revoke", ["delete", "expire"])
def test_receipts_vanish_on_revocation_while_private_free_counts_survive(app, revoke):
    client, headers = anonymous(app)
    token = client.get_cookie("harujido_session").value
    store = app.extensions["harujido_store"]
    for event in EVENTS:
        assert post(client, headers, event).status_code == 202
    if revoke == "delete":
        assert client.delete("/api/profile", headers=headers).status_code == 200
        client.set_cookie("harujido_session", token)
    else:
        with store.connect() as db:
            db.execute("UPDATE web_sessions SET expires = 0")
        store.purge_expired()
    assert post(client, headers, EVENTS[1]).status_code == 401
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
    exported = counts(app)
    assert len(exported) == 2 and all(r["count"] == 1 for r in exported)
    assert all(set(r) == {"day", "event", "view", "count"} for r in exported)
    assert token not in json.dumps(exported) and store.key(token) not in json.dumps(exported)
    fresh_headers = {**session(client), "Origin": "http://localhost"}
    assert post(client, fresh_headers, EVENTS[1]).status_code == 409
