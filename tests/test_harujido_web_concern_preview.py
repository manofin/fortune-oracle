"""The separate preview uses real daily calculations and keeps selections private."""

from datetime import datetime, timedelta, timezone
import gzip
from pathlib import Path
import secrets
import sqlite3
from types import SimpleNamespace

import pytest

from test_harujido_web import PROFILE, session
from harujido_web import concern_preview as engine, create_app, service


NOW = datetime(2026, 10, 28, 1, tzinfo=timezone.utc)
PAGE = "/preview/concern"
READING = "/api/readings/concern"
MONEY = {"concern": "money"}
CONCERN_ROWS = {
    "money": ("돈", "지출 · 정산 · 돈 관리", "resources"),
    "work": ("일", "업무 · 공부 · 마감", "career"),
    "relationship": ("관계", "약속 · 대화 · 거리 조절", "relationships"),
    "direction": ("방향", "선택 · 우선순위 · 속도 조절", "question"),
}


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    monkeypatch.delenv("HARUJIDO_WEB_CONCERN_PREVIEW_ENABLED", raising=False)

    def make(**options):
        return create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                           "WEB_STORE": str(tmp_path / "concern.sqlite3"), "COOKIE_SECURE": False,
                           "NOW": NOW, **options})
    return make


@pytest.fixture
def app(make_app):
    return make_app(CONCERN_PREVIEW_ENABLED=True)


def fail_on_call(*args, **kwargs):
    pytest.fail("Unexpected limiter, session lookup or calculation")


def assert_gate(app, enabled, monkeypatch):
    monkeypatch.setattr(app.extensions["harujido_store"], "find", fail_on_call)
    monkeypatch.setattr(app.extensions["harujido_ingress_limiter"], "consume", fail_on_call)
    monkeypatch.setattr(service, "concern_preview", fail_on_call)
    client = app.test_client()
    client.set_cookie("harujido_session", "synthetic-cookie")
    assert app.config["CONCERN_PREVIEW_ENABLED"] is enabled
    for path in (PAGE, PAGE + "/"):
        response = client.get(path)
        assert response.status_code == (200 if enabled else 404)
        if not enabled:
            assert response.json["error"] == "feature_unavailable"
    assert client.get("/assets/concern-preview.html").status_code == 404
    if not enabled:
        response = client.post(READING, headers={"Origin": "https://wrong.example"}, json=MONEY)
        assert response.status_code == 404 and response.json["error"] == "feature_unavailable"


@pytest.mark.parametrize("value", [None, "", "0", "true", " 1 ", "1"])
def test_environment_opt_in(make_app, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("HARUJIDO_WEB_CONCERN_PREVIEW_ENABLED", value)
    assert_gate(make_app(), value == "1", monkeypatch)


@pytest.mark.parametrize("value", [False, None, 1, "1", "true", True])
def test_config_only_accepts_a_boolean_opt_in(make_app, monkeypatch, value):
    assert_gate(make_app(CONCERN_PREVIEW_ENABLED=value), value is True, monkeypatch)


def test_public_shell_is_private_cache_safe_and_has_no_active_inline_content(app, monkeypatch):
    monkeypatch.setattr(app.extensions["harujido_store"], "find", fail_on_call)
    client = app.test_client()
    response = client.get(PAGE, headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in response.vary
    assert "Set-Cookie" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    csp = response.headers["Content-Security-Policy"].split("; ")
    assert {"script-src 'self'", "style-src 'self'", "connect-src 'self'", "frame-ancestors 'none'"} <= set(csp)
    html = gzip.decompress(response.data).decode()
    assert html == client.get(PAGE + "/").text
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert all(tag not in html for tag in ("<img", "<style", "<script>"))


def test_concern_requires_session_csrf_origin_and_profile(app, monkeypatch):
    monkeypatch.setattr(service, "concern_preview", fail_on_call)
    client = app.test_client()
    for headers, code, error in [
        ({}, 401, "session_required"),
        ({"X-CSRF-Token": secrets.token_hex(32)}, 403, "csrf_invalid"),
        ({"Origin": "https://unrelated.example"}, 403, "origin_invalid"),
        ({"Origin": "http://localhost"}, 409, "profile_required"),
    ]:
        if error == "csrf_invalid":
            valid = session(client)
        if error in {"origin_invalid", "profile_required"}:
            headers = {**headers, **valid}
        response = client.post(READING, json=MONEY, headers=headers)
        assert response.status_code == code
        assert response.json["error"] == error


@pytest.fixture
def registered(app):
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    return client, headers


@pytest.mark.parametrize("payload", [
    None, [], "money", True, {}, {"concern": ""}, {"concern": "career"}, {"concern": []},
    {"concern": 1}, {"concern": None}, *({**MONEY, key: "synthetic"} for key in ("birth_date", "text", "email")),
])
def test_invalid_concern_never_reaches_calculation(registered, monkeypatch, payload):
    monkeypatch.setattr(engine, "calculate_bazi_from_profile", fail_on_call)
    client, headers = registered
    response = client.post(READING, headers=headers, json=payload)
    assert response.status_code == 400
    assert response.json["error"] == "invalid_concern"
    assert response.json["text"] == "고민 항목을 다시 선택해 주세요."


@pytest.mark.parametrize("failure", ["chart", "daily", "exception"])
def test_calculation_fails_closed(registered, monkeypatch, failure):
    client, headers = registered
    if failure == "chart":
        monkeypatch.setattr(engine, "calculate_bazi_from_profile", lambda *a, **kw: SimpleNamespace(ok=False))
    elif failure == "daily":
        monkeypatch.setattr(engine, "_daily_from_chart", lambda *a: None)
    else:
        def unavailable(*args, **kwargs):
            raise RuntimeError("internal details")
        monkeypatch.setattr(engine, "_daily_from_chart", unavailable)
    response = client.post(READING, headers=headers, json=MONEY)
    assert response.status_code == 503
    assert response.json == {
        "ok": False, "computed": False, "error": "calculation_unavailable",
        "text": "계산 결과가 아님\n오늘의 고민 풀이를 계산하지 못했어요. 출생정보를 확인해 주세요.",
    }


def test_all_forty_editorial_pairs_follow_the_real_daily_result():
    profile = service.validate_birth(PROFILE)
    assert tuple(engine.CONCERNS) == tuple(CONCERN_ROWS)
    assert {key for key, values in engine.GUIDANCE.items() if len(values) == 10} == set(CONCERN_ROWS)
    seen = set()
    clauses, actions = set(), set()
    for offset in range(10):
        today = NOW + timedelta(days=offset)
        reference = service.daily(profile, "today", today)["reading"]
        results = [service.concern_preview(profile, {"concern": concern}, today) for concern in CONCERN_ROWS]
        assert len({row["avoid"]["reason"] for row in results}) == 4
        for row in results:
            concern = row["concern"]["id"]
            label, subtitle, interest = CONCERN_ROWS[concern]
            assert row["concern"] == {"id": concern, "label": label, "subtitle": subtitle, "interest_theme": interest}
            assert row["ok"] and row["computed"] and row["kind"] == "concern_preview"
            assert row["date"] == reference["date"]
            computed = row["calculated"]
            for key in ("day_master", "day_pillar", "ten_god", "favorable_elements"):
                assert computed[key] == reference[key]
            assert computed["branch_relation"] == reference["relation"]
            assert computed["unknown_time"] is False
            ten_god = computed["ten_god"]
            seen.add((concern, ten_god))
            line = row["first_line"]
            assert len(line) <= 110
            assert all(value in line for value in (f"({computed['day_master']})", computed["day_pillar"], ten_god, label))
            summary = row["basis"]["summary"]
            subject, topic = ("가", "는") if ten_god in {"겁재", "편재", "정재"} else ("이", "은")
            assert f"{ten_god}{subject} 나와요. {ten_god}{topic} " in summary
            assert summary.endswith("힘을 뜻해요.")
            assert "힘)예요" not in summary
            assert any(item["label"] == "십신" and item["value"].startswith(f"{ten_god}(")
                       for item in row["basis"]["items"])
            clause = engine.GUIDANCE[concern][ten_god].first_line_clause
            assert line.endswith(clause)
            clauses.add(clause)
            action = row["avoid"]["action"]
            assert action.endswith("마세요.") and action.count(".") == 1
            actions.add(action)
            assert not any(word in str(row) for word in ("반드시", "100%", "보장합니다", "확정", "★", "별점", "카운트다운"))
            wealth = concern == "money" or ten_god in {"편재", "정재"} or reference["relation"] == "wealth"
            assert ("수익이나 손실" in row["safety_notice"]) is wealth
            assert ("건강 상태" in row["safety_notice"]) is (reference["relation"] == "pressure")
    assert len(seen) == len(clauses) == len(actions) == 40


@pytest.mark.parametrize("concern,offset,ten_god,action,reason", [
    ("direction", 9, "식신", "손에 익었다는 이유만으로 하던 방식을 그대로 반복하지 마세요.", "새 방향을 시험해 볼 시간"),
    ("work", 3, "편관", "남은 분량을 세기 전에 오늘 모두 끝내겠다고 답하지 마세요.", "촉박한 시한을 약속"),
    ("relationship", 2, "정재", "반납 시간을 혼자 정하지 마세요.", "상대가 물건을 받을 수 있는 때"),
])
def test_revised_advice_stays_grounded_in_the_readers_situation(concern, offset, ten_god, action, reason):
    row = service.concern_preview(service.validate_birth(PROFILE), {"concern": concern}, NOW + timedelta(days=offset))
    assert row["calculated"]["ten_god"] == ten_god
    assert "시제품" not in str(row)
    assert row["avoid"]["action"] == action
    assert reason in row["avoid"]["reason"]


@pytest.mark.parametrize("alternative,offset,match", [("1990-05-27", 1, "육충"), ("1990-06-06", 0, "육합")])
def test_same_day_stem_different_natal_branches_change_basis_and_reason(alternative, offset, match):
    today = NOW + timedelta(days=offset)
    profiles = [service.validate_birth({**PROFILE, "birth_date": day})
                for day in [PROFILE["birth_date"], alternative]]
    rows = [service.concern_preview(profile, MONEY, today) for profile in profiles]
    left, right = (row["calculated"] for row in rows)
    assert left["day_master"] == right["day_master"]
    assert left["ten_god"] == right["ten_god"]
    assert {left["natal_relation"], right["natal_relation"]} == {"", match}
    assert rows[0]["basis"]["items"] != rows[1]["basis"]["items"]
    assert rows[0]["avoid"]["reason"] != rows[1]["avoid"]["reason"]


def test_hour_participates_in_san_he_only_when_known():
    now = NOW + timedelta(days=11)
    timed = service.validate_birth({**PROFILE, "birth_time": "03:30"})
    unknown = service.validate_birth({**PROFILE, "unknown_time": True})
    timed_result = service.concern_preview(timed, MONEY, now)
    unknown_result = service.concern_preview(unknown, MONEY, now)
    assert timed_result["calculated"]["natal_relation"] == "삼합"
    assert "시지 인" in timed_result["avoid"]["reason"]
    assert "삼합" in str(timed_result["basis"]["items"])
    assert unknown_result["calculated"]["natal_relation"] == ""
    assert unknown_result["calculated"]["unknown_time"] is True
    assert service.daily(unknown, "today", now)["reading"]["dayun_pillar"] == ""
    assert {"label": "출생시각 기준",
            "value": "출생시각을 몰라 시주와 대운은 빼고 년·월·일주와 오늘 일진으로만 계산했어요."
            } in unknown_result["basis"]["items"]


def test_true_solar_shift_matches_the_normal_daily_engine():
    uncorrected = service.validate_birth({**PROFILE, "birth_time": "00:10"})
    corrected = service.validate_birth({**PROFILE, "birth_time": "00:10", "use_true_solar_time": True,
                                        "solar_longitude": 126.98})
    result = service.concern_preview(corrected, MONEY, NOW)
    reference = service.daily(corrected, "today", NOW)["reading"]
    assert result["calculated"]["day_master"] != service.concern_preview(uncorrected, MONEY, NOW)["calculated"]["day_master"]
    assert result["calculated"]["day_master"] == reference["day_master"]
    assert result["calculated"]["ten_god"] == reference["ten_god"]
    assert "진태양시" in str(result["basis"]["items"])


def test_projection_never_persists_concerns_or_returns_birth_fields(app, registered):
    client, headers = registered
    path = Path(app.config["WEB_STORE"])
    before = path.read_bytes()
    for concern in CONCERN_ROWS:
        response = client.post(READING, headers={**headers, "Accept-Encoding": "gzip"}, json={"concern": concern})
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
        assert response.headers["Content-Encoding"] == "gzip"
        body = gzip.decompress(response.data).decode()
        row = app.json.loads(body)
        assert set(row) == {"ok", "computed", "kind", "date", "concern", "first_line", "avoid", "basis",
                            "calculated", "safety_notice", "disclaimer"}
        assert set(row["calculated"]) == {"day_master", "day_master_element", "day_pillar", "ten_god",
                                          "branch_relation", "natal_relation", "favorable_elements", "unknown_time"}
        assert not any(value in str(row) for value in (
            "birth_date", "birth_time", "birth_place", "birthplace_text", "latitude", "longitude", "display_name",
            PROFILE["birth_date"], PROFILE["birth_time"], PROFILE["display_name"],
        ))
    assert path.read_bytes() == before
    store = app.extensions["harujido_store"]
    token = client.get_cookie(app.config["COOKIE_NAME"]).value
    with sqlite3.connect(path) as db:
        stored = db.execute("SELECT * FROM web_sessions").fetchall()
        assert stored and store.find(token)["profile"]["birth_date"] == PROFILE["birth_date"]
        for concern, (label, _, _) in CONCERN_ROWS.items():
            assert concern.encode() not in before and label.encode() not in before
            assert concern not in str(stored) and label not in str(stored)


def test_only_explicit_acknowledged_interest_is_restored(app, registered, monkeypatch):
    client, headers = registered
    reading = client.post(READING, headers=headers, json=MONEY).json
    payload = {"event": "premium_interest", "view": reading["concern"]["interest_theme"]}

    def unavailable(*args, **kwargs):
        raise OSError("synthetic write failure")

    assert client.get("/api/session").json["interest"]["premium_interest"] == []
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["harujido_store"], "record_event", unavailable)
        failed = client.post("/api/events", headers=headers, json=payload)
    assert failed.status_code == 503 and not failed.json["ok"]
    assert client.get("/api/session").json["interest"]["premium_interest"] == []
    assert client.post("/api/events", headers=headers, json=payload).status_code == 202
    assert client.get("/api/session").json["interest"]["premium_interest"] == ["resources"]
    client.delete_cookie(app.config["COOKIE_NAME"])
    failed = client.post("/api/events", headers=headers, json=payload)
    assert failed.status_code == 401 and not failed.json["ok"]
    assert client.get("/api/session").json["interest"]["premium_interest"] == []
