"""웹 계약 — 세운과 12개월 월운 (이슈 #20 후속).

`/api/chart`가 입춘·절기 기반 세운·월운을 화면용 payload로 내보내고, 출생시각이
없어도 일간만으로 계산되는지, 통합 성향 리포트(PERIOD_NOTE)의 계약과 섞이지
않는지 확인한다. 모든 프로필은 가상 인물이다.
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


def test_chart_exposes_a_ready_seun_and_twelve_months(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client))
    seun = chart["seun"]
    assert seun["schema_version"] == 1
    assert seun["rule_version"] == "seun-display-v1"
    assert seun["status"] == "ready"
    assert seun["as_of"] == "2026-10-28"
    assert seun["seun"]["year"] == 2026 and len(seun["seun"]["pillar"]) == 2
    assert len(seun["months"]) == 12
    current = seun["months"][seun["current_month_index"]]
    assert current["is_current"] is True
    assert current["start_date"] <= "2026-10-28" <= current["end_date"]
    assert sum(month["is_current"] for month in seun["months"]) == 1
    assert current["ten_god"] and current["pillar_korean"] and current["label"]
    encoded = json.dumps(seun, ensure_ascii=False)
    assert PROFILE["birth_date"] not in encoded and PROFILE["birth_time"] not in encoded
    assert seun["summary"] and seun["interpretation"] and seun["limits"]


def test_the_twelve_months_run_from_lichun_without_gaps(app):  # noqa: F811
    client = app.test_client()
    seun = _chart(client, session(client))["seun"]
    months = seun["months"]
    assert seun["seun"]["start_date"] == months[0]["start_date"]
    assert seun["seun"]["end_date"] == months[-1]["end_date"]
    assert [month["label"] for month in months] == [
        "인월", "묘월", "진월", "사월", "오월", "미월",
        "신월", "유월", "술월", "해월", "자월", "축월"]
    for earlier, later in zip(months, months[1:]):
        assert earlier["end_date"] < later["start_date"]


def test_unknown_birth_time_still_gets_the_month_but_not_the_dayun(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client), {"birth_time": ""})
    assert chart["dayun"]["status"] == "insufficient_input"
    seun = chart["seun"]
    assert seun["status"] == "ready" and len(seun["months"]) == 12
    assert chart["computed"] is True


def test_unselected_gender_does_not_hide_the_period(app):  # noqa: F811
    client = app.test_client()
    chart = _chart(client, session(client), {"gender": "unknown"})
    assert chart["dayun"]["status"] == "insufficient_input"
    assert chart["seun"]["status"] == "ready"


def test_the_integrated_reading_does_not_start_using_periods(app):  # noqa: F811
    app.config.update(INTEGRATED_ENABLED=True)
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    report = client.get("/api/readings/integrated").json
    assert report["computed"] is True
    text = json.dumps(report, ensure_ascii=False)
    assert "seun" not in text
    chapters = report["chapters"]
    assert all(chapter["why"]["period"] == "대운·세운은 이 성향 풀이에 쓰지 않았습니다."
               for chapter in chapters)


def test_markup_and_script_wire_the_period_to_the_chart_response():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="seun-details"' in html and 'id="seun-months"' in html
    assert 'id="seun-current"' in html
    assert 'id="seun-next-summary"' in html and 'id="seun-practice"' not in html
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "drawSeun(result.seun)" in script and "clearSeun()" in script
    assert '$("seun-next-summary")' in script and '$("seun-practice")' not in script


def test_one_action_suggestion_at_a_time_keeps_the_month_practice_inside_the_month_list():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    all_start = html.index('id="seun-all"')
    practice = html.index('id="seun-month-practice"')
    months = html.index('id="seun-months"', all_start)
    assert all_start < practice < months, "이번 달 제안은 12개월 월운 접이식 영역 안에 둔다"
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '$("seun-month-practice")' in script
