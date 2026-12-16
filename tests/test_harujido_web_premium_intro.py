"""The free preview shares the PDF's first dayun paragraph and exposes only it."""
from datetime import datetime, timezone
from html import unescape
import re

import pytest

from test_harujido_web import PROFILE, app, session
from test_harujido_new_year_pdf import pdf
from harujido_web import chart_boundary, service
from harujido_web.reading_cache import profile_fingerprint

NOW = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
FORBIDDEN = ("조심", "위험", "흉", "액운", "불길", "손해", "경고")


def test_preview_matches_the_actual_pdf_page():
    profile = {**PROFILE, "birth_date": "1992-03-08", "birth_time": "09:15", "gender": "female"}
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    page = pdf._dayun(bundle)
    first = unescape(re.search(r"<p>(.*?)</p>", page)[1])
    intro = service.chart(profile, NOW)["premium_intro"]
    assert intro == {
        "schema_version": 1, "rule_version": "premium-intro-v2", "title": "대운 정밀 풀이 미리보기",
        "status": "ready", "paragraphs": [first], "basis": "", "reason": "",
    }
    assert first == bundle["dayun"]["summary"][0]
    assert all(word not in first for word in FORBIDDEN)


def test_paid_prose_is_absent_from_free_http_json_html_and_cache(app, monkeypatch):
    app.config.update(NOW=NOW, INTEGRATED_ENABLED=True)
    real_build = service.build_dayun_report
    source = {}

    def build(*args, **kwargs):
        report = real_build(*args, **kwargs)
        source.update(report)
        source["future_fields"] = {"paragraphs": [report["interpretation"], report["reflection"]]}
        source["cycles"][0]["future_detail"] = {"summary": ["PRIVATE-FUTURE-PARAGRAPH"]}
        return source

    monkeypatch.setattr(service, "build_dayun_report", build)
    client = app.test_client()
    assert client.put("/api/profile", headers=session(client), json=PROFILE).status_code == 200
    chart = client.get("/api/chart")
    assert chart.status_code == 200 and chart.headers["Cache-Control"] == "no-store"
    assert chart.json["premium_intro"]["paragraphs"] == source["summary"][:1]
    cookie = client.get_cookie(app.config["COOKIE_NAME"]).value
    store = app.extensions["harujido_store"]
    fp = profile_fingerprint(store.find(cookie)["profile"])
    cache = app.extensions["harujido_reading_cache"]
    payload = cache.get(store.key(cookie), fp, "chart", "2026-12-07")
    assert payload == chart.data

    def unexpected_chart(*args):
        pytest.fail("expected a chart cache hit")

    monkeypatch.setattr(service, "chart", unexpected_chart)
    cached = client.get("/api/chart")
    assert cached.data == payload
    private = [*source["summary"][1:], source["interpretation"], source["reflection"], "PRIVATE-FUTURE-PARAGRAPH"]
    integrated = client.get("/api/readings/integrated")
    for response in (chart, cached, integrated, client.get("/"), client.get("/samples")):
        assert response.status_code == 200
        assert all(text and text not in response.text for text in private)
    copy = " ".join([str(chart.json["premium_intro"]), str(chart.json["time_frame"]),
                     chart.json["dayun"]["reason"], integrated.json["lead"]["personal_fact"]])
    assert all(word not in copy for word in FORBIDDEN)


@pytest.mark.parametrize("update", [
    {"summary": None},
    {"summary": "PRIVATE-TEXT"},
    {"summary": {"0": "PRIVATE-TEXT"}},
    {"summary": [{"text": "PRIVATE-TEXT"}]},
    {"summary": [["PRIVATE-TEXT"]]},
    {"summary": [True]},
    {"summary": ["", "PRIVATE-TEXT"]},
    {"summary": ["공개 문장\nPRIVATE-TEXT"]},
    {"schema_version": True},
    {"schema_version": 2},
    {"rule_version": "dayun-display-v2"},
])
def test_preview_refuses_non_v1_or_malformed_summary(update):
    report = {"schema_version": 1, "rule_version": "dayun-display-v1",
              "summary": ["PRIVATE-TEXT"], "interpretation": "PRIVATE-TEXT", **update}
    public_dayun = {"status": "ready", "cycles": [{}], "current_index": 0}
    result = chart_boundary.free_premium_intro(report, public_dayun)
    assert result["status"] == "unavailable" and result["paragraphs"] == []
    assert result["reason"] and result["basis"] == "" and "PRIVATE" not in str(result)


@pytest.mark.parametrize("profile,now,reason", [
    ({**PROFILE, "birth_time": ""}, NOW, "출생시각"),
    ({**PROFILE, "gender": "unknown"}, NOW, "성별"),
    (PROFILE, datetime(1990, 5, 18, tzinfo=timezone.utc), "기준 연도"),
    ({**PROFILE, "birth_date": "1901-05-17"}, NOW, "기준 연도"),
])
def test_preview_requires_an_actual_current_cycle(profile, now, reason):
    chart = service.chart(profile, now)
    intro = chart["premium_intro"]
    assert chart["dayun"]["cycles"] == []
    assert chart["dayun"]["reason"]
    assert chart["time_frame"]["next_change_year"] is None
    assert chart["time_frame"]["annual"]["year"] == 2027
    assert intro["status"] == "unavailable" and intro["paragraphs"] == []
    assert reason in intro["reason"] and intro["basis"] == ""
    assert all(word not in intro["reason"] + chart["dayun"]["reason"] for word in FORBIDDEN)
