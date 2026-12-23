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
