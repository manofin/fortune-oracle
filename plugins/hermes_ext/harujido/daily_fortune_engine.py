#!/usr/bin/env python3
"""Slice 1 — Deterministic personalized daily fortune engine.

Replaces the hardcoded static text in core._render_fortune with a fortune that is
derived from chart element counts and today's day pillar (일진).
Scores are entertainment heuristics, not calibrated probabilities. The two least
represented elements approximate favorable elements, not a full 용신 analysis;
Dayun pillars and solar-term start are computed by lunar-javascript (sect 2).
Its calendar-year cycle intervals feed an explicit, bounded interpretive score
adjustment; this is not an empirically calibrated prediction. Missing gender or
birth time leaves that adjustment at zero instead of inventing a cycle.

Design constraints:
- Deterministic: same profile + same date => same output. No RNG, no LLM.
- Privacy: never emits birth_date, birth_time, birth_place, name_hanja.
- Fail-closed: if the chart cannot be computed, returns None so the caller can
  fall back to the existing static text. Never raises into the bot handler.
- Recomputes per call (the existing kline.py does the same); the dominant cost is
  a single Node subprocess, which bazi_bridge already bounds with a 5s timeout.

Not a medical, investment, or legal instruction. 오락과 자기성찰용.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import math
from typing import Any, Dict, Mapping, NamedTuple, Optional

from .bazi_reference import get_ten_god
from .bazi_relations import LIU_CHONG, LIU_HE, SAN_HE

KST_OFFSET_HOURS = 9


def _display_score(score: float) -> int:
    """Round 0..100 score half-up to match JS Math.round."""
    return int(math.floor(score + 0.5))

# 오행 상생/상극 관계 (bazi_element_strength와 동일한 표를 쓰지 않고
# 여기서 자기완결적으로 정의 — 의존성 없이 동작하기 위함)
SHENG = {"목": "화", "화": "토", "토": "금", "금": "수", "수": "목"}
KE = {"목": "토", "토": "수", "수": "화", "화": "금", "금": "목"}

# Each slot uses a disjoint part of the shared Korean/English keyword vocabulary.
_STEM_KEYWORD = {
    "비견": "기준", "겁재": "균형", "식신": "표현", "상관": "유연", "편재": "선별",
    "정재": "숫자", "편관": "결단", "정관": "계획", "편인": "관심", "정인": "정리",
}
# Each entry keeps its keyword and gives the yang-branch then yin-branch wording.
_BRANCH_FOCUS = {
    "same": ("방향", ("지난번에 세운 기준도 떠올려 봐요.", "비슷한 선택을 할 때 무엇을 먼저 따졌는지 짚어요.")),
    "output": ("행동", ("말로 정한 일은 글로도 남겨요.", "떠오른 생각을 어떻게 보여 줄지 골라요.")),
    "input": ("배움", ("전에 써 본 방법은 그때의 결과도 짚어요.", "전에 배운 것 중 하나를 지금 하는 일에 써 봐요.")),
    "pressure": ("회복", ("시간이 모자라면 어디서 멈출지 정해요.", "요청이 몰리면 오늘 할 일의 범위부터 좁혀요.")),
    "wealth": ("저축", ("들인 시간과 비용도 예상과 맞춰 봐요.", "남은 시간과 비용으로 어디까지 할지 따로 계산해요.")),
    "육충": ("대처", ("시간이 겹치면 미룰 일을 골라요.", "일정이 어긋나면 옮길 수 있는 약속부터 봐요.")),
    "육합": ("연결", ("함께 정한 일은 서로 어떻게 기억하는지 맞춰 봐요.", "같이 할 일은 서로 생각한 날짜부터 맞춰 봐요.")),
    "삼합": ("성장", ("따로 한 일도 겹치는 부분은 묶어요.", "각자 준비한 것을 어떻게 한데 모을지 정리해요.")),
}
_RHYTHM_KEYWORD = {
    "same": "안정", "output": "속도", "input": "시작", "pressure": "정돈", "wealth": "마무리",
}

ASPECT_ELEMENT = {
    "종합": None,
    "활동": "화",
    "관계": "목",
    "재물": "금",
    "건강": "수",
}

ASPECT_TITLE = {
    "종합": "종합 운세",
    "활동": "활동·업무 운세",
    "관계": "관계·소통 운세",
    "재물": "재물 운세",
    "건강": "컨디션 운세",
}

HARUJIDO_MASTERS = {
    "관음": "고민을 말로 꺼내놓으면 정리됩니다.",
    "태허": "큰 틀보다 오늘의 한 걸음을 먼저 두는 편이 좋습니다.",
    "티코": "일정 하나를 지우면 속도가 나옵니다.",
    "자허": "미뤄 둔 답장 하나를 짧게 끝내 보세요.",
}


def _kst_today() -> date:
    return datetime.now(timezone(timedelta(hours=KST_OFFSET_HOURS))).date()


def _stem_element(stem: str) -> str:
    """천간 → 오행. 엔진은 한자(庚), 내부 표는 한글(경) — 둘 다 받는다."""
    s = _to_korean_stem(stem)
    return {
        "갑": "목", "을": "목",
        "병": "화", "정": "화", "무": "토",
        "기": "토",
        "경": "금", "신": "금",
        "임": "수", "계": "수",
    }.get(s, "")


def _branch_element(branch: str) -> str:
    """지지 → 오행. 한자/한글 양쪽 수용."""
    s = _to_korean_branch(branch)
    return {
        "인": "목", "묘": "목", "진": "토",
        "사": "화", "오": "화", "유": "금",
        "신": "금", "술": "토", "축": "토", "미": "토",
        "해": "수", "자": "수",
    }.get(s, "")


_HANZI_STEM = {
    "甲": "갑", "乙": "을", "丙": "병", "丁": "정", "戊": "무",
    "己": "기", "庚": "경", "辛": "신", "壬": "임", "癸": "계",
}
_HANZI_BRANCH = {
    "子": "자", "丑": "축", "寅": "인", "卯": "묘", "辰": "진", "巳": "사",
    "午": "오", "未": "미", "申": "신", "酉": "유", "戌": "술", "亥": "해",
}
_STEM_HANZI = {ko: han for han, ko in _HANZI_STEM.items()}
_BRANCH_HANZI = {ko: han for han, ko in _HANZI_BRANCH.items()}
_BRANCHES = tuple(_BRANCH_HANZI)


def _to_korean_stem(ch: str) -> str:
    return _HANZI_STEM.get(ch, ch)


def _to_korean_branch(ch: str) -> str:
    return _HANZI_BRANCH.get(ch, ch)


def _element_key(raw: str) -> str:
    """'화(火)' → '화', '火' → '화', '화' → '화'."""
    for ko, han in (("목", "木"), ("화", "火"), ("토", "土"), ("금", "金"), ("수", "水")):
        if raw.startswith(ko) or raw.startswith(han):
            return ko
    return raw


def _day_pillar_for(target: date) -> Optional[str]:
    """일진(날짜의 천간지지) — JDN 기반 결정론적 계산.

    2000-01-01은 무오일. (JDN + 49) % 60 → 0=甲子.
    """
    a = (14 - target.month) // 12
    y = target.year + 4800 - a
    m = target.month + 12 * a - 3
    jdn = target.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    stems = list("갑을병정무기경신임계")  # 10간 정순 — 순서를 틀면 전 날짜가 밀린다
    idx = (jdn + 49) % 60  # lunar-javascript getDayInGanZhiExact와 17/17 일치 검증됨
    return stems[idx % 10] + _BRANCHES[idx % 12]


def _strength_score(elements: Mapping[str, int]) -> float:
    """오행 분포 → 0..1 균형도. 한 오행이 몰수록 낮다."""
    total = sum(elements.values())
    if total <= 0:
        return 0.0
    max_share = max(elements.values()) / total
    return max(0.0, min(1.0, 1.0 - (max_share - 0.2) / 0.6))


def _element_day_relation(day_master_element: str, day_element: str) -> str:
    """일간 기준 일진 오행의 관계."""
    if not day_master_element or not day_element:
        return "unknown"
    if day_element == day_master_element:
        return "same"          # 비견/겁재 — 자기 확장에 편한 날
    if SHENG.get(day_master_element) == day_element:
        return "output"        # 식상 — 말이 나오고 표현이 풀리는 날
    if SHENG.get(day_element) == day_master_element:
        return "input"         # 인성 — 배우고 안정되는 날
    if KE.get(day_master_element) == day_element:
        return "wealth"        # 재성 — 일간이 극하는 오행
    if KE.get(day_element) == day_master_element:
        return "pressure"      # 관성 — 일간을 극하는 오행
    return "unknown"


RELATION_LINE = {
    "same": "일간과 일진의 지지는 같은 오행에 속해요.",
    "output": "내 오행이 날짜의 오행을 돕는 상생 관계예요.",
    "input": "날짜의 오행이 내 오행을 돕는 상생 관계예요.",
    "pressure": "날짜의 오행이 내 오행을 제어하는 상극 관계예요.",
    "wealth": "내 오행이 날짜의 오행을 제어하는 상극 관계예요.",
    "unknown": "두 오행의 관계를 확인하지 못했어요.",
}

# Second sentence of the daily action: a follow-up check chosen by the element
# relation between the day master and the daily branch. It is appended to the
# stem's ten-god task, so the pair (ten god, branch relation) selects the action.
_RELATION_CHECK = {
    "same": ("가장 중요하게 본 기준도 적어 두세요.", "어느 쪽을 골라도 지킬 기준을 하나 정하세요."),
    "output": ("남에게 설명할 핵심만 한 줄로 쓰세요.", "막상 설명하기 어려운 부분을 한 번 소리 내어 말해 보세요."),
    "input": ("다시 써 볼 방법을 골라 두세요.", "기억해 둘 방법 옆에 언제 쓸지도 적어 보세요."),
    "pressure": ("쉴 시간도 남겨 두세요.", "오늘 못 끝내는 일은 언제 이어 갈지 정하세요."),
    "wealth": ("시간·비용의 한도도 정하세요.", "다 하고도 시간과 돈이 얼마나 남을지 짚어 보세요."),
    "unknown": ("다음에 할 일 하나를 정해 두세요.", "끝난 뒤 확인할 일도 하나 남겨 두세요."),
}

# A clash (육충) or harmony (육합) between the natal day branch and the daily
# branch replaces the relation check, so charts sharing a day stem differ.
_NATAL_BRANCH_CHECK = {
    "삼합": ("같이 할 일은 한데 모아 두세요.", "각자 마친 일을 어디에서 이어 붙일지 정해 보세요."),
    "육충": ("옮길 시간도 함께 적어 두세요.", "바뀐 일정은 다른 약속과 겹치지 않는지 보세요."),
    "육합": ("함께 정한 건 한 줄로 남기세요.", "서로 맡기로 한 일부터 다시 맞춰 보세요."),
}

# The follow-up check above is written for any task, so a few (ten-god group,
# branch relation) pairs read as a second, unrelated topic: a subscription check
# followed by "남에게 설명할 핵심" (정재 + output). Those pairs use a bridge that
# keeps the relation's theme (표현·정리·여유·일정·합의) on the group's own task.
# Every other pair keeps the shared sentence. Within one group every key still
# maps to a different sentence, so the PR #56 variety guarantees are unchanged.
_TEN_GOD_GROUP = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "편재": "재성",
    "정재": "재성", "편관": "관성", "정관": "관성", "편인": "인성", "정인": "인성",
}
_GROUP_CHECK = {
    "재성": {
        "output": ("계속할지 바꿀지, 그 이유를 한 줄로 적어 두세요.", "시간이나 비용이 달라진 곳을 한 줄로 설명해 보세요."),
        "input": ("비교한 금액과 시간은 한곳에 정리해 두세요.", "지난번에 들인 시간과 돈도 함께 적어 보세요."),
        "pressure": ("무리 없이 감당할 범위도 정해 두세요.", "지금 맡아도 지킬 수 있는 시간과 비용의 한도를 정하세요."),
        "육충": ("옮겨도 되는 날짜에 표시하세요.", "날짜를 바꾸면 비용도 달라지는지 살펴보세요."),
        "육합": ("같이 낼 몫은 미리 정해 두세요.", "함께 쓰기로 한 돈과 각자 낼 돈을 나눠 보세요."),
    },
    "관성": {
        "output": ("어디까지 마쳤는지도 알려 주세요.", "아직 끝내지 못한 일도 한 줄로 덧붙이세요."),
        "input": ("받은 요청은 한곳에 모아 두세요.", "전에 받았던 요청과 달라진 조건을 짚어 보세요."),
    },
}


def _follow_up_check(ten_god: str, key: str, polarity: int) -> str:
    """Follow-up for a branch relation or 육충/육합 key, bridged to the ten-god group."""
    shared = _NATAL_BRANCH_CHECK.get(key) or _RELATION_CHECK[key]
    return _GROUP_CHECK.get(_TEN_GOD_GROUP[ten_god], {}).get(key, shared)[polarity]


# Safety sentences are attached by the day's domain and never replace the
# ten-god caution: money days (a 재성 stem or a 재성 branch relation) always carry
# the no-gain-guarantee line, and pressure (관성 branch) days the health line.
_MONEY_SAFETY_CAUTION = "점수와 상관없이 이익을 보장하지 않습니다. 중요한 결정은 실제 조건을 보고 정하세요."
_HEALTH_SAFETY_CAUTION = "이 점수로 건강 상태를 판단하지 마세요. 쉬어야 할 때는 무리하지 마세요."
_RELATION_SAFETY_CAUTION = {
    "wealth": _MONEY_SAFETY_CAUTION,
    "pressure": _HEALTH_SAFETY_CAUTION,
}
_MONEY_TEN_GODS = frozenset({"편재", "정재"})


def _safety_cautions(ten_god: str, relation: str) -> list[str]:
    lines = []
    if ten_god in _MONEY_TEN_GODS or relation == "wealth":
        lines.append(_MONEY_SAFETY_CAUTION)
    if relation == "pressure":
        lines.append(_HEALTH_SAFETY_CAUTION)
    return lines

# Theme, action and caution for the daily stem's ten-god role. Each action
# specifies a different task, even when two roles share an element.
_STEM_PRACTICE = {
    "비견": ("남의 답을 듣기 전에 내 기준부터 세워요.",
           "막힌 일이 있다면 이미 시도한 방법을 적어 보세요.",
           "혼자 풀다가 동료의 일까지 늦추지 마세요."),
    "겁재": ("둘이 같은 일을 맡았다면 나눌 곳을 찾아요.",
           "같이 할 일 옆에 각자 이름을 적어 보세요.",
           "상의하기 전에 상대 몫까지 정해 두지 마세요."),
    "식신": ("만들고 싶은 게 있다면 손이 가는 부분부터 시작해요.",
           "아직 표현하고 싶은 게 있다면 다듬는 일은 잠시 미뤄 두세요.",
           "마무리하기 전에 처음 담으려던 것이 들어 있는지 살펴보세요."),
    "상관": ("같은 일을 두 번 한다면 어디서 되풀이되는지 살펴요.",
           "한 번만 해도 되는 단계에 표시해 보세요.",
           "단계를 빼기 전에 그 결과를 쓰는 사람이 있는지 물어보세요."),
    "편재": ("새 제안을 받으면 준비할 시간까지 따져요.",
           "새 제안이 있다면 하던 일과 새 일의 마감을 적어 보세요.",
           "빈 시간만 보고 바로 수락하지 마세요."),
    "정재": ("매달 나가는 돈도 지난달과 금액이 같은지 살펴요.",
           "정기 결제가 있다면 두 달치 내역을 펼쳐 보세요.",
           "금액이나 날짜가 달라졌다면 바뀐 조건부터 살펴보세요."),
    "편관": ("급한 요청을 받으면 마감부터 물어요.",
           "기다리는 사람이 있다면 답할 시각을 알려 주세요.",
           "내 일정을 보기 전에 맡겠다고 답하지 마세요."),
    "정관": ("맡은 일은 함께 정한 기준과 순서에 맞춰요.",
           "약속한 조건 중 아직 못 챙긴 것에 표시하세요.",
           "모호한 대목은 마감 전에 물어보세요."),
    "편인": ("답이 막히면 다른 분야에서 닮은 문제를 찾아요.",
           "닮은 사례가 있다면 풀이 순서를 따라가 보세요.",
           "같은 방법을 쓰기 전에 조건이 다른 곳부터 살펴보세요."),
    "정인": ("방금 배운 것을 내 말로 풀어요.",
           "배운 게 있다면 자료를 덮고 예를 하나 들어 보세요.",
           "기억이 흐릿한 대목은 배운 자료에서 다시 찾아보세요."),
}


class _Practice(NamedTuple):
    ten_god: str
    keywords: list[str]
    theme: str
    action: str
    caution: str
    basis: str
    natal_relation: str


def natal_branch_relation(natal_branch: str, daily_branch: str, hour_branch: str = "") -> str:
    """Match the daily reading's branch interactions using Korean branch names."""
    pair = frozenset({_BRANCH_HANZI.get(natal_branch), _BRANCH_HANZI[daily_branch]})
    if (pair | {_BRANCH_HANZI.get(hour_branch)}) in SAN_HE:
        return "삼합"
    if pair in LIU_CHONG:
        return "육충"
    if pair in LIU_HE:
        return "육합"
    return ""


def _daily_practice(natal_day: str, daily_pillar: str, relation: str, *,
                    hour: str = "", dayun: str = "", favorable: bool = False) -> _Practice:
    """Compose the stem task with day-branch context and the available natal rhythm."""
    stem, branch = daily_pillar
    master = _STEM_HANZI[_to_korean_stem(natal_day[0])]
    ten_god = get_ten_god(master, _STEM_HANZI[stem])["name"]
    theme, task, caution = _STEM_PRACTICE[ten_god]
    caution = " ".join([caution, *_safety_cautions(ten_god, relation)])
    # The preceding RELATION_LINE already explains the direction of the five elements.
    evidence = [f"일진 천간 {stem}의 십신({ten_god})과"]

    natal_branch = _to_korean_branch(natal_day[1:2])
    hour_branch = _to_korean_branch(hour[1:2])
    natal_relation = natal_branch_relation(natal_branch, branch, hour_branch)
    key = natal_relation or relation
    polarity = _BRANCHES.index(branch) % 2
    keyword, focus_variants = _BRANCH_FOCUS[key]
    focus = focus_variants[polarity]
    check = _follow_up_check(ten_god, key, polarity)
    if natal_relation == "삼합":
        evidence.append(f"일지 {natal_branch}·시지 {hour_branch}·일진 지지 {branch}의 삼합을 봤어요.")
    elif natal_relation:
        evidence.append(f"일지 {natal_branch}·일진 지지 {branch}의 {natal_relation}을 봤어요.")
    else:
        evidence.append(f"지지({branch})를 봤어요.")

    # Even without an hour, use a calculated branch. Never substitute a clock time.
    day_element = _branch_element(branch)
    rhythm = _element_day_relation(_branch_element(hour_branch or natal_branch), day_element)
    rhythm_word = _RHYTHM_KEYWORD[rhythm]
    rhythm_source = f"시지 {hour_branch}" if hour_branch else f"일지 {natal_branch}"
    evidence.append(f"셋째 키워드는 {rhythm_source} 기준이에요.")
    if not natal_relation and dayun and _stem_element(dayun[0]) == day_element:
        keyword = "안정감"
    elif favorable and not natal_relation:
        keyword = "묵묵함"
    keywords = [_STEM_KEYWORD[ten_god], keyword, rhythm_word]
    return _Practice(ten_god, keywords, f"{theme} {focus}", f"{task} {check}", caution,
                     " ".join(evidence), natal_relation)


# Favorable elements weigh more on the branch. Stem relations are further
# apart so a favorable-element adjustment cannot cancel the 10-stem cycle.
_BRANCH_POINTS = {"same": 3, "output": 2, "input": 1, "wealth": -1, "pressure": -2}
_STEM_POINTS = {"same": 6, "output": 3.5, "input": 1, "wealth": -4, "pressure": -8}
_NATAL_POINTS = {"삼합": 4, "육합": 3, "육충": -4, "": 0}


def _score_for(daily_score: float, elements: Mapping[str, int], branch_element: str, aspect: str) -> float:
    """Apply the aspect adjustments to the shared daily index, then bound it once."""
    aspect_bonus = 8 if branch_element == ASPECT_ELEMENT.get(aspect) else 0
    return max(0.0, min(100.0, daily_score + aspect_bonus + _aspect_component(elements, aspect)))


def _aspect_component(elements: Mapping[str, int], aspect: str) -> float:
    """영역별 소수 보정 (-6..+6).

    종합은 0. 그 외 4개 영역은 해당 오행이 원국에 얼마나 있는지를 반영해
    같은 날짜·같은 사람이라도 영역별로 체감 지수가 달라지게 한다.
    """
    el = ASPECT_ELEMENT.get(aspect)
    if not el:
        return 0.0
    total = sum(elements.values()) or 1
    share = elements.get(el, 0) / total
    # 20%면 중립, 그 위는 +, 아래는 -
    return max(-6.0, min(6.0, (share - 0.2) * 40.0))


def _grade(score: float) -> str:
    if score >= 78:
        return "힘을 모으는 날"
    if score >= 62:
        return "순풍"
    if score >= 46:
        return "평온"
    if score >= 32:
        return "속도 조절"
    return "여유를 두는 날"


def build_personalized_daily(
    profile: Optional[Mapping[str, Any]],
    *,
    target_date: Optional[date] = None,
    aspect: str = "종합",
    language: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """개인화 일일 운세 생성. 실패 시 None.

    Returns dict with keys: score, grade, date, day_pillar, day_element,
    relation, keywords, lines, dayun_theme, disclaimer.
    """
    if not isinstance(profile, Mapping):
        return None
    birth_date = profile.get("birth_date")
    if not isinstance(birth_date, str):
        return None
    birth_date = birth_date.strip()
    if not birth_date:
        return None

    try:
        from . import bazi_bridge  # type: ignore
    except Exception:
        try:
            from plugins.hermes_ext.harujido import bazi_bridge  # type: ignore
        except Exception:
            return None

    try:
        result = bazi_bridge.calculate_bazi_from_profile(dict(profile))
    except Exception:
        return None
    if not getattr(result, "ok", False) or not getattr(result, "eight_char", None):
        return None

    try:
        from .localization import localize_daily, language_code
        reading = _daily_from_chart(profile, result, target_date or _profile_today(profile), aspect)
        return localize_daily(reading, language_code(language if language is not None else profile.get("language")))
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return None


def build_personalized_series(
    profile: Optional[Mapping[str, Any]], dates: list[date], *, aspect: str = "종합",
) -> Optional[list[Dict[str, Any]]]:
    """Calculate a chart once per request, then score every date; never return partial data."""
    if not isinstance(profile, Mapping) or not isinstance(profile.get("birth_date"), str):
        return None
    if not profile["birth_date"].strip():
        return None
    try:
        from .bazi_bridge import calculate_bazi_from_profile
        result = calculate_bazi_from_profile(dict(profile))
        if not result.ok or not result.eight_char:
            return None
        readings = [_daily_from_chart(profile, result, d, aspect) for d in dates]
        return readings if all(readings) else None
    except Exception:
        return None


def _profile_today(profile=None):
    from .localization import local_today, reading_zone
    # Preserve the existing default clock seam while honoring explicit overseas zones.
    zone = reading_zone(profile)
    return _kst_today() if zone.key == "Asia/Seoul" else local_today(profile)


def _section_line(section: Mapping[str, str]) -> str:
    qualifier = f" ({section['qualifier']})" if section["qualifier"] else ""
    return f"{section['title']}{qualifier}: {section['text']}"


def _daily_from_chart(profile: Mapping[str, Any], result: Any, target_date: date, aspect: str) -> Dict[str, Any]:
    """Shared interpretation for single-day and period readings. No subprocesses."""
    birth_date = profile["birth_date"].strip()
    ec = result.eight_char
    if any(not ec.get(key) for key in ('year', 'month', 'day')):
        raise ValueError('Unresolved birth pillars cannot support a numeric score')
    if not result.ok or not result.elements:
        raise ValueError("Incomplete chart")
    counts = {_element_key(k): v for k, v in result.elements.items()}
    if any(k not in ("목", "화", "토", "금", "수") or type(v) is not int or v < 0
           for k, v in counts.items()):
        raise ValueError("Invalid element counts")
    # Equal counts use canonical order: 목, 화, 토, 금, 수.
    # Only successful calculations may omit zero-count elements.
    elements = {e: counts.get(e, 0) for e in "목화토금수"}
    day_pillar_today = _day_pillar_for(target_date)
    if not day_pillar_today:
        raise ValueError("Missing day pillar")

    day_master = ec.get("day", "")[:1]
    dm_element = _stem_element(day_master)
    stem, branch = day_pillar_today
    stem_element = _stem_element(stem)
    branch_element = _branch_element(branch)
    if not dm_element or not stem_element or not branch_element or sum(elements.values()) <= 0:
        raise ValueError("Incomplete chart")

    # 용신(오용) 근사: 세기가 낮은 오행을 보강. 전용 세력 모듈 대신
    # 오행 분포의 최약 2개로 근사 — heuristic임을 문서에 명시.
    ordered = sorted(elements.items(), key=lambda kv: kv[1])
    favorable = {e for e, _ in ordered[:2]}

    # 실제 절기 기반 대운 간지. 연도 구간 선택과 해석 보정은 명시적으로 분리한다.
    dayun_theme = ""
    dayun_pillar = ""
    dayun_years = None
    dayun_adjustment = 0.0
    dayun_data = getattr(result, "dayun", None)
    if isinstance(dayun_data, dict):
        for cycle in dayun_data.get("cycles", []):
            if cycle["start_year"] <= target_date.year <= cycle["end_year"]:
                dayun_pillar = cycle["pillar"]
                dayun_years = (cycle["start_year"], cycle["end_year"])
                cycle_element = _stem_element(dayun_pillar[:1])
                if not cycle_element:
                    raise ValueError("Invalid dayun pillar")
                cycle_relation = _element_day_relation(dm_element, cycle_element)
                dayun_adjustment = {"same": 2, "output": 1, "input": 2,
                                    "pressure": -2, "wealth": -1}.get(cycle_relation, 0)
                dayun_adjustment += 2 if cycle_element in favorable else -2
                dayun_theme = f"{dayun_pillar}({cycle_element}) · 연도 구간 {cycle['start_year']}–{cycle['end_year']}"
                break

    relation = _element_day_relation(dm_element, branch_element)
    practice = _daily_practice(ec["day"], day_pillar_today, relation, hour=ec.get("time") or "",
                               dayun=dayun_pillar, favorable=branch_element in favorable)
    ten_god, keywords, theme, action, caution, practice_basis, natal_relation = practice

    # The 10 stems and 12 branches repeat together every 60 days. Reserve
    # room above the 42..62 base for both, the natal interaction and Dayun.
    base = 42.0 + 20.0 * _strength_score(elements)
    stem_points = _STEM_POINTS[_element_day_relation(dm_element, stem_element)]
    branch_points = _BRANCH_POINTS[relation]
    stem_match = 4 if stem_element in favorable else -2
    branch_match = 8 if branch_element in favorable else -6
    natal_points = _NATAL_POINTS[natal_relation]
    daily_score = (base + stem_points + stem_match + branch_points + branch_match
                   + natal_points + dayun_adjustment)
    aspect_scores = {name: _score_for(daily_score, elements, branch_element, name) for name in ASPECT_TITLE}
    score = aspect_scores.get(aspect, aspect_scores["종합"])

    distribution = ' · '.join(f'{e} {n}' for e, n in elements.items())
    favorable_label = '·'.join(e for e, _ in ordered[:2])
    theme_section = {"title": "이날의 해석", "text": theme, "qualifier": ""}
    action_section = {"title": "실천 제안", "text": action, "qualifier": ""}
    caution_section = {"title": "주의할 점", "text": caution, "qualifier": ""}
    score_summary = f"{ASPECT_TITLE.get(aspect, '종합 운세')} · {_display_score(score)}점 — {_grade(score)}"
    relation_body = (
        f"일간(나를 나타내는 기준) {dm_element} · 일진 {day_pillar_today}의 지지(날짜의 아래 글자) {branch_element}. "
        f"{RELATION_LINE.get(relation, RELATION_LINE['unknown'])}")
    if practice_basis:
        relation_body = f"{relation_body} {practice_basis}"
    birth_basis = dict(getattr(result, 'time_basis', {}) or {})
    unknown_time = (not ec.get('time') and birth_basis.get('solar_terms')
                    in ('civil_day_interval_confirmed', 'date_only_uncertain'))
    distribution_label = "계산된 오행 수는"
    if unknown_time and sum(elements.values()) == sum(len(ec[key]) for key in ('year', 'month', 'day')):
        distribution_label = f"시주를 제외한 년·월·일주 {sum(elements.values())}글자의 오행 수는"
    distribution_body = (f"{distribution_label} {distribution}입니다. 적은 순으로 고른 두 오행은 {favorable_label}입니다. "
                         "같은 개수일 때는 목·화·토·금·수 순입니다.")
    selection_body = (
        f"일간과의 관계로 일진 천간 {stem}({stem_element}) {stem_points:+g}점, "
        f"지지 {branch}({branch_element}) {branch_points:+d}점, "
        f"{favorable_label} 포함 여부로 천간 {stem_match:+d}점, 지지 {branch_match:+d}점을 매겼습니다.")
    if natal_relation:
        natal_source = "일지·시지" if natal_relation == "삼합" else "일지"
        selection_body += f" 출생 {natal_source}와 일진 지지의 {natal_relation}으로 {natal_points:+d}점입니다."
    selection_body += " 정밀한 용신 분석은 아닙니다."
    keyword_line = f"{target_date.isoformat()}의 키워드는 {' · '.join(keywords)}입니다."
    if dayun_theme:
        cycle_title = "대운 보정"
        cycle_body = f"절기 기반 대운 {dayun_theme} · 해석 보정 {dayun_adjustment:+.0f}점 (예측 확률이 아님)."
        cycle_line = cycle_body
    else:
        cycle_title = "대운 보정 미적용"
        cycle_body = ("출생시각을 몰라 계산하지 않았습니다." if unknown_time else
                      "계산 결과에서 이 날짜에 적용할 대운 구간을 확인하지 못했습니다.")
        cycle_line = f"{cycle_title}: {cycle_body}"
    time_paragraphs = []
    if birth_basis:
        if birth_basis.get('day_hour') == 'true_solar_time' and birth_basis.get('true_solar_time') is True:
            time_paragraphs.append("출생 일·시주는 경도와 균시차로 보정한 진태양시 기준입니다.")
        elif birth_basis.get('day_hour') == 'local_civil_time' and birth_basis.get('true_solar_time') is False:
            time_paragraphs.append("출생 일·시주는 현지 민간시 기준이며 진태양시 보정은 적용하지 않았습니다."
                                   if ec.get('time') else
                                   "출생 일주는 현지 민간 날짜 기준이며 진태양시 보정은 적용하지 않았습니다.")
        if unknown_time and birth_basis.get('solar_terms') == 'civil_day_interval_confirmed':
            time_paragraphs.append("년·월주는 현지 출생일 내내 같습니다. 시주와 대운은 제외합니다.")
        elif unknown_time:
            time_paragraphs.append("출생시각 미확정 — 절기 경계의 년·월주는 불확실합니다.")
    limitations_body = ("점수와 조언은 경험적 해석이며 예측 확률이 아닙니다. 실제 성격·상황이나 미래를 확인한 결과가 아닙니다. "
                        "이 운세는 오락과 자기성찰용이며 의학, 투자, 법률 결정을 지시하지 않습니다.")
    evidence = [
        {"id": "relation", "title": "해석 근거", "paragraphs": [relation_body, keyword_line]},
        {"id": "score", "title": "점수 근거", "paragraphs": [score_summary, distribution_body, selection_body]},
        {"id": "cycle", "title": cycle_title, "paragraphs": [cycle_body]},
    ]
    if time_paragraphs:
        evidence.append({"id": "time", "title": "출생시각 기준", "paragraphs": list(time_paragraphs)})
    evidence.append({"id": "limitations", "title": "해석의 한계", "paragraphs": [limitations_body]})
    sections = {"schema_version": 1, "theme": theme_section, "action": action_section,
                "caution": caution_section, "evidence": evidence}
    lines = [score_summary, _section_line(theme_section), _section_line(action_section),
             _section_line(caution_section), f"해석 근거: {relation_body}",
             f"점수 근거: {distribution_body}", selection_body, keyword_line, cycle_line, *time_paragraphs]

    return {
        "ok": True,
        "score": round(score, 1),
        "grade": _grade(score),
        "aspect_scores": {k: round(v, 1) for k, v in aspect_scores.items()},
        "date": (target_date).isoformat(),
        "day_pillar": day_pillar_today,
        "day_element": branch_element,
        "day_master": day_master,
        "ten_god": ten_god,
        "relation": relation,
        "aspect": aspect,
        "keywords": keywords,
        "dayun_theme": dayun_theme,
        "dayun_pillar": dayun_pillar,
        "dayun_years": dayun_years,
        "dayun_adjustment": dayun_adjustment,
        "dayun_basis": "lunar-javascript sect 2 / calendar_year" if dayun_data else "unavailable",
        "birth_time_basis": birth_basis,
        "lines": lines,
        "sections": sections,
        "favorable_elements": sorted(favorable),
        "disclaimer": f"해석의 한계: {limitations_body}",
    }


def daily_display_sections(reading: Mapping[str, Any], *, theme_override: Optional[str] = None,
                           action_override: Optional[str] = None,
                           caution_override: Optional[str] = None) -> dict:
    """Return independent Korean display sections, preserving the base reading."""
    sections = deepcopy(reading["sections"])
    if theme_override is None and action_override is None and caution_override is None:
        return sections
    if any(not isinstance(value, str) or not value.strip()
           for value in (action_override, caution_override)):
        raise ValueError("Daily action and caution overrides must be supplied together")
    if theme_override is not None:
        if not isinstance(theme_override, str) or not theme_override.strip():
            raise ValueError("Daily theme override must be nonempty text")
        sections["theme"]["text"] = theme_override
    sections["action"].update(text=action_override,
                              qualifier="선택한 상황에 맞춘 제안 · 별도 점수·성공 확률 아님")
    sections["caution"].update(text=caution_override, qualifier="선택한 상황에 맞춘 제안")
    return sections


def daily_display_lines(reading: Mapping[str, Any], *, theme_override: Optional[str] = None,
                        action_override: Optional[str] = None,
                        caution_override: Optional[str] = None) -> list[str]:
    """Copy detailed lines, replacing the selected scenario paragraphs when supplied.

    Situation suggestions are explicitly labelled and never mutate the reading
    or rely on an array position or a parsed heading.
    """
    lines = list(reading["lines"])
    if theme_override is None and action_override is None and caution_override is None:
        return lines
    display = daily_display_sections(reading, theme_override=theme_override, action_override=action_override,
                                     caution_override=caution_override)
    replacements = {_section_line(reading["sections"][key]): _section_line(display[key])
                    for key in ("theme", "action", "caution") if display[key] != reading["sections"][key]}
    if any(lines.count(original) != 1 for original in replacements):
        raise ValueError("Daily action/caution paragraphs are unavailable or ambiguous")
    return [replacements.get(line, line) for line in lines]


def render_daily_channel_text(reading: Mapping[str, Any], *, reading_timezone: Optional[str] = None) -> str:
    """Render the calculated daily result for a short message or narration.

    Detailed ``lines`` remain available to the web renderer. Build the Korean
    summary from calculated fields, without parsing or truncating those lines.
    English retains its existing localized presentation.
    """
    from .localization import language_code
    zone_suffix = f" · {reading_timezone}" if reading_timezone else ""
    if language_code(reading.get("language")) == "en":
        header = f"Interpretation of calculated chart data (heuristic) · {reading['date']}{zone_suffix}"
        return "\n".join([header, *reading["lines"], reading["disclaimer"]])
    sections = reading["sections"]
    birth_basis = reading.get("birth_time_basis", {})
    cycle = (f"대운 보정 {reading['dayun_adjustment']:+.0f}점."
             if reading["dayun_pillar"] else "대운 보정 미적용.")
    if not reading["dayun_pillar"] and birth_basis.get("solar_terms") == "civil_day_interval_confirmed":
        cycle = "출생시각 미상으로 대운 보정 미적용."
    lines = [
        f"계산된 사주·일진의 경험적 해석 · {reading['date']} · {ASPECT_TITLE.get(reading['aspect'], '종합 운세')} · "
        f"{_display_score(reading['score'])}점 — {reading['grade']}{zone_suffix}",
        *(_section_line(sections[key]) for key in ("theme", "action", "caution")),
        f"계산 근거: 일간 {_stem_element(reading['day_master'])}·일진 {reading['day_pillar']}"
        f"({reading['day_element']})의 관계와 오행 수를 반영했습니다. {cycle}",
        f"{reading['date']}의 키워드는 {' · '.join(reading['keywords'])}입니다.",
    ]
    if birth_basis.get("solar_terms") == "civil_day_interval_confirmed":
        lines.append("출생시각 미확정: 시주·대운은 제외했습니다.")
    elif birth_basis.get("solar_terms") == "date_only_uncertain":
        lines.append("출생시각 미확정: 절기 경계의 년·월주는 불확실합니다.")
    lines.append("점수와 조언은 경험적 해석이며 예측 확률이 아닙니다. "
                 "오락과 자기성찰용이며 의학, 투자, 법률 결정을 지시하지 않습니다.")
    return "\n".join(lines)


def render_personalized_daily_text(
    profile: Optional[Mapping[str, Any]],
    *,
    target_date: Optional[date] = None,
    aspect: str = "종합",
    language: Optional[str] = None,
) -> Optional[str]:
    """짧은 메시지용 텍스트. 실패 시 None(호출부가 기존 정적 문구로 폴백)."""
    d = build_personalized_daily(profile, target_date=target_date, aspect=aspect, language=language)
    if not d:
        return None
    return render_daily_channel_text(d)
