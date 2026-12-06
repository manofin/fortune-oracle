"""Fortune Oracle — Dayun (大運) Skeleton (Phase 14B).

대운 10년 주기 계산 skeleton.
강한 예언이 아닌 장기 리듬 참고 도구입니다.

원칙:
- gender 정보가 없고 정밀 계산 결과도 없으면 direction=unknown, fail-open
- 절기 기반 정밀 계산(bazi_bridge → lunar-javascript sect 2) 결과가 있으면
  그 시작일·연도 구간으로 시작 나이를 계산한다. 결과가 없을 때만 근사
  자리표시자를 쓰고, 그 사실을 경고문에 밝힌다.
- 외부 네트워크/AI 없음
- birth_date/time/name_hanja 미노출
- 오락과 자기성찰용 참고

이 결과는 오락과 자기성찰용 참고입니다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 천간/지지 테이블
# ---------------------------------------------------------------------------

_HEAVENLY_STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
_EARTHLY_BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]

_STEM_ELEMENT: Dict[str, str] = {
    "甲": "목", "乙": "목",
    "丙": "화", "丁": "화",
    "戊": "토", "己": "토",
    "庚": "금", "辛": "금",
    "壬": "수", "癸": "수",
}

_BRANCH_ELEMENT: Dict[str, str] = {
    "子": "수", "丑": "토", "寅": "목", "卯": "목",
    "辰": "토", "巳": "화", "午": "화", "未": "토",
    "申": "금", "酉": "금", "戌": "토", "亥": "수",
}

# 대운 주제 매핑 (간지 기반 간단 해석)
_DAYUN_THEMES: Dict[str, str] = {
    "목": "성장과 연결의 흐름",
    "화": "표현과 추진력의 흐름",
    "토": "안정과 정착의 흐름",
    "금": "정제와 결단의 흐름",
    "수": "유연과 성찰의 흐름",
}

# 절기 기반 정밀 계산 결과가 없을 때만 쓰는 근사 자리표시자.
# 실제 대운수는 생일과 절입 시각의 차이로 사람마다 달라진다.
_DEFAULT_APPROX_START_AGE = 7

# start_age_precision 값
# - "term": 절기 기반 정밀 계산(bazi_bridge)에서 산출
# - "approx": 정밀 계산 결과가 없어 근사 자리표시자 사용
# - "unknown": 계산 보류(성별·월주·출생연도 부족)
_PRECISION_TERM = "term"
_PRECISION_APPROX = "approx"
_PRECISION_UNKNOWN = "unknown"

# ---------------------------------------------------------------------------
# 연간 음양 판별
# ---------------------------------------------------------------------------

def _year_stem_yin_yang(year_pillar: str) -> Optional[str]:
    """연주 천간에서 음/양 판별. 甲丙戊庚壬=양, 乙丁己辛癸=음."""
    if not year_pillar:
        return None
    stem = year_pillar[0]
    yang_stems = {"甲", "丙", "戊", "庚", "壬"}
    yin_stems = {"乙", "丁", "己", "辛", "癸"}
    if stem in yang_stems:
        return "양"
    if stem in yin_stems:
        return "음"
    return None


def _determine_direction(gender: Optional[str], year_yin_yang: Optional[str]) -> Tuple[str, str]:
    """대운 방향 결정.

    전통 규칙:
    - 남성(양남/음녀): 연간 양 → forward, 연간 음 → reverse
    - 여성(음남/양녀): 연간 양 → reverse, 연간 음 → forward
    gender가 None이면 unknown.

    Returns:
        (direction, reason)
    """
    if gender is None:
        return ("unknown", "성별 정보 미등록으로 대운 방향은 참고 계산 보류입니다.")
    if year_yin_yang is None:
        return ("unknown", "연간 음양 판별 불가로 대운 방향을 확정할 수 없습니다.")

    g = gender.strip().lower()
    is_male = g in {"male", "남", "남성", "m"}
    is_female = g in {"female", "여", "여성", "f"}

    if not (is_male or is_female):
        return ("unknown", "성별 값을 인식하지 못했습니다 (male/female/남/여 중 하나를 사용하세요).")

    if is_male:
        direction = "forward" if year_yin_yang == "양" else "reverse"
        reason = f"남성·연간{year_yin_yang} → {'순행' if direction == 'forward' else '역행'}"
    else:
        direction = "reverse" if year_yin_yang == "양" else "forward"
        reason = f"여성·연간{year_yin_yang} → {'역행' if direction == 'reverse' else '순행'}"

    return (direction, reason)


# ---------------------------------------------------------------------------
# 대운 간지 계산 (pillar sequence)
# ---------------------------------------------------------------------------

def _pillar_index(pillar: str) -> int:
    """간지 → 순서 인덱스 (0~59)."""
    if len(pillar) < 2:
        return 0
    stem = pillar[0]
    branch = pillar[1]
    s_idx = _HEAVENLY_STEMS.index(stem) if stem in _HEAVENLY_STEMS else 0
    b_idx = _EARTHLY_BRANCHES.index(branch) if branch in _EARTHLY_BRANCHES else 0
    return s_idx * 6 + b_idx % 10  # simplified — 60갑자 순서


def _next_pillar(pillar: str, step: int = 1) -> str:
    """간지에서 step만큼 앞(forward)으로 이동."""
    if len(pillar) < 2:
        return pillar
    stem = pillar[0]
    branch = pillar[1]
    s_idx = _HEAVENLY_STEMS.index(stem) if stem in _HEAVENLY_STEMS else 0
    b_idx = _EARTHLY_BRANCHES.index(branch) if branch in _EARTHLY_BRANCHES else 0
    new_s = _HEAVENLY_STEMS[(s_idx + step) % 10]
    new_b = _EARTHLY_BRANCHES[(b_idx + step) % 12]
    return new_s + new_b


def _prev_pillar(pillar: str, step: int = 1) -> str:
    """간지에서 step만큼 뒤(reverse)로 이동."""
    if len(pillar) < 2:
        return pillar
    stem = pillar[0]
    branch = pillar[1]
    s_idx = _HEAVENLY_STEMS.index(stem) if stem in _HEAVENLY_STEMS else 0
    b_idx = _EARTHLY_BRANCHES.index(branch) if branch in _EARTHLY_BRANCHES else 0
    new_s = _HEAVENLY_STEMS[(s_idx - step) % 10]
    new_b = _EARTHLY_BRANCHES[(b_idx - step) % 12]
    return new_s + new_b


def _pillar_element(pillar: str) -> str:
    """간지 → 주요 오행 (천간 기준)."""
    if not pillar:
        return "미상"
    stem = pillar[0]
    return _STEM_ELEMENT.get(stem, "미상")


# ---------------------------------------------------------------------------
# 대운 사이클 생성
# ---------------------------------------------------------------------------

def _build_cycles(
    month_pillar: str,
    direction: str,
    start_age: int,
    num_cycles: int = 8,
) -> List[Dict]:
    """대운 사이클 목록 생성 (근사 경로 — 연도 구간 없음)."""
    cycles = []
    current_age = start_age
    for i in range(num_cycles):
        if direction == "forward":
            pillar = _next_pillar(month_pillar, step=i + 1)
        elif direction == "reverse":
            pillar = _prev_pillar(month_pillar, step=i + 1)
        else:
            pillar = "미상"

        element = _pillar_element(pillar) if pillar != "미상" else "미상"
        theme = _DAYUN_THEMES.get(element, "변화와 흐름의 시기")

        cycles.append({
            "index": i,
            "age_from": current_age,
            "age_to": current_age + 9,
            "pillar": pillar,
            "element": element,
            "theme": theme,
            "start_year": None,
            "end_year": None,
        })
        current_age += 10

    return cycles


# ---------------------------------------------------------------------------
# 절기 기반 정밀 계산 결과 (bazi_bridge) 검증·변환
# ---------------------------------------------------------------------------

def _resolve_birth_year(birth_year: Optional[int], birth_date: Optional[str]) -> Optional[int]:
    """출생 연도 확정. birth_date(YYYY-MM-DD)가 있으면 그 연도를 쓴다."""
    if type(birth_year) is int and 1800 <= birth_year <= 2100:
        return birth_year
    if isinstance(birth_date, str):
        match = re.fullmatch(r"(\d{4})-\d{2}-\d{2}", birth_date.strip())
        if match:
            year = int(match.group(1))
            if 1800 <= year <= 2100:
                return year
    return None


def _valid_precise_dayun(data: Any) -> bool:
    """bazi_bridge가 만든 dayun dict가 대운 타임라인으로 쓸 수 있는지 확인."""
    if not isinstance(data, dict):
        return False
    if data.get("direction") not in ("forward", "reverse"):
        return False
    cycles = data.get("cycles")
    if not isinstance(cycles, list) or not cycles:
        return False
    for cycle in cycles:
        if not isinstance(cycle, dict):
            return False
        pillar = cycle.get("pillar")
        start_year = cycle.get("start_year")
        end_year = cycle.get("end_year")
        if not isinstance(pillar, str) or len(pillar) != 2:
            return False
        if type(start_year) is not int or type(end_year) is not int:
            return False
        if not 1800 <= start_year <= 2200 or not 1800 <= end_year <= 2200:
            return False
        if end_year < start_year:
            return False
    start_date = data.get("start_date")
    if start_date is not None and not (
        isinstance(start_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_date)
    ):
        return False
    return True


def _direction_label(direction: str) -> str:
    return "순행" if direction == "forward" else "역행"


def _build_precise_result(
    precise_dayun: Dict[str, Any],
    birth_year: Optional[int],
    gender: Optional[str],
    year_pillar: str,
) -> "DayunResult":
    """절기 기반 정밀 대운 결과 → DayunResult."""
    direction = str(precise_dayun["direction"])
    cycles: List[DayunCycle] = []
    # 첫 대운 시작이 출생 연도보다 앞서면 payload와 출생연도가 모순이므로
    # 나이 구간을 만들지 않는다(음수 나이 표시 방지).
    first_start_year = int(precise_dayun["cycles"][0]["start_year"])
    has_age_axis = birth_year is not None and first_start_year >= int(birth_year)

    for index, raw in enumerate(precise_dayun["cycles"]):
        start_year = int(raw["start_year"])
        end_year = int(raw["end_year"])
        pillar = str(raw["pillar"])
        element = _pillar_element(pillar)
        if has_age_axis:
            age_from = start_year - int(birth_year)
            age_to = end_year - int(birth_year)
        else:
            age_from = 0
            age_to = 0
        cycles.append(DayunCycle(
            index=index,
            age_from=age_from,
            age_to=age_to,
            pillar=pillar,
            element=element,
            theme=_DAYUN_THEMES.get(element, "변화와 흐름의 시기"),
            start_year=start_year,
            end_year=end_year,
        ))

    start_age = cycles[0].age_from if (cycles and has_age_axis) else 0
    precision = _PRECISION_TERM if has_age_axis else _PRECISION_UNKNOWN

    rule_direction, rule_reason = _determine_direction(gender, _year_stem_yin_yang(year_pillar))
    if rule_direction == direction:
        reason = f"{rule_reason} (절기 기반 계산과 일치)"
    elif rule_direction == "unknown":
        reason = f"절기 기반 계산: {_direction_label(direction)}"
    else:
        reason = f"절기 기반 계산: {_direction_label(direction)} (입력 규칙 계산과 다름)"

    warnings = [
        "대운 시작 나이와 연도 구간은 절기 기반 정밀 계산(lunar-javascript, sect 2)으로 산출했습니다.",
    ]
    if not has_age_axis:
        warnings.append("출생 연도와 대운 시작 연도의 관계를 확인할 수 없어 나이 구간은 표시하지 않습니다.")
    warnings.append("진태양시·경도 보정은 적용하지 않았습니다.")

    return DayunResult(
        ok=True,
        direction=direction,
        direction_reason=reason,
        start_age=start_age,
        start_age_precision=precision,
        start_date=str(precise_dayun.get("start_date") or ""),
        calculation_source="solar_term_bridge",
        cycles=cycles,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 결과 데이터클래스
# ---------------------------------------------------------------------------

@dataclass
class DayunCycle:
    index: int
    age_from: int
    age_to: int
    pillar: str
    element: str
    theme: str
    start_year: Optional[int] = None
    end_year: Optional[int] = None


@dataclass
class DayunResult:
    ok: bool
    direction: str = "unknown"          # "forward" | "reverse" | "unknown"
    direction_reason: str = ""
    start_age: int = 0
    start_age_precision: str = "unknown"  # "term" | "approx" | "unknown"
    start_date: str = ""                  # 절기 기반 첫 대운 시작일 (YYYY-MM-DD)
    calculation_source: str = "unknown"   # "solar_term_bridge" | "skeleton_placeholder" | "unknown"
    cycles: List[DayunCycle] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    disclaimer: str = "이 결과는 오락과 자기성찰용 참고입니다."

    def current_cycle(self, current_age: int) -> Optional[DayunCycle]:
        """현재 나이에 해당하는 대운 사이클 반환."""
        if current_age is None or self.start_age_precision == _PRECISION_UNKNOWN:
            return None
        for c in self.cycles:
            if c.age_from <= current_age <= c.age_to:
                return c
        return None


# ---------------------------------------------------------------------------
# 메인 API
# ---------------------------------------------------------------------------

def calculate_dayun_skeleton(
    eight_char: Dict[str, str],
    gender: Optional[str] = None,
    birth_year: Optional[int] = None,
    *,
    birth_date: Optional[str] = None,
    precise_dayun: Optional[Dict[str, Any]] = None,
    num_cycles: int = 8,
) -> DayunResult:
    """대운 계산.

    Args:
        eight_char: {"year": "甲子", "month": "乙丑", "day": "丙寅", "time": "丁卯"}
        gender: "male"/"female"/"남"/"여" 또는 None
        birth_year: 출생 연도 (현재 대운 감지와 나이 구간에 사용)
        birth_date: 출생일 YYYY-MM-DD (birth_year가 없을 때 연도만 사용)
        precise_dayun: bazi_bridge `BaziResult.dayun` dict. 있으면 시작 나이와
            연도 구간을 그 값으로 계산한다.
        num_cycles: 정밀 결과가 없을 때 생성할 근사 사이클 수

    Returns:
        DayunResult
    """
    if not eight_char:
        return DayunResult(ok=False, warnings=["eight_char 없음"])

    year_pillar = eight_char.get("year", "")
    month_pillar = eight_char.get("month", "")

    if not month_pillar or len(month_pillar) < 2:
        return DayunResult(ok=False, warnings=["월주 정보 없음 — 대운 계산 불가"])

    resolved_birth_year = _resolve_birth_year(birth_year, birth_date)

    if precise_dayun is not None and _valid_precise_dayun(precise_dayun):
        return _build_precise_result(precise_dayun, resolved_birth_year, gender, year_pillar)

    warnings: List[str] = []
    if precise_dayun is not None:
        warnings.append("정밀 대운 계산 결과 형식이 올바르지 않아 근사 계산으로 대체했습니다.")

    year_yin_yang = _year_stem_yin_yang(year_pillar)
    direction, reason = _determine_direction(gender, year_yin_yang)

    if direction == "unknown":
        warnings.append("성별 미등록: 대운 방향 및 시작 나이 계산 보류.")
        return DayunResult(
            ok=True,
            direction="unknown",
            direction_reason=reason,
            start_age=0,
            start_age_precision=_PRECISION_UNKNOWN,
            calculation_source="unknown",
            cycles=[],
            warnings=warnings,
        )

    # 절기 기반 정밀 결과가 없으므로 시작 나이는 근사 자리표시자다.
    # 화면·경고문에서 "정밀 계산"으로 보이지 않게 여기서 명시한다.
    start_age = _DEFAULT_APPROX_START_AGE
    warnings.append(
        "절기 기반 정밀 계산(bazi_bridge) 결과가 없어 시작 나이는 "
        f"{_DEFAULT_APPROX_START_AGE}세 자리표시자를 쓴 근사값입니다. "
        "실제 대운 시작 나이·연도 구간은 정밀 계산 결과로 확인해야 합니다."
    )

    cycles_raw = _build_cycles(month_pillar, direction, start_age, num_cycles=num_cycles)
    cycles = [DayunCycle(**c) for c in cycles_raw]

    return DayunResult(
        ok=True,
        direction=direction,
        direction_reason=reason,
        start_age=start_age,
        start_age_precision=_PRECISION_APPROX,
        calculation_source="skeleton_placeholder",
        cycles=cycles,
        warnings=warnings,
    )


def calculate_dayun_from_bazi(bazi: Any) -> Optional[DayunResult]:
    """정밀 사주 계산(BaziResult)에서 대운 타임라인을 만든다.

    bazi_bridge가 계산한 절기 기반 대운(start_date, 연도 구간)을 그대로 쓰므로
    Python 근사 자리표시자(7세)가 개입하지 않는다.
    """
    if bazi is None or not getattr(bazi, "ok", False):
        return None
    eight_char = getattr(bazi, "eight_char", None)
    if not isinstance(eight_char, dict) or not eight_char:
        return None

    profile_input = getattr(bazi, "input", None)
    birth_date = profile_input.get("birth_date") if isinstance(profile_input, dict) else None
    gender = profile_input.get("gender") if isinstance(profile_input, dict) else None
    if isinstance(gender, str) and gender.strip().lower() in {"", "unknown", "none"}:
        gender = None

    return calculate_dayun_skeleton(
        eight_char,
        gender=gender,
        birth_date=birth_date if isinstance(birth_date, str) else None,
        precise_dayun=getattr(bazi, "dayun", None),
    )


def calculate_dayun(
    eight_char: Dict[str, str],
    gender: Optional[str] = None,
    *,
    birth_date: Optional[str] = None,
    birth_time: Optional[str] = None,
    timezone: str = "Asia/Seoul",
    birth_time_known: Optional[bool] = None,
    birth_year: Optional[int] = None,
    num_cycles: int = 8,
) -> DayunResult:
    """출생 정보로 절기 기반 정밀 대운을 계산하고, 불가하면 근사 결과를 돌려준다.

    Node bridge를 쓸 수 없는 환경에서는 근사 경로로 fail-open 한다.
    """
    precise_dayun: Optional[Dict[str, Any]] = None
    gender_value = (gender or "").strip().lower()
    if birth_date and gender_value in {"male", "female", "남", "여", "남성", "여성", "m", "f"}:
        try:
            from .bazi_bridge import BaziInput, calculate_bazi

            result = calculate_bazi(BaziInput(
                birth_date=birth_date,
                birth_time=birth_time,
                timezone=timezone,
                gender=gender_value,
                birth_time_known=birth_time_known,
            ))
            if result.ok:
                precise_dayun = result.dayun
        except Exception:
            precise_dayun = None

    return calculate_dayun_skeleton(
        eight_char,
        gender=gender,
        birth_year=birth_year,
        birth_date=birth_date,
        precise_dayun=precise_dayun,
        num_cycles=num_cycles,
    )
