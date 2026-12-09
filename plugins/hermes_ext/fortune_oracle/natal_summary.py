"""Three traditional readings anchored to confirmed natal placements."""
from .natal_pillars import confirmed_pillars
from .yongshen import count_elements_from_eight_char


# Verb phrases turn the stem image into an everyday way of approaching a task.
_APPROACH = {
    "甲": "큰 줄기부터 잡고", "乙": "상대의 방식에 맞춰",
    "丙": "사람들 앞에서", "丁": "한 사람에게 초점을 맞춰",
    "戊": "일의 큰 틀을 잡고", "己": "손닿는 일부터 챙기며",
    "庚": "선택지를 몇 가지로 좁혀", "辛": "세부까지 살피며",
    "壬": "여러 사람의 이야기를 모아", "癸": "작은 변화도 눈여겨보며",
}
_SCENES = {
    "비겁": ("동료와 역할 나누기", "역할을 나누면 손발을 맞추기 쉽지만, 혼자 정할 몫까지 의논하다 보면 결정이 늦어질 수 있어요."),
    "식상": ("예를 들어 설명하기", "예시를 고르면 설명이 선명해지지만, 한 줄로 답해야 할 때는 말을 줄이는 데 시간이 걸릴 수 있어요."),
    "재성": ("일정에 맞춰 분량 정하기", "오늘 끝낼 분량을 정해 두면 시간이 얼마나 들지 보이지만, 갑자기 부탁이 들어오면 일정을 다시 짜느라 손이 멈출 수 있어요."),
    "관성": ("시작 전에 기준 맞추기", "기준을 정해 두면 검토가 수월하지만, 처음 맡은 일에서는 기준을 세우느라 첫 시도가 늦어질 수 있어요."),
    "인성": ("지난 기록에서 단서 찾기", "앞선 기록을 읽으면 맥락이 잡히지만, 참고할 글이 많으면 초안을 쓰기까지 시간이 걸릴 수 있어요."),
}
_MARKER_SCENES = {
    "문곡귀인": "메모 한 장에 생각을 옮기는 일", "태극귀인": "‘왜 그럴까’ 한 번 더 묻는 일",
    "천을귀인": "막힌 곳을 짚어 동료에게 도움을 청하는 일", "천주귀인": "모임에 필요한 것을 미리 챙기는 일",
    "정록": "늘 맡는 일을 제 손으로 마무리하는 일", "현침살": "초안에서 어긋난 표현을 골라내는 일",
}
_PRACTICES = {
    "목": "초안 첫 줄 써 보기", "화": "생각을 소리 내어 들려주기", "토": "밀린 일을 달력에 옮기기",
    "금": "오늘 할 일 하나만 남기기", "수": "답하기 전에 상대 말을 끝까지 듣기",
}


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
    approach = _APPROACH[master["stem"]]
    tasks = [_SCENES[group][0] for group in top]
    actions = "거나 ".join(task.removesuffix("기") for task in tasks)
    strength = f"{approach} {actions}는 모습으로 읽어요."
    hits = {rule.get("label") for rule in natal_markers["rules"] if rule["status"] == "detected"}
    strength_basis = basis
    for marker, scene in _MARKER_SCENES.items():
        if marker in hits:
            strength += f" {marker}은 {scene}에 빗대요."
            strength_basis += f" · {marker} 관찰"
            break
    if len(top) == 1:
        tension = f"{approach} {_SCENES[top[0]][1]}"
    else:
        tension = f"{approach} 일할 때 ‘{tasks[0]}’와 ‘{tasks[1]}’ 중 어디에 먼저 시간을 쓸지 망설일 수 있어요."

    counts = count_elements_from_eight_char(pillars)
    absent = [e for e, count in counts.items() if count == 0]
    if absent:
        observation = f"확인된 글자에는 {'·'.join(absent)} 기운이 없어요."
        balance_basis = f"천간·지지 {'·'.join(absent)} 0개"
    else:
        scores = yongshen_result.strength_score
        lowest = "·".join(e for e, score in scores.items() if score == min(scores.values()))
        observation = f"오행이 모두 있고, 계절과 지장간까지 따지면 {lowest} 기운이 가장 낮아요."
        balance_basis = f"오행 5종 · 가중치 최저 {lowest}"
    missing_groups = [group for group, count in groups.items() if count == 0]
    if missing_groups:
        balance_basis += f" · 천간·본기 십성 {'·'.join(missing_groups)} 0자리"
    favorable = yongshen_result.favorable_elements
    if favorable:
        practices = "’, ‘".join(_PRACTICES[e] for e in favorable)
        observation += f" 보완 방향인 {'·'.join(favorable)}에 맞춰 ‘{practices}’를 시도해 볼 수 있어요."
        balance_basis += f" · 용신 보완 {'·'.join(favorable)}"
    return {
        "schema_version": 1, "rule_version": "natal-summary-v1", "headline": headline,
        "lines": [
            {"id": "strength", "label": "강점", "text": strength, "basis": strength_basis},
            {"id": "tension", "label": "반복되는 양면성", "text": tension, "basis": basis},
            {"id": "balance", "label": "비어 있는 기운 · 보완 방향", "text": observation, "basis": balance_basis},
        ],
        "disclaimer": "원국 배치에 붙인 전통적 성향 해석이며, 성격·미래를 단정하지 않습니다.",
    }
