"""Compare the print calendar's two local ephemeris sources without the web app."""
import pytest

from hermes_ext.harujido import ephemeris, new_year_monthly
from hermes_ext.harujido.bazi_bridge import BaziInput, calculate_bazi


@pytest.mark.astronomy
def test_de440s_kst_boundaries_match_bridge_fallback(monkeypatch, tmp_path):
    try:
        ephemeris.resources()
    except ephemeris.EphemerisUnavailable:
        pytest.skip("로컬 Skyfield와 검증된 DE440s가 필요합니다.")

    chart = calculate_bazi(BaziInput("2002-09-14", "04:30", gender="female"), reference_date="2027-02-06")
    assert chart.ok
    raw = chart.seun
    assert raw["basis"] == "lichun_and_jieqi_utc_plus_8"
    assert raw["months"][9]["start_date"] == "2027-11-07"
    precise, source = new_year_monthly.solar_month_boundaries(raw)
    assert source == "skyfield-de440s"
    localized = new_year_monthly.localize_seun(raw)
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    fallback, source = new_year_monthly.solar_month_boundaries(raw)
    assert source == "lunar-javascript"
    fallback_localized = new_year_monthly.localize_seun(raw)
    assert len(precise) == len(fallback) == 13
    assert all(abs((a - b).total_seconds()) < 3 for a, b in zip(precise, fallback, strict=True))
    for a, b in zip(localized["months"], fallback_localized["months"], strict=True):
        assert (a["start_date"], a["end_date"]) == (b["start_date"], b["end_date"])
    assert localized["months"][0]["start_kst"] == "2027-02-04 10:46"
    assert localized["months"][9]["start_kst"] == "2027-11-08 00:38"
    assert localized["end_date"] == "2028-02-03"
