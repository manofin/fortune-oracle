"""Fixed-year calendar, dayun transitions and HTTP cache validation."""
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier

import pytest

from test_harujido_web import PROFILE, app, session
from test_harujido_new_year_pdf import pdf
from harujido_web import service, time_frame
from harujido_web.app import _cacheable_chart
from hermes_ext.harujido.bazi_bridge import BaziInput, calculate_bazi

NOW = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
SAMPLE = {**PROFILE, "birth_date": "1992-03-08", "birth_time": "09:15", "gender": "female"}


def test_contacts_cover_all_twelve_day_branches_in_solar_month_order():
    # The first month starts in February, the last in the following January.
    # Check the published month numbers independently of the shared PDF helper.
    for i, branch in enumerate("子丑寅卯辰巳午未申酉戌亥"):
        annual = time_frame.annual_contacts(("甲" if i % 2 == 0 else "乙") + branch)
        assert annual["clash_months"] == [(6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5)[i]]
        assert annual["harmony_months"] == [(1, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2)[i]]


def test_fallback_uses_the_pdfs_kst_calendar_and_contacts(monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    real_localize = time_frame.localize_seun
    localized = []

    def capture(raw):
        report = real_localize(raw)
        localized.append(report)
        return report

    monkeypatch.setattr(time_frame, "localize_seun", capture)
    time_frame._calendar.cache_clear()
    try:
        bundle = pdf.assemble_new_year_report(SAMPLE, allow_partial=True)
        annual = bundle["seun"]["seun"]
        assert (annual["start_date"], annual["end_date"]) == ("2027-02-04", "2028-02-03")
        months = bundle["monthly"]["months"]
        raw = calculate_bazi(BaziInput("2000-01-01"), reference_date="2027-02-06").seun
        assert raw["months"][9]["start_date"] == "2027-11-07"
        assert months[9]["start_kst"] == "2027-11-08 00:38"
        assert months[-1]["start_date"].startswith("2028-01-")
        assert bundle["seun"]["source"] == "lunar-javascript"
        expected = {
            "year": annual["year"], "pillar": annual["pillar"], "pillar_korean": annual["pillar_korean"],
            "clash_months": [m["calendar_month"] for m in months if any(c.kind == "일지 충" for c in m["contacts"])],
            "harmony_months": [m["calendar_month"] for m in months if any(c.kind == "일지 합" for c in m["contacts"])],
        }
        assert expected == {"year": 2027, "pillar": "丁未", "pillar_korean": "정미",
                            "clash_months": [1], "harmony_months": [6]}
        chart = service.chart(SAMPLE, NOW)
        assert chart["time_frame"]["annual"] == expected
        assert len(localized) == 1 and localized[0]["source"] == "lunar-javascript"
        assert localized[0]["months"][9]["start_kst"] == "2027-11-08 00:38"
        assert localized[0]["months"][-1]["start_date"].startswith("2028-01-")
        assert time_frame._calendar.cache_info().misses == 1

        def unexpected_bridge(*args, **kwargs):
            pytest.fail("calendar should be reused across sessions")

        monkeypatch.setattr(time_frame, "calculate_bazi", unexpected_bridge)
        different = service.chart(PROFILE, NOW)
        assert different["time_frame"]["annual"]["clash_months"] == [12]
        assert time_frame._calendar.cache_info().hits == 1
    finally:
        time_frame._calendar.cache_clear()


@pytest.mark.parametrize("now,years,next_year", [
    (datetime(2032, 12, 31, 14, 59, tzinfo=timezone.utc), (2023, 2032), 2033),
    (datetime(2032, 12, 31, 15, tzinfo=timezone.utc), (2033, 2042), 2043),
])
def test_next_dayun_switches_at_the_engine_year_boundary(app, now, years, next_year):
    app.config["NOW"] = now
    client = app.test_client()
    assert client.put("/api/profile", headers=session(client), json=SAMPLE).status_code == 200
    chart = client.get("/api/chart").json
    cycle, = chart["dayun"]["cycles"]
    assert (cycle["start_year"], cycle["end_year"]) == years
    assert chart["time_frame"]["next_change_year"] == next_year
    assert chart["time_frame"]["annual"]["year"] == 2027


def test_annual_keeps_the_year_and_distinguishes_an_unconfirmed_day(app, monkeypatch):
    real_calculate = service.calculate_bazi_from_profile

    def without_day(*args, **kwargs):
        result = real_calculate(*args, **kwargs)
        return replace(result, eight_char={k: v for k, v in result.eight_char.items() if k != "day"})

    monkeypatch.setattr(service, "calculate_bazi_from_profile", without_day)
    client = app.test_client()
    assert client.put("/api/profile", headers=session(client), json={**SAMPLE, "birth_time": ""}).status_code == 200
    chart = client.get("/api/chart").json
    assert chart["time_frame"]["annual"] == {"year": 2027, "pillar": "丁未", "pillar_korean": "정미",
                                             "clash_months": None, "harmony_months": None}


def test_annual_is_projected_before_http_serialization(app, monkeypatch):
    real_annual = service.annual_contacts

    def annual_with_future_fields(pillar):
        return {**real_annual(pillar), "future": {"interpretation": "PRIVATE-ANNUAL-TEXT"}}

    monkeypatch.setattr(service, "annual_contacts", annual_with_future_fields)
    client = app.test_client()
    assert client.put("/api/profile", headers=session(client), json=SAMPLE).status_code == 200
    response = client.get("/api/chart")
    assert response.status_code == 200 and "PRIVATE-ANNUAL-TEXT" not in response.text
    assert response.json["time_frame"]["annual"]["clash_months"] == [1]


@pytest.mark.parametrize("failure", ["missing-calendar", "io-error"])
def test_annual_failure_retries_without_hiding_the_next_dayun(app, monkeypatch, failure):
    real_calculate = time_frame.calculate_bazi
    calls = []

    def calculate(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1 and failure == "io-error":
            raise OSError("synthetic calendar read failure")
        result = real_calculate(*args, **kwargs)
        return replace(result, seun=None) if len(calls) == 1 else result

    monkeypatch.setattr(time_frame, "calculate_bazi", calculate)
    time_frame._calendar.cache_clear()
    try:
        client = app.test_client()
        assert client.put("/api/profile", headers=session(client), json=SAMPLE).status_code == 200
        unavailable = client.get("/api/chart").json
        assert unavailable["time_frame"] == {"next_change_year": 2033, "annual": None}
        assert unavailable["premium_intro"]["status"] == "ready"
        recovered = client.get("/api/chart")
        assert recovered.json["time_frame"]["annual"]["clash_months"] == [1]
        assert client.get("/api/chart").data == recovered.data
        assert len(calls) == 2
    finally:
        time_frame._calendar.cache_clear()


@pytest.mark.parametrize("fail_first", [False, True])
def test_simultaneous_annual_requests_share_one_calculation(monkeypatch, fail_first):
    real_calculate = time_frame.calculate_bazi
    calls = []
    cohort = Barrier(6, timeout=5)

    class WaitingFuture(Future):
        def result(self, timeout=None):
            cohort.wait()
            return super().result(timeout=5)

    def calculate(birth, **kwargs):
        assert birth.birth_date == "2000-01-01"
        calls.append(True)
        if len(calls) == 1:
            # Hold the calculation until the other five calls have joined it.
            cohort.wait()
            if fail_first:
                raise OSError("synthetic calendar read failure")
        return real_calculate(birth, **kwargs)

    monkeypatch.setattr(time_frame, "Future", WaitingFuture)
    monkeypatch.setattr(time_frame, "calculate_bazi", calculate)
    time_frame._calendar.cache_clear()
    try:
        day_pillars = ["己未", "己酉"] * 3
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(time_frame.annual_contacts, day_pillars))
        assert len(calls) == 1
        if fail_first:
            assert results == [None] * 6
        else:
            assert [item["clash_months"] for item in results] == [[1], [3]] * 3

        assert time_frame.annual_contacts("己未")["clash_months"] == [1]
        assert time_frame.annual_contacts("己酉")["clash_months"] == [3]
        assert len(calls) == (2 if fail_first else 1)
        assert time_frame._calendar.cache_info().currsize == 1
    finally:
        time_frame._calendar.cache_clear()


@pytest.mark.parametrize("path,value", [
    (("time_frame",), None),
    (("time_frame",), []),
    (("time_frame", "next_change_year"), True),
    (("time_frame", "next_change_year"), {"future": 2028}),
    (("time_frame", "annual"), None),
    (("time_frame", "annual"), ["丁未"]),
    (("time_frame", "annual", "year"), "2027"),
    (("time_frame", "annual", "pillar"), {"reading": "丁未"}),
    (("time_frame", "annual", "pillar_korean"), "본문"),
    (("time_frame", "annual", "clash_months"), [True]),
    (("time_frame", "annual", "clash_months"), [13]),
    (("time_frame", "annual", "clash_months"), [1, 1]),
    (("time_frame", "annual", "clash_months"), [{"month": 1}]),
    (("time_frame", "annual", "clash_months"), None),
    (("time_frame", "annual", "future"), "PRIVATE"),
    (("premium_intro",), None),
    (("premium_intro",), ["PRIVATE"]),
    (("premium_intro", "paragraphs"), [{"summary": "PRIVATE"}]),
    (("premium_intro", "paragraphs"), ["요약", "PRIVATE"]),
    (("premium_intro", "basis"), "PRIVATE"),
    (("premium_intro", "schema_version"), True),
    (("premium_intro", "rule_version"), "premium-intro-v1"),
    (("premium_intro", "interpretation"), {"text": "PRIVATE"}),
])
def test_cache_rejects_bad_new_sections(valid_chart, path, value):
    chart = deepcopy(valid_chart)
    target = chart
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert _cacheable_chart(chart) is False


@pytest.fixture(scope="module")
def valid_chart():
    chart = service.chart(SAMPLE, NOW)
    assert _cacheable_chart(chart) is True
    return chart
