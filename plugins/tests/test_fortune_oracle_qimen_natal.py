"""Birth-time Qimen resolves the day stem on the rotating heaven plate."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from hermes_ext.fortune_oracle import ephemeris, integrated_report, oracle_method_adapters as adapters, qimen_chaibu
from hermes_ext.fortune_oracle.oracle_input import UnifiedOracleInput
from hermes_ext.fortune_oracle.oracle_method_card import OracleMethodCard
from hermes_ext.fortune_oracle.solar_terms import SOLAR_TERMS, SolarTermInstant


INPUT = UnifiedOracleInput(birth_datetime="2024-02-02T05:30", timezone="America/New_York")


@pytest.fixture
def fixed_term(monkeypatch):
    zone = ZoneInfo(INPUT.timezone)
    event = SolarTermInstant(next(t for t in SOLAR_TERMS if t.hanja == "大寒"), datetime(2024, 1, 20, tzinfo=zone))

    def current_term(local):
        assert local == datetime(2024, 2, 2, 5, 30, tzinfo=zone)
        assert local.tzinfo == zone
        return event

    monkeypatch.setattr(qimen_chaibu, "current_solar_term", current_term)


@pytest.mark.parametrize(("day", "effective", "num", "stem_layer"), [
    ("甲子", "戊", 1, "heaven_stem"), ("甲戌", "己", 3, "heaven_stem"),
    ("甲申", "庚", 6, "heaven_stem"), ("甲午", "辛", 2, "heaven_stem"),
    ("甲辰", "壬", 9, "heaven_stem"), ("甲寅", "癸", 6, "attached_heaven_stem"),
    ("乙亥", "乙", 8, "attached_heaven_stem"),
])
def test_day_stem_lands_on_rotating_heaven_plate(fixed_term, day, effective, num, stem_layer):
    pillars = {"year": "癸卯", "month": "乙丑", "day": day, "hour": "丙寅"}
    result = adapters.adapt_qimen_natal(INPUT, four_pillars=pillars)
    assert (result.method, result.label_ko, result.status) == ("qimen", "기문둔갑", "runnable")
    assert (result.backend, result.calculation_mode) == ("qimen-chaibu-v1", "computed")
    facts = result.facts
    assert facts["rule_version"] == result.backend and facts["solar_term_source"] == "skyfield-de440s"
    assert facts["four_pillars_source"] == "provided" and facts["four_pillars"] == pillars
    assert facts["conventions"]["chart_type"] == "時家奇門（出生時刻）"
    assert (facts["day_stem"], facts["day_stem_effective"], facts["day_palace_num"]) == (day[0], effective, num)
    cell = facts["palaces"][str(num)]
    assert cell[stem_layer] == effective
    for layer in ("trigram", "door", "star", "deity"):
        assert facts[f"day_{layer}"] == cell[layer]


def test_all_sixty_day_pillars_reach_all_four_report_cells(fixed_term, monkeypatch):
    stems = "甲乙丙丁戊己庚辛壬癸"
    branches = "子丑寅卯辰巳午未申酉戌亥"
    anchors = {"temperament": "day_door", "relationships": "day_deity",
               "work": "zhi_fu_star", "resources": "zhi_shi_door"}
    seen = {anchor: set() for anchor in anchors.values()}
    profile = {"birth_date": "2024-02-02", "birth_time": "05:30", "timezone": INPUT.timezone}
    for i in range(60):
        day = stems[i % 10] + branches[i % 12]
        hour = stems[(2 * i + i % 12) % 10] + branches[i % 12]
        pillars = {"year": "癸卯", "month": "乙丑", "day": day, "hour": hour}
        card = adapters.adapt_qimen_natal(INPUT, four_pillars=pillars)
        assert card.status == "runnable", day
        monkeypatch.setattr(integrated_report, "adapt_all", lambda *args, **kw: [card])
        result = integrated_report.build_integrated_report(profile)
        evidence = {row["id"]: row["value"] for row in result["evidence"]}
        for theme in result["themes"]:
            anchor = anchors[theme["id"]]
            claim, = theme["claims"]
            assert claim["evidence_ids"] == [f"qimen.{anchor}"]
            symbol = card.facts[anchor]
            assert evidence[f"qimen.{anchor}"].startswith(symbol + "(")
            seen[anchor].add(symbol)
    assert seen["day_door"] == seen["zhi_shi_door"] == set(integrated_report.QIMEN_DOOR_POLES)
    assert seen["day_deity"] == set(integrated_report.QIMEN_DEITY_POLES)
    assert seen["zhi_fu_star"] == set(integrated_report.QIMEN_STAR_POLES)


def test_unknown_time_excluded_before_calculation(monkeypatch):
    inp = UnifiedOracleInput(birth_datetime="2024-02-02")
    monkeypatch.setattr(qimen_chaibu, "calculate_qimen_at", lambda *_a, **_kw: pytest.fail("Unknown time"))
    result = adapters.adapt_qimen_natal(inp)
    assert result.status == "blocked" and not result.facts
    assert result.blockers == ["INSUFFICIENT_BIRTH_DATA: 출생시각 미상으로 시간에 의존하는 계산을 제외했습니다."]


@pytest.mark.parametrize("birth_time", ["2024-03-10T02:30", "2024-11-03T01:30", "2024-02-30T12:00"])
def test_ambiguous_or_invalid_civil_birth_time_is_blocked(monkeypatch, birth_time):
    inp = UnifiedOracleInput(birth_datetime=birth_time, timezone="America/New_York")
    monkeypatch.setattr(qimen_chaibu, "calculate_qimen_at", lambda *_a, **_kw: pytest.fail("Invalid clock"))
    result = adapters.adapt_qimen_natal(inp)
    assert result.status == "blocked" and not result.facts


def test_missing_kernel_has_public_exclusion(tmp_path, monkeypatch):
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    result = adapters.adapt_qimen_natal(INPUT)
    assert result.status == "blocked" and not result.facts
    assert ephemeris.exclusion_reason(result.blockers) == "천체력 미설치(DE440s) 때문에 제외했습니다."


@pytest.mark.parametrize(("basis", "hour", "expected_source"), [
    ({"day_hour": "local_civil_time", "true_solar_time": False}, "丙寅", "provided"),
    ({"day_hour": "true_solar_time", "true_solar_time": True}, "丙寅", "local-civil"),
    ({"day_hour": "local_civil_time", "true_solar_time": False}, None, "local-civil"),
])
def test_bulk_adapter_shares_only_four_computed_civil_pillars(fixed_term, monkeypatch, basis, hour, expected_source):
    bazi = OracleMethodCard(method="bazi", status="runnable", calculation_mode="computed", facts={
        "time_basis": basis, "eight_char": {"year": "癸卯", "month": "乙丑", "day": "甲寅", "time": hour},
    })
    monkeypatch.setattr(adapters, "adapt_bazi", lambda inp: bazi)
    for name in ("adapt_ziwei", "adapt_western", "adapt_vedic"):
        monkeypatch.setattr(adapters, name, lambda *_a, **_kw: OracleMethodCard())
    cards = adapters.adapt_all(INPUT, include_qimen_natal=True)
    assert len(cards) == 5 and cards[-1].status == "runnable"
    facts = cards[-1].facts
    assert facts["four_pillars_source"] == expected_source
    if expected_source == "provided":
        assert facts["four_pillars"] == {"year": "癸卯", "month": "乙丑", "day": "甲寅", "hour": hour}
    else:
        assert facts["four_pillars"] == {"year": "癸卯", "month": "乙丑", "day": "丙申", "hour": "辛卯"}
