"""Issue #29: today's interest state comes from existing receipts, nothing new is stored."""
from datetime import datetime, timezone
import sqlite3

from test_harujido_web import app, session, PROFILE
from metrics_report import read_counts


SAMPLE = "precise_topic_v1"
QUESTION = "single_question_v1"
DAY = "2026-10-28"
NOTHING = {"day": DAY, "premium_interest": [], "product_sample_interest": []}


def registered(app):
    client = app.test_client()
    headers = {**session(client), "Origin": "http://localhost"}
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    return client, headers


def post(client, headers, event, view):
    assert client.post("/api/events", headers=headers,
                       json={"event": event, "view": view}).status_code == 202


def state(client):
    response = client.get("/api/session")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return response.json["interest"]


def test_only_explicit_interest_of_this_browser_is_returned_without_new_counts(app):
    client, headers = registered(app)
    other, _ = registered(app)
    assert state(client) == NOTHING
    post(client, headers, "reading_viewed", "today")
    post(client, headers, "product_sample_viewed", SAMPLE)
    assert state(client) == NOTHING
    post(client, headers, "premium_interest", "study")
    post(client, headers, "premium_interest", "career")
    post(client, headers, "product_sample_interest", SAMPLE)
    before = read_counts(app.config["WEB_STORE"])
    expected = {"day": DAY, "premium_interest": ["career", "study"], "product_sample_interest": [SAMPLE]}
    assert state(client) == expected
    assert state(client) == expected
    assert state(other) == NOTHING
    assert read_counts(app.config["WEB_STORE"]) == before


def test_response_carries_only_the_day_and_labels(app):
    client, headers = registered(app)
    post(client, headers, "product_sample_viewed", SAMPLE)
    post(client, headers, "product_sample_interest", SAMPLE)
    token = client.get_cookie("harujido_session").value
    response = client.get("/api/session")
    assert response.headers["Cache-Control"] == "no-store"
    assert set(response.json["interest"]) == {"day", "premium_interest", "product_sample_interest"}
    body = response.get_data(as_text=True)
    key = app.extensions["harujido_store"].key(token)
    assert token not in body and key not in body
    # A browser without a session gets a new, empty one; no one else's labels.
    fresh = app.test_client().get("/api/session")
    assert fresh.headers["Cache-Control"] == "no-store"
    assert fresh.json["interest"] == NOTHING


def test_both_sample_interests_restore_independently_without_a_profile(app):
    # /samples does not require a profile; its receipts are restored the same way.
    client = app.test_client()
    headers = {**session(client), "Origin": "http://localhost"}
    post(client, headers, "product_sample_viewed", SAMPLE)
    post(client, headers, "product_sample_interest", SAMPLE)
    post(client, headers, "product_sample_viewed", QUESTION)
    assert state(client) == {**NOTHING, "product_sample_interest": [SAMPLE]}
    post(client, headers, "product_sample_interest", QUESTION)

    other = app.test_client()
    other_headers = {**session(other), "Origin": "http://localhost"}
    post(other, other_headers, "product_sample_viewed", QUESTION)
    before = read_counts(app.config["WEB_STORE"])
    expected = {**NOTHING, "product_sample_interest": [SAMPLE, QUESTION]}
    assert state(client) == expected
    assert state(client) == expected
    assert state(other) == NOTHING
    assert read_counts(app.config["WEB_STORE"]) == before


def test_state_follows_the_kst_day(app):
    app.config["NOW"] = datetime(2026, 10, 28, 14, 59, tzinfo=timezone.utc)
    client, headers = registered(app)
    post(client, headers, "premium_interest", "career")
    assert state(client)["premium_interest"] == ["career"]
    app.config["NOW"] = datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc)
    assert state(client) == {**NOTHING, "day": "2026-10-29"}


def test_deletion_and_expiry_remove_the_state(app):
    client, headers = registered(app)
    post(client, headers, "premium_interest", "career")
    token = client.get_cookie("harujido_session").value
    store = app.extensions["harujido_store"]
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = 0")
    assert store.interests(token, DAY) == []
    assert state(client) == NOTHING

    client, headers = registered(app)
    post(client, headers, "premium_interest", "career")
    assert client.delete("/api/profile", headers=headers).status_code == 200
    assert state(client) == NOTHING


def test_retired_labels_are_not_returned(app):
    client, _ = registered(app)
    store = app.extensions["harujido_store"]
    key = store.key(client.get_cookie("harujido_session").value)
    with store.connect() as db:
        db.executemany("INSERT INTO metric_receipts VALUES (?, ?, ?, ?)", [
            (key, DAY, "premium_interest", "western"),
            (key, DAY, "product_sample_interest", "self_manual_v1")])
    assert state(client) == NOTHING


def test_lookup_failure_does_not_block_the_session_or_leak(app, monkeypatch, caplog):
    client, _ = registered(app)
    marker = "SYNTHETIC_PRIVATE_EXCEPTION /private/store/path"

    def broken(*_args):
        raise sqlite3.OperationalError(marker)

    monkeypatch.setattr(app.extensions["harujido_store"], "interests", broken)
    assert state(client) == NOTHING
    assert marker not in caplog.text
