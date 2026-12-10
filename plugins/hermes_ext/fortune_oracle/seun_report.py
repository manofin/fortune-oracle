"""Display payload for the current 세운(歲運) and its 12 절기 months.

The values come from ``bazi_bridge``'s solar-term calculation
(lunar-javascript): the year pillar is read at the 입춘 instant of the year and
each month pillar at the midpoint between two 절기 instants. This module does
not calculate a chart, choose a year, or read a saved profile. When the precise
result is missing or malformed it says why instead of filling in a guess.

The reading vocabulary below is a versioned interpretation policy for
self-reflection and planning, not a prediction. A 세운 year or 월운 month is a
label in this system; it does not say that an event will or will not happen.
The integrated reading (``reading_narrative``) still does not use 대운·세운
(``PERIOD_NOTE``); this payload belongs to the calculated natal-chart panel.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, Optional

from .bazi_reference import get_ten_god
from .dayun_report import BRANCH_KOREAN, STEM_KOREAN

SCHEMA_VERSION = 1
RULE_VERSION = "seun-display-v1"
BASIS = "lichun_and_jieqi_utc_plus_8"

MONTH_BRANCHES = "寅卯辰巳午未申酉戌亥子丑"
MONTH_LABELS = ("인월", "묘월", "진월", "사월", "오월", "미월",
                "신월", "유월", "술월", "해월", "자월", "축월")
ELEMENT_LABELS = {"목": "목(木)", "화": "화(火)", "토": "토(土)",
                  "금": "금(金)", "수": "수(水)"}
STEM_ELEMENTS = {"甲": "목", "乙": "목", "丙": "화", "丁": "화", "戊": "토",
                 "己": "토", "庚": "금", "辛": "금", "壬": "수", "癸": "수"}
BRANCH_ELEMENTS = {"子": "수", "丑": "토", "寅": "목", "卯": "목", "辰": "토", "巳": "화",
                   "午": "화", "未": "토", "申": "금", "酉": "금", "戌": "토", "亥": "수"}
PILLAR = re.compile(r"^[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# 올해의 흐름을 읽는 문장 — 사건이 아니라 점검할 주제로만 쓴다.
YEAR_READING = {
    "비견": "내 기준과 속도를 다시 세우는 해로 읽습니다. 동료·가족과 역할이 겹치는 자리에서 내가 맡을 몫을 정리해 볼 만합니다.",
    "겁재": "여럿이 함께 쓰는 시간·돈·자원의 경계를 확인하는 해로 읽습니다. 함께하는 일이 늘수록 나눌 기준을 먼저 정하는 편이 좋습니다.",
    "식신": "배우고 만들며 즐기는 일에 시간을 배분하는 해로 읽습니다. 결과를 서두르기보다 꾸준히 손대는 습관을 만드는 쪽이 맞습니다.",
    "상관": "익숙한 규칙을 의심하고 새 방식을 시험하는 해로 읽습니다. 바꾸고 싶은 것 하나를 골라 작게 시험해 보는 편이 좋습니다.",
    "편재": "기회가 여러 방향에서 보이는 해로 읽습니다. 넓게 살피되 금액·기간·조건을 적어 확인하는 습관이 필요합니다.",
    "정재": "생활의 기준과 계획을 다시 정리하는 해로 읽습니다. 고정 지출과 시간표를 점검하면 마음이 덜 급해집니다.",
    "편관": "해야 할 일이 몰리거나 압박이 큰 장면을 다루는 해로 읽습니다. 우선순위를 정해 하나씩 끝내는 방식이 맞습니다.",
    "정관": "맡은 역할과 약속을 지키는 데 힘이 실리는 해로 읽습니다. 기준을 적어 두고 스스로 확인해 보세요.",
    "편인": "새로운 자료와 관점을 파고드는 해로 읽습니다. 관심이 흩어지지 않게 주제 하나를 정해 깊이 보는 편이 좋습니다.",
    "정인": "배운 것을 생활에 붙여 가는 해로 읽습니다. 자격·공부·돌봄처럼 오래 걸리는 일에 시간을 두는 쪽이 맞습니다.",
}
YEAR_PRACTICE = {
    "비견": "올해 지키고 싶은 기준 하나를 적고, 3개월마다 아직 맞는지 확인해 보세요.",
    "겁재": "함께 쓰는 돈이나 시간이 있다면, 나눌 기준을 한 줄로 정해 두세요.",
    "식신": "완성보다 손대는 습관을 목표로, 작은 결과물 하나를 꾸준히 만들어 보세요.",
    "상관": "바꾸고 싶은 규칙 하나를 골라, 작게 시험할 기간과 방법을 정해 보세요.",
    "편재": "새로 눈에 들어온 기회는 금액·기간·조건을 적은 뒤 결정하세요.",
    "정재": "올해의 고정 지출과 시간표를 표로 정리해, 줄일 하나를 정해 보세요.",
    "편관": "일이 몰릴 때 먼저 끝낼 하나와 미뤄도 되는 하나를 나눠 적어 보세요.",
    "정관": "맡은 일의 기준과 마감을 한 줄로 적어, 달마다 스스로 확인해 보세요.",
    "편인": "관심 있는 주제 하나를 정해, 읽은 것을 내 말로 한 문단 정리해 보세요.",
    "정인": "배우는 것을 생활의 한 장면에 적용해 보고, 달라진 점을 적어 보세요.",
}
YEAR_CAUTION = {
    "비견": "내 방식만 옳다고 밀면 함께하는 사람의 몫을 놓칠 수 있습니다.",
    "겁재": "나눌 기준 없이 함께 쓰면 내 시간과 돈이 먼저 비어 버릴 수 있습니다.",
    "식신": "즐기는 일에만 시간이 쏠리면 해야 할 관리가 밀릴 수 있습니다.",
    "상관": "바꾸려는 마음이 앞서면 이미 정한 약속을 흔들 수 있습니다.",
    "편재": "넓게 벌이기만 하면 하나도 끝내지 못할 수 있습니다.",
    "정재": "계획을 지키는 데만 매달리면 필요한 조정을 놓칠 수 있습니다.",
    "편관": "압박을 버티는 데 집중하다 몸과 휴식을 뒤로 미루기 쉽습니다.",
    "정관": "기준을 지키는 일이 늘면 다른 사람에게 같은 기준을 강요하게 될 수 있습니다.",
    "편인": "자료를 모으는 데 머물면 실행으로 옮기기 어려워집니다.",
    "정인": "배우는 시간이 길어지면 결정할 시점을 놓칠 수 있습니다.",
}
MONTH_PRACTICE = {
    "비견": "이 달에 내가 정한 기준 하나를 다시 확인해 보세요.",
    "겁재": "함께 쓰는 자원이 있다면 이 달에 나눌 몫을 정해 두세요.",
    "식신": "이 달에 손댈 작은 결과물 하나를 정해 보세요.",
    "상관": "이 달에 바꿔 볼 작은 규칙 하나를 골라 보세요.",
    "편재": "이 달에 본 기회의 조건을 적어 두고 결정하세요.",
    "정재": "이 달의 지출과 시간 계획을 한 번 점검해 보세요.",
    "편관": "이 달에 먼저 끝낼 일 하나를 정해 두세요.",
    "정관": "이 달에 지킬 약속과 마감을 한 줄로 적어 보세요.",
    "편인": "이 달에 읽을 주제 하나를 정해 정리해 보세요.",
    "정인": "배우는 것을 이 달 생활에 한 번 적용해 보세요.",
}

LIMITS = (
    "세운·월운의 간지와 기간은 입춘·절기 기반 정밀 계산(lunar-javascript) 결과입니다.",
    "절기 시각은 중국 표준시(UTC+8) 기준 표를 쓰고, 기간은 절입일의 달력 날짜로 적었습니다. 실제 절입 시각과 하루 차이가 날 수 있습니다.",
    "진태양시·경도 보정은 적용하지 않았습니다.",
    "세운·월운은 사건의 시기나 결과를 예측하지 않습니다. 이 체계에서 읽는 흐름과 참고할 실천 제안만 보여 줍니다.",
    "성향 리포트(통합 풀이)는 대운·세운을 쓰지 않습니다. 이 화면의 계산값은 그 리포트와 별개입니다.",
)


def _blocked(status: str, reason: str) -> Dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
            "status": status, "reason": reason, "as_of": "",
            "seun": None, "next_seun": None, "current_month_index": None,
            "months": [], "summary": [], "interpretation": "",
            "reflection": "", "caution": "", "limits": list(LIMITS)}


def _iso_date(value: Any) -> bool:
    """실제 달력에 있는 YYYY-MM-DD인지 확인한다(정규식만으로는 13월을 거른다)."""
    if not isinstance(value, str) or not ISO_DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _short_date(value: str) -> str:
    """'2026-02-04' → '2월 4일' (payload 형식은 호출 전에 검증한다)."""
    return f"{int(value[5:7])}월 {int(value[8:10])}일"


def _pillar_parts(pillar: str) -> tuple:
    return pillar[0], pillar[1]


def _valid_month(raw: Any, index: int) -> bool:
    if not isinstance(raw, dict):
        return False
    if raw.get("index") != index or raw.get("branch") != MONTH_BRANCHES[index]:
        return False
    if not isinstance(raw.get("pillar"), str) or not PILLAR.match(raw["pillar"]):
        return False
    start, end = raw.get("start_date"), raw.get("end_date")
    if not _iso_date(start) or not _iso_date(end):
        return False
    return start <= end


def _valid_seun(precise: Any, reference_date: str) -> Optional[Dict[str, Any]]:
    """bridge payload를 화면에 쓸 수 있는지 확인한다. 아니면 None."""
    if not isinstance(precise, dict) or precise.get("basis") != BASIS:
        return None
    year = precise.get("year")
    if type(year) is not int or not 1801 <= year <= 2099:
        return None
    pillar = precise.get("pillar")
    if not isinstance(pillar, str) or not PILLAR.match(pillar):
        return None
    start, end = precise.get("start_date"), precise.get("end_date")
    if not _iso_date(start) or not _iso_date(end) or end < start:
        return None
    if not start[:4].isdigit() or int(start[:4]) != year:
        return None
    next_year, next_pillar = precise.get("next_year"), precise.get("next_pillar")
    if next_year != year + 1 or not isinstance(next_pillar, str) or not PILLAR.match(next_pillar):
        return None
    months = precise.get("months")
    if not isinstance(months, list) or len(months) != 12:
        return None
    if not all(_valid_month(raw, index) for index, raw in enumerate(months)):
        return None
    if months[0]["start_date"] != start or months[-1]["end_date"] != end:
        return None
    if any(months[i]["end_date"] >= months[i + 1]["start_date"] for i in range(11)):
        return None
    if not start <= reference_date <= end:
        return None
    current = precise.get("current_month_index")
    if type(current) is not int or not 0 <= current <= 11:
        return None
    if not months[current]["start_date"] <= reference_date <= months[current]["end_date"]:
        return None
    if sum(months[i]["start_date"] <= reference_date <= months[i]["end_date"]
           for i in range(12)) != 1:
        return None
    return precise


def _month_payload(raw: Dict[str, Any], day_master: str, current: int) -> Dict[str, Any]:
    stem, branch = _pillar_parts(raw["pillar"])
    ten_god = get_ten_god(day_master, stem) if day_master else None
    return {
        "index": raw["index"],
        "order": raw["index"] + 1,
        "label": MONTH_LABELS[raw["index"]],
        "pillar": raw["pillar"],
        "pillar_korean": STEM_KOREAN.get(stem, "") + BRANCH_KOREAN.get(branch, ""),
        "stem": stem,
        "branch": branch,
        "stem_element": STEM_ELEMENTS.get(stem, ""),
        "branch_element": BRANCH_ELEMENTS.get(branch, ""),
        "ten_god": ten_god["name"] if isinstance(ten_god, dict) else "",
        "start_date": raw["start_date"],
        "end_date": raw["end_date"],
        "is_current": raw["index"] == current,
    }


def build_seun_report(eight_char: Any, precise_seun: Any, reference_date: Any) -> Dict[str, Any]:
    """Build the JSON-safe 세운·월운 payload, or an explicit blocked state.

    Only the day stem of the natal chart is needed for the ten-god labels, so a
    chart without a birth time still gets this panel. The year and month pillars
    are never recalculated here; an unusable precise value is reported.
    """
    if not isinstance(eight_char, dict) or not eight_char:
        return _blocked("unavailable", "사주 계산 결과가 없어 세운·월운을 표시하지 않았습니다.")
    day_master = eight_char.get("day", "")[:1]
    if not day_master or day_master not in STEM_KOREAN:
        return _blocked("unavailable", "일간을 확인하지 못해 세운·월운을 표시하지 않았습니다.")
    if not _iso_date(reference_date):
        return _blocked("unavailable", "기준 날짜를 확인하지 못해 세운·월운을 표시하지 않았습니다.")
    precise = _valid_seun(precise_seun, reference_date)
    if precise is None:
        return _blocked("unavailable", "절기 기반 세운·월운 계산 결과를 받지 못했습니다.")

    current = precise["current_month_index"]
    months = [_month_payload(raw, day_master, current) for raw in precise["months"]]
    stem, branch = _pillar_parts(precise["pillar"])
    next_stem, next_branch = _pillar_parts(precise["next_pillar"])
    ten_god = get_ten_god(day_master, stem)
    ten_god_name = ten_god["name"] if isinstance(ten_god, dict) else ""
    current_month = months[current]

    summary = [
        f"{precise['year']}년 세운은 입춘({_short_date(precise['start_date'])})부터 "
        f"다음 입춘 전날({_short_date(precise['end_date'])})까지 "
        f"{precise['pillar']}({STEM_KOREAN.get(stem, '')}{BRANCH_KOREAN.get(branch, '')})로 읽습니다.",
        f"지금은 {current_month['label']}({_short_date(current_month['start_date'])}~"
        f"{_short_date(current_month['end_date'])}) "
        f"{current_month['pillar']}({current_month['pillar_korean']})입니다.",
        f"다음 세운은 {precise['next_year']}년 "
        f"{precise['next_pillar']}({STEM_KOREAN.get(next_stem, '')}{BRANCH_KOREAN.get(next_branch, '')})입니다.",
    ]
    element = ELEMENT_LABELS.get(STEM_ELEMENTS.get(stem, ""), "")
    interpretation = (
        f"세운 천간 {stem}({STEM_KOREAN.get(stem, stem)})은 일간 {day_master}"
        f"({STEM_KOREAN.get(day_master, day_master)}) 기준 {ten_god_name}입니다. "
        if ten_god_name else
        f"세운 천간은 {stem}({STEM_KOREAN.get(stem, stem)})이고 일간은 {day_master}"
        f"({STEM_KOREAN.get(day_master, day_master)})입니다. "
    )
    if element:
        interpretation += f"천간의 오행은 {element}입니다. "
    interpretation += YEAR_READING.get(ten_god_name, "")

    payload = {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "status": "ready",
        "reason": "",
        "as_of": reference_date,
        "seun": {
            "year": precise["year"],
            "pillar": precise["pillar"],
            "pillar_korean": STEM_KOREAN.get(stem, "") + BRANCH_KOREAN.get(branch, ""),
            "stem": stem,
            "branch": branch,
            "stem_element": STEM_ELEMENTS.get(stem, ""),
            "branch_element": BRANCH_ELEMENTS.get(branch, ""),
            "ten_god": ten_god_name,
            "start_date": precise["start_date"],
            "end_date": precise["end_date"],
        },
        "next_seun": {
            "year": precise["next_year"],
            "pillar": precise["next_pillar"],
            "pillar_korean": STEM_KOREAN.get(next_stem, "") + BRANCH_KOREAN.get(next_branch, ""),
        },
        "current_month_index": current,
        "months": months,
        "summary": summary,
        "interpretation": interpretation.strip(),
        "reflection": (f"올해의 실천: {YEAR_PRACTICE[ten_god_name]}"
                       if ten_god_name in YEAR_PRACTICE else ""),
        "caution": (f"올해 살펴볼 점: {YEAR_CAUTION[ten_god_name]}"
                    if ten_god_name in YEAR_CAUTION else ""),
        "month_practice": MONTH_PRACTICE.get(current_month["ten_god"], ""),
        "limits": list(LIMITS),
    }
    return payload
