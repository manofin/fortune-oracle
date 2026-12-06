"""Fortune Oracle — Dayun Interpreter (Phase 14B).

DayunResult → Telegram compact text 변환.

표현 정책:
- 확정적 예언 금지, 오락/자기성찰 톤 유지
- gender unknown → 명확한 안내 메시지
- 절기 기반 정밀 계산 결과가 있으면 시작 연도·나이를 그대로 표기하고,
  근사 자리표시자일 때는 근사값임을 밝힌다
- 의학/투자/법률 결정 지시 금지
- 공포 조장 금지
- birth_date/time/name_hanja 미노출

이 결과는 오락과 자기성찰용 참고입니다.
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, Optional

from hermes_ext.fortune_oracle.dayun import DayunCycle, DayunResult, calculate_dayun_skeleton

_DISCLAIMER = "이 결과는 오락과 자기성찰용 참고입니다."


def _period_label(cycle: DayunCycle) -> str:
    """사이클의 연도·나이 구간 표기."""
    if cycle.start_year is not None and cycle.end_year is not None:
        return f"{cycle.start_year}~{cycle.end_year}년 · 연 나이 {cycle.age_from}~{cycle.age_to}세"
    return f"{cycle.age_from}~{cycle.age_to}세"


def _start_label(result: DayunResult) -> str:
    """첫 대운 시작 표기. 정밀 계산이면 연도·나이, 아니면 근사값."""
    if result.start_age_precision == "term":
        if result.start_date:
            year_month = f"{result.start_date[:4]}년 {int(result.start_date[5:7])}월"
            return f"첫 대운 시작 {year_month}, 연 나이 {result.start_age}세 · 절기 기반"
        first_year = result.cycles[0].start_year if result.cycles else None
        if first_year is not None:
            return f"첫 대운 시작 {first_year}년, 연 나이 {result.start_age}세 · 절기 기반"
        return f"첫 대운 시작 연 나이 {result.start_age}세 · 절기 기반"
    return f"시작 나이 약 {result.start_age}세 · 근사값(절기 정밀 계산 미적용)"


def build_dayun_note(
    result: DayunResult,
    current_year: Optional[int] = None,
    birth_year: Optional[int] = None,
    max_lines: int = 3,
) -> str:
    """DayunResult → /show_profile 대운 compact note.

    Args:
        result: calculate_dayun_skeleton 반환값
        current_year: 현재 연도 (기본: 실제 현재 연도)
        birth_year: 출생 연도 (현재 대운 감지에 사용)
        max_lines: 최대 출력 줄 수

    Returns:
        대운 note 텍스트 (헤더 포함)
    """
    if current_year is None:
        current_year = datetime.date.today().year

    if not result.ok:
        return "\n대운 흐름\n- 대운 계산 불가: " + ", ".join(result.warnings)

    # gender unknown
    if result.direction == "unknown":
        lines = [
            "대운 방향 산정에는 성별 정보가 필요합니다.",
            "현재는 팔자 구조 기반의 장기 리듬 참고만 표시합니다.",
        ]
        body = "\n".join(f"- {l}" for l in lines[:max_lines])
        return f"\n대운 흐름\n{body}"

    # 현재 나이 계산
    current_age: Optional[int] = None
    if birth_year is not None:
        current_age = current_year - birth_year

    # 현재 대운 사이클
    current_cycle = None
    if current_age is not None and result.cycles:
        current_cycle = result.current_cycle(current_age)

    lines = []

    direction_label = "순행" if result.direction == "forward" else "역행"
    lines.append(f"대운은 {direction_label}으로 흐릅니다 ({_start_label(result)}).")

    if current_cycle:
        lines.append(
            f"현재 대운 ({_period_label(current_cycle)}): "
            f"{current_cycle.pillar} — {current_cycle.theme}."
        )
        # 다음 대운 preview
        next_cycles = [c for c in result.cycles if c.index > current_cycle.index]
        if next_cycles:
            nxt = next_cycles[0]
            lines.append(
                f"다음 대운 ({_period_label(nxt)}): "
                f"{nxt.pillar} — {nxt.theme}."
            )
    elif result.cycles:
        # 현재 나이 불명 시 첫 대운 표시
        first = result.cycles[0]
        lines.append(
            f"첫 대운 ({_period_label(first)}): "
            f"{first.pillar} — {first.theme}."
        )

    body = "\n".join(f"- {l}" for l in lines[:max_lines])
    return f"\n대운 흐름\n{body}"


def build_show_profile_dayun_note(
    eight_char: Optional[dict],
    gender: Optional[str] = None,
    birth_year: Optional[int] = None,
    max_lines: int = 2,
    *,
    birth_date: Optional[str] = None,
    precise_dayun: Optional[Dict[str, Any]] = None,
) -> str:
    """eight_char → /show_profile 대운 compact note (fail-open).

    gender 없으면 unknown 안내 반환.
    eight_char 없거나 실패 시 빈 문자열 반환.
    precise_dayun(bazi_bridge 결과)을 넘기면 절기 기반 시작 나이·연도를 쓴다.
    """
    if not eight_char:
        return ""
    try:
        result = calculate_dayun_skeleton(
            eight_char,
            gender=gender,
            birth_year=birth_year,
            birth_date=birth_date,
            precise_dayun=precise_dayun,
        )
        return build_dayun_note(result, birth_year=birth_year, max_lines=max_lines)
    except Exception:
        return ""
