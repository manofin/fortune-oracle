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

    monkeypatch.setattr(service, "calculate_ziwei_chart", capture)
    clock = resolve_ziwei_birth_clock("1988-07-01", "00:05", longitude=127, use_true_solar_time=True)
    assert clock["day_offset"] == -1 and clock["solar_correction"]["daylight_saving_minutes"] == 60
    chart = service.chart(dict(PROFILE, birth_date="1988-07-01", birth_time="00:05", timezone="Asia/Seoul",
                               use_true_solar_time=True, solar_longitude=127))
    assert calls[0]["birth_date"] == "1988-06-30"
    assert calls[0]["birth_time"] == clock["effective_birth_time"]
    assert "true_solar_time" in chart["ziwei"]["basis"]
    assert "서머타임" in chart["ziwei"]["basis"]
