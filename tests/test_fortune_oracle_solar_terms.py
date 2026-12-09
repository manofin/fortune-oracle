"""Solar-term definitions, DE440s longitude crossings and civil-time boundaries."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
import sys
from threading import Barrier
from timeit import repeat
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
from hermes_ext.fortune_oracle import ephemeris, solar_terms


def test_solar_term_names_longitudes_and_jie_flags():
    korean = "춘분 청명 곡우 입하 소만 망종 하지 소서 대서 입추 처서 백로 추분 한로 상강 입동 소설 대설 동지 소한 대한 입춘 우수 경칩"
    hanja = "春分 清明 穀雨 立夏 小滿 芒種 夏至 小暑 大暑 立秋 處暑 白露 秋分 寒露 霜降 立冬 小雪 大雪 冬至 小寒 大寒 立春 雨水 驚蟄"
    terms = solar_terms.SOLAR_TERMS
    assert isinstance(terms, tuple)
    assert [term.korean for term in terms] == korean.split()
    assert [term.hanja for term in terms] == hanja.split()
    assert [term.longitude for term in terms] == list(range(0, 360, 15))
    assert [term.is_jie for term in terms] == [False, True] * 12
    with pytest.raises(AttributeError):
        terms[0].longitude = 360


def test_solar_term_provenance_identifies_the_rules_and_kernel():
    provenance = solar_terms.solar_term_provenance()
    assert provenance["source"] == "skyfield-de440s"
    assert provenance["schema_version"] == solar_terms.SCHEMA_VERSION == 1
    assert provenance["rule_version"] == solar_terms.RULE_VERSION == "skyfield-solar-terms-v1"
    assert provenance["kernel"] == "DE440s"
    assert provenance["sha256"] == ephemeris.KERNEL_SHA256


def test_missing_kernel_reports_the_ephemeris_blocker(tmp_path, monkeypatch):
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path / "missing.bsp"))
    with pytest.raises(ephemeris.EphemerisUnavailable) as error:
        solar_terms.solar_terms_for_year(2026)
    assert str(error.value) == "JPL DE440s is not provisioned"


def test_current_term_requires_an_aware_datetime():
    with pytest.raises(ValueError):
        solar_terms.current_solar_term(datetime(2026, 2, 4, 5, 2))


def test_invalid_year_or_longitude_is_rejected_before_loading_skyfield():
    for year in (1849, 2150, 2026.5, True):
        with pytest.raises(ValueError):
            solar_terms.solar_terms_for_year(year)
    for longitude in (-15, 11, 360, True):
        with pytest.raises(ValueError):
            solar_terms.find_solar_term_instant(2026, longitude)


@pytest.mark.astronomy
def test_all_terms_cross_the_apparent_solar_longitude_within_one_second():
    from skyfield.framelib import ecliptic_frame

    # Gregorian dates in Korea, from KASI's annual 24절기 tables:
    # https://astro.kasi.re.kr/kor/life/post/calendarData?year=2024 (also 2025–2027).
    kasi_dates = {
        2024: ("01-06 01-20 02-04 02-19 03-05 03-20 04-04 04-19 05-05 05-20 06-05 06-21 "
               "07-06 07-22 08-07 08-22 09-07 09-22 10-08 10-23 11-07 11-22 12-07 12-21"),
        2025: ("01-05 01-20 02-03 02-18 03-05 03-20 04-04 04-20 05-05 05-21 06-05 06-21 "
               "07-07 07-22 08-07 08-23 09-07 09-23 10-08 10-23 11-07 11-22 12-07 12-22"),
        2026: ("01-05 01-20 02-04 02-19 03-05 03-20 04-05 04-20 05-05 05-21 06-06 06-21 "
               "07-07 07-23 08-07 08-23 09-07 09-23 10-08 10-23 11-07 11-22 12-07 12-22"),
        2027: ("01-05 01-20 02-04 02-19 03-06 03-21 04-05 04-20 05-06 05-21 06-06 06-21 "
               "07-07 07-23 08-08 08-23 09-08 09-23 10-08 10-24 11-08 11-22 12-07 12-22"),
    }
    kernel, ts = ephemeris.resources()
    for year, dates in kasi_dates.items():
        events = solar_terms.solar_terms_for_year(year)
        assert len(events) == 24
        assert [event.term.longitude for event in events] == [(285 + 15 * i) % 360 for i in range(24)]
        instants = [event.instant for event in events]
        assert [t.strftime("%m-%d") for t in instants] == dates.split()
        assert all(t.year == year and t.utcoffset() == timedelta(hours=9) for t in instants)
        assert all(first < second for first, second in zip(instants, instants[1:]))

        # At the Sun's apparent speed, 0.001 degrees alone would allow over a
        # minute of timing error. Observe both sides of each root independently.
        for offset in (-0.5, 0, 0.5):
            times = ts.from_datetimes([t + timedelta(seconds=offset) for t in instants])
            sun = kernel["earth"].at(times).observe(kernel["sun"]).apparent()
            _, longitudes, _ = sun.frame_latlon(ecliptic_frame)
            for event, degrees in zip(events, longitudes.degrees):
                error = (degrees - event.term.longitude + 180) % 360 - 180
                assert abs(error) < 0.001, (event, degrees)
                if offset:
                    assert offset * error > 0, (event, offset, degrees)


@pytest.mark.astronomy
def test_published_2026_term_times():
    # KASI, 2026 calendar data, KST rounded to the nearest minute.
    # https://astro.kasi.re.kr/kor/life/post/calendarData?year=2026
    kst = ZoneInfo("Asia/Seoul")
    for longitude, reference in (
        (315, datetime(2026, 2, 4, 5, 2, tzinfo=kst)),
        (255, datetime(2026, 12, 7, 11, 53, tzinfo=kst)),
    ):
        actual = solar_terms.find_solar_term_instant(2026, longitude)
        assert abs(actual - reference) <= timedelta(seconds=30)


@pytest.mark.astronomy
def test_current_term_boundaries_and_timezones():
    kst_events = solar_terms.solar_terms_for_year(2026)
    utc_events = solar_terms.solar_terms_for_year(2026, tz="UTC")
    assert kst_events == utc_events
    assert all(event.instant.utcoffset() == timedelta(0) for event in utc_events)
    microsecond = timedelta(microseconds=1)
    winter_solstice = solar_terms.solar_terms_for_year(2025)[-1]
    assert solar_terms.current_solar_term(datetime(2026, 1, 1, tzinfo=timezone.utc)) == winter_solstice
    for previous, event in zip((winter_solstice, *kst_events), kst_events):
        assert solar_terms.current_solar_term(event.instant - microsecond) == previous
        assert solar_terms.current_solar_term(event.instant) == event
        assert solar_terms.current_solar_term(event.instant + microsecond) == event

    # In Newfoundland the 2021 start of winter occurred in the second 01:00
    # hour. The very same wall time in the first hour still belonged to Frost's Descent.
    start_of_winter = solar_terms.find_solar_term_instant(2021, 225, tz=ZoneInfo("America/St_Johns"))
    assert start_of_winter.fold == 1
    assert solar_terms.current_solar_term(start_of_winter.replace(fold=0)).term.korean == "상강"
    current = solar_terms.current_solar_term(start_of_winter)
    assert current.term.korean == "입동"
    assert current.instant.tzinfo == start_of_winter.tzinfo
    assert current.instant.fold == 1

    first_known = solar_terms.solar_terms_for_year(1850)[0]
    with pytest.raises(ValueError, match="solstice predates DE440s"):
        solar_terms.current_solar_term(first_known.instant - microsecond)
    assert solar_terms.current_solar_term(first_known.instant) == first_known


@pytest.mark.astronomy
def test_concurrent_year_lookups_and_warm_cache_speed():
    years = [2030, 2031] * 4
    start = Barrier(len(years))

    def lookup(year):
        start.wait(timeout=10)
        return solar_terms.solar_terms_for_year(year)

    with ThreadPoolExecutor(max_workers=len(years)) as executor:
        tables = list(executor.map(lookup, years))
    for year, table in zip(years, tables):
        assert isinstance(table, tuple)
        assert len(table) == 24
        assert all(event.instant.year == year for event in table)
        assert table == solar_terms.solar_terms_for_year(year)
    with pytest.raises(AttributeError):
        tables[0][0].instant = None

    runs = repeat(lambda: solar_terms.solar_terms_for_year(2030), repeat=5, number=100)
    assert median(runs) / 100 < 0.001
