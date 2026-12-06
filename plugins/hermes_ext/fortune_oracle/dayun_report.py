"""Display payload for the precise dayun timeline of the natal chart.

The values come from ``bazi_bridge``'s solar-term calculation
(lunar-javascript, sect 2) and the already calculated natal pillars. This
module does not calculate a chart, choose a start age, or read a saved profile.

When the precise result is unavailable, the payload says why. It never falls
back to the Python placeholder start age of the Telegram skeleton: a web page
that shows "7세" for every chart would present an approximation as a fact.

The reading vocabulary below is a versioned interpretation policy for
self-reflection, not a prediction. A dayun segment is a 10-year label in this
system; it does not say that an event will happen.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .bazi_reference import get_ten_god
from .dayun import calculate_dayun_skeleton

SCHEMA_VERSION = 1
RULE_VERSION = "dayun-display-v1"

DIRECTION_LABELS = {"forward": "순행", "reverse": "역행"}
ELEMENT_LABELS = {"목": "목(木)", "화": "화(火)", "토": "토(土)",
                  "금": "금(金)", "수": "수(水)"}
STEM_KOREAN = {"甲": "갑", "乙": "을", "丙": "병", "丁": "정", "戊": "무",
               "己": "기", "庚": "경", "辛": "신", "壬": "임", "癸": "계"}
BRANCH_KOREAN = {"子": "자", "丑": "축", "寅": "인", "卯": "묘", "辰": "진", "巳": "사",
                 "午": "오", "未": "미", "申": "신", "酉": "유", "戌": "술", "亥": "해"}
MALE_VALUES = {"male", "m", "남", "남성"}
FEMALE_VALUES = {"female", "f", "여", "여성"}

# One reflection theme per ten god, written as what this rule set reads — not as
# the reader's fate. "이 체계에서는 이렇게 읽는다" 수준으로만 씁니다.
TEN_GOD_REFLECTION = {
    "비견": "내 기준을 세우고 동료·또래와의 균형을 살펴보는 흐름으로 읽습니다.",
    "겁재": "함께 나누거나 경쟁하는 자리에서 내 몫과 속도를 점검하는 흐름으로 읽습니다.",
    "식신": "즐기며 만들고 표현하는 일에 시간을 쓰는 흐름으로 읽습니다.",
    "상관": "정해진 틀을 벗어나 새 방식을 시험해 보는 흐름으로 읽습니다.",
    "편재": "여러 기회를 넓게 살피고 실제 조건을 확인하는 흐름으로 읽습니다.",
    "정재": "정한 계획과 꾸준한 관리에 힘을 두는 흐름으로 읽습니다.",
    "편관": "압박이 큰 자리에서 우선순위를 정하는 흐름으로 읽습니다.",
    "정관": "맡은 역할과 기준을 지키며 신뢰를 쌓는 흐름으로 읽습니다.",
    "편인": "익숙하지 않은 자료와 관점을 파고들어 정리하는 흐름으로 읽습니다.",
    "정인": "배우고 익힌 것을 생활에 천천히 붙여 가는 흐름으로 읽습니다.",
}
TEN_GOD_PRACTICE = {
    "비견": "내가 중요하게 여기는 기준 하나를 적고, 동료와 다른 점은 무엇인지 확인해 보세요.",
    "겁재": "함께 쓰는 자원이 있다면, 무엇을 어떻게 나눌지 한 번 정해 두세요.",
    "식신": "만들고 싶던 작은 결과물 하나를 정해, 완성보다 시작에 초점을 두어 보세요.",
    "상관": "익숙한 방식 대신 새 방식 하나를 골라 한 번만 시험해 보세요.",
    "편재": "새로 생긴 기회가 있다면, 금액·기간·조건을 적어 보고 결정해 보세요.",
    "정재": "이번 달에 지키고 싶은 지출·시간 계획 하나를 정해 두세요.",
    "편관": "해야 할 일이 몰릴 때, 먼저 끝낼 하나와 미뤄도 되는 하나를 나눠 보세요.",
    "정관": "맡은 일의 기준과 마감을 한 줄로 적어, 스스로 확인해 보세요.",
    "편인": "관심 있는 주제 하나를 골라 자료를 읽고, 내 말로 한 문단 정리해 보세요.",
    "정인": "배우고 있는 것을 실제 생활의 한 장면에 적용해 보고, 달라진 점을 적어 보세요.",
}

LIMITS = (
    "대운 간지와 시작일·연도 구간은 절기 기반 정밀 계산(lunar-javascript, sect 2) 결과입니다.",
    "나이 구간은 출생 연도와 대운 시작 연도의 차이로 표시하며, 생일 전후로 실제 만 나이와 1년 차이가 날 수 있습니다.",
    "진태양시·경도 보정은 적용하지 않았습니다.",
    "대운은 사건의 시기나 결과를 예측하지 않습니다. 이 체계에서 읽는 흐름과 확인해 볼 질문만 보여 줍니다.",
)


def _topic_particle(word: str) -> str:
    """은/는 by the final Hangul syllable (the Korean reading is passed in)."""
    final = (word or "")[-1:]
    if "가" <= final <= "힣":
        return "은" if (ord(final) - 0xAC00) % 28 else "는"
    return "은"


def _gender_value(gender: Any) -> Optional[str]:
    if not isinstance(gender, str):
        return None
    value = gender.strip().lower()
    if value in MALE_VALUES:
        return "male"
    if value in FEMALE_VALUES:
        return "female"
    return None


def _blocked(status: str, reason: str) -> Dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
            "status": status, "reason": reason, "cycles": [],
            "current_index": None, "summary": [], "limits": list(LIMITS)}


def _cycle_payload(cycle, day_master: str, current_index: Optional[int]) -> dict:
    pillar = cycle.pillar if isinstance(cycle.pillar, str) else ""
    stem, branch = (pillar[0], pillar[1]) if len(pillar) == 2 else ("", "")
    ten_god = get_ten_god(day_master, stem) if stem and day_master else None
    return {
        "index": cycle.index,
        "order": cycle.index + 1,
        "pillar": pillar,
        "pillar_korean": STEM_KOREAN.get(stem, "") + BRANCH_KOREAN.get(branch, ""),
        "stem": stem,
        "branch": branch,
        "stem_element": cycle.element,
        "branch_element": _branch_element(branch),
        "ten_god": ten_god["name"] if isinstance(ten_god, dict) else "",
        "start_year": cycle.start_year,
        "end_year": cycle.end_year,
        "age_from": cycle.age_from,
        "age_to": cycle.age_to,
        "is_current": cycle.index == current_index,
    }


def _branch_element(branch: str) -> str:
    return {"子": "수", "丑": "토", "寅": "목", "卯": "목", "辰": "토", "巳": "화",
            "午": "화", "未": "토", "申": "금", "酉": "금", "戌": "토", "亥": "수"}.get(branch, "")


def _summary(cycles: list, current_index: Optional[int], direction_label: str,
             start_date: str, start_age: int, current_year: Optional[int]) -> list:
    first = cycles[0]
    if start_date:
        start_text = f"{start_date[:4]}년 {int(start_date[5:7])}월"
    else:
        start_text = f"{first['start_year']}년" if first["start_year"] else ""
    lines = [f"대운은 {direction_label}으로 흐르며, 첫 대운은 {start_text}에 시작되었습니다"
             f"(만 {start_age}세, 연도 차 기준)."]
    if current_index is None:
        if current_year is None:
            lines.append("현재 연도를 확인하지 못해 지금 구간을 표시하지 않습니다.")
        elif first["start_year"] and current_year < first["start_year"]:
            lines.append(f"{current_year}년은 첫 대운 시작 전입니다.")
        else:
            lines.append("현재 연도는 이 표의 대운 구간에 들어 있지 않습니다.")
    else:
        cycle = cycles[current_index]
        lines.append(f"지금은 {cycle['pillar']}({cycle['pillar_korean']}) 대운 · "
                     f"{cycle['start_year']}~{cycle['end_year']}년 · "
                     f"만 {cycle['age_from']}~{cycle['age_to']}세입니다.")
        if current_index + 1 < len(cycles):
            nxt = cycles[current_index + 1]
            lines.append(f"다음 대운은 {nxt['pillar']}({nxt['pillar_korean']}) · "
                         f"{nxt['start_year']}~{nxt['end_year']}년 · "
                         f"만 {nxt['age_from']}~{nxt['age_to']}세입니다.")
    return lines


def _interpretation(cycle: dict, day_master: str) -> str:
    stem = cycle["stem"]
    stem_korean = STEM_KOREAN.get(stem, stem)
    day_korean = STEM_KOREAN.get(day_master, day_master)
    element = ELEMENT_LABELS.get(cycle["stem_element"], "")
    ten_god = cycle["ten_god"]
    reading = TEN_GOD_REFLECTION.get(ten_god, "")
    parts = [f"대운 천간 {stem}({stem_korean}){_topic_particle(stem_korean)} "
             f"일간 {day_master}({day_korean}) 기준 {ten_god}입니다."
             if ten_god else
             f"대운 천간은 {stem}({stem_korean})이고 일간은 {day_master}({day_korean})입니다."]
    if element:
        parts.append(f"천간의 오행은 {element}입니다.")
    if reading:
        parts.append(reading)
    return " ".join(parts)


def build_dayun_report(eight_char: Any, precise_dayun: Any, birth_date: Any,
                       gender: Any, current_year: Any = None) -> Dict[str, Any]:
    """Build the JSON-safe timeline payload, or an explicit blocked state.

    ``precise_dayun`` is ``BaziResult.dayun``. A missing or malformed value is
    reported instead of being replaced by the Python approximation.
    """
    if not isinstance(eight_char, dict) or not eight_char:
        return _blocked("unavailable", "사주 계산 결과가 없어 대운을 표시하지 않았습니다.")
    if not eight_char.get("time"):
        return _blocked("insufficient_input",
                        "출생시각을 입력하지 않아 시주와 대운을 계산하지 않았습니다.")
    if _gender_value(gender) is None:
        return _blocked("insufficient_input",
                        "성별을 선택하지 않아 대운 방향을 계산하지 않았습니다.")
    if precise_dayun is None:
        return _blocked("unavailable", "절기 기반 대운 계산 결과를 받지 못했습니다.")
    if not isinstance(birth_date, str) or not birth_date[:4].isdigit():
        return _blocked("unavailable", "출생 연도를 확인하지 못해 대운 나이 구간을 표시하지 않았습니다.")
    year = current_year if type(current_year) is int and 1800 <= current_year <= 2200 else None

    result = calculate_dayun_skeleton(
        eight_char, gender=_gender_value(gender), birth_date=birth_date,
        precise_dayun=precise_dayun,
    )
    if not result.ok or result.start_age_precision != "term" or not result.cycles:
        return _blocked("unavailable",
                        "대운 계산 결과의 형식이 올바르지 않아 표시하지 않았습니다.")
    if any(not isinstance(cycle.start_year, int) or not isinstance(cycle.end_year, int)
           for cycle in result.cycles):
        return _blocked("unavailable", "대운 연도 구간을 확인하지 못해 표시하지 않았습니다.")

    day_master = eight_char.get("day", "")[:1]
    current_index = None
    if year is not None:
        for cycle in result.cycles:
            if cycle.start_year <= year <= cycle.end_year:
                current_index = cycle.index
                break
    cycles = [_cycle_payload(cycle, day_master, current_index)
              for cycle in result.cycles]
    direction_label = DIRECTION_LABELS.get(result.direction, "")
    summary = _summary(cycles, current_index, direction_label,
                       result.start_date, result.start_age, year)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "status": "ready",
        "reason": "",
        "direction": result.direction,
        "direction_label": direction_label,
        "start_date": result.start_date,
        "start_age": result.start_age,
        "current_year": year,
        "current_index": current_index,
        "cycles": cycles,
        "summary": summary,
        "interpretation": _interpretation(cycles[current_index], day_master) if current_index is not None else "",
        "reflection": (f"확인해 볼 일: {TEN_GOD_PRACTICE[cycles[current_index]['ten_god']]}"
                       if current_index is not None
                       and cycles[current_index]["ten_god"] in TEN_GOD_PRACTICE else ""),
        "limits": list(LIMITS),
    }
    return payload
