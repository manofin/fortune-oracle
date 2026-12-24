import pytest
from test_harujido_web import PROFILE
from harujido_web import service
from hermes_ext.harujido.ziwei_solar import historical_dst_notice, resolve_ziwei_birth_clock


@pytest.mark.parametrize("options", [{}, {"use_true_solar_time": True},
    dict(use_true_solar_time=True, longitude=127, birth_time_precision="approximate")])
def test_civil(options):
    clock = resolve_ziwei_birth_clock("1988-07-01", "00:05", **options)
    assert not clock["applied"]
    assert (clock["effective_birth_date"], clock["effective_birth_time"]) == ("1988-07-01", "00:05")


def test_dst():
    for year in (1949, 1960, 1987, 1988):
        assert historical_dst_notice(f"{year}-07-01", "12:00")["daylight_saving_minutes"] == 60
    assert historical_dst_notice("2020-07-01", "12:00") is None
    assert historical_dst_notice("2020-07-01", "12:00", "America/New_York")
    with pytest.raises(ValueError):
        resolve_ziwei_birth_clock("2020-11-01", "01:30", timezone_name="America/New_York",
                                  longitude=-74, use_true_solar_time=True)


def test_service(monkeypatch):
    calls = []
    calculate = service.calculate_ziwei_chart

    def capture(**kwargs):
        calls.append(kwargs)
        return calculate(**kwargs)

    internal = {}
    project = service.free_ziwei

    def capture_report(report):
        internal.update(report)
        return project(report)

    monkeypatch.setattr(service, "free_ziwei", capture_report)
    monkeypatch.setattr(service, "calculate_ziwei_chart", capture)
    clock = resolve_ziwei_birth_clock("1988-07-01", "00:05", longitude=127, use_true_solar_time=True)
    assert clock["day_offset"] == -1 and clock["solar_correction"]["daylight_saving_minutes"] == 60
    chart = service.chart(dict(PROFILE, birth_date="1988-07-01", birth_time="00:05", timezone="Asia/Seoul",
                               use_true_solar_time=True, solar_longitude=127))
    assert calls[0]["birth_date"] == "1988-06-30"
    assert calls[0]["birth_time"] == clock["effective_birth_time"]
    assert "true_solar_time" in chart["ziwei"]["basis"]
    assert "서머타임" in chart["ziwei"]["basis"]
    assert internal["limits"][:3] == chart["ziwei"]["limits"][:3]
    assert "당시 서머타임을 반영했습니다." in chart["ziwei"]["limits"][2]
    assert "(1시간)" not in str(chart["ziwei"]["limits"])
    assert "적용하지 않았습니다" not in str(chart["ziwei"]["limits"])


@pytest.mark.parametrize("civil,precision,day,solar,expected", [
    ("23:45", "exact", "2020-07-01", "23:15", "2020-07-02"),
    ("00:15", "exact", "2020-06-30", "23:45", "2020-07-01"),
    ("00:15", "approximate", "2020-07-01", "00:15", "2020-07-01"),
])
def test_solar_clock_then_late_zi(civil, precision, day, solar, expected):
    clock = resolve_ziwei_birth_clock("2020-07-01", civil, longitude=128.5,
                                      use_true_solar_time=True, birth_time_precision=precision)
    assert (clock["effective_birth_date"], clock["effective_birth_time"]) == (day, solar)
    facts = service.calculate_ziwei_chart(clock["effective_birth_date"], clock["effective_birth_time"],
                                          "female", target_date="2027-03-01")
    assert facts["late_zi_rolled_over"] is solar.startswith("23:")
    assert facts["effective_solar_date"] == expected
    assert facts["horoscope"]["yearly"] and facts["horoscope"]["monthly"]
    assert len(facts["palace_extras"]) == 12


def test_dst_notice_precedes_solar_adjustment():
    clock = resolve_ziwei_birth_clock("1988-07-01", "00:15", longitude=127, use_true_solar_time=True)
    assert clock["dst_notice"] == historical_dst_notice("1988-07-01", "00:15")
    assert "서머타임" in clock["dst_notice"]["message"]
    facts = service.calculate_ziwei_chart(clock["effective_birth_date"], clock["effective_birth_time"], "female")
    assert facts["effective_solar_date"] == "1988-06-30"


@pytest.mark.parametrize("longitude", [True, 999, -181, "127", float("nan"), float("inf")])
def test_invalid_longitude_is_rejected_when_enabled(longitude):
    with pytest.raises(ValueError):
        resolve_ziwei_birth_clock("2020-07-01", "12:00", longitude=longitude, use_true_solar_time=True)


_CHART_IDENTITY_FIELDS = (
    "effective_solar_date", "solar", "lunar", "ming_gong",
    "body_palace", "wuxing_ju", "stars", "aux_stars", "sihua",
)


@pytest.mark.parametrize(
    "birth_date, birth_time, tz, longitude, expected_date, expected_time, "
    "day_offset, expected_solar_date, late_zi, canonical_time",
    [
        # Ported from Renhuai123/ziwei-doushu scripts/regression/form-true-solar-day.test.ts (MIT),
        # 2000-01-31 UTC+8 (EoT approx -13m); our Ziwei late-zi default advances 23:00-23:59 to next day.
        ("2000-01-31", "23:30", "Asia/Shanghai", 120.0,  "2000-01-31", "23:16",  0, "2000-02-01", True,  "00:00"),
        ("2000-01-31", "00:30", "Asia/Shanghai", 120.0,  "2000-01-31", "00:17",  0, "2000-01-31", False, "00:00"),
        ("2000-01-31", "23:30", "Asia/Shanghai", 100.0,  "2000-01-31", "21:56",  0, "2000-01-31", False, "22:00"),
        ("2000-01-31", "22:30", "Asia/Shanghai", 135.0,  "2000-01-31", "23:16",  0, "2000-02-01", True,  "00:00"),
        ("2000-01-31", "00:30", "Asia/Shanghai",  80.0,  "2000-01-30", "21:37", -1, "2000-01-30", False, "22:00"),
        ("2000-01-31", "23:50", "Asia/Shanghai", 130.0,  "2000-02-01", "00:16",  1, "2000-02-01", False, "00:00"),
        # Korean longitude boundary pair (Asia/Seoul UTC+9, standard meridian 135E, EoT approx -13m):
        # Seoul 126.98E at 23:40 KST -> 22:54 same-day Hai; Busan 129.08E -> 23:03 late-zi next-day Zi.
        ("2000-01-31", "23:40", "Asia/Seoul",    126.98, "2000-01-31", "22:54",  0, "2000-01-31", False, "22:00"),
        ("2000-01-31", "23:40", "Asia/Seoul",    129.08, "2000-01-31", "23:03",  0, "2000-02-01", True,  "00:00"),
    ],
)
def test_true_solar_day_rollover_regression_utc8_and_korea(
    birth_date, birth_time, tz, longitude, expected_date, expected_time,
    day_offset, expected_solar_date, late_zi, canonical_time,
):
    clock = resolve_ziwei_birth_clock(
        birth_date, birth_time, timezone_name=tz, longitude=longitude, use_true_solar_time=True,
    )
    assert clock["applied"] is True
    assert clock["day_offset"] == day_offset
    assert (clock["effective_birth_date"], clock["effective_birth_time"]) == (expected_date, expected_time)
    assert clock["solar_correction"]["equation_of_time_minutes"] == pytest.approx(-13.0, abs=0.25)

    facts = service.calculate_ziwei_chart(clock["effective_birth_date"], clock["effective_birth_time"], "male")
    canonical = service.calculate_ziwei_chart(expected_solar_date, canonical_time, "male")
    assert facts["ok"] is True and canonical["ok"] is True
    assert facts["effective_solar_date"] == expected_solar_date
    assert facts["late_zi_rolled_over"] is late_zi
    assert {k: facts[k] for k in _CHART_IDENTITY_FIELDS} == {k: canonical[k] for k in _CHART_IDENTITY_FIELDS}


@pytest.mark.parametrize("birth_time", [None, ""])
def test_unknown_time_does_not_roll_over_true_solar_day(birth_time):
    clock = resolve_ziwei_birth_clock(
        "2000-01-31", birth_time, timezone_name="Asia/Shanghai", longitude=100.0, use_true_solar_time=True,
    )
    assert clock["applied"] is False
    assert clock["day_offset"] == 0
    assert clock["effective_birth_date"] == "2000-01-31"
    assert clock["effective_birth_time"] == birth_time


@pytest.mark.parametrize("longitude", [-180, 0, 116.4, 120, 180])
def test_valid_longitudes_are_accepted_when_enabled(longitude):
    clock = resolve_ziwei_birth_clock(
        "2000-01-31", "08:00", timezone_name="Asia/Shanghai", longitude=longitude, use_true_solar_time=True,
    )
    assert clock["applied"] is True
    assert clock["solar_correction"]["longitude"] == longitude
