"""웹 계약 — 대운 타임라인과 십이신살 표식 (이슈 #20 후속).

`/api/chart`가 절기 기반 대운 타임라인을 화면용 payload로 내보내고, 출생시각·
성별이 없을 때 근사값을 사실처럼 채우지 않는지 확인한다. 모든 프로필은
가상 인물이다.
"""
import json
from pathlib import Path

from _fo_paths import repo_path
from test_fortune_oracle_web import app, session, PROFILE  # noqa: F401  (pytest fixtures)

STATIC = Path(repo_path("web/fortune_web/static"))


def _chart(client, headers, profile=None):
    payload = PROFILE if profile is None else {**PROFILE, **profile}
    assert client.put("/api/profile", headers=headers, json=payload).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200
    return response.json


def test_chart_exposes_a_ready_dayun_timeline_with_current_cycle(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client))
    dayun = chart["dayun"]
    assert dayun["schema_version"] == 1
    assert dayun["rule_version"] == "dayun-display-v1"
    assert dayun["status"] == "ready"
    assert len(dayun["cycles"]) == 12
    assert dayun["current_year"] == 2026
    current = dayun["cycles"][dayun["current_index"]]
    assert current["is_current"] is True
    assert current["start_year"] <= 2026 <= current["end_year"]
    assert current["ten_god"] and current["pillar_korean"]
    assert sum(cycle["is_current"] for cycle in dayun["cycles"]) == 1
    encoded = json.dumps(dayun, ensure_ascii=False)
    assert PROFILE["birth_date"] not in encoded and PROFILE["birth_time"] not in encoded
    assert dayun["summary"] and dayun["interpretation"] and dayun["limits"]


def test_unknown_birth_time_reports_no_dayun_instead_of_guessing(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client), {"birth_time": ""})
    dayun = chart["dayun"]
    assert dayun["status"] == "insufficient_input"
    assert "출생시각" in dayun["reason"]
    assert dayun["cycles"] == [] and dayun["current_index"] is None
    # The natal chart and its markers are still calculated for the known pillars.
    assert chart["computed"] is True and chart["pillars"]["day"] == "壬午"


def test_unselected_gender_reports_no_dayun_direction(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client), {"gender": "unknown"})
    dayun = chart["dayun"]
    assert dayun["status"] == "insufficient_input"
    assert "성별" in dayun["reason"]
    assert dayun["cycles"] == []


def test_chart_exposes_the_versioned_twelve_spirit_rules(app):  # noqa: F811
    client = app.test_client()
    markers = _chart(client, session(client))["natal_markers"]
    assert markers["rule_version"] == "natal-markers-v2"
    assert len(markers["rules"]) == 16
    spirits = [rule for rule in markers["rules"] if rule["id"].startswith("spirit_")]
    assert len(spirits) == 12
    assert all(rule["reference_position"] == "year" and rule["label"] and rule["hanja"]
               and rule["status"] in {"detected", "not_detected", "insufficient_input"}
               for rule in spirits)


def test_markup_and_script_wire_the_timeline_to_the_chart_response():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="dayun-details"' in html and 'id="dayun-timeline"' in html
    assert 'id="dayun-current"' in html
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "drawDayun(result.dayun)" in script
    assert '"dayun-display-v1"' in script and '"natal-markers-v2"' in script
    assert "clearDayun()" in script
