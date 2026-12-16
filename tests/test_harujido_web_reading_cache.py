"""Session-local RAM caching through the HTTP boundary and under invalidation."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import gzip
from pathlib import Path
import re
import threading
import time
from types import SimpleNamespace

import pytest

from test_harujido_web import PROFILE, app, session
import harujido_web.app as app_module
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
DAILY = {**SUCCESS, "date": "2026-10-28", "text": "오늘의 풀이", "reading": {"keywords": ["회복"], "score": 50}}
CHART = {**SUCCESS, "pillars": {"day": "壬午"}, "elements": {"水": 1}, "warnings": []}
NATAL_PROFILE = {
    "pillars": {"day": {"stem_ten_god": "비견", "branch_ten_god": "정재", "stage": {"name": "태", "hanja": "胎"}}},
    "day_master": {"name": "임수", "stem": "壬", "image": "물"},
    "day_pillar_nayin": {"name": "양류목", "hanja": "楊柳木", "image": "버들"},
    "group_counts": {"비겁": 0, "식상": 1, "재성": 1, "관성": 1, "인성": 0},
}
KLINE = {**SUCCESS, "text": "이번 달 흐름",
         "candles": [{"date": "2026-10-28", "open": 50, "close": 52, "high": 54, "low": 49}]}
INTEGRATED = {
    **SUCCESS, "schema_version": 1, "scope": "natal", "kind": "integrated", "title": "통합 성향",
    "text": "통합 풀이", "summary": ["요약"], "limitations": ["한계"], "evidence": [], "themes": [],
    "methods": [{"method": method, "label": method, "used_in_reading": True, "reason": "", "status": "ready"}
                for method in ("bazi", "ziwei", "western", "vedic", "qimen")],
}
STATE = "X-Harujido-State"
DAY = "X-Harujido-Reading-Day"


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
        shape = {"chart": {**CHART, "natal_profile": NATAL_PROFILE}, "kline": KLINE,
                 "integrated": INTEGRATED}.get(name, DAILY)
        return {**shape, "calculation": calls[name], "birth_date": profile["birth_date"]}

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


def test_state_header_distinguishes_sessions_and_updates_with_profile(app, mocked_readings):
    first = app.test_client()
    started = first.get("/api/session")
    empty_tag = started.headers[STATE]
    assert re.fullmatch(r"[0-9a-f]{32}", empty_tag)
    assert DAY not in started.headers
    expires = int(started.headers["X-Harujido-Session-Expires"])
    token = first.get_cookie(app.config["COOKIE_NAME"]).value
    assert expires == app.extensions["harujido_store"].session_expires(token)
    headers = {"X-CSRF-Token": started.json["csrf"]}
    saved = first.put("/api/profile", headers=headers, json=PROFILE)
    first_tag = saved.headers[STATE]
    day = service.local_today(PROFILE, now=app.config["NOW"]).isoformat()
    assert saved.headers[DAY] == day
    second, _ = register(app)
    assert len({empty_tag, first_tag, second.get("/api/chart").headers[STATE]}) == 3
    bootstrap = first.get("/api/session")
    assert bootstrap.headers[STATE] == first_tag and bootstrap.headers[DAY] == day
    assert int(bootstrap.headers["X-Harujido-Session-Expires"]) == expires
    for path in READINGS:
        for _ in range(2):
            response = first.get(path)
            assert response.headers[STATE] == first_tag and response.headers[DAY] == day
    for method, status in (("GET", 200), ("POST", 201), ("DELETE", 200)):
        invite = first.open("/api/compat/invite", method=method, headers=headers)
        assert invite.status_code == status and invite.headers[STATE] == first_tag
        assert invite.headers[DAY] == day
    updated = first.put("/api/profile", headers=headers, json={**PROFILE, "birth_date": "1990-05-18"})
    assert updated.headers[STATE] != first_tag
    assert first.get("/api/chart").headers[STATE] == updated.headers[STATE]


def test_state_headers_are_limited_to_profile_preserving_routes(app, monkeypatch):
    client, headers = register(app)
    monkeypatch.setattr(service, "compatibility", lambda *args: {"ok": True})
    compatibility = client.post("/api/compat", json={}, headers=headers)
    assert compatibility.status_code == 200
    for response in (client.options("/api/profile"), client.options("/api/chart"),
                     client.options("/api/compat/invite"), compatibility,
                     client.delete("/api/profile", headers=headers)):
        assert response.status_code == 200
        assert STATE not in response.headers and DAY not in response.headers


def test_bootstrap_state_tag_uses_legacy_stored_profile(app, mocked_readings):
    client, _ = register(app)
    store = app.extensions["harujido_store"]
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    assert store.save(token, PROFILE)
    bootstrap = client.get("/api/session")
    assert bootstrap.json["profile"]["birth_calendar"] == "solar"
    assert bootstrap.headers[STATE] == client.get("/api/chart").headers[STATE]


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


@pytest.mark.parametrize("method", ["DELETE", "PUT", "EXPIRE", "CLEAR_PROFILE"])
def test_inflight_reading_cannot_repopulate_invalidated_cache(app, monkeypatch, mocked_readings, method):
    client, headers = register(app)
    name = app.config["COOKIE_NAME"]
    reader = app.test_client()
    token = client.get_cookie(name).value
    reader.set_cookie(name, token)
    cache = app.extensions["harujido_reading_cache"]
    store = app.extensions["harujido_store"]
    assert client.get("/api/readings/today").status_code == 200
    started, resume = threading.Event(), threading.Event()
    birth_date = "1990-05-18"

    def slow_chart(profile, now):
        started.set()
        assert resume.wait(10)
        return {**CHART, "birth_date": profile["birth_date"]}

    monkeypatch.setattr(service, "chart", slow_chart)
    responses = []
    worker = threading.Thread(target=lambda: responses.append(reader.get("/api/chart")))
    worker.start()
    try:
        assert started.wait(10)
        if method in {"EXPIRE", "CLEAR_PROFILE"}:
            change = "expires = 0" if method == "EXPIRE" else "profile = NULL"
            with store.connect() as db:
                db.execute(f"UPDATE web_sessions SET {change} WHERE id = ?", (store.key(token),))
            assert cache.stats()["entries"] == 1
        else:
            mutation = client.open("/api/profile", method=method, headers=headers,
                                   json={**PROFILE, "birth_date": birth_date})
            assert mutation.status_code == 200
            assert cache.stats() == EMPTY
    finally:
        resume.set()
        worker.join(10)
    assert not worker.is_alive()
    status, code = {"DELETE": (401, "session_required"), "EXPIRE": (401, "session_required"),
                    "PUT": (409, "profile_changed"), "CLEAR_PROFILE": (409, "profile_required")}[method]
    assert responses[0].status_code == status and responses[0].json["error"] == code
    assert "birth_date" not in responses[0].json and STATE not in responses[0].headers
    assert cache.stats() == EMPTY
    latest = reader.get("/api/chart")
    if method == "PUT":
        assert latest.json["birth_date"] == birth_date
        assert cache.stats()["entries"] == 1
    else:
        assert latest.status_code == status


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
    response = reader.get("/api/chart")
    assert response.status_code == 409 and response.json["error"] == "profile_changed"
    assert cache.stats() == EMPTY


def test_local_date_rollover_keeps_only_latest_scope_and_preserves_natal(app, mocked_readings, monkeypatch):
    client, _ = register(app)
    for path in READINGS:
        assert client.get(path).json["calculation"] == 1
    monkeypatch.setitem(app.config, "NOW", app.config["NOW"] + timedelta(days=1))
    day = service.local_today(PROFILE, now=app.config["NOW"]).isoformat()
    for path, name in READINGS.items():
        response = client.get(path)
        assert response.json["calculation"] == (1 if name == "integrated" else 2)
        assert response.headers[DAY] == day
    assert app.extensions["harujido_reading_cache"].stats()["entries"] == len(READINGS)


@pytest.mark.parametrize("engine,path,result,status", [
    ("integrated", "/api/readings/integrated", {"ok": True, "computed": False}, 503),
    ("integrated", "/api/readings/integrated", {**INTEGRATED, "ok": False}, 200),
    ("integrated", "/api/readings/integrated", {**INTEGRATED, "methods": [
        {**INTEGRATED["methods"][0], "used_in_reading": False, "status": "unavailable",
         "reason": "이 체계는 지금 계산하지 못했어요. 다시 시도해 주세요."},
        *INTEGRATED["methods"][1:],
    ]}, 200),
    ("integrated", "/api/readings/integrated", {k: v for k, v in INTEGRATED.items() if k != "ok"}, 200),
    ("integrated", "/api/readings/integrated", {**INTEGRATED, "methods": [{}]}, 200),
    ("integrated", "/api/readings/integrated", {**INTEGRATED, "themes": [{"id": "theme"}]}, 200),
    ("integrated", "/api/readings/integrated", {**SUCCESS, "text": "통합 성향"}, 200),
    ("daily", "/api/readings/today", {**DAILY, "ok": False}, 200),
    ("daily", "/api/readings/tomorrow", {**DAILY, "computed": False}, 200),
    ("daily", "/api/readings/today", {**DAILY, "reading": {"keywords": ["회복"], "score": float("nan")}}, 503),
    ("daily", "/api/readings/today", {**DAILY, "reading": {"keywords": ["회복"]}}, 200),
    ("daily", "/api/readings/today", {**DAILY, "reading": {"keywords": [5], "score": 50}}, 200),
    ("daily", "/api/readings/today", {**DAILY, "date": "2026-02-30"}, 200),
    ("daily", "/api/readings/today", {**DAILY, "sections": {"schema_version": 1}}, 200),
    ("kline", "/api/kline", {"ok": False}, 200),
    ("kline", "/api/kline", {**KLINE, "computed": False}, 200),
    ("kline", "/api/kline", {**KLINE, "candles": []}, 200),
    ("kline", "/api/kline", {**KLINE, "candles": [{**KLINE["candles"][0], "close": True}]}, 200),
    ("kline", "/api/kline", {**KLINE, "candles": [{**KLINE["candles"][0], "high": float("inf")}]}, 503),
    ("chart", "/api/chart", {**CHART, "computed": False}, 200),
    ("chart", "/api/chart", {**CHART, "ziwei": {"status": "unavailable"}}, 200),
    ("chart", "/api/chart", {**CHART, "dayun": {"status": "unavailable"}}, 200),
    ("chart", "/api/chart", {**CHART, "seun": {"status": "unavailable"}}, 200),
    ("chart", "/api/chart", {**SUCCESS, "elements": {}, "warnings": []}, 200),
    ("chart", "/api/chart", {**SUCCESS, "pillars": CHART["pillars"], "warnings": []}, 200),
    ("chart", "/api/chart", {**SUCCESS, "pillars": CHART["pillars"], "elements": {}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_summary": {"headline": "요약", "lines": None, "disclaimer": "한계"}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_profile": {"pillars": {}}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_profile": {**NATAL_PROFILE, "pillars": {"day": {}}}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_profile": {**NATAL_PROFILE, "day_master": {"name": "임수"}}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_profile": {**NATAL_PROFILE, "group_counts": {"비겁": 1}}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_markers": {"rules": None}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_markers": {
        "coverage": {"available_positions": ["day"]},
        "rules": [{"id": "wonjin_all_pairs", "status": "detected", "evidence": [{}]}]}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_marker_reading": {"groups": None}}, 200),
    ("chart", "/api/chart", {**CHART, "natal_marker_reading": {
        "summary": {"headline": "요약", "text": "설명"}, "groups": [{"title": "신살", "items": None}]}}, 200),
    ("chart", "/api/chart", {**CHART, "solar_time_correction": {"applied": "false"}}, 200),
    ("chart", "/api/chart", {**CHART, "dayun": {"status": "ready", "cycles": None}}, 200),
    ("chart", "/api/chart", {**CHART, "dayun": {
        "schema_version": 1, "rule_version": "dayun-display-v1", "status": "ready",
        "current_year": 2026, "current_index": 0, "cycles": [], "summary": []}}, 200),
    ("chart", "/api/chart", {**CHART, "elements": {"水": False}}, 200),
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
    assert cache.get("a", "profile", "integrated", "natal") == b"{}"
    now.value = 20
    assert cache.purge_expired() == 1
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


def test_cache_deadline_is_capped_by_session_expiry(app, mocked_readings):
    client, _ = register(app)
    store = app.extensions["harujido_store"]
    cache = app.extensions["harujido_reading_cache"]
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    key = store.key(token)
    expires = int(time.time()) + 120
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = ? WHERE id = ?", (expires, key))
    assert client.get("/api/chart").status_code == 200
    fp = profile_fingerprint(store.find(token)["profile"])
    day = service.local_today(PROFILE, now=app.config["NOW"]).isoformat()
    assert cache._sessions[key].entries["chart", day].expires_at == expires
    # Exercise the boundary without putting the SQLite session into the future.
    cache._clock = lambda: expires
    assert cache.get(key, fp, "chart", day) is None


@pytest.mark.parametrize("method,path,hook,payload", [
    ("POST", "/api/events", "record_sample_event", {"event": "product_sample_viewed", "view": "precise_topic_v1"}),
    ("POST", "/api/events", "record_event", {"event": "premium_interest", "view": "career"}),
    ("POST", "/api/compat/invite", "create_invite", {}),
    ("GET", "/api/compat/invite", "has_invite", None),
])
def test_mid_request_session_expiry_clears_cache(app, mocked_readings, monkeypatch, method, path, hook, payload):
    client, headers = register(app)
    store = app.extensions["harujido_store"]
    cache = app.extensions["harujido_reading_cache"]
    assert client.get("/api/chart").status_code == 200
    original = getattr(store, hook)

    def expire_before_operation(token, *args):
        with store.connect() as db:
            db.execute("UPDATE web_sessions SET expires = 0 WHERE id = ?", (store.key(token),))
        return original(token, *args)

    monkeypatch.setattr(store, hook, expire_before_operation)
    response = client.open(path, method=method, headers={**headers, "Origin": "http://localhost"}, json=payload)
    assert response.status_code == 401 and response.json["error"] == "session_expired"
    assert cache.stats() == EMPTY


def test_late_previous_day_calculation_preserves_new_scope_and_uses_original_now(app, mocked_readings, monkeypatch):
    client, _ = register(app)
    old = datetime(2026, 10, 28, 14, 59, tzinfo=timezone.utc)
    new = old + timedelta(minutes=2)
    clock = SimpleNamespace(now=old)
    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return clock.now

    monkeypatch.setattr(app_module, "datetime", Clock)
    monkeypatch.setitem(app.config, "NOW", None)

    name = app.config["COOKIE_NAME"]
    reader = app.test_client()
    reader.set_cookie(name, client.get_cookie(name).value)
    started, resume = threading.Event(), threading.Event()
    calls, responses = [], []

    def chart(profile, now):
        calls.append(now)
        if now == old:
            started.set()
            assert resume.wait(10)
        return {**CHART, "as_of": service.local_today(profile, now=now).isoformat()}

    monkeypatch.setattr(service, "chart", chart)
    worker = threading.Thread(target=lambda: responses.append(reader.get("/api/chart")))
    worker.start()
    try:
        assert started.wait(10)
        clock.now = new
        assert client.get("/api/chart").json["as_of"] == "2026-10-29"
    finally:
        resume.set()
        worker.join(10)
    assert not worker.is_alive()
    assert responses[0].json["as_of"] == "2026-10-28"
    assert client.get("/api/chart").json["as_of"] == "2026-10-29"
    assert calls == [old, new]
    assert app.extensions["harujido_reading_cache"].stats()["entries"] == 1


def test_old_profile_finishing_preserves_new_profile_cache_and_inflight(app, mocked_readings, monkeypatch):
    client, headers = register(app)
    cookie = app.config["COOKIE_NAME"]
    token = client.get_cookie(cookie).value
    updated = {**PROFILE, "birth_date": "1990-05-18"}
    old_started, old_resume = threading.Event(), threading.Event()
    new_started, new_resume = threading.Event(), threading.Event()
    chart, daily = service.chart, service.daily

    def slow_old_chart(profile, now):
        if profile["birth_date"] == PROFILE["birth_date"]:
            old_started.set()
            assert old_resume.wait(10)
        return chart(profile, now)

    def slow_new_daily(profile, day, now):
        if not new_resume.is_set():
            assert profile["birth_date"] == updated["birth_date"]
            new_started.set()
            assert new_resume.wait(10)
        return daily(profile, day, now)

    monkeypatch.setattr(service, "chart", slow_old_chart)
    monkeypatch.setattr(service, "daily", slow_new_daily)
    results = {}

    def request(key, path):
        reader = app.test_client()
        reader.set_cookie(cookie, token)
        results[key] = reader.get(path)

    old = threading.Thread(target=request, args=("old", "/api/chart"))
    new = threading.Thread(target=request, args=("new", "/api/readings/today"))
    old.start()
    try:
        assert old_started.wait(10)
        assert client.put("/api/profile", headers=headers, json=updated).status_code == 200
        fresh_chart = client.get("/api/chart").json
        assert fresh_chart["birth_date"] == updated["birth_date"]
        new.start()
        assert new_started.wait(10)
        old_resume.set()
        old.join(10)
        assert not old.is_alive()
        assert results["old"].status_code == 409 and results["old"].json["error"] == "profile_changed"
        assert client.get("/api/chart").json == fresh_chart
    finally:
        old_resume.set()
        new_resume.set()
        old.join(10)
        if new.ident is not None:
            new.join(10)
    assert not new.is_alive()
    assert results["new"].status_code == 200
    assert client.get("/api/readings/today").json == results["new"].json
    assert mocked_readings == {"chart": 2, "today": 1}


def test_old_profile_entering_cache_lookup_preserves_new_profile_hit(app, mocked_readings, monkeypatch):
    client, headers = register(app)
    cache = app.extensions["harujido_reading_cache"]
    cookie = app.config["COOKIE_NAME"]
    token = client.get_cookie(cookie).value
    stored = app.extensions["harujido_store"].find(token)["profile"]
    old_fp = profile_fingerprint(stored)
    get, chart = cache.get, service.chart
    started, resume = threading.Event(), threading.Event()
    calls = Counter()

    def delayed_lookup(session_id, fp, endpoint, scope):
        if fp == old_fp:
            started.set()
            assert resume.wait(10)
        return get(session_id, fp, endpoint, scope)

    def counted_chart(profile, now):
        calls[profile["birth_date"]] += 1
        return chart(profile, now)

    monkeypatch.setattr(cache, "get", delayed_lookup)
    monkeypatch.setattr(service, "chart", counted_chart)
    reader = app.test_client()
    reader.set_cookie(cookie, token)
    result = []
    thread = threading.Thread(target=lambda: result.append(reader.get("/api/chart")))
    thread.start()
    updated = {**PROFILE, "birth_date": "1990-05-18"}
    try:
        assert started.wait(10)
        assert client.put("/api/profile", headers=headers, json=updated).status_code == 200
        fresh = client.get("/api/chart")
        assert fresh.status_code == 200
    finally:
        resume.set()
        thread.join(10)
    assert not thread.is_alive()
    assert result[0].status_code == 409 and result[0].json["error"] == "profile_changed"
    assert client.get("/api/chart").json == fresh.json
    assert calls[updated["birth_date"]] == 1


@pytest.mark.parametrize("section,field,invalid", [
    ("dayun", "pillar", None),
    ("dayun", "pillar", "?"),
    ("seun", "pillar", "?"),
    ("ziwei", "ganzhi", "?"),
    ("ziwei", "daxian_ganzhi", None),
])
def test_invalid_chart_pillars_are_not_cached(app, monkeypatch, section, field, invalid):
    client, _ = register(app)
    calculate = service.chart
    calls = []

    def chart_with_bad_first_pillar(profile, now):
        calls.append(True)
        chart = calculate(profile, now)
        if len(calls) == 1:
            current = {"dayun": lambda: chart["dayun"]["cycles"][0],
                       "seun": lambda: chart["seun"]["seun"],
                       "ziwei": lambda: chart["ziwei"]["palaces"][0]}[section]()
            current[field] = invalid
        return chart

    monkeypatch.setattr(service, "chart", chart_with_bad_first_pillar)
    assert client.get("/api/chart").status_code == 200
    assert app.extensions["harujido_reading_cache"].stats() == EMPTY
    recovered = client.get("/api/chart")
    assert recovered.status_code == 200
    assert client.get("/api/chart").data == recovered.data
    assert len(calls) == 2


@pytest.mark.parametrize("birth_date,birth_time,gender,empty_ming", [
    ("1990-05-17", "12:30", "male", False),
    ("1990-05-17", "12:30", "unknown", None),
    ("1990-05-17", "", "female", None),
    ("1990-05-17", "", "unknown", None),
    ("1990-05-07", "09:30", "male", True),
])
def test_real_charts_are_cacheable_with_optional_birth_inputs(app, monkeypatch, birth_date, birth_time, gender, empty_ming):
    client, _ = register(app, {**PROFILE, "birth_date": birth_date, "birth_time": birth_time, "gender": gender})
    chart = client.get("/api/chart")
    assert chart.status_code == 200
    report = chart.json
    if empty_ming is None:
        assert report["ziwei"]["status"] == "insufficient_input"
    else:
        assert report["ziwei"]["status"] == "ready"
        assert report["ziwei"]["palaces"][0]["is_empty"] is empty_ming
    assert app.extensions["harujido_reading_cache"].stats()["entries"] == 1

    def unexpected_calculation(*args):
        pytest.fail("The chart should be served from cache")

    monkeypatch.setattr(service, "chart", unexpected_calculation)
    assert client.get("/api/chart").data == chart.data


@pytest.mark.parametrize("birth_date", ["2025-05-17", "1901-05-17"], ids=["before-first", "after-last"])
def test_chart_outside_dayun_cycles_is_cached(app, monkeypatch, birth_date):
    client, _ = register(app, {**PROFILE, "birth_date": birth_date})
    calls = []
    calculate = service.chart

    def counted_chart(profile, now):
        calls.append(True)
        return calculate(profile, now)

    monkeypatch.setattr(service, "chart", counted_chart)
    response = client.get("/api/chart")
    assert response.status_code == 200
    assert response.json["dayun"]["status"] == "ready"
    assert response.json["dayun"]["current_index"] is None
    assert response.json["dayun"]["cycles"] == []
    assert client.get("/api/chart").data == response.data
    assert len(calls) == 1
    assert app.extensions["harujido_reading_cache"].stats()["entries"] == 1
