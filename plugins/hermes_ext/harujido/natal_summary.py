"""Three traditional readings anchored to confirmed natal placements.

Each line draws on its own vocabulary so the summary never echoes itself:
line 1 uses _APPROACH + _SCENES (+ one _MARKER_SCENES entry), line 2 uses
_PRESSURE + _TRADEOFFS (or _TIE_LABELS), and line 3 uses _PRACTICES.
"""
from .natal_pillars import confirmed_pillars
from .reading_narrative import _instrument_particle, _join_with_and, _particle, _topic_particle
from .yongshen import _KE, _SEASON_ELEMENT, _SEASONAL_BOOST, _SHENG, count_elements_from_eight_char


# Line 1: verb phrases turn the stem image into an everyday way of approaching a task.
_APPROACH = {
    "甲": "목표부터 적고", "乙": "상대가 정한 순서에 맞춰",
    "丙": "모임에서 앞장서서", "丁": "한 사람에게 초점을 맞춰",
    "戊": "일을 단계별로 나누고", "己": "손에 닿는 물건부터 정리하고",
    "庚": "선택지를 둘로 좁혀", "辛": "이름과 숫자를 대조하고",
    "壬": "여러 사람의 의견을 모아", "癸": "어제와 달라진 점을 적고",
}
# Line 1: the dominant ten-god group as a concrete task.
_SCENES = {
    "비겁": "동료와 역할을 나누기", "식상": "예를 들어 설명하기", "재성": "일정에 맞춰 분량을 정하기",
    "관성": "시작 전에 담당 범위를 정하기", "인성": "지난 기록에서 단서를 찾기",
}
# Line 2: compare a specific action with what happened in the last such case.
_PRESSURE = {
    "甲": "마감이 겹친 날", "乙": "회의에서 반대에 부딪힌 날",
    "丙": "팀에 결과를 보고할 때", "丁": "질문을 한꺼번에 받았을 때",
    "戊": "추가 요청을 받은 날", "己": "한 달 계획을 세울 때",
    "庚": "두 안을 놓고 결정할 때", "辛": "마감이 앞당겨진 날",
    "壬": "팀을 대표해 결정할 때", "癸": "전체 과정을 요약할 때",
}
_TRADEOFFS = {
    "비겁": "내 몫도 팀의 동의를 구한 뒤에 정했나요?",
    "식상": "비유를 앞세우고 결론은 끝에 말했나요?",
    "재성": "계획표부터 고치고 나중에 답을 보냈나요?",
    "관성": "예외를 두지 않고 원칙대로 처리했나요?",
    "인성": "자료를 더 찾은 뒤에야 답을 보냈나요?",
}
# Line 2 for tied groups: short labels that differ from the line 1 scenes.
_TIE_LABELS = {
    "비겁": "팀에 동의 구하기", "식상": "비유 들기", "재성": "계획표 고치기",
    "관성": "원칙 밝히기", "인성": "자료 더 찾기",
}
# Each strength line illustrates one detected marker. Start with specific stem
# sequences and day pillars before looking up month and day reference matches.
_MARKER_SCENES = {
    "삼기귀인": "따로 익힌 기술들을 한 과제에 써 보는 일",
    "괴강살": "선택에 앞서 양보하지 않을 조건을 적는 일",
    "백호대살": "과제를 마치자마자 다음 단계를 시작하는 일",
    "월덕귀인": "의견이 다른 사람과 합의한 내용을 적는 일",
    "천덕귀인": "실수한 동료에게 다시 해 볼 기회를 건네는 일",
    "문창귀인": "긴 글을 작은 제목으로 나누는 일",
    "학당귀인": "새로 배운 내용을 내 말로 설명해 보는 일",
    "암록": "막힌 일의 실마리를 지난 메모에서 찾는 일",
    "금여": "모임을 앞두고 오는 사람의 이동 방법을 묻는 일",
    "양인살": "공동 과제에서 맡을 몫을 스스로 정하는 일",
    "홍염살": "모임에서 상대의 이름을 부르며 인사하는 일",
    "귀문관살": "대화에서 들은 말과 내 해석을 따로 적는 일",
    "문곡귀인": "메모 한 장에 생각을 옮기는 일", "태극귀인": "‘왜 그럴까’ 한 번 더 묻는 일",
    "천을귀인": "막힌 곳을 짚어 동료에게 도움을 청하는 일", "천주귀인": "모임에 필요한 것을 미리 챙기는 일",
    "정록": "늘 맡는 일을 제 손으로 마무리하는 일", "현침살": "초안에서 어긋난 표현에 줄을 긋는 일",
}
# Line 3: one small practice per favorable element.
_PRACTICES = {
    "목": "첫 문장부터 써 보기", "화": "오늘 할 일 소리 내어 말하기", "토": "미뤄 둔 일마다 날짜 붙이기",
    "금": "할 일 목록에서 하나만 남기기", "수": "말을 끝까지 듣고 답하기",
}


def _strength_text(stem, top, marker=None):
    actions = "거나 ".join(_SCENES[group].removesuffix("기") for group in top)
    text = f"{_APPROACH[stem]} {actions}는 모습으로 읽어요."
    if marker:
        text += f" {marker}의 상징은 {_MARKER_SCENES[marker]}에 빗댈 수 있어요."
    return text


def _tension_text(stem, top):
    if len(top) == 1:
        return f"{_PRESSURE[stem]} {_TRADEOFFS[top[0]]}"
    labels = [f"‘{_TIE_LABELS[group]}’" for group in top]
    choices = f"{', '.join(labels[:-1])}와 {labels[-1]}"
    return f"{_PRESSURE[stem]} {choices} 중 무엇부터 했나요?"


def _priority_reasons(strength, dm):
    """Describe the priority pairs in yongshen._determine_favorable without re-ranking the result."""
    if strength == "strong":
        controlling = next(e for e, target in _KE.items() if target == dm)
        return {_SHENG[dm]: "일간이 생하는", controlling: "일간을 제어하는"}
    supporting = next(e for e, target in _SHENG.items() if target == dm)
    if strength == "weak":
        return {supporting: "일간을 돕는", dm: "일간과 같은"}
    return {supporting: "일간을 돕는", _SHENG[dm]: "일간이 생하는"}


def _favorable_reason(favorable, strength, dm, scores, reasons):
    priority_elems = [e for e in favorable if e in reasons]
    lowest_elems = [e for e in favorable if e not in reasons]
    if not priority_elems:
        elements = "·".join(lowest_elems)
        ranking = ("가중치가 가장 낮은" if len({scores[e] for e in lowest_elems}) == 1
                   else "가중치가 낮은 순으로")
        return f"{ranking} {elements}{_particle(elements, '을', '를')} 보완 오행으로 봐요."

    state = {"weak": "약해", "strong": "강해", "balanced": "균형 구간이라"}[strength]
    first = priority_elems[0]
    text = f"일간({dm})이 {state} {reasons[first]} {first}"
    if lowest_elems:
        other = lowest_elems[0]
        return (f"{text}{_particle(first, '을', '를')} 우선하고, 남은 후보 중 가중치가 가장 낮은 "
                f"{other}{_particle(other, '을', '를')} 함께 보완 오행으로 봐요.")
    if len(priority_elems) == 2:
        second = priority_elems[1]
        text += f"{_particle(first, '과', '와')} {reasons[second]} {second}"
    return f"{text}{_particle(priority_elems[-1], '을', '를')} 보완 오행으로 봐요."


def _weight_source(element, season, score):
    """With no direct occurrences, only the season and hidden stems can add weight."""
    if not score:
        return "가중치가 0인"
    if _SEASON_ELEMENT.get(season) != element:
        return "지장간을 반영한"
    if score > _SEASONAL_BOOST:
        return "태어난 계절과 지장간을 반영한"
    return "태어난 계절을 반영한"


def _skipped_reasons(skipped, season, scores, favorable, reasons):
    """Explain the original selection once per reason, keeping each weight source."""
    if not skipped:
        return []
    # The mean cutoff applies even if both slots are filled. Only eligible
    # candidates can lose on priority, tie order or relative weight.
    mean = sum(scores.values()) / len(scores)
    last = favorable[-1]
    grouped = {}
    for element in skipped:
        weight = scores[element]
        if weight >= mean:
            rule = "cutoff"
        elif last in reasons:
            rule = "priority"
        elif weight == scores[last]:
            rule = "tie"
        else:
            rule = "weight"
        source = _weight_source(element, season, weight)
        grouped.setdefault(rule, {}).setdefault(source, []).append(element)

    lines = []
    choice = last + _particle(last, "을", "를")
    for rule, sources in grouped.items():
        names = _join_with_and(f"{source} {'·'.join(group)}" for source, group in sources.items())
        topic = names + _topic_particle(names)
        if rule == "cutoff":
            lines.append(f"{topic} 가중치가 평균 이상이라 보완 후보에서 뺐어요.")
        elif rule == "priority":
            chosen = "·".join(favorable)
            lines.append(f"{topic} 후보지만, 일간과의 관계를 따져 {chosen}{_particle(chosen, '을', '를')} 먼저 골랐어요.")
        elif rule == "tie":
            equality = "가중치가 같아" if scores[last] else "동률이라"
            lines.append(f"{topic} {last}{_particle(last, '과', '와')} {equality}, "
                         f"{'·'.join(scores)} 순으로 {choice} 먼저 골랐어요.")
        else:
            lines.append(f"{names}보다 가중치가 낮은 {choice} 먼저 골랐어요.")
    return lines


def _balance_copy(absent, lowest, favorable, strength, day_master_element, scores, season=""):
    if absent:
        text = f"확인된 글자에는 {'·'.join(absent)} 오행이 없어요."
    else:
        text = f"오행이 모두 있고, 계절과 지장간까지 따지면 {lowest} 오행이 가장 낮아요."
    if not favorable:
        return {"text": text}

    elements = "·".join(favorable)
    practices = "’, ‘".join(_PRACTICES[e] for e in favorable)
    text += f" 보완 오행은 {elements}{_instrument_particle(elements)} 보니, ‘{practices}’를 시도해 보세요."

    reasons = _priority_reasons(strength, day_master_element)
    skipped = [e for e in absent if e not in favorable]
    comparisons = _skipped_reasons(skipped, season, scores, favorable, reasons)
    # Leave room for both comparisons within three sentences.
    ending = "삼고," if len(comparisons) > 1 else "삼아요."
    detail = f"용신 규칙은 천간·지지에 계절·지장간을 더한 가중치가 평균보다 낮은 오행을 후보로 {ending} "
    detail += _favorable_reason(favorable, strength, day_master_element, scores, reasons)
    return {"text": text, "detail": " ".join([detail, *comparisons])}


def build_natal_summary(eight_char, natal_profile, natal_markers, yongshen_result):
    pillars, _, _ = confirmed_pillars(eight_char)
    if not natal_profile or "day" not in pillars:
        return None
    master = natal_profile["day_master"]
    groups = natal_profile["group_counts"]
    peak = max(groups.values())
    top = [group for group, count in groups.items() if count == peak]
    group_label = "·".join(top) + (" 공동 최다" if len(top) > 1 else " 중심 배치")
    image = f"{master['name']}({master['image']})"
    headline = f"{image} · {group_label}"
    if len(pillars) < 4:
        headline += f" (확인된 {len(pillars)}주 기준)"
    each = "각 " if len(top) > 1 else ""
    basis = f"{image} · {'·'.join(top)} {each}{peak}자리"
    hits = {rule.get("label") for rule in natal_markers["rules"] if rule["status"] == "detected"}
    marker = next((label for label in _MARKER_SCENES if label in hits), None)
    strength = _strength_text(master["stem"], top, marker)
    strength_basis = basis + (f" · {marker} 관찰" if marker else "")
    tension = _tension_text(master["stem"], top)

    counts = count_elements_from_eight_char(pillars)
    absent = [e for e, count in counts.items() if count == 0]
    scores = yongshen_result.strength_score
    lowest = None
    if absent:
        balance_basis = f"천간·지지 {'·'.join(absent)} 0개"
    else:
        lowest = "·".join(e for e, score in scores.items() if score == min(scores.values()))
        balance_basis = f"오행 5종 · 가중치 최저 {lowest}"
    missing_groups = [group for group, count in groups.items() if count == 0]
    if missing_groups:
        balance_basis += f" · 천간·본기 십성 {'·'.join(missing_groups)} 0자리"
    favorable = yongshen_result.favorable_elements
    if favorable:
        balance_basis += f" · 용신 보완 {'·'.join(favorable)}"
    balance = _balance_copy(absent, lowest, favorable, yongshen_result.strength,
                            yongshen_result.day_master_element, scores, yongshen_result.season)
    return {
        "schema_version": 1, "rule_version": "natal-summary-v1", "headline": headline,
        "lines": [
            {"id": "strength", "label": "강점", "text": strength, "basis": strength_basis},
            {"id": "tension", "label": "반복되는 양면성", "text": tension, "basis": basis},
            {"id": "balance", "label": "비어 있는 오행 · 보완 방향", **balance, "basis": balance_basis},
        ],
        "disclaimer": "원국 배치에 붙인 전통적 성향 해석이며, 성격·미래를 단정하지 않습니다.",
    }
