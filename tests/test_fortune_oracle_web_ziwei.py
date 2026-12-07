"""웹 계약 — 자미두수 명궁 (이슈 #20 후속).

`/api/chart`가 iztro 계산 결과의 명궁·주성·밝기·대궁 차성을
화면용 payload(`ziwei-display-v1`)로 내보내고, 출생시각·성별이 없을 때
추측하지 않고 `insufficient_input`을 반환하는지, 통합 성향 리포트
(`PERIOD_NOTE`)의 계약과 섞이지 않는지 확인한다. 모든 프로필은 가상 성인이다.
"""
import json
from pathlib import Path

from _fo_paths import repo_path
from test_fortune_oracle_web import app, session, PROFILE  # noqa: F401  (pytest fixtures)
from fortune_web import service

STATIC = Path(repo_path("web/fortune_web/static"))


def _chart(client, headers, profile=None):
    payload = PROFILE if profile is None else {**PROFILE, **profile}
    assert client.put("/api/profile", headers=headers, json=payload).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200
    return response.json


def test_chart_exposes_a_ready_ziwei_ming_palace(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client))
    ziwei = chart["ziwei"]
    assert ziwei["schema_version"] == 1
    assert ziwei["rule_version"] == "ziwei-display-v1"
    assert ziwei["status"] == "ready"
    ming, = ziwei["palaces"]
    assert ming["id"] == "ming" and ming["reading"] and ziwei["limits"]
    empty = [p for p in ziwei["palaces"] if p["is_empty"]]
    if empty:
        assert all("대궁 차성" in p["borrowing_note"] for p in empty)
    encoded = json.dumps(ziwei, ensure_ascii=False)
    assert PROFILE["birth_date"] not in encoded and PROFILE["birth_time"] not in encoded


def test_unknown_birth_time_returns_insufficient_input_without_calling_bridge(app, monkeypatch):  # noqa: F811
    called = []
    monkeypatch.setattr(service, "calculate_ziwei_chart", lambda **kw: called.append(kw))
    client = app.test_client()
    chart = _chart(client, session(client), {"birth_time": ""})
    assert chart["computed"] is True
    assert chart["ziwei"]["status"] == "insufficient_input"
    assert "출생시각" in chart["ziwei"]["reason"]
    assert chart["ziwei"]["palaces"] == []
    assert not called


def test_unselected_gender_returns_insufficient_input_without_calling_bridge(app, monkeypatch):  # noqa: F811
    called = []
    monkeypatch.setattr(service, "calculate_ziwei_chart", lambda **kw: called.append(kw))
    client = app.test_client()
    chart = _chart(client, session(client), {"gender": "unknown"})
    assert chart["computed"] is True
    assert chart["ziwei"]["status"] == "insufficient_input"
    assert "성별" in chart["ziwei"]["reason"]
    assert chart["ziwei"]["palaces"] == []
    assert not called


def test_chart_selects_current_daxian_with_iztro_horoscope_of_local_today(app, monkeypatch):  # noqa: F811
    calls = []
    real = service.calculate_ziwei_chart
    monkeypatch.setattr(service, "calculate_ziwei_chart",
                        lambda **kw: calls.append(kw) or real(**kw))
    client = app.test_client()
    chart = _chart(client, session(client))
    ziwei = chart["ziwei"]
    today = service.local_today(PROFILE, now=app.config["NOW"]).isoformat()
    assert today == "2026-10-28"
    assert [call.get("target_date") for call in calls] == [today]
    assert ziwei["reference_date"] == today
    assert ziwei["nominal_age"] > 0
    assert "current_daxian" not in ziwei


def test_ziwei_bridge_failure_stays_unavailable_while_bazi_chart_succeeds(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(service, "calculate_ziwei_chart", lambda **_kw: {"ok": False, "error_code": "TIMEOUT"})
    client = app.test_client()
    chart = _chart(client, session(client))
    assert chart["computed"] is True
    assert chart["ziwei"]["status"] == "unavailable"
    assert chart["ziwei"]["reason"] and chart["ziwei"]["palaces"] == []


def test_integrated_reading_contract_remains_untouched(app):  # noqa: F811
    app.config.update(INTEGRATED_ENABLED=True)
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    report = client.get("/api/readings/integrated").json
    assert report["computed"] is True
    chapters = report["chapters"]
    assert all(chapter["why"]["period"] == "대운·세운은 이 성향 풀이에 쓰지 않았습니다."
               for chapter in chapters)


def test_markup_and_script_wire_ziwei_safely():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="ziwei-details"' in html
    assert 'id="ziwei-overview"' in html
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "drawZiwei(result.ziwei)" in script and "clearZiwei()" in script
    start = script.index("function drawZiwei(")
    end = script.index("function drawChart(", start)
    ziwei_js = script[start:end]
    assert "innerHTML" not in ziwei_js and "insertAdjacentHTML" not in ziwei_js
