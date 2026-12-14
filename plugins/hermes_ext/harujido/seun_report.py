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
    "비견": "올해는 일하는 속도를 누구에게 맞추는지 살펴봐요. 동료가 먼저 끝내면 나도 손이 빨라지나요?",
    "겁재": "올해는 함께 쓰는 돈과 시간을 어떻게 나누는지 봐요. 모임을 준비한다면 장을 보는 시간도 누군가의 몫이에요.",
    "식신": "올해는 만들다 만 것에 다시 손을 대는 순간을 눈여겨봐요. 다시 손이 간다면 어디부터 이어 하고 싶나요?",
    "상관": "올해는 늘 해 오던 일의 순서를 되짚어 봐요. 이미 끝낸 단계를 또 거친다면 두 번 필요한 이유가 뭘까요?",
    "편재": "올해는 여러 제안에 어떻게 답하는지 살펴봐요. 같은 금액을 제시해도 준비에 드는 시간까지 같을까요?",
    "정재": "올해는 달마다 나가는 돈과 되풀이되는 일정을 함께 봐요. 지난달과 달라진 금액이나 시간이 있나요?",
    "편관": "올해는 급한 일이 겹칠 때의 선택을 살펴봐요. 나중에 부탁받은 일의 마감이 더 이르다면 어느 쪽부터 시작하나요?",
    "정관": "올해는 맡은 일의 끝을 어디로 보는지 짚어요. 내 몫을 마치면 끝일까요, 다음 사람이 이어받았는지 살펴야 끝일까요?",
    "편인": "올해는 같은 일을 다르게 설명한 두 글을 나란히 놓고 읽어 봐요. 어디까지 같은 얘기를 하다 갈라지나요?",
    "정인": "올해는 배운 것을 어디에 쓰는지 봐요. 처음엔 도움을 받았지만 이제는 혼자 해내는 일이 있나요?",
}
YEAR_PRACTICE = {
    "비견": "하루에 무리 없이 마칠 분량을 적어 두고 석 달마다 아직 알맞은지 돌아보세요.",
    "겁재": "함께 맡은 일이라면 준비부터 뒷정리까지 각자 들인 시간을 적어 보세요.",
    "식신": "하던 일을 다시 시작할 수 있게 다음에 손댈 곳을 적어 두세요.",
    "상관": "되풀이하는 일 하나를 골라 한 번만 해도 되는지 담당자에게 물어보세요.",
    "편재": "제안마다 준비를 시작할 날과 마칠 날을 달력에 표시해 보세요.",
    "정재": "지난달 달력과 지출 내역을 펴고 이번 달에도 챙길 날짜와 금액을 적어 보세요.",
    "편관": "급한 일을 맡으면 언제까지 끝내야 할지 먼저 물어보세요.",
    "정관": "새 일을 맡을 때 어디까지 마치면 될지 한 문장으로 합의해 두세요.",
    "편인": "결론이 갈린 대목에서 두 글이 각각 어떤 근거를 드는지 살펴보세요.",
    "정인": "예전에 적은 공부 계획에서 이제 혼자 할 수 있는 일에 표시해 보세요.",
}
YEAR_CAUTION = {
    "비견": "함께 정할 몫까지 혼자 정하진 마세요.",
    "겁재": "들인 시간이 같아도 나누고 싶은 몫까지 같다고 짐작하지 마세요.",
    "식신": "만들던 일에 더 시간을 쓰기 전에 오늘까지 마칠 일도 살펴보세요.",
    "상관": "순서를 바꾸면 다른 사람이 맡은 일도 달라지는지 먼저 살펴보세요.",
    "편재": "새 일을 맡기 전에 이미 약속한 날짜와 겹치지 않는지 살펴보세요.",
    "정재": "한 달만 보고 정하기 어렵다면 계절에 따라 쓰임이 달라지는지도 짚어 보세요.",
    "편관": "일이 몰려도 쉬기로 한 시간까지 일정으로 채우지 마세요.",
    "정관": "내 기준을 동료에게도 요구하기 전에 함께 정한 약속인지 돌아보세요.",
    "편인": "자료를 더 찾기 전에 어떤 질문에 답하려 했는지 다시 읽어 보세요.",
    "정인": "더 배우고 싶은 게 있어도 결정을 내릴 날짜는 따로 챙기세요.",
}
MONTH_PRACTICE = {
    "비견": "이번 달 일정에 내 뜻대로 쓸 시간을 한 칸 남겨 두세요.",
    "겁재": "함께 준비하는 일이 있다면 뒷정리는 누가 맡을지도 정해 두세요.",
    "식신": "이번 달에 이어서 만들고 싶은 것 하나를 골라 보세요.",
    "상관": "이번 달에 되풀이한 일에서 한 번만 해도 되는 단계를 찾아보세요.",
    "편재": "검토 중인 제안이 있다면 답을 줄 날짜를 달력에 적어 두세요.",
    "정재": "지난달과 같은 날에 나간 돈 중 금액이 바뀐 항목을 찾아보세요.",
    "편관": "이번 달에 마감이 겹치는 날이 있다면 먼저 끝낼 일을 골라 두세요.",
    "정관": "이번 달에 맡은 일의 마지막 단계를 누구에게 넘길지 정해 보세요.",
    "편인": "최근 읽은 글의 여백에 아직 풀리지 않은 질문을 남겨 보세요.",
    "정인": "이번 달에 배운 내용을 자료 없이 한 번 설명해 보세요.",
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
        f"{precise['pillar']}({STEM_KOREAN.get(stem, '')}{BRANCH_KOREAN.get(branch, '')})의 해예요.",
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
