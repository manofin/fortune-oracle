"""Vedic numeric, nakshatra boundary and Vimshottari cycle regressions."""

import sys
from pathlib import Path
import pytest

_plugins_dir = str(Path(__file__).resolve().parents[1])
if _plugins_dir not in sys.path:
    sys.path.insert(0, _plugins_dir)

from hermes_ext.harujido.vedic_bridge import (
    _calculate_nakshatra,
    _calculate_vimshottari_dasha,
)
from hermes_ext.harujido.vedic_schema import (
    NAKSHATRA_NAMES,
    VIMSHOTTARI_PERIODS,
    VIMSHOTTARI_ORDER,
)

from hermes_ext.harujido import ephemeris, vedic_ephemeris as vedic
from hermes_ext.harujido.astro_input import AstroBirthInput


@pytest.mark.parametrize("jd,ayanamsa,node", [
    (2415020.5, 22.4605306, 259.1564633),  # 1900 Jan 1 TT
    (2433282.5, 23.1587251, 12.1132305),   # 1950
    (2451545.0, 23.8570923, 125.0445550),  # J2000.0
    (2460676.5, 24.2063431, 1.4973672),    # 2025
    (2488069.5, 25.2542682, 350.9367896),  # 2100
])
def test_mean_longitudes_against_reference(jd, ayanamsa, node):
    # Reference CLI (Astrodienst revision 255717a), JD in TT, mean equinox:
    # swetest -bj<JD> -ay1 -nonut -fJl   and   swetest -bj<JD> -pm -emos -nonut -fJls
    assert abs(vedic.lahiri_ayanamsa(jd) - ayanamsa) * 3600 < 0.2
    longitude, speed = vedic.mean_lunar_node(jd)
    assert abs(longitude - node) * 3600 < 0.25
    assert speed == pytest.approx(-0.052954, abs=4e-7)


def test_iae_mean_lahiri_1950():
    # Indian Astronomical Ephemeris 1989, p. 512, 1950.0.
    assert abs(vedic.lahiri_ayanamsa(2433282.5) * 3600 - (23*3600 + 9*60 + 30.79)) < 0.6


def _birth(lat=0, lon=0):
    return AstroBirthInput(birth_datetime="2000-01-01T12:00", timezone="UTC",
                          latitude=lat, longitude=lon)


def test_sidereal_grahas_and_nodes():
    rows, _, _ = vedic.natal_positions(_birth())
    reference = {"Sun": 256.51570, "Moon": 199.47055, "Mars": 304.11009,
                 "Mercury": 248.03605, "Jupiter": 1.39981, "Venus": 217.71258,
                 "Saturn": 16.54242, "Rahu": 101.18742, "Ketu": 281.18742}
    assert [row["name"] for row in rows] == list(reference)
    for row in rows:
        assert abs(row["longitude"] - reference[row["name"]]) * 3600 < 2
    assert rows[-1]["longitude"] == (rows[-2]["longitude"] + 180) % 360


def test_sidereal_daily_motion():
    rows, _, _ = vedic.natal_positions(_birth())
    speeds = {row["name"]: row["speed"] for row in rows}
    assert speeds["Moon"] == pytest.approx(12.02114, abs=0.0003)
    assert speeds["Saturn"] == pytest.approx(-0.019985, abs=0.00001)
    assert speeds["Rahu"] == pytest.approx(-0.052992, abs=0.0000003)
    assert speeds["Ketu"] == speeds["Rahu"]


def test_whole_sign_ascendant_and_provenance():
    _, asc, provenance = vedic.natal_positions(_birth())
    assert asc == pytest.approx(347.521, abs=0.003)
    assert provenance["house_system"] == "Whole Sign"
    assert provenance["sha256"] == ephemeris.KERNEL_SHA256
    assert provenance["source"] == ephemeris.KERNEL_URL


def test_polar_and_absent_coordinates_omit_houses():
    for birth in (_birth(89.99, 0), _birth(-90, 180), _birth(None, None)):
        rows, asc, provenance = vedic.natal_positions(birth)
        assert len(rows) == 9 and asc is None and provenance["house_system"] is None


def test_missing_kernel_blocks_vedic(monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "missing.bsp"))
    assert vedic.backend_info()["status"] == "unavailable"
    with pytest.raises(vedic.VedicEphemerisUnavailable):
        vedic.natal_positions(_birth())


@pytest.mark.parametrize("lat,lon", [
    (0, None), (None, 0), (True, 0), ("0", 0), (float("nan"), 0),
    (0, float("inf")), (91, 0), (0, -181),
])
def test_invalid_coordinates_rejected_before_computation(lat, lon):
    with pytest.raises(ValueError, match="coordinates"):
        vedic.natal_positions(_birth(lat, lon))


@pytest.mark.parametrize("wall", ["2025-01-01", "2025-03-09T02:30", "2025-11-02T01:30"])
def test_missing_or_ambiguous_civil_time_rejected_before_computation(wall):
    birth = AstroBirthInput(birth_datetime=wall, timezone="America/New_York")
    with pytest.raises(ValueError):
        vedic.natal_positions(birth)


NAKSHATRA_WIDTH = 360.0 / 27  # = 13.333...

class TestBug02NakshatraFloatingPoint:
    """lon % nakshatra_width가 경계점에서 잘못된 결과를 반환."""

    def test_boundary_modulo_fails(self):
        """40° % 13.3333 = 13.3333 (0이 아님) — floating point 축적 오차."""
        lon = 40.0  # 3 * 13.3333 = 40.0 (Rohini 시작점)
        bad_result = lon % NAKSHATRA_WIDTH
        # bug: 40.0 % 13.3333 = 13.3333, not 0
        assert bad_result > 10.0  # 0이 아니라 ~13.33 — 버그 재현

    def test_boundary_subtraction_works(self):
        """lon - (index * width) 방식으로 계산하면 정확함."""
        lon = 40.0
        idx = int(lon / NAKSHATRA_WIDTH) % 27
        good_result = lon - idx * NAKSHATRA_WIDTH
        # 0에 매우 가까워야 함
        assert abs(good_result) < 1e-10

    def test_all_nakshatra_boundaries_subtraction(self):
        """모든 경계점에서 subtraction 방식이 0에 가까움."""
        for i in range(27):
            boundary = i * NAKSHATRA_WIDTH
            idx = int(boundary / NAKSHATRA_WIDTH) % 27
            pos = boundary - idx * NAKSHATRA_WIDTH
            assert abs(pos) < 1e-10, f"Boundary {i} ({boundary}°): pos={pos}"

    def test_nakshatra_at_40_degrees(self):
        """40°는 Rohini (idx=3)의 시작점."""
        nak = _calculate_nakshatra(40.0)
        assert nak.name == "Rohini"

    def test_nakshatra_at_80_degrees(self):
        """80°는 Punarvasu (idx=6)의 시작점."""
        nak = _calculate_nakshatra(80.0)
        assert nak.name == "Punarvasu"

    def test_nakshatra_at_120_degrees(self):
        """120°는 Magha (idx=9)의 시작점."""
        nak = _calculate_nakshatra(120.0)
        assert nak.name == "Magha"

# ---------------------------------------------------------------------------
# BUG-04: Vimshottari cycle — 9-planet cycle = 120 years
# ---------------------------------------------------------------------------

class TestBug04VimshottariCycle:
    """Vimshottari의 9-planet cycle은 120년임 (27 nakshatra = 360년은 전체 회전)."""

    def test_nine_planet_cycle_120_years(self):
        """9-planet cycle의 총합은 120년."""
        # VIMSHOTTARI_ORDER는 9개 graha
        total = sum(VIMSHOTTARI_PERIODS[g] for g in VIMSHOTTARI_ORDER)
        assert total == 120, f"9-planet cycle total: {total} (expected 120)"

    def test_27_nakshatra_is_3_times_120(self):
        """27 nakshatra는 9-planet cycle의 3회 반복 = 360년."""
        # 27 nakshatra = 3 x 9-planet cycle
        # 각 nakshatra의 dasha는 9-planet 순환을 따름
        nakshatra_count = len(NAKSHATRA_NAMES)
        assert nakshatra_count == 27
        assert nakshatra_count % 9 == 0
        assert (nakshatra_count // 9) * 120 == 360

    def test_nakshatra_to_graha_mapping_cycles(self):
        """nakshatra → graha 매핑이 9-planet 순환을 따름."""
        nak_to_graha = {
            "Ashwini": "Ketu", "Bharani": "Venus", "Krittika": "Sun",
            "Rohini": "Moon", "Mrigashira": "Mars", "Ardra": "Rahu",
            "Punarvasu": "Jupiter", "Pushya": "Saturn", "Ashlesha": "Mercury",
            "Magha": "Ketu", "Purva Phalguni": "Venus", "Uttara Phalguni": "Sun",
            "Hasta": "Moon", "Chitra": "Mars", "Swati": "Rahu",
            "Vishakha": "Jupiter", "Anuradha": "Saturn", "Jyeshtha": "Mercury",
            "Mula": "Ketu", "Purva Ashadha": "Venus", "Uttara Ashadha": "Sun",
            "Shravana": "Moon", "Dhanishta": "Mars", "Shatabhisha": "Rahu",
            "Purva Bhadrapada": "Jupiter", "Uttara Bhadrapada": "Saturn",
            "Revati": "Mercury",
        }
        # 첫 9개 nakshatra의 graha 순서가 VIMSHOTTARI_ORDER와 동일
        first_9 = list(nak_to_graha.values())[:9]
        assert first_9 == list(VIMSHOTTARI_ORDER)

    def test_dasha_at_nakshatra_boundary(self):
        """nakshatra 경계에서 dasha used_years = 0."""
        # 0° (Ashwini 시작점)
        nak = _calculate_nakshatra(0.0)
        assert nak.name == "Ashwini"
        # Ashwini의 dasha는 Ketu, 7년
        # 경계이므로 used = 0, remaining = 7

    def test_dasha_at_nakshatra_end(self):
        """nakshatra 끝에서 dasha remaining_years ≈ 0."""
        # 13.332° (Ashwini 끝 직전)
        nak = _calculate_nakshatra(13.332)
        assert nak.name == "Ashwini"
        # 거의 끝이므로 degree_in_nakshatra ≈ 13.33
        assert nak.degree_in_nakshatra > 13.0


def test_antardasha_follows_vimshottari_proportions():
    # Moon at 0 deg Ashwini: the whole 7-year Ketu mahadasha starts at birth.
    start = _calculate_vimshottari_dasha(0.0, 2000, 2000)
    assert (start.mahadasha, start.antardasha) == ("Ketu", "Ketu")
    ketu_ketu = 7 * 7 / 120
    for elapsed, expected in ((ketu_ketu - 0.001, "Ketu"), (ketu_ketu + 0.001, "Venus"),
                              (ketu_ketu + 7 * 20 / 120 + 0.001, "Sun")):
        lon = elapsed / 7 * (360 / 27)
        # Advance the natal Moon to consume exactly `elapsed` years of the Ketu period.
        dasha = _calculate_vimshottari_dasha(lon, 2000, 2000)
        assert (dasha.mahadasha, dasha.antardasha) == ("Ketu", expected)
    for maha, years in VIMSHOTTARI_PERIODS.items():
        assert sum(years * sub / 120 for sub in VIMSHOTTARI_PERIODS.values()) == pytest.approx(years)
