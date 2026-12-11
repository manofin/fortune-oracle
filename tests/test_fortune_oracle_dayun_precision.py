"""Tests — 대운 시작 나이/연도 구간 정밀 계산 통일 (가상 프로필 전용).

dayun.py의 start_age=7 고정을 bazi_bridge의 절기 기반 정밀 계산 결과로
통일했는지 확인한다. 실제 사용자 출생정보는 쓰지 않으며, 모든 날짜·간지는
가상 프로필과 손으로 만든 payload만 사용한다.
"""
from _fo_paths import repo_path

import sys

sys.path.insert(0, repo_path("plugins"))

import pytest

from hermes_ext.fortune_oracle.bazi_bridge import BaziInput, calculate_bazi, bridge_available
from hermes_ext.fortune_oracle.dayun import (
    calculate_dayun,
    calculate_dayun_from_bazi,
    calculate_dayun_skeleton,
)
from hermes_ext.fortune_oracle.dayun_exactness_audit import audit_dayun_exactness
from hermes_ext.fortune_oracle.dayun_interpreter import build_dayun_note, build_show_profile_dayun_note
from hermes_ext.fortune_oracle.deep_review import format_dayun_for_deep_review

# 가상 프로필 A: 1988-11-02 23:40 여성 (절기 계산 시작 나이 9세가 나오는 조합)
_VIRTUAL_A = {"birth_date": "1988-11-02", "birth_time": "23:40", "gender": "female"}
# 가상 프로필 B: 1990-05-17 09:30 남성
_VIRTUAL_B = {"birth_date": "1990-05-17", "birth_time": "09:30", "gender": "male"}

_EC_A = {"year": "戊辰", "month": "壬戌", "day": "辛酉", "time": "庚子"}

# 손으로 만든 정밀 대운 payload (가상 인물, 1995년생)
_PRECISE_1995 = {
    "backend": "lunar-javascript",
    "sect": 2,
    "interval_mode": "calendar_year",
    "direction": "forward",
    "start_date": "2004-03-15",
    "cycles": [
        {"pillar": "甲子", "start_year": 2004, "end_year": 2013},
        {"pillar": "乙丑", "start_year": 2014, "end_year": 2023},
        {"pillar": "丙寅", "start_year": 2024, "end_year": 2033},
        {"pillar": "丁卯", "start_year": 2034, "end_year": 2043},
    ],
}
_EC_1995 = {"year": "乙亥", "month": "戊寅", "day": "丁未", "time": "乙巳"}

_UNSAFE_PHRASES = [
    "반드시 파산합니다",
    "피할 수 없는 파국",
    "이혼한다",
    "사고가 난다",
    "병이 생긴다",
    "투자하면 손해",
]


def _bazi(profile):
    return calculate_bazi(BaziInput(
        birth_date=profile["birth_date"],
        birth_time=profile["birth_time"],
        timezone="Asia/Seoul",
        gender=profile["gender"],
    ))


# ---------------------------------------------------------------------------
# 1. 정밀 경로: 시작 나이·연도 구간이 bridge 계산값과 같다
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not bridge_available(), reason="Node + bridge not available")
def test_precise_start_age_comes_from_bridge_not_fixed_seven():
    bazi = _bazi(_VIRTUAL_A)
    assert bazi.ok and bazi.dayun, bazi.message
    result = calculate_dayun_from_bazi(bazi)
    assert result is not None and result.ok

    first_cycle = bazi.dayun["cycles"][0]
    expected_age = first_cycle["start_year"] - int(_VIRTUAL_A["birth_date"][:4])
    assert result.start_age == expected_age
    assert result.start_age != 7  # 고정값이 남아 있으면 이 프로필에서 실패한다
    assert result.start_age_precision == "term"
    assert result.calculation_source == "solar_term_bridge"
    assert result.start_age in (8, 9)


@pytest.mark.skipif(not bridge_available(), reason="Node + bridge not available")
def test_precise_cycles_follow_bridge_year_ranges():
    bazi = _bazi(_VIRTUAL_A)
    result = calculate_dayun_from_bazi(bazi)
    bridge_cycles = [(c["pillar"], c["start_year"], c["end_year"]) for c in bazi.dayun["cycles"]]
    ours = [(c.pillar, c.start_year, c.end_year) for c in result.cycles]
    assert ours == bridge_cycles
    assert len(result.cycles) == 12
    for cycle in result.cycles:
        assert cycle.age_to - cycle.age_from == 9


@pytest.mark.skipif(not bridge_available(), reason="Node + bridge not available")
def test_precise_current_cycle_uses_calendar_years():
    bazi = _bazi(_VIRTUAL_A)
    result = calculate_dayun_from_bazi(bazi)
    birth_year = int(_VIRTUAL_A["birth_date"][:4])
    # 2021년은 2017~2026년 대운 구간에 들어간다.
    current = result.current_cycle(2021 - birth_year)
    assert current is not None
    assert current.start_year == 2017 and current.end_year == 2026
    bridge_match = [c for c in bazi.dayun["cycles"]
                    if c["start_year"] <= 2021 <= c["end_year"]]
    assert current.pillar == bridge_match[0]["pillar"]


@pytest.mark.skipif(not bridge_available(), reason="Node + bridge not available")
def test_calculate_dayun_convenience_calls_bridge():
    result = calculate_dayun(
        _EC_A,
        gender=_VIRTUAL_A["gender"],
        birth_date=_VIRTUAL_A["birth_date"],
        birth_time=_VIRTUAL_A["birth_time"],
    )
    assert result.start_age_precision == "term"
    assert result.start_date
    assert result.cycles[0].start_year is not None


# ---------------------------------------------------------------------------
# 2. 정밀 payload 직접 주입 (Node 없이도 동작)
# ---------------------------------------------------------------------------

def test_injected_precise_payload_sets_start_age_and_years():
    result = calculate_dayun_skeleton(
        _EC_1995,
        gender="male",
        birth_date="1995-07-01",
        precise_dayun=_PRECISE_1995,
    )
    assert result.start_age_precision == "term"
    assert result.start_age == 9  # 2004 - 1995
    assert result.start_date == "2004-03-15"
    assert result.direction == "forward"
    assert result.cycles[0].start_year == 2004
    assert result.cycles[0].age_from == 9 and result.cycles[0].age_to == 18


def test_injected_precise_payload_without_birth_year_does_not_guess_ages():
    result = calculate_dayun_skeleton(_EC_1995, gender="male", precise_dayun=_PRECISE_1995)
    assert result.start_age_precision == "unknown"
    assert result.start_age == 0
    assert result.current_cycle(30) is None
    # 연도 구간은 그대로 남는다.
    assert result.cycles[0].start_year == 2004


def test_precise_age_axis_tracks_bridge_years_across_starts_and_directions():
    for birth_year in (1900, 1995, 2000, 2050):
        for start_age in range(13):
            first = birth_year + start_age
            for direction in ("forward", "reverse"):
                pillars = ["甲子", "乙丑", "丙寅", "丁卯"]
                if direction == "reverse":
                    pillars.reverse()
                cycles = [
                    {"pillar": pillar, "start_year": first + 10 * i, "end_year": first + 10 * i + 9}
                    for i, pillar in enumerate(pillars)
                ]
                payload = {"start_date": f"{first}-03-15", "direction": direction, "cycles": cycles}
                result = calculate_dayun_skeleton(_EC_1995, birth_year=birth_year, precise_dayun=payload)
                assert result.start_age_precision == "term" and result.start_age == start_age
                for offset in range(-1, 41):
                    cycle = result.current_cycle(start_age + offset)
                    if 0 <= offset < 40:
                        assert cycle is not None and cycle.pillar == pillars[offset // 10]
                    else:
                        assert cycle is None


@pytest.mark.parametrize("change", [{"pillar": "乙子"}, {"start_year": 1995, "end_year": 2090}])
def test_ambiguous_years_or_invalid_pillar_cannot_be_a_precise_cycle(change):
    for index in range(len(_PRECISE_1995["cycles"])):
        cycles = [row.copy() for row in _PRECISE_1995["cycles"]]
        cycles[index].update(change)
        result = calculate_dayun_skeleton(
            _EC_1995, gender="male", birth_year=1995,
            precise_dayun={**_PRECISE_1995, "cycles": cycles},
        )
        assert result.start_age_precision == "approx", (index, change)


# ---------------------------------------------------------------------------
# 3. 근사 경로: 고정 7세를 '정밀 계산'으로 표기하지 않는다
# ---------------------------------------------------------------------------

def test_fallback_labels_placeholder_and_keeps_existing_contract():
    result = calculate_dayun_skeleton(_EC_1995, gender="male", birth_year=1995)
    assert result.start_age_precision == "approx"
    assert result.calculation_source == "skeleton_placeholder"
    assert len(result.cycles) == 8
    assert any("자리표시자" in warning for warning in result.warnings)
    for warning in result.warnings:
        assert "허용오차 내 계산" not in warning
    assert all(cycle.start_year is None for cycle in result.cycles)


def test_invalid_precise_payload_falls_back_with_warning():
    broken = {"direction": "forward", "cycles": [{"pillar": "甲子", "start_year": 2020}]}
    result = calculate_dayun_skeleton(
        _EC_1995, gender="male", birth_year=1995, precise_dayun=broken,
    )
    assert result.start_age_precision == "approx"
    assert any("형식이 올바르지 않아" in warning for warning in result.warnings)


def test_precise_payload_direction_is_used_without_gender_argument():
    # 정밀 payload는 이미 성별을 반영해 방향을 계산한 값이므로 그 방향을 그대로 쓴다.
    result = calculate_dayun_skeleton(_EC_1995, gender=None, precise_dayun=_PRECISE_1995)
    assert result.direction == "forward"
    assert result.start_age_precision == "unknown"  # 출생연도가 없으니 나이는 추정하지 않는다


def test_inconsistent_birth_year_does_not_produce_negative_ages():
    # 대운 시작(2004)이 출생(2010)보다 앞서는 모순 payload → 나이 구간을 만들지 않는다.
    result = calculate_dayun_skeleton(
        _EC_1995, gender="male", birth_date="2010-04-09", precise_dayun=_PRECISE_1995,
    )
    assert result.start_age_precision == "unknown"
    assert result.start_age == 0
    assert all(cycle.age_from == 0 and cycle.age_to == 0 for cycle in result.cycles)
    assert any("나이 구간은 표시하지 않습니다" in warning for warning in result.warnings)


# ---------------------------------------------------------------------------
# 4. 화면 문구가 계산 방식과 어긋나지 않는다
# ---------------------------------------------------------------------------

def test_note_shows_term_period_and_not_approximation():
    result = calculate_dayun_skeleton(
        _EC_1995, gender="male", birth_year=1995, precise_dayun=_PRECISE_1995,
    )
    note = build_dayun_note(result, current_year=2026, birth_year=1995)
    assert "절기 기반" in note
    assert "2004년 3월" in note
    assert "2024~2033년 · 연 나이 29~38세" in note
    assert "근사값" not in note


def test_note_fallback_marks_approximation():
    result = calculate_dayun_skeleton(_EC_1995, gender="male", birth_year=1995)
    note = build_dayun_note(result, current_year=2026, birth_year=1995)
    assert "근사값" in note
    assert "절기 기반" not in note


def test_show_profile_note_accepts_precise_payload():
    note = build_show_profile_dayun_note(
        _EC_1995,
        gender="male",
        birth_year=1995,
        precise_dayun=_PRECISE_1995,
        max_lines=2,
    )
    assert "절기 기반" in note
    assert len([line for line in note.splitlines() if line.strip()]) <= 3


def test_deep_review_summary_uses_precise_start():
    result = calculate_dayun_skeleton(
        _EC_1995, gender="male", birth_year=1995, precise_dayun=_PRECISE_1995,
    )
    summary = format_dayun_for_deep_review(result)
    assert "2004년 연 나이 9세" in summary
    assert "2004~2013년 · 연 나이 9~18세" in summary
    assert "근사값" not in summary


def test_audit_reports_term_precision():
    audit = audit_dayun_exactness(
        _EC_1995,
        gender="male",
        birth_year=1995,
        current_age=31,
        precise_dayun=_PRECISE_1995,
    )
    assert audit["start_age_precision"] == "term"
    assert audit["start_age"] == 9
    assert audit["start_date"] == "2004-03-15"
    assert audit["calculation_source"] == "solar_term_bridge"
    assert audit["current_cycle"] == "丙寅"


# ---------------------------------------------------------------------------
# 5. 안전·프라이버시
# ---------------------------------------------------------------------------

def test_note_does_not_leak_birth_date_or_unsafe_phrases():
    note = build_show_profile_dayun_note(
        _EC_1995,
        gender="male",
        birth_date="1995-07-01",
        precise_dayun=_PRECISE_1995,
        max_lines=3,
    )
    assert "1995-07-01" not in note
    assert "1995" not in note
    for phrase in _UNSAFE_PHRASES:
        assert phrase not in note


def test_calculate_dayun_from_bazi_handles_missing_or_failed_result():
    assert calculate_dayun_from_bazi(None) is None
    assert calculate_dayun_from_bazi(_FailedBazi()) is None


class _FailedBazi:
    ok = False
    eight_char = {"year": "乙亥", "month": "戊寅", "day": "丁未", "time": "乙巳"}
    dayun = _PRECISE_1995
    input = {"birth_date": "1995-07-01", "gender": "male"}
