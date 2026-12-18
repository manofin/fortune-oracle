"""Anonymous bootstrap, first writes and revocation use synthetic browser identities."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import sqlite3
from threading import Barrier, Event
from types import SimpleNamespace

import pytest

from test_harujido_web import PROFILE, app, session
from harujido_web import create_app, storage


def counts(app):
    with app.extensions["harujido_store"].connect() as db:
        return tuple(db.execute("SELECT count(*) FROM " + table).fetchone()[0]
                     for table in ("web_sessions", "metric_receipts", "metric_counts"))


@pytest.mark.parametrize("metrics_only", [False, True])
def test_anonymous_get_and_head_never_allocate_database_rows(app, metrics_only):
    headers = {"X-Harujido-Session": "metrics"} if metrics_only else {}
    for _ in range(4):
        client = app.test_client()
        first = client.get("/api/session", headers=headers)
        assert first.status_code == 200 and first.cache_control.no_store
        if metrics_only:
            assert set(first.json) == {"ok", "csrf"}
        else:
            assert first.json["profile"] is None
        again = client.get("/api/session", headers=headers)
        assert first.json == again.json and "Set-Cookie" not in again.headers
        assert first.headers["X-Harujido-Session-Expires"] == again.headers["X-Harujido-Session-Expires"]
        assert app.test_client().head("/api/session", headers=headers).status_code == 200
    assert counts(app) == (0, 0, 0)


def test_rejected_writes_and_empty_profile_deletion_do_not_persist(app):
    client = app.test_client()
    auth = session(client)
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    assert client.put("/api/profile", json=PROFILE).status_code == 403
    assert client.put("/api/profile", headers={**auth, "Origin": "https://other.test"}, json=PROFILE).status_code == 403
    assert client.put("/api/profile", headers=auth, json={}).status_code == 400
    assert client.post("/api/events", headers=auth, json={"event": "unknown"}).status_code == 400
    assert client.post("/api/events", headers=auth, json={"event": "reading_viewed", "view": "today"}).status_code == 409
    origin = {**auth, "Origin": "http://localhost"}
    unsampled = {"event": "product_sample_interest", "view": "new_year_2027_v1"}
    assert client.post("/api/events", headers=origin, json=unsampled).json["error"] == "sample_not_viewed"
    feedback = {"campaign": "new_year_2027_v1", "text": "가상 의견"}
    assert client.post("/api/feedback", headers=origin, json=feedback).json["error"] == "sample_not_viewed"
    assert counts(app) == (0, 0, 0)
    assert client.delete("/api/profile", headers=auth).status_code == 200
    client.set_cookie(app.config["COOKIE_NAME"], token)
    assert client.put("/api/profile", headers=auth, json=PROFILE).status_code == 401
    assert counts(app) == (0, 0, 0)


def test_concurrent_first_save_and_metric_keep_the_same_browser(app):
    client = app.test_client()
    auth = session(client)
    cookie = app.config["COOKIE_NAME"]
    token = client.get_cookie(cookie).value
    ready = Barrier(6, timeout=10)

    def submit(index):
        other = app.test_client()
        other.set_cookie(cookie, token)
        ready.wait()
        if index == 0:
            return other.put("/api/profile", headers=auth, json=PROFILE).status_code
        return other.post("/api/events", headers=auth, json={"event": "form_started", "view": "entry"}).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(submit, range(6))) == [200] + [202] * 5
    assert counts(app) == (1, 3, 3)
    with app.extensions["harujido_store"].connect() as db:
        assert sorted(tuple(row) for row in db.execute("SELECT event, count FROM metric_counts")) == [
            ("form_started", 1), ("profile_saved", 1), ("visit", 1)]
    restarted = create_app(app.config).test_client()
    restarted.set_cookie(cookie, token)
    current = restarted.get("/api/session")
    assert current.json["profile"]["birth_date"] == PROFILE["birth_date"]
    assert current.json["csrf"] == auth["X-CSRF-Token"]
    assert counts(app) == (1, 3, 3)


def test_unwritten_session_is_bounded_and_cannot_be_revived(app, monkeypatch):
    store = app.extensions["harujido_store"]
    monkeypatch.setattr(storage, "MAX_PENDING_SESSIONS", 2)
    client = app.test_client()
    auth = session(client)
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    assert token not in repr(store._pending)
    for _ in range(3):
        session(app.test_client())
    assert len(store._pending) == 2
    assert client.put("/api/profile", headers=auth, json=PROFILE).status_code == 401
    refreshed = session(client)
    assert refreshed != auth
    assert client.put("/api/profile", headers=refreshed, json=PROFILE).status_code == 200
    assert counts(app) == (1, 2, 2)


def test_expired_pending_cookie_requires_a_fresh_bootstrap(app, monkeypatch):
    client = app.test_client()
    first = client.get("/api/session")
    expires = int(first.headers["X-Harujido-Session-Expires"])
    monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: expires))
    auth = {"X-CSRF-Token": first.json["csrf"]}
    assert client.put("/api/profile", headers=auth, json=PROFILE).status_code == 401
    assert session(client) != auth
    assert counts(app) == (0, 0, 0)


@pytest.mark.parametrize("reason", ["delete", "expiry"])
def test_first_save_rechecks_reservation_after_waiting_for_sqlite(app, monkeypatch, reason):
    client = app.test_client()
    auth = session(client)
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    store = app.extensions["harujido_store"]
    expires = store.session_expires(token)
    connect, waiting = store.connect, Event()

    @contextmanager
    def watch_writer():
        with connect() as db:
            db.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
            yield db

    monkeypatch.setattr(store, "connect", watch_writer)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with connect() as writer:
            writer.execute("BEGIN IMMEDIATE")
            saving = pool.submit(client.put, "/api/profile", headers=auth, json=PROFILE)
            assert waiting.wait(3)
            if reason == "delete":
                store.delete(token)
            else:
                monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: expires))
        assert saving.result(timeout=5).status_code == 401
    assert counts(app) == (0, 0, 0)


def test_worker_restart_replaces_only_unwritten_cookie_and_keeps_its_new_expiry(app, monkeypatch):
    client = app.test_client()
    auth = session(client)
    cookie = app.config["COOKIE_NAME"]
    restarted = create_app(app.config).test_client()
    restarted.set_cookie(cookie, client.get_cookie(cookie).value)
    assert restarted.put("/api/profile", headers=auth, json=PROFILE).status_code == 401
    first = restarted.get("/api/session")
    assert first.json["csrf"] != auth["X-CSRF-Token"]
    assert counts(app) == (0, 0, 0)
    expires = int(first.headers["X-Harujido-Session-Expires"])
    monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: expires - 60))
    auth = {"X-CSRF-Token": first.json["csrf"]}
    assert restarted.put("/api/profile", headers=auth, json=PROFILE).status_code == 200
    current = restarted.get("/api/session")
    assert current.json["profile"]["birth_date"] == PROFILE["birth_date"]
    assert int(current.headers["X-Harujido-Session-Expires"]) == expires


@pytest.mark.parametrize("event,view,status", [
    ("form_started", "entry", 202),
    ("product_sample_viewed", "new_year_2027_v1", 503),
])
def test_first_metric_write_failure_preserves_retry_and_event_contract(app, event, view, status, caplog, monkeypatch):
    client = app.test_client()
    auth = {**session(client), "Origin": "http://localhost"}
    store = app.extensions["harujido_store"]
    data = {"event": event, "view": view}

    def fail_during_persist(db, today):
        raise sqlite3.OperationalError("SYNTHETIC_DB_DIAGNOSTIC")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_purge_expired", fail_during_persist)
        first = client.post("/api/events", headers=auth, json=data)
    assert first.status_code == status
    if status == 503:
        assert first.json["error"] == "interest_unavailable"
    assert "SYNTHETIC_DB_DIAGNOSTIC" not in caplog.text + first.get_data(as_text=True)
    assert counts(app) == (0, 0, 0)
    assert client.post("/api/events", headers=auth, json=data).status_code == 202
    assert counts(app) == (1, 2, 2)
