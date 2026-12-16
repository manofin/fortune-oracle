"""Session-local RAM caching through the HTTP boundary and under invalidation."""
from collections import Counter
from datetime import timedelta
import gzip
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from test_harujido_web import PROFILE, app, session
from harujido_web import service
from harujido_web.reading_cache import SessionReadingCache, profile_fingerprint


READINGS = {
    "/api/readings/today": "today",
    "/api/readings/tomorrow": "tomorrow",
    "/api/kline": "kline",
    "/api/chart": "chart",
    "/api/readings/integrated": "integrated",
}
SUCCESS = {"ok": True, "computed": True}
EMPTY = {"sessions": 0, "entries": 0, "bytes": 0}


def register(app, profile=PROFILE):
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200
    return client, headers


@pytest.fixture
def mocked_readings(app, monkeypatch):
    monkeypatch.setitem(app.config, "INTEGRATED_ENABLED", True)
    calls = Counter()

    def result(name, profile):
        calls[name] += 1
        return {**SUCCESS, "calculation": calls[name], "birth_date": profile["birth_date"]}

    monkeypatch.setattr(service, "daily", lambda profile, day, now: result(day, profile))
    monkeypatch.setattr(service, "kline", lambda profile, now: result("kline", profile))
    monkeypatch.setattr(service, "chart", lambda profile, now: result("chart", profile))
    monkeypatch.setattr(service, "integrated", lambda profile: result("integrated", profile))
    return calls


def test_http_cache_hits_are_private_and_read_only(app, mocked_readings):
    client, _ = register(app)
    db_path = Path(app.config["WEB_STORE"])
    before = db_path.read_bytes()
    for path in READINGS:
        first = client.get(path, base_url="https://localhost")
        second = client.get(path, base_url="https://localhost")
        assert first.status_code == second.status_code == 200
        assert first.json == second.json
        for response in (first, second):
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["Content-Security-Policy"]
            assert response.headers["Strict-Transport-Security"]
        if path != "/api/kline":
            compressed = client.get(path, headers={"Accept-Encoding": "gzip"})
            assert compressed.headers["Content-Encoding"] == "gzip"
            assert gzip.decompress(compressed.data) == first.data
    assert mocked_readings == Counter(dict.fromkeys(READINGS.values(), 1))
    assert db_path.read_bytes() == before


def test_sessions_with_identical_profiles_do_not_share_results(app, mocked_readings):
    first, _ = register(app)
    second, _ = register(app)
    for client, expected in ((first, 1), (second, 2), (first, 1), (second, 2)):
        assert client.get("/api/readings/today").json["calculation"] == expected
    assert app.extensions["harujido_reading_cache"].stats()["sessions"] == 2


def test_profile_validation_preserves_cache_and_write_and_delete_clear_it(app, mocked_readings):
    client, headers = register(app)
    cache = app.extensions["harujido_reading_cache"]
    original = client.get("/api/chart").json
    assert client.put("/api/profile", headers=headers, json={}).status_code == 400
    assert client.get("/api/chart").json == original
    updated_profile = {**PROFILE, "birth_date": "1990-05-18"}
    assert client.put("/api/profile", headers=headers, json=updated_profile).status_code == 200
    assert cache.stats() == EMPTY
    updated = client.get("/api/chart").json
    assert updated["calculation"] == 2 and updated["birth_date"] == updated_profile["birth_date"]
    assert client.delete("/api/profile", headers=headers).status_code == 200
    assert cache.stats() == EMPTY
    assert client.get("/api/chart").status_code == 401


def test_profile_that_expires_during_save_clears_cache(app, mocked_readings, monkeypatch):
    client, headers = register(app)
    cache = app.extensions["harujido_reading_cache"]
    assert client.get("/api/chart").status_code == 200
    monkeypatch.setattr(app.extensions["harujido_store"], "save", lambda *args: False)
    response = client.put("/api/profile", headers=headers, json=PROFILE)
    assert response.status_code == 401 and response.json["error"] == "session_expired"
    assert cache.stats() == EMPTY


@pytest.mark.parametrize("cleanup", ["boundary", "purge"])
def test_expired_session_removes_cached_result(app, mocked_readings, cleanup):
    client, _ = register(app)
    live, _ = register(app)
    assert client.get("/api/chart").status_code == live.get("/api/chart").status_code == 200
    cache = app.extensions["harujido_reading_cache"]
    store = app.extensions["harujido_store"]
    session_id = store.key(client.get_cookie(app.config["COOKIE_NAME"]).value)
    live_id = store.key(live.get_cookie(app.config["COOKIE_NAME"]).value)
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = 0 WHERE id = ?", (session_id,))
    # Exercise multiple IN chunks with an expired row and a live row.
    assert store.existing_session_ids([session_id, *("missing" + str(i) for i in range(401)), live_id]) == {live_id}
    assert not store.existing_session_ids([])
    if cleanup == "boundary":
        assert client.get("/api/chart").status_code == 401
    else:
        assert cache.purge_expired(live_check=store.existing_session_ids) == 1
        assert store.purge_expired() == 1
    assert cache.stats()["sessions"] == cache.stats()["entries"] == 1
    assert live.get("/api/chart").json["calculation"] == 2


@pytest.mark.parametrize("method", ["DELETE", "PUT"])
def test_inflight_reading_cannot_repopulate_invalidated_cache(app, monkeypatch, method):
    client, headers = register(app)
    name = app.config["COOKIE_NAME"]
    reader = app.test_client()
    reader.set_cookie(name, client.get_cookie(name).value)
    cache = app.extensions["harujido_reading_cache"]
    started, resume = threading.Event(), threading.Event()
    birth_date = "1990-05-18"

    def slow_chart(profile, now):
        started.set()
        assert resume.wait(10)
        return {**SUCCESS, "birth_date": profile["birth_date"]}

    monkeypatch.setattr(service, "chart", slow_chart)
    responses = []
    worker = threading.Thread(target=lambda: responses.append(reader.get("/api/chart")))
    worker.start()
    try:
        assert started.wait(10)
        mutation = client.open("/api/profile", method=method, headers=headers, json={**PROFILE, "birth_date": birth_date})
        assert mutation.status_code == 200
        assert cache.stats() == EMPTY
    finally:
        resume.set()
        worker.join(10)
    assert not worker.is_alive()
    assert responses[0].json["birth_date"] == PROFILE["birth_date"]
    assert cache.stats() == EMPTY
    latest = reader.get("/api/chart")
    if method == "PUT":
        assert latest.json["birth_date"] == birth_date
        assert cache.stats()["entries"] == 1
    else:
        assert latest.status_code == 401


def test_profile_updated_before_token_registration_cannot_cache_old_profile(app, mocked_readings, monkeypatch):
    client, headers = register(app)
    cache = app.extensions["harujido_reading_cache"]
    begin = cache.begin_compute
    updated = {**PROFILE, "birth_date": "1990-05-18"}

    def update_then_begin(session_id):
        assert client.put("/api/profile", headers=headers, json=updated).status_code == 200
        return begin(session_id)

    reader = app.test_client()
    name = app.config["COOKIE_NAME"]
    reader.set_cookie(name, client.get_cookie(name).value)
    monkeypatch.setattr(cache, "begin_compute", update_then_begin)
    assert reader.get("/api/chart").json["birth_date"] == PROFILE["birth_date"]
    assert cache.stats() == EMPTY


def test_local_date_rollover_keeps_only_latest_scope_and_preserves_natal(app, mocked_readings, monkeypatch):
    client, _ = register(app)
    for path in READINGS:
        assert client.get(path).json["calculation"] == 1
    monkeypatch.setitem(app.config, "NOW", app.config["NOW"] + timedelta(days=1))
    for path, name in READINGS.items():
        assert client.get(path).json["calculation"] == (1 if name == "integrated" else 2)
    assert app.extensions["harujido_reading_cache"].stats()["entries"] == len(READINGS)


@pytest.mark.parametrize("engine,path,result,status", [
    ("integrated", "/api/readings/integrated", {"ok": True, "computed": False}, 503),
    ("integrated", "/api/readings/integrated", {**SUCCESS, "ok": False}, 200),
    ("integrated", "/api/readings/integrated", {**SUCCESS, "methods": [
        {"used_in_reading": False, "reason": "이 체계는 지금 계산하지 못했어요. 다시 시도해 주세요."}
    ]}, 200),
    ("daily", "/api/readings/today", {**SUCCESS, "ok": False}, 200),
    ("daily", "/api/readings/tomorrow", {**SUCCESS, "computed": False}, 200),
    ("kline", "/api/kline", {"ok": False}, 200),
    ("chart", "/api/chart", {**SUCCESS, "computed": False}, 200),
    ("chart", "/api/chart", {**SUCCESS, "ziwei": {"status": "unavailable"}}, 200),
])
def test_failed_and_partial_calculations_are_retried(app, mocked_readings, monkeypatch, engine, path, result, status):
    client, _ = register(app)
    success = getattr(service, engine)
    calls = []

    def fail_then_succeed(*args):
        calls.append(True)
        return result if len(calls) == 1 else success(*args)

    monkeypatch.setattr(service, engine, fail_then_succeed)
    assert client.get(path).status_code == status
    assert app.extensions["harujido_reading_cache"].stats() == EMPTY
    assert client.get(path).json["calculation"] == 1
    assert client.get(path).json["calculation"] == 1
    assert len(calls) == 2


def test_hit_bypasses_all_calculation_slots(app, mocked_readings, monkeypatch):
    client, _ = register(app)
    assert client.get("/api/chart").status_code == 200
    slots = app.extensions["harujido_calculations"]
    monkeypatch.setitem(app.config, "CALCULATION_WAIT_SECONDS", 0)
    for _ in range(4):
        assert slots.acquire(blocking=False)
    try:
        assert client.get("/api/chart").status_code == 200
        assert client.get("/api/readings/bad-period").status_code == 400
        busy = client.get("/api/readings/today")
        assert busy.status_code == 503 and busy.json["error"] == "busy"
    finally:
        for _ in range(4):
            slots.release()
    assert client.get("/api/readings/today").json["calculation"] == 1


@pytest.mark.parametrize("engine,path", [("compatibility", "/api/compat"), ("dated_reading", "/api/readings/date")])
def test_post_requests_still_calculate_every_time(app, monkeypatch, engine, path):
    client, headers = register(app)
    calls = []

    def calculate(*args):
        calls.append(True)
        return SUCCESS

    monkeypatch.setattr(service, engine, calculate)
    for _ in range(2):
        assert client.post(path, headers=headers, json={}).json == SUCCESS
    assert len(calls) == 2
    assert app.extensions["harujido_reading_cache"].stats() == EMPTY


def save(cache, sid, *, fp="profile", endpoint="chart", scope="today", payload=b"{}", ttl=None):
    token = cache.begin_compute(sid)
    try:
        return cache.put(sid, fp, endpoint, scope, payload, token=token, ttl=ttl)
    finally:
        cache.end_compute(sid, token)


@pytest.mark.parametrize("limits", [{"max_sessions": 2}, {"max_bytes": 4}])
def test_lru_evicts_the_least_recently_used_session(limits):
    cache = SessionReadingCache(**limits)
    assert save(cache, "a") and save(cache, "b")
    assert cache.get("a", "profile", "chart", "today") == b"{}"
    assert save(cache, "c")
    assert cache.get("b", "profile", "chart", "today") is None
    assert cache.get("a", "profile", "chart", "today") == cache.get("c", "profile", "chart", "today") == b"{}"
    assert cache.stats() == {"sessions": 2, "entries": 2, "bytes": 4}


def test_scope_profile_ttl_and_payload_limits():
    now = SimpleNamespace(value=10)
    cache = SessionReadingCache(clock=lambda: now.value, default_ttl=5, max_entry_bytes=4)
    assert profile_fingerprint({"이름": "가상", "tz": "UTC"}) == profile_fingerprint({"tz": "UTC", "이름": "가상"})
    assert save(cache, "a", endpoint="integrated", scope="natal", ttl=10)
    assert save(cache, "a")
    assert save(cache, "a", scope="tomorrow", payload=b"null")
    assert cache.get("a", "profile", "chart", "today") is None
    assert not save(cache, "a", payload="{}")
    assert not save(cache, "a", payload=b"false")
    assert not save(cache, "a", ttl=0)
    assert cache.stats() == {"sessions": 1, "entries": 2, "bytes": 6}
    now.value = 15
    assert cache.purge_expired() == 1
    assert cache.get("a", "profile", "integrated", "natal") == b"{}"
    assert cache.get("a", "different-profile", "integrated", "natal") is None
    assert cache.stats() == EMPTY


def test_purge_checks_liveness_outside_lock_and_uses_a_snapshot():
    cache = SessionReadingCache()
    assert save(cache, "expired")
    token = cache.begin_compute("expired")

    def live_check(snapshot):
        assert snapshot == {"expired"}
        assert save(cache, "new")
        return set()

    assert cache.purge_expired(live_check=live_check) == 1
    assert cache.get("new", "profile", "chart", "today") == b"{}"
    assert not cache.put("expired", "profile", "chart", "today", b"{}", token=token)
    cache.clear()
    assert cache.stats() == EMPTY
