"""HTTP contracts with real engines, isolated browser identities, and a temporary DB."""
import gzip
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import create_app


PROFILE = {"birth_date": "1990-05-17", "birth_time": "12:30", "display_name": "가상가",
           "timezone": "Asia/Seoul", "gender": "male"}
PUBLIC_PRIVACY_CONFIG = {
    "OPERATOR_NAME": "Test Operator",
    "OPERATOR_BUSINESS_INFO": "Test Business",
    "PRIVACY_OFFICER": "Test Privacy Officer",
    "PRIVACY_CONTACT": "privacy@example.test",
    "HOSTING_INFO": "Test Hosting",
    "PRIVACY_EFFECTIVE_DATE": "2026-12-03",
}


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                       "WEB_STORE": str(tmp_path / "web.sqlite3"), "COOKIE_SECURE": False,
                       "NOW": datetime(2026, 10, 28, 1, tzinfo=timezone.utc)})


def session(client):
    response = client.get("/api/session")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json["csrf"]}


def test_gender_notes_disclose_all_calculation_uses(app):
    response = app.test_client().get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "자미두수 계산에만" not in html
    assert "성별이 필요한 자미두수 계산은 제외" not in html

    for section_id, closing_tag, note_class in (
        ("form-card", "</section>", "field-note"),
        ("gender-help", "</div>", "field-note"),
    ):
        section = html.split(f'id="{section_id}"', 1)[1].split(closing_tag, 1)[0]
        note = re.search(rf'<p class="{note_class}">(성별[^<]*)</p>', section)
        assert note is not None, section_id
        for use in ("자미두수", "대운", "지수"):
            assert use in note.group(1), (section_id, use)


@pytest.mark.parametrize("path", ["/", "/assets/app.js"])
def test_public_text_negotiates_gzip(app, path):
    client = app.test_client()
    identity = client.get(path, headers={"Accept-Encoding": "gzip;q=0"})
    compressed = client.get(path, headers={"Accept-Encoding": "gzip"})
    assert "Accept-Encoding" in identity.vary and "Accept-Encoding" in compressed.vary
    assert "Content-Encoding" not in identity.headers
    assert compressed.headers["Content-Encoding"] == "gzip"
    assert gzip.decompress(compressed.data) == identity.data


def test_static_gzip_etag_identifies_the_encoded_representation(app):
    client = app.test_client()
    etag = client.get("/assets/app.js", headers={"Accept-Encoding": "gzip"}).headers["ETag"]
    headers = {"If-None-Match": etag, "Accept-Encoding": "gzip"}
    assert client.get("/assets/app.js", headers=headers).status_code == 304
    assert client.get("/assets/app.js", headers={"If-None-Match": etag}).status_code == 200
    assert "Content-Encoding" not in client.get("/api/session", headers=headers).headers


@pytest.mark.parametrize("profile", [
    {**PROFILE, "birth_time": "09:30"},
    {**PROFILE, "birth_date": "1988-11-03", "birth_time": "14:20", "gender": "female"},
    {**PROFILE, "birth_time": ""},
], ids=["timed-male", "timed-female", "unknown-time"])
@pytest.mark.parametrize("start", [
    datetime(2026, 10, 3, 3, tzinfo=timezone.utc),
    datetime(2026, 12, 29, 3, tzinfo=timezone.utc),
])
def test_seven_daily_readings_have_no_consecutive_action_repeats(app, profile, start):
    client = app.test_client()
    assert client.put("/api/profile", headers=session(client), json=profile).status_code == 200

    previous = None
    for offset in range(7):
        now = start + timedelta(days=offset)
        app.config["NOW"] = now
        response = client.get("/api/readings/today")
        assert response.status_code == 200
        result = response.json
        assert result["computed"] and result["date"] == now.date().isoformat()
        action = result["sections"]["action"]["text"]
        assert action != previous
        assert f"실천 제안: {action}" in result["text"].splitlines()
        assert "예측 확률이 아닙니다" in result["text"]
        if not profile["birth_time"]:
            assert "시주와 대운은 제외합니다" in result["text"]
        previous = action


def test_register_first_reading_return_delete_and_other_browser_isolation(app):
    a, b = app.test_client(), app.test_client()
    ha, hb = session(a), session(b)
    assert a.put("/api/profile", headers=ha, json=PROFILE).status_code == 200
    assert b.get("/api/session").json["profile"] is None
    assert b.get("/api/readings/today").status_code == 409
    other = {**PROFILE, "birth_date": "1990-05-15", "display_name": "가상나"}
    assert b.put("/api/profile", headers=hb, json=other).status_code == 200
    assert a.get("/api/session").json["profile"]["display_name"] == "가상가"
    today, tomorrow = a.get("/api/readings/today").json, a.get("/api/readings/tomorrow").json
    assert today["computed"] and tomorrow["computed"]
    assert today["date"] == "2026-10-28" and tomorrow["date"] == "2026-10-29"
    assert "경험적 해석" in today["text"] and "예측 확률이 아닙니다" in tomorrow["text"]
    chart = a.get("/api/chart").json
    assert chart["pillars"]["day"] == "壬午"
    markers = chart["natal_markers"]
    assert markers["coverage"]["complete"] is True
    by_rule = {rule["id"]: rule for rule in markers["rules"]}
    assert {"position": "day", "branch": "午"} in by_rule["dohwa_broad_branches"]["evidence"]
    assert "natal_markers" not in today["reading"]
    assert len(a.get("/api/kline").json["candles"]) == 31
    assert a.delete("/api/profile", headers=ha).status_code == 200
    assert a.get("/api/readings/today").status_code == 401
    assert b.get("/api/session").json["profile"]["display_name"] == "가상나"
    assert b.get("/api/readings/today").json["computed"]
    assert b.delete("/api/profile", headers=hb).status_code == 200
    raw = Path(app.config["WEB_STORE"]).read_bytes()
    assert "가상가".encode() not in raw and "가상나".encode() not in raw
    assert b"1990-05-17" not in raw and b"1990-05-15" not in raw


@pytest.mark.parametrize("change", [
    {"birth_date": "2026-02-31"}, {"birth_date": "2100-01-01"}, {"birth_time": "25:00"},
    {"birth_time": "12:65"}, {"timezone": "invalid/zone"}, {"birth_date": 19900517},
    {"display_name": "x" * 31}, {"gender": "bad"}, {"owner_id": "other"},
    {"display_name": "a\nb"},
    {"birth_time_precision": "rough"}, {"birth_time_precision": None},
    {"birth_time_precision": " exact "}, {"birth_time_precision": "shichen"},
    {"birth_time_precision": "shichen", "birth_time": ""},
    {"birth_date": "2024-11-03", "birth_time": "01:30", "timezone": "America/New_York"},
])
def test_bad_input_does_not_replace_profile(app, change):
    client = app.test_client(); headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    result = client.put("/api/profile", headers=headers, json={**PROFILE, **change})
    assert result.status_code == 400
    assert client.get("/api/session").json["profile"]["birth_date"] == PROFILE["birth_date"]


@pytest.mark.parametrize("day,clock,precision,month,notice", [
    ("2026-12-07", "11:30", None, "己亥", ""),
    ("2026-12-07", "12:30", "exact", "庚子", ""),
    ("2026-12-07", "12:00", None, "庚子", ""),
    ("2026-12-07", "12:00", "shichen", "庚子", "월주"),
    ("2026-12-07", "", None, "", ""),
    ("2026-12-06", "12:00", "shichen", "己亥", ""),
    ("2024-02-04", "18:00", "shichen", "丙寅", "년·월주"),
])
def test_chart_for_saved_shichen_or_direct_time(app, day, clock, precision, month, notice, monkeypatch):
    from datetime import date
    from harujido_web import service

    monkeypatch.setattr(service, "_birth_today", lambda: date(2026, 12, 7))
    client = app.test_client()
    headers = session(client)
    payload = {**PROFILE, "birth_date": day, "birth_time": clock}
    if precision:
        payload["birth_time_precision"] = precision
    assert client.put("/api/profile", headers=headers, json=payload).status_code == 200
    saved = client.get("/api/session").json["profile"]
    assert saved.get("birth_time_precision", "exact") == (precision or "exact")
    response = client.get("/api/chart")
    assert response.status_code == 200 and response.json["pillars"]["month"] == month
    warnings = response.json["warnings"]
    boundary = [w for w in warnings if "선택한 시진 범위" in w]
    assert boundary == ([f"선택한 시진 범위 안에 절입 시각이 걸려 있어 실제 출생 시각에 따라 {notice}가 달라질 수 있어요."] if notice else [])
    if not clock:
        assert any("미확정" in warning for warning in warnings)


def test_unknown_birth_time_can_register_without_fabricated_daily_result(app):
    client = app.test_client(); headers = session(client)
    payload = {**PROFILE, "birth_date": "2024-02-04", "birth_time": ""}
    assert client.put("/api/profile", headers=headers, json=payload).status_code == 200
    chart = client.get("/api/chart").json
    assert chart["computed"] and chart["pillars"]["day"] == "戊戌"
    assert not chart["pillars"].get("time")
    markers = chart["natal_markers"]
    assert markers["coverage"]["available_positions"] == ["day"]
    for rule in markers["rules"]:
        if rule["id"] == "noble_taegeuk":
            assert rule["status"] == "detected"
            assert rule["evidence"] == [dict(position="day", branch="戌", reference_position="day",
                                              reference_stem="戊")]
        elif rule["id"] == "special_goegang":
            assert rule["status"] == "detected"
            assert rule["evidence"] == [{"position": "day", "pillar": "戊戌"}]
        elif rule["id"] == "special_baekho":
            assert rule["status"] == "not_detected" and not rule["evidence"]
        else:
            assert rule["status"] == "insufficient_input"
    assert set(chart["natal_profile"]["pillars"]) == {"day"}
    assert sum(chart["natal_profile"]["group_counts"].values()) == 1
    for day in ("today", "tomorrow"):
        reading = client.get("/api/readings/" + day).json
        assert not reading["computed"] and reading["text"].startswith("계산 결과가 아님")
        assert "reading" not in reading
    assert client.get("/api/session").json["profile"]["birth_time"] == ""


def test_csrf_cross_origin_cookie_tamper_and_no_environment_profile_fallback(app, monkeypatch):
    monkeypatch.setenv("HARUJIDO_USER", "telegram:operator")
    monkeypatch.setenv("HARUJIDO_DEEP_ANALYSIS", "1")
    client, stranger = app.test_client(), app.test_client()
    headers = session(client)
    assert client.put("/api/profile", json=PROFILE).status_code == 403
    assert client.put("/api/profile", json=PROFILE, headers={**headers, "Origin": "https://other.example"}).status_code == 403
    assert stranger.get("/api/readings/today").status_code == 401
    stranger.set_cookie("harujido_session", "a" * 64)
    assert stranger.get("/api/readings/today").status_code == 401
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    response = client.get("/api/readings/today")
    assert response.json["computed"] and response.headers["Cache-Control"] == "no-store"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_deletion_revokes_old_cookie_and_no_plain_session_token_stored(app):
    client = app.test_client(); headers = session(client)
    cookie = client.get_cookie("harujido_session").value
    assert client.put("/api/profile", json=PROFILE, headers=headers).status_code == 200
    assert cookie.encode() not in Path(app.config["WEB_STORE"]).read_bytes()
    assert client.delete("/api/profile", headers=headers).status_code == 200
    client.set_cookie("harujido_session", cookie)
    assert client.put("/api/profile", json=PROFILE, headers=headers).status_code == 401
    assert client.get("/api/readings/today").status_code == 401


def test_production_cookie_and_no_implicit_storage_on_homepage(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3")})
    client = app.test_client()
    assert "Set-Cookie" not in client.get("/").headers
    cookie = client.get("/api/session", base_url="https://harujido.test").headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    with sqlite3.connect(app.config["WEB_STORE"]) as db:
        assert db.execute("SELECT profile FROM web_sessions").fetchall() == []


def test_expired_personal_data_is_removed_without_a_new_browser_visit(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"),
                      "START_CLEANUP": True, "CLEANUP_INTERVAL": .02})
    store = app.extensions["harujido_store"]
    stop, worker = app.extensions["harujido_cleanup"]
    try:
        token = store.create(86400)
        assert store.save(token, PROFILE)
        with store.connect() as db:
            db.execute("UPDATE web_sessions SET expires = 0")
        for _ in range(100):
            with store.connect() as db:
                count = db.execute("SELECT count(*) FROM web_sessions").fetchone()[0]
            if count == 0:
                break
            time.sleep(.01)
        assert count == 0
        assert b"1990-05-17" not in Path(app.config["WEB_STORE"]).read_bytes()
    finally:
        stop.set(); worker.join(timeout=2)


def test_https_proxy_origin_is_explicit_and_forwarded_headers_cannot_override_it(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"),
                      "PUBLIC_ORIGIN": "https://harujido.test:10000", **PUBLIC_PRIVACY_CONFIG})
    client = app.test_client()
    response = client.get("/api/session", base_url="http://harujido.test:10000")
    headers = {"X-CSRF-Token": response.json["csrf"], "Origin": "https://harujido.test:10000"}
    assert "Secure" in response.headers["Set-Cookie"]
    assert "max-age=" in response.headers["Strict-Transport-Security"]
    assert client.put("/api/profile", base_url="http://harujido.test:10000", headers=headers, json=PROFILE).status_code == 200
    for bad_origin in ("https://evil.test", "https://harujido.test", "http://harujido.test:10000"):
        spoofed = {**headers, "Origin": bad_origin, "X-Forwarded-Host": "evil.test", "X-Forwarded-Proto": "https"}
        assert client.put("/api/profile", base_url="http://harujido.test:10000", headers=spoofed, json=PROFILE).status_code == 403
    assert client.get("/api/session", base_url="http://evil.test").status_code == 400
    assert client.get("/healthz", base_url="http://127.0.0.1:8766").status_code == 200


@pytest.mark.parametrize("origin", ["http://harujido.test", "https://user:pass@harujido.test", "https://harujido.test/app", "https://harujido.test?x=1"])
def test_public_origin_rejects_unsafe_configuration(tmp_path, origin):
    with pytest.raises(RuntimeError, match="must be an HTTPS origin"):
        create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                    "WEB_STORE": str(tmp_path / "web.sqlite3"), "PUBLIC_ORIGIN": origin,
                    **PUBLIC_PRIVACY_CONFIG})


def test_share_home_uses_the_configured_public_origin_not_the_request_host(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"),
                      "PUBLIC_ORIGIN": "https://harujido.example.test", **PUBLIC_PRIVACY_CONFIG})
    page = app.test_client().get("/", base_url="http://harujido.example.test").get_data(as_text=True)
    # The share card prints this value, so a tunnel or 127.0.0.1 must never win here.
    assert 'data-public-origin="https://harujido.example.test"' in page
    assert 'href="https://harujido.example.test/"' in page


def test_share_home_falls_back_to_the_request_origin_when_none_is_configured(app):
    page = app.test_client().get("/", base_url="http://127.0.0.1:8766").get_data(as_text=True)
    assert 'data-public-origin="http://127.0.0.1:8766"' in page

@pytest.mark.parametrize("field,value", [("timezone", "서울"), ("birth_date", "1990-02-31"), ("birth_time", "25:00")])
def test_invalid_profile_identifies_field(app, field, value):
    client = app.test_client()
    response = client.put("/api/profile", headers=session(client), json={**PROFILE, field: value})
    assert response.status_code == 400
    assert response.json["field"] == field


def test_clock_comparison_requires_session_profile_and_bounded_json(app):
    client = app.test_client()
    payload = {"solar_longitude": 126.98}
    assert client.post("/api/chart", json=payload).status_code == 401
    headers = session(client)
    assert client.post("/api/chart", headers=headers, json=payload).json["error"] == "profile_required"
    saved = client.put("/api/profile", headers=headers, json=PROFILE)
    assert saved.status_code == 200
    for key, value, error in (("X-CSRF-Token", "invalid", "csrf_invalid"),
                              ("Origin", "https://other.example", "origin_invalid")):
        response = client.post("/api/chart", headers={**headers, key: value}, json=payload)
        assert response.status_code == 403 and response.json["error"] == error
    body = b'{"solar_longitude":126.98}' + b' ' * app.config["MAX_CONTENT_LENGTH"]
    assert client.post("/api/chart", headers=headers, data=body, content_type="application/json").status_code == 413
    assert client.get("/api/session").json["profile"] == saved.json["profile"]


def test_compare_clocks_preserves_civil_profile_and_chart(app):
    client = app.test_client()
    headers = session(client)
    data = {"birth_date": "2024-06-13", "birth_time": "13:10", "timezone": "Asia/Seoul"}
    saved = client.put("/api/profile", json=data, headers=headers)
    assert saved.status_code == 200
    chart = client.get("/api/chart").json
    assert chart["pillars"]["time"] == "己未"
    payload = {"solar_longitude": 126.98}
    assert client.post("/api/chart", json=payload).status_code == 403
    assert client.post("/api/chart", json=payload, headers={**headers, "X-Harujido-State": "stale"}).status_code == 409
    response = client.post("/api/chart", json=payload, headers=headers)
    assert response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
    assert response.headers["X-Harujido-State"] == saved.headers["X-Harujido-State"]
    assert set(response.json) == {"ok", "pillars", "solar_time_correction"}
    assert response.json["pillars"] == {"day": chart["pillars"]["day"], "time": "戊午"}
    assert client.get("/api/session").json["profile"] == saved.json["profile"]
    assert client.get("/api/chart").json == chart
    for invalid in ({}, {"solar_longitude": True}, {"solar_longitude": -181}, {**payload, **data}):
        assert client.post("/api/chart", json=invalid, headers=headers).status_code == 400
    for changes in ({"birth_time": ""}, {"birth_time": "14:00", "birth_time_precision": "shichen"}):
        assert client.put("/api/profile", json={**data, **changes}, headers=headers).status_code == 200
        assert client.post("/api/chart", json=payload, headers=headers).status_code == 400
