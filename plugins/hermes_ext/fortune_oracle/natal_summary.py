"""Three traditional readings anchored to confirmed natal placements.

Each line draws on its own vocabulary so the summary never echoes itself:
line 1 uses _APPROACH + _SCENES (+ one _MARKER_SCENES entry), line 2 uses
_PRESSURE + _TRADEOFFS (or _TIE_LABELS), and line 3 uses _PRACTICES.
"""
from .natal_pillars import confirmed_pillars
from .yongshen import count_elements_from_eight_char


# Line 1: verb phrases turn the stem image into an everyday way of approaching a task.
_APPROACH = {
    "甲": "큰 줄기부터 잡고", "乙": "상대의 방식에 맞춰",
    "丙": "사람들 앞에서", "丁": "한 사람에게 초점을 맞춰",
    "戊": "일의 큰 틀을 잡고", "己": "손닿는 일부터 챙기며",
    "庚": "선택지를 몇 가지로 좁혀", "辛": "세부까지 살피며",
    "壬": "여러 사람의 이야기를 모아", "癸": "작은 변화도 눈여겨보며",
}
# Line 1: the dominant ten-god group as a concrete task.
_SCENES = {
    "비겁": "동료와 역할 나누기", "식상": "예를 들어 설명하기", "재성": "일정에 맞춰 분량 정하기",
    "관성": "시작 전에 기준 맞추기", "인성": "지난 기록에서 단서 찾기",
}
# Line 2: the situation where each stem's habit costs something. Written so it
# never reuses the stem's line 1 image.
_PRESSURE = {
    "甲": "세부 마감이 몰린 날에는", "乙": "내 입장을 먼저 밝혀야 할 때는",
    "丙": "홀로 집중해야 하는 시간에는", "丁": "질문이 한꺼번에 쏟아질 때는",
    "戊": "자잘한 요청이 이어지는 날에는", "己": "멀리 내다볼 일 앞에서는",
    "庚": "답이 여러 갈래로 열린 문제 앞에서는", "辛": "빠르게 넘겨야 하는 순간에는",
    "壬": "홀로 결론을 내야 할 때는", "癸": "큰 그림을 한 번에 그려야 할 때는",
}
# Line 2: (what the group's habit gives, what it can cost under pressure).
_TRADEOFFS = {
    "비겁": ("팀으로 움직이면 손발이 잘 맞지만", "사소한 일까지 의논하다가 끝맺음이 늦어질 수 있어요."),
    "식상": ("뉘앙스를 살려 단어를 고르면 전달이 깊어지지만", "짧게 답하는 데 한 박자 늦을 수 있어요."),
    "재성": ("계획표대로 움직일 때는 든든하지만", "하루 흐름을 새로 짜느라 손이 멈출 수 있어요."),
    "관성": ("무엇이 맞는지 분명하면 검토가 수월하지만", "규칙부터 세우느라 첫걸음이 늦어질 수 있어요."),
    "인성": ("충분히 읽고 시작하면 맥락이 잡히지만", "자기 목소리를 내기까지 시간이 걸릴 수 있어요."),
}
# Line 2 for tied groups: short labels that differ from the line 1 scenes.
_TIE_LABELS = {
    "비겁": "팀워크 다지기", "식상": "뉘앙스 살리기", "재성": "계획표 따르기",
    "관성": "원칙 세우기", "인성": "자료 읽기",
}
# Each strength line illustrates one detected marker. Start with specific stem
# sequences and day pillars before looking up month and day reference matches.
_MARKER_SCENES = {
    "삼기귀인": "따로 익힌 기술들을 한 과제에 함께 써 보는 일",
    "괴강살": "결정을 앞두고 지키고 싶은 기준을 적어 보는 일",
    "백호대살": "일에 속도가 붙을 때 잠시 멈춰 다음 단계를 살피는 일",
    "월덕귀인": "의견이 다른 사람과 작은 합의점부터 찾는 일",
    "천덕귀인": "실수한 동료에게 다시 해 볼 기회를 건네는 일",
    "문창귀인": "처음 읽는 사람도 따라오도록 글의 순서를 다듬는 일",
    "학당귀인": "오늘 배운 내용을 내 말로 설명해 보는 일",
    "암록": "막힌 일의 실마리를 지난 메모에서 찾는 일",
    "금여": "자리를 마련할 때 함께할 사람의 편의를 살피는 일",
    "양인살": "앞장서서 일을 맡고 동료와 속도를 맞추는 일",
    "홍염살": "반가운 마음을 따뜻한 인사로 전하는 일",
    "귀문관살": "대화 뒤에 남은 느낌을 메모하며 생각을 정리하는 일",
    "문곡귀인": "메모 한 장에 생각을 옮기는 일", "태극귀인": "‘왜 그럴까’ 한 번 더 묻는 일",
    "천을귀인": "막힌 곳을 짚어 동료에게 도움을 청하는 일", "천주귀인": "모임에 필요한 것을 미리 챙기는 일",
    "정록": "늘 맡는 일을 제 손으로 마무리하는 일", "현침살": "초안에서 어긋난 표현을 골라내는 일",
}
# Line 3: one small practice per favorable element.
_PRACTICES = {
    "목": "첫 문장부터 써 보기", "화": "소리 내어 말해 보기", "토": "미뤄 둔 일마다 날짜 붙이기",
    "금": "할 일 목록에서 하나만 남기기", "수": "말을 끝까지 듣고 나서 입 열기",
}


def _strength_text(stem, top, marker=None):
    actions = "거나 ".join(_SCENES[group].removesuffix("기") for group in top)
    text = f"{_APPROACH[stem]} {actions}는 모습으로 읽어요."
    if marker:
        text += f" {marker}의 상징은 {_MARKER_SCENES[marker]}에 빗댈 수 있어요."
    return text


def _tension_text(stem, top):
    if len(top) == 1:
        gain, cost = _TRADEOFFS[top[0]]
        return f"{gain}, {_PRESSURE[stem]} {cost}"
    labels = [f"‘{_TIE_LABELS[group]}’" for group in top]
    choices = f"{', '.join(labels[:-1])}와 {labels[-1]}"
    return f"{_PRESSURE[stem]} {choices} 사이에서 어느 쪽에 힘을 실을지 망설일 수 있어요."


def _balance_text(absent, lowest, favorable):
    if absent:
        text = f"확인된 글자에는 {'·'.join(absent)} 기운이 없어요."
    else:
        text = f"오행이 모두 있고, 계절과 지장간까지 따지면 {lowest} 기운이 가장 낮아요."
    if favorable:
        practices = "’, ‘".join(_PRACTICES[e] for e in favorable)
        text += f" 보완 방향인 {'·'.join(favorable)}에는 ‘{practices}’ 같은 시도가 어울려요."
    return text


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
    lowest = None
    if absent:
        balance_basis = f"천간·지지 {'·'.join(absent)} 0개"
    else:
        scores = yongshen_result.strength_score
        lowest = "·".join(e for e, score in scores.items() if score == min(scores.values()))
        balance_basis = f"오행 5종 · 가중치 최저 {lowest}"
    missing_groups = [group for group, count in groups.items() if count == 0]
    if missing_groups:
        balance_basis += f" · 천간·본기 십성 {'·'.join(missing_groups)} 0자리"
    favorable = yongshen_result.favorable_elements
    if favorable:
        balance_basis += f" · 용신 보완 {'·'.join(favorable)}"
    observation = _balance_text(absent, lowest, favorable)
    return {
        "schema_version": 1, "rule_version": "natal-summary-v1", "headline": headline,
        "lines": [
            {"id": "strength", "label": "강점", "text": strength, "basis": strength_basis},
            {"id": "tension", "label": "반복되는 양면성", "text": tension, "basis": basis},
            {"id": "balance", "label": "비어 있는 기운 · 보완 방향", "text": observation, "basis": balance_basis},
        ],
        "disclaimer": "원국 배치에 붙인 전통적 성향 해석이며, 성격·미래를 단정하지 않습니다.",
    }
