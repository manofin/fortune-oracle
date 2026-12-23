"""Exercise the public question-time bridge and its Chai Bu chart contract."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Barrier
from types import ModuleType

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from hermes_ext.harujido import ephemeris, qimen_chaibu
from hermes_ext.harujido.qimen_bridge import bridge_available, calculate_qimen
from hermes_ext.harujido.qimen_interpreter import format_qimen_at
from hermes_ext.harujido.qimen_schema import (
    EIGHT_PALACES,
    PALACE_GRID,
    QIMEN_DISCLAIMER,
    QimenChart,
    QimenPalace,
    QimenQuery,
    QimenResult,
)
from hermes_ext.harujido.solar_terms import SOLAR_TERMS, SolarTermInstant


# --- Schema tests ---

def test_qimen_query_valid():
    q = QimenQuery(2026, 5, 28, 12, 30)
    assert q.validate() is None


def test_qimen_query_invalid_year():
    q = QimenQuery(1800, 5, 28, 12, 30)
    assert q.validate() is not None


def test_qimen_query_invalid_hour():
    q = QimenQuery(2026, 5, 28, 25, 30)
    assert q.validate() is not None


def test_qimen_query_invalid_month():
    q = QimenQuery(2026, 13, 28, 12, 30)
    assert q.validate() is not None


def test_qimen_result_error_factory():
    r = QimenResult.error("TEST", "test error")
    assert r.ok is False
    assert r.error_code == "TEST"
    assert r.message == "test error"
    assert r.disclaimer == QIMEN_DISCLAIMER


def test_qimen_chart_get_palace():
    chart = QimenChart(
        palaces={"坎": QimenPalace(palace_name="坎", sky_stem="戊")}
    )
    p = chart.get_palace("坎")
    assert p is not None
    assert p.sky_stem == "戊"
    assert chart.get_palace("離") is None


def test_palace_grid_structure():
    assert len(PALACE_GRID) == 3
    assert len(PALACE_GRID[0]) == 3
    # Check corners
    assert PALACE_GRID[0][0] == "巽"
    assert PALACE_GRID[1][1] == "中"
    assert PALACE_GRID[2][2] == "乾"


def test_eight_palaces():
    assert "巽" in EIGHT_PALACES
    assert "離" in EIGHT_PALACES
    assert "中" not in EIGHT_PALACES  # 중앙은 팔괘에 포함 안됨


# Pillars of the synthetic QMV1-01 question in the golden fixture.
PILLARS = {"year": "癸卯", "month": "乙丑", "day": "戊戌", "hour": "庚申"}


@pytest.fixture
def dahan(monkeypatch):
    # Pin just the astronomical observation. The civil-clock and board rules
    # still run in the core profile, which has no local Skyfield or DE440s.
    term = next(term for term in SOLAR_TERMS if term.hanja == "大寒")
    monkeypatch.setattr(qimen_chaibu, "current_solar_term",
                        lambda local: SolarTermInstant(term, local.replace(month=1, day=20)))


def assert_golden_chart(result, pillars_source):
    assert result.ok, (result.error_code, result.message)
    chart = result.chart
    assert chart is not None
    assert chart.rule_version == "qimen-chaibu-v1"
    assert chart.solar_term_source == "skyfield-de440s"
    assert chart.method == "拆補"
    assert (chart.ju_day, chart.pai_ju, chart.jie_qi) == ("戊癸日", "陽遁三局上元", "大寒")
    assert chart.four_pillars == PILLARS
    assert chart.four_pillars_source == pillars_source
    assert all(pillar in chart.ganzhi for pillar in PILLARS.values())
    assert (chart.xun_shou, chart.zhi_fu_stem, chart.tian_yi) == ("甲寅", "癸", "天禽")
    assert (chart.zhi_fu_star, chart.zhi_fu_palace) == ("天任", 2)
    assert (chart.zhi_shi_door, chart.zhi_shi_palace) == ("生門", 2)
    assert chart.horse_star == {"時馬": "寅", "宮": "8"}
    assert chart.void_branches == ["子", "丑"] and chart.void_palaces == [1, 8]
    assert all(branch in chart.xun_kong for branch in chart.void_branches)

    board = qimen_chaibu.calculate_qimen_board(
        jie_qi="大寒", **{name + "_pillar": pillar for name, pillar in PILLARS.items()}
    )
    assert chart.geju is not None
    assert chart.geju.formations == qimen_chaibu.detect_qimen_formations(board)
    assert len(chart.palaces) == len(chart.palace_list()) == 9
    for number, trigram in enumerate("坎坤震巽中乾兌艮離", 1):
        palace = chart.get_palace(number)
        assert palace is not None
        assert palace is chart.get_palace(trigram)
        assert (palace.palace_num, palace.palace_name) == (number, trigram)
        expected = board["palaces"][str(number)]
        for field in ("earth_stem", "heaven_stem", "door", "star", "deity",
                      "attached_earth_stem", "attached_heaven_stem"):
            assert getattr(palace, field) == expected[field], (number, field)
        assert palace.earth_stem
        assert (palace.sky_stem, palace.god) == (palace.heaven_stem, palace.deity)
        wheels = (palace.heaven_stem, palace.door, palace.star, palace.deity)
        if number == 5:
            # The rotating layers of the center are hosted outside it.
            assert wheels == (None, None, None, None)
        else:
            assert all(wheels), number
        assert palace.life_phase is None  # No life-phase calculation in v1.
    assert chart.get_palace(2).attached_earth_stem == chart.get_palace(5).earth_stem
    assert chart.get_palace(8).attached_heaven_stem == chart.get_palace(5).earth_stem


def test_bridge_projects_synthetic_board_and_preserves_supplied_pillars(dahan):
    # Deliberately use a different civil day/hour, so ignoring the supplied
    # pillars cannot accidentally produce the same chart.
    query = QimenQuery(2024, 2, 1, 9, four_pillars=PILLARS)
    result = calculate_qimen(query)
    assert result.query == query
    assert_golden_chart(result, "provided")


@pytest.mark.parametrize("query", [
    QimenQuery(1800, 5, 28, 12, 30),
    QimenQuery(2026, 5, 28, 12, 60),
    QimenQuery(2026, 2, 30, 12),
])
def test_qimen_bridge_input_validation(query):
    result = calculate_qimen(query)
    assert not result.ok and result.chart is None
    assert result.error_code == "INVALID_INPUT"


@pytest.mark.parametrize("style", [
    {"method": "置閏"}, {"method": "zhirun"}, {"method": "2"},
    {"option": 2}, {"pan_style": "置閏"},
])
def test_zhirun_is_unsupported_even_without_kernel(style, monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    result = calculate_qimen(QimenQuery(2026, 5, 28, 12, **style))
    assert not result.ok and result.chart is None
    assert result.error_code == "UNSUPPORTED_METHOD"
    assert "置閏" in result.message


def test_missing_kernel_has_bounded_dependency_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    result = calculate_qimen(QimenQuery(2026, 5, 28, 12))
    assert not result.ok and result.chart is None
    assert result.error_code == "DEPENDENCY_MISSING"
    assert result.message == ephemeris.EphemerisUnavailable("JPL DE440s is not provisioned").public_blocker()
    assert bridge_available() is False


def test_concurrent_calculations_never_access_host_config(dahan, monkeypatch):
    # A check only at the end would miss a temporary replacement and restore.
    accesses = []

    def observed(method):
        def call(self, key, *args):
            if key == "config":
                accesses.append(method.__name__)
            return method(self, key, *args)
        return call

    class ObservedModules(dict):
        __contains__ = observed(dict.__contains__)
        __getitem__ = observed(dict.__getitem__)
        __setitem__ = observed(dict.__setitem__)
        __delitem__ = observed(dict.__delitem__)
        get = observed(dict.get)
        pop = observed(dict.pop)
        setdefault = observed(dict.setdefault)

    modules = ObservedModules(sys.modules)
    sentinel = ModuleType("config")
    dict.__setitem__(modules, "config", sentinel)
    start = Barrier(8)

    def calculate_at(hour):
        start.wait(timeout=10)
        return calculate_qimen(QimenQuery(2024, 2, 4, hour))

    with monkeypatch.context() as patch:
        patch.setattr(sys, "modules", modules)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(calculate_at, range(0, 16, 2)))

    assert all(result.ok for result in results)
    assert len({result.chart.four_pillars["hour"] for result in results}) == 8
    assert not accesses
    assert dict.get(modules, "config") is sentinel


@pytest.mark.astronomy
def test_question_time_chart_and_reading_with_de440s():
    # QMV1-01 at its Seoul civil time, shortly before the 立春 boundary.
    assert bridge_available() is True
    query = QimenQuery(2024, 2, 4, 16, 45)
    result = calculate_qimen(query)
    assert_golden_chart(result, "local-civil")
    reading = format_qimen_at("2024-02-04 16:45")
    assert "Asia/Seoul" in reading
    assert result.chart.jie_qi in reading and result.chart.pai_ju in reading
    assert "구궁" in reading and QIMEN_DISCLAIMER in reading


@pytest.mark.parametrize("when", ["1988-10-09 02:30", "1988-05-08 02:30"])
def test_repeated_or_skipped_seoul_time_is_rejected(monkeypatch, when):
    from hermes_ext.harujido import qimen_bridge

    monkeypatch.setattr(qimen_bridge, "calculate_qimen", lambda _q: pytest.fail("Ambiguous time calculated"))
    assert "실제 달력 날짜와 시각" in format_qimen_at(when)


def test_year_one_is_reported_as_invalid_input():
    assert "실제 달력 날짜와 시각" in format_qimen_at("0001-01-01 00:00")
