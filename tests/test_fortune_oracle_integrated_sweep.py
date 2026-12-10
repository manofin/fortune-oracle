"""One live five-engine calculation per shichen and gender, over ten natal year stems."""
import pytest

from hermes_ext.fortune_oracle.integrated_report import build_integrated_report
from integrated_invariants import assert_report_grid, record_adapter_facts
from integrated_sihua import NATAL_SIHUA, assert_iztro_sihua

# Each pair lies after its lunar new year. Vary the season within each pair,
# and pin the stem independently of the two astronomy and three calendar engines.
YEARS = (
    (2000, "庚", "03-12", "05-12"), (2001, "辛", "06-13", "08-13"),
    (2002, "壬", "09-14", "11-14"), (2003, "癸", "12-15", "02-15"),
    (2004, "甲", "03-16", "05-16"), (2005, "乙", "06-17", "08-17"),
    (2006, "丙", "09-18", "11-18"), (2007, "丁", "12-19", "02-19"),
    (2008, "戊", "03-20", "05-20"), (2009, "己", "06-21", "08-21"),
    (2000, "庚", "09-22", "11-22"), (2001, "辛", "12-23", "02-23"),
)


@pytest.mark.parametrize("gender", ["female", "male"])
@pytest.mark.parametrize("shichen", range(12), ids=list("子丑寅卯辰巳午未申酉戌亥"))
def test_live_twenty_cells(shichen, gender):
    assert {stem for _, stem, _, _ in YEARS} == set(NATAL_SIHUA)
    year, stem, first, second = YEARS[shichen]
    day = first if gender == "female" else second
    profile = dict(birth_date=f"{year}-{day}", birth_time=f"{shichen * 2:02}:30", gender=gender,
                   timezone="Asia/Seoul", latitude=36.0, longitude=127.0)
    result = build_integrated_report(profile)
    assert_report_grid(result)
    assert_iztro_sihua(stem, result)
    if year == 2002 and gender == "female":
        evidence = [e["id"] for e in result["evidence"]]
        assert any(e.startswith("ziwei.borrowed_ming_") for e in evidence)
        assert sum(e.startswith("bazi.elements_") for e in evidence) > 1


@pytest.mark.parametrize("day,clock,anchor,expected", [
    ("2000-03-20", "07:34", "western.sun", "열대황도 물고기자리 29.99…°"),
    ("2000-04-11", "16:44", "vedic.moon", "항성황도 Mithuna 29.99…°"),
])
def test_live_sign_cusps(day, clock, anchor, expected):
    result = build_integrated_report(dict(birth_date=day, birth_time=clock, gender="male",
                                          timezone="UTC", latitude=0.0, longitude=0.0))
    assert_report_grid(result)
    assert_iztro_sihua("庚", result)
    assert next(e["value"] for e in result["evidence"] if e["id"] == anchor) == expected


@pytest.mark.parametrize("clock,term,year,month", [
    ("03:20", "大寒", "癸卯", "乙丑"), ("03:35", "立春", "甲辰", "丙寅"),
])
def test_lichun_crossing_in_new_york(monkeypatch, clock, term, year, month):
    cards = record_adapter_facts(monkeypatch)
    result = build_integrated_report(dict(birth_date="2024-02-04", birth_time=clock, gender="female",
                                          timezone="America/New_York", latitude=40.7, longitude=-74.0))
    assert_report_grid(result)
    assert_iztro_sihua("癸", result)  # Still before the lunar new year on both sides of 立春.
    assert cards["bazi"]["eight_char"] == dict(year=year, month=month, day="戊戌", time="甲寅")
    assert cards["qimen"]["four_pillars"] == dict(year=year, month=month, day="戊戌", hour="甲寅")
    assert cards["qimen"]["jie_qi"] == term


def test_true_solar_bazi_and_civil_qimen_either_side_of_midnight(monkeypatch):
    cards = record_adapter_facts(monkeypatch)
    result = build_integrated_report(dict(birth_date="2024-02-10", birth_time="00:10", gender="male",
                                          timezone="Asia/Seoul", latitude=36.0, longitude=126.98,
                                          use_true_solar_time=True, solar_longitude=126.98))
    assert_report_grid(result)
    assert_iztro_sihua("甲", result)
    assert cards["bazi"]["time_basis"]["true_solar_time"] is True
    assert cards["bazi"]["eight_char"]["day"] == "癸卯"
    assert cards["qimen"]["four_pillars_source"] == "local-civil"
    assert cards["qimen"]["four_pillars"]["day"] == "甲辰"
