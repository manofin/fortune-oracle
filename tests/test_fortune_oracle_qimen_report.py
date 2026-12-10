"""Question-time report contracts using synthetic clocks and adopted Qimen boards."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
from hermes_ext.fortune_oracle import qimen_chaibu
from hermes_ext.fortune_oracle.qimen_report import RULE_VERSION, SCHEMA_VERSION, build_qimen_now_report
from hermes_ext.fortune_oracle.solar_terms import SOLAR_TERMS, SolarTermInstant


KST = ZoneInfo("Asia/Seoul")
GOLDEN = json.loads((Path(__file__).parent / "fixtures/qimen_golden_v1.json").read_text())
ADOPTED = {case["id"]: case for case in GOLDEN["cases"] if case["status"] == "adopted"}
BOARD_FIELDS = (
    "dun", "ju", "yuan", "jie_qi", "four_pillars", "xun_shou",
    "zhi_fu_star", "zhi_fu_palace", "zhi_shi_door", "zhi_shi_palace",
    "horse_branch", "horse_palace", "void_branches", "void_palaces",
)


def _golden(case_id):
    case = ADOPTED[case_id]
    return datetime.fromisoformat(case["timestamp"]), case["source_outputs"][case["expected_source"]]


def _observation(name, instant):
    term = next(term for term in SOLAR_TERMS if term.hanja == name)
    return SolarTermInstant(term, instant)


def _assert_golden(report, expected):
    assert report["status"] == "ready", report
    assert (report["schema_version"], report["rule_version"]) == (1, "qimen-chaibu-v1")
    assert (SCHEMA_VERSION, RULE_VERSION) == (GOLDEN["schema_version"], GOLDEN["rule_version"])
    assert {k: report[k] for k in BOARD_FIELDS} == {k: expected[k] for k in BOARD_FIELDS}
    assert len(report["palaces"]) == 9
    assert report["formations"] and report["conventions"]["plate"] == "轉盤"
    assert "질문 시각" in report["basis_note"]


@pytest.mark.parametrize("case_id", ("QMV1-02", "QMV1-08"))
def test_report_preserves_fixture_pillars_across_timezone_conversion(case_id, monkeypatch):
    # For both records, the extra hour in Seoul puts the civil clock in a
    # different shichen than the fixture. The caller's pillars take precedence.
    dt, expected = _golden(case_id)
    event = _observation(expected["jie_qi"], dt)
    monkeypatch.setattr(qimen_chaibu, "current_solar_term", lambda local: event)
    report = build_qimen_now_report(dt, four_pillars=expected["four_pillars"])
    assert report["reference_time_kst"] == dt.astimezone(KST).isoformat()
    _assert_golden(report, expected)


@pytest.mark.parametrize(("start", "old_hour", "new_hour"), [
    ("2024-08-04T15:00:00+09:00", "癸未", "甲申"),
    ("2024-08-04T23:00:00+09:00", "丁亥", "戊子"),
    ("2024-08-05T01:00:00+09:00", "戊子", "己丑"),
])
def test_next_shichen_and_board_at_the_hour_change(start, old_hour, new_hour, monkeypatch):
    boundary = datetime.fromisoformat(start)
    before = boundary - timedelta(seconds=1)
    event = _observation("大暑", datetime(2024, 7, 22, tzinfo=KST))
    monkeypatch.setattr(qimen_chaibu, "current_solar_term", lambda local: event)

    old = build_qimen_now_report(now_provider=lambda: before.astimezone(timezone.utc))
    new = build_qimen_now_report(now_provider=lambda: boundary.astimezone(timezone.utc))
    assert old["status"] == new["status"] == "ready"
    assert old["reference_time_kst"] == before.isoformat()
    assert old["next_shichen_start_kst"] == new["reference_time_kst"] == start
    assert new["next_shichen_start_kst"] == (boundary + timedelta(hours=2)).isoformat()
    assert (old["four_pillars"]["hour"], new["four_pillars"]["hour"]) == (old_hour, new_hour)
    assert old["palaces"] != new["palaces"]


def test_board_and_clock_agree_at_a_subminute_solar_term_boundary(monkeypatch):
    # A synthetic solar transition can occur inside a shichen and a minute.
    crossing = datetime(2024, 6, 21, 5, 50, 13, 500001, tzinfo=KST)
    old_term = _observation("芒種", crossing - timedelta(days=15))
    new_term = _observation("夏至", crossing)
    monkeypatch.setattr(qimen_chaibu, "current_solar_term",
                        lambda local: old_term if local < crossing else new_term)
    for instant, term, dun in (
        (crossing - timedelta(microseconds=1), "芒種", "阳遁"),
        (crossing, "夏至", "阴遁"),
    ):
        report = build_qimen_now_report(instant)
        assert report["reference_time_kst"] == instant.isoformat()
        assert (report["jie_qi"], report["dun"]) == (term, dun)


def test_observation_preserves_both_occurrences_of_a_repeated_seoul_hour(monkeypatch):
    # On 1988-10-09 the Seoul civil clock reached 02:15 at two UTC instants.
    observed = []

    def observe(local):
        observed.append(local.astimezone(timezone.utc))
        return _observation("寒露", local)

    monkeypatch.setattr(qimen_chaibu, "current_solar_term", observe)
    instants = [datetime(1988, 10, 8, hour, 15, tzinfo=timezone.utc) for hour in (16, 17)]
    for instant in instants:
        report = build_qimen_now_report(instant)
        assert report["status"] == "ready"
        assert report["reference_time_kst"] == instant.astimezone(KST).isoformat()
    assert observed == instants


@pytest.mark.parametrize(("style", "status", "code"), [
    ("拆補", "dependency_missing", "DEPENDENCY_MISSING"),
    ("置閏", "unsupported_method", "UNSUPPORTED_METHOD"),
])
def test_unavailable_reports_have_a_reason_and_no_board(style, status, code, tmp_path, monkeypatch):
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    report = build_qimen_now_report(datetime(2024, 8, 4, 23, 15), pan_style=style)
    assert report["status"] == status
    assert report["error_code"] == code and report["reason"]
    assert report["reference_time_kst"] == "2024-08-04T23:15:00+09:00"
    assert report["next_shichen_start_kst"] == "2024-08-05T01:00:00+09:00"
    assert set(BOARD_FIELDS).union({"palaces", "formations"}).isdisjoint(report)


@pytest.mark.astronomy
def test_now_report_matches_golden_boards_with_de440s(tmp_path, monkeypatch):
    # The +08 fixture clocks fall in the same shichen in Seoul for both records.
    for case_id in ("QMV1-01", "QMV1-07"):
        instant, expected = _golden(case_id)
        report = build_qimen_now_report(instant)
        _assert_golden(report, expected)
        assert report["reference_time_kst"] == instant.astimezone(KST).isoformat()
        assert report["solar_term_source"] == "skyfield-de440s"

    # Losing the kernel after a successful request must invalidate a warm result,
    # even for the very same question instant.
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path / "missing.bsp"))
    unavailable = build_qimen_now_report(instant)
    assert unavailable["status"] == "dependency_missing"
    assert set(BOARD_FIELDS).union({"palaces", "formations"}).isdisjoint(unavailable)
