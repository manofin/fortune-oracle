"""Long-form reading story built from already computed natal claims.

This module only arranges text. It never calculates a chart, never reads a
profile and never invents an event. Every sentence here is either

* a statement about what the rule engine read (with its counting scope), or
* an everyday example the reader may recognise or discard, or
* an action suggestion attached to that chapter.

The vocabulary is a versioned interpretation policy, not a measurement. The
same honesty rules as ``integrated_report`` apply: no certainty words such as
"반드시" or "100%", no forecast of events, and the counting scope (the
characters actually computed, no hidden stems) is stated in the sentence that
uses it. Each system contributes to one pole or is listed separately if it
spans several. Only a strict majority contributes to the lead.
"""
from __future__ import annotations

import re
from collections import Counter

POLE_LABELS = {
    "initiative": "새 시도",
    "structure": "꾸준함",
    "connection": "소통",
    "reflection": "탐구",
    "adaptation": "유연함",
}
# Tied leads and chapter evidence use the same everyday words.
POLE_WORDS = POLE_LABELS
METHOD_LABELS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}

SUPPORTING_METHODS = ("vedic", "qimen")
SUPPORTING_TITLE = "출생 차트 기준 보조 시선"
DIVIDED_READING = "체계마다 의견이 갈렸어요"

REFLECTIONS = {
    "temperament": "지난번 결정을 내리기 직전에 한 일을 적어 보세요.",
    "relationships": "다음 약속을 잡을 때 서로 가능한 날짜를 하나씩 제안해 보세요.",
    "work": "최근 과제에서 처음 쓴 메모와 제출한 답을 비교해 보세요.",
    "resources": "이번 주에 쓴 돈과 시간을 항목별로 기록해 보세요.",
}

COUNT_ADNOMINAL = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"}

TIE_GUIDE = "그중 가까운 쪽이 이번 읽기의 중심이에요."

CHAPTERS = {
    "temperament": {
        "title": "기질",
        "context": "선택할 때는",
        "multiway_reading": "선택할 때는 상황에 따라 중요하게 보는 기준이 달라지는 편이에요.",
        "closing": "같은 메뉴를 골라도 선택의 기준은 다를 수 있어요.",
        "scene": "처음 간 식당에서 메뉴판을 펼쳤을 때",
        "tie": "처음 간 식당에서 주문 전에 한 일이 {poles} 중 무엇과 닮았는지 떠올려 보세요. " + TIE_GUIDE,
    },
    "relationships": {
        "title": "관계",
        "context": "관계에서는",
        "multiway_reading": "약속을 잡을 때는 상대와 상황에 따라 맡는 역할이 달라지는 편이에요.",
        "closing": "약속을 잡는 짧은 대화에도 각자의 역할이 드러나요.",
        "scene": "친구와 약속을 잡을 때",
        "tie": "최근 약속을 잡을 때 내가 먼저 꺼낸 말이 {poles} 중 무엇과 닮았는지 살펴보세요. " + TIE_GUIDE,
    },
    "work": {
        "title": "일과 공부",
        "context": "일과 공부에서는",
        "multiway_reading": "일이나 공부를 시작할 때는 과제에 따라 첫 단계를 다르게 잡는 편이에요.",
        "closing": "발표를 준비하는 순서에 일하는 습관이 묻어나요.",
        "scene": "발표 과제를 받았을 때",
        "tie": "최근 끝낸 과제의 첫 메모를 펴고, 시작할 때 한 일이 {poles} 중 무엇과 닮았는지 살펴보세요. " + TIE_GUIDE,
    },
    "resources": {
        "title": "돈과 시간",
        "context": "돈과 시간을 나눌 때는",
        "multiway_reading": "그때 필요한 일에 따라 돈과 시간을 어디에 먼저 쓸지 정하는 편이에요.",
        "closing": "주말 예산과 일정에는 각자의 우선순위가 드러나요.",
        "scene": "주말 계획을 세울 때",
        "tie": "지난 주말에 돈을 쓰기 직전에 한 일이 {poles} 중 무엇과 닮았는지 떠올려 보세요. " + TIE_GUIDE,
    },
}

CHAPTER_HEADING_LABEL = {key: chapter["title"] for key, chapter in CHAPTERS.items()}
CONTRAST_CONTEXT = {
    "temperament": "선택 앞에서는",
    "relationships": "사람 앞에서는",
    "work": "맡은 일 앞에서는",
    "resources": "돈과 시간 앞에서는",
}
LEAD_BASE_CLAUSE = {
    "initiative": "먼저 시도해 보고",
    "structure": "정한 순서대로 가고",
    "connection": "주변과 맞춰 움직이고",
    "reflection": "근거부터 따져 보고",
    "adaptation": "상황에 맞춰 움직이고",
}
LEAD_END_CLAUSE = {
    "initiative": "새 방법부터 꺼내는 사람.",
    "structure": "끝까지 가는 사람.",
    "connection": "상대부터 살피는 사람.",
    "reflection": "하나씩 따져 보는 사람.",
    "adaptation": "상황에 맞춰 바꾸는 사람.",
}
LEAD_UNITY_CLAUSE = {
    "initiative": "먼저 시도하는 사람.",
    "structure": "정한 순서대로 끝까지 가는 사람.",
    "connection": "주변과 맞춰 움직이는 사람.",
    "reflection": "근거부터 따져 보는 사람.",
    "adaptation": "상황에 맞춰 움직이는 사람.",
}

LEAD_MID_END_CLAUSE = {
    "initiative": "새 방법부터 꺼내요.",
    "structure": "끝까지 가요.",
    "connection": "상대부터 살펴요.",
    "reflection": "하나씩 따져 봐요.",
    "adaptation": "상황에 맞춰 바꿔요.",
}


def report_title(methods) -> str:
    """Build an integrated title matching how many reading systems actually ran."""
    used = [m["label"] for m in methods if m.get("used_in_reading")]
    if not used:
        return "나의 성향"
    if len(used) == 1:
        return f"{used[0]}{_instrument_particle(used[0])} 읽는 나의 성향"
    return f"{count_word(len(used))} 관점으로 읽는 나의 성향"
CONTRAST_CALLOUT_BASE = {
    "initiative": "새 시도가 앞서는데",
    "structure": "꾸준한데",
    "connection": "소통이 앞서는데",
    "reflection": "탐구가 앞서는데",
    "adaptation": "유연한데",
}
# The same behavior can be a qualified lead, one side of a tie or a split system's observation.
POLE_BEHAVIOR = {
    "temperament": {
        "initiative": "새 선택지를 먼저 시도하는",
        "structure": "처음 정한 기준을 지키는",
        "connection": "주변 의견을 먼저 묻는",
        "reflection": "장단점을 따져 보는",
        "adaptation": "조건에 맞춰 선택을 바꾸는",
    },
    "relationships": {
        "initiative": "먼저 연락해 만남을 제안하는",
        "structure": "정한 약속을 지키는",
        "connection": "상대의 의견부터 듣는",
        "reflection": "지난 대화를 돌아보는",
        "adaptation": "서로의 사정에 맞춰 약속을 조율하는",
    },
    "work": {
        "initiative": "새 방법부터 시도하는",
        "structure": "정한 순서대로 끝까지 가는",
        "connection": "역할을 함께 의논하는",
        "reflection": "근거부터 확인하는",
        "adaptation": "일정에 맞춰 순서를 바꾸는",
    },
    "resources": {
        "initiative": "새 경험에 먼저 쓰는",
        "structure": "정해 둔 예산을 지키는",
        "connection": "함께 쓸 돈을 의논하는",
        "reflection": "지난 기록부터 살피는",
        "adaptation": "필요에 따라 예산을 다시 나누는",
    },
}

# One concrete action uses both directions. The keys follow POLE_LABELS order.
TIE_PRACTICE = {
    "temperament": {
        ("initiative", "structure"): "늘 고르던 기준을 하나 지키면서 새 선택지를 시험해 보세요.",
        ("initiative", "connection"): "새로 해 보고 싶은 일을 하나 제안하고 일행의 의견을 들어 보세요.",
        ("initiative", "reflection"): "처음 고른 방법을 짧게 시험한 뒤 예상과 달랐던 점을 적어 보세요.",
        ("initiative", "adaptation"): "새 방법을 하나 정하고 조건이 바뀌면 바꿔 볼 부분을 표시해 보세요.",
        ("structure", "connection"): "평소 지키는 기준을 하나 말하고 함께 고르는 사람의 기준도 물어보세요.",
        ("structure", "reflection"): "지난 두 번의 선택에서 같은 기준이 어떤 결과를 냈는지 비교해 보세요.",
        ("structure", "adaptation"): "다음 선택에서 지킬 조건과 바꿔도 될 조건을 하나씩 적어 보세요.",
        ("connection", "reflection"): "두 사람의 추천을 듣고 각자 내세운 이유를 나란히 적어 보세요.",
        ("connection", "adaptation"): "함께 고를 때 상대가 원하는 조건을 듣고 후보를 하나 바꿔 보세요.",
        ("reflection", "adaptation"): "가장 중요한 조건이 바뀌면 두 후보의 장단점이 어떻게 달라지는지 비교해 보세요.",
    },
    "relationships": {
        ("initiative", "structure"): "늘 만나던 요일에 새로 가 볼 곳을 먼저 제안해 보세요.",
        ("initiative", "connection"): "다음 약속에서 가고 싶은 곳을 먼저 제안하고 상대가 편한 시간을 물어보세요.",
        ("initiative", "reflection"): "지난 대화에서 함께 가자던 곳을 찾아 먼저 약속을 제안해 보세요.",
        ("initiative", "adaptation"): "다음 약속을 먼저 제안할 때 일정이 바뀌어도 괜찮은 날짜를 하나 더 적어 보세요.",
        ("structure", "connection"): "정해 둔 약속 시간이 여전히 편한지 상대에게 연락해 보세요.",
        ("structure", "reflection"): "지난 대화에서 내가 한 약속을 찾아 달력에 옮겨 보세요.",
        ("structure", "adaptation"): "약속을 조정할 때는 원래 정한 시간과 장소 중 하나를 유지한 대안을 제안해 보세요.",
        ("connection", "reflection"): "지난 대화에서 상대가 중요하게 여긴 조건이 지금도 같은지 물어보세요.",
        ("connection", "adaptation"): "약속을 바꿀 때 상대가 편한 시간을 듣고 새 날짜를 함께 정해 보세요.",
        ("reflection", "adaptation"): "지난 약속에서 불편했던 점을 하나 짚어 다음 만남의 시간이나 장소를 바꿔 보세요.",
    },
    "work": {
        ("initiative", "structure"): "늘 하던 순서에서 한 단계에만 새 방법을 적용해 보세요.",
        ("initiative", "connection"): "새로 떠오른 풀이를 동료에게 보여 주고 함께 한 문제를 풀어 보세요.",
        ("initiative", "reflection"): "새 풀이를 한 문제에 적용한 뒤 답이 맞는지 다른 자료로 확인해 보세요.",
        ("initiative", "adaptation"): "남은 시간에 맞춰 새 방법으로 해 볼 분량을 한 단락으로 줄여 보세요.",
        ("structure", "connection"): "함께 맡은 일의 순서를 적고 단계마다 담당자를 정해 보세요.",
        ("structure", "reflection"): "늘 쓰는 점검표에 자료의 출처를 확인하는 칸을 하나 넣어 보세요.",
        ("structure", "adaptation"): "마감이 당겨져도 지킬 단계와 뒤로 옮길 단계를 계획표에 표시해 보세요.",
        ("connection", "reflection"): "동료와 각자 찾은 자료를 펼쳐 놓고 결론이 다른 이유를 함께 짚어 보세요.",
        ("connection", "adaptation"): "일정이 바뀐 과제에서 각자 맡을 분량을 다시 의논해 보세요.",
        ("reflection", "adaptation"): "지난번에 오래 걸린 단계를 찾아 이번 계획표에서 순서를 바꿔 보세요.",
    },
    "resources": {
        ("initiative", "structure"): "이번 주 예산 안에서 새로 해 볼 일에 쓸 금액을 정해 보세요.",
        ("initiative", "connection"): "함께 해 보고 싶은 활동을 제안하고 각자 낼 비용을 의논해 보세요.",
        ("initiative", "reflection"): "새 수업에 쓸 시간을 정하기 전에 지난달 실제로 비어 있던 시간을 확인해 보세요.",
        ("initiative", "adaptation"): "새로 해 볼 일에 시간을 내도록 이번 주 일정 하나를 옮겨 보세요.",
        ("structure", "connection"): "공동 예산의 한도를 지키도록 각자 쓸 금액을 함께 정해 보세요.",
        ("structure", "reflection"): "지난달 카드 내역에서 정해 둔 한도를 지킨 항목을 하나 찾아보세요.",
        ("structure", "adaptation"): "이번 달 총예산은 그대로 두고 두 항목 사이에서 금액을 옮겨 보세요.",
        ("connection", "reflection"): "함께 쓴 내역을 펼쳐 놓고 각자 낸 금액을 확인해 보세요.",
        ("connection", "adaptation"): "모임 비용이 달라지면 각자 낼 몫을 다시 의논해 보세요.",
        ("reflection", "adaptation"): "지난달에 남은 금액을 확인해 이번 달에 더 필요한 항목으로 옮겨 보세요.",
    },
}

# For a three- to five-way tie, use all the tied directions in a single task.
TIE_PLANS = {
    "temperament": ("다음 선택을 앞두고 {items} 한 장에 정리해 보세요.", {
        "initiative": "새로 해 볼 일", "structure": "지킬 기준", "connection": "주변의 의견",
        "reflection": "선택지별 장단점", "adaptation": "조건이 바뀔 때의 대안",
    }),
    "relationships": ("다음 약속을 잡을 때 {items} 한 메시지에 담아 보세요.", {
        "initiative": "새로 가 볼 곳", "structure": "늘 만나던 요일", "connection": "상대가 편한 시간",
        "reflection": "지난번에 나온 제안", "adaptation": "일정이 바뀔 때의 대안",
    }),
    "work": ("다음 과제의 계획표에 {items} 적어 보세요.", {
        "initiative": "시험해 볼 새 방법", "structure": "지킬 순서", "connection": "함께 정한 역할",
        "reflection": "확인할 자료", "adaptation": "일정에 따라 옮길 단계",
    }),
    "resources": ("이번 주말 계획에 {items} 함께 표시해 보세요.", {
        "initiative": "새 경험에 쓸 시간", "structure": "예산 한도", "connection": "함께 정한 분담액",
        "reflection": "지난 주말 지출액", "adaptation": "줄여도 될 비용",
    }),
}


# Alternatives within a theme share one concrete situation, including multi-way ties.
SCENES = {
    "temperament": {
        "initiative": "낯선 요리를 주문하",
        "structure": "평소 즐겨 먹는 메뉴를 찾",
        "connection": "일행에게 좋아하는 음식을 묻",
        "reflection": "재료와 조리법을 꼼꼼히 읽",
        "adaptation": "매운 음식을 못 먹는 일행에 맞춰 주문을 바꾸",
    },
    "relationships": {
        "initiative": "새로운 장소를 제안하",
        "structure": "늘 만나던 요일을 고르",
        "connection": "상대에게 편한 시간을 묻",
        "reflection": "지난 대화에서 함께 가자던 곳을 찾",
        "adaptation": "상대의 일정에 맞춰 시간을 옮기",
    },
    "work": {
        "initiative": "떠오른 생각을 첫 장에 바로 적",
        "structure": "지난번 목차에 맞춰 자료를 정리하",
        "connection": "팀원들과 각자 맡을 부분을 정하",
        "reflection": "자료에 나온 통계의 출처를 확인하",
        "adaptation": "주어진 시간에 맞춰 예시를 두 개에서 하나로 줄이",
    },
    "resources": {
        "initiative": "새로 배워 보고 싶은 일에 시간을 배정하",
        "structure": "다음 주 생활비를 따로 빼 두",
        "connection": "함께 갈 친구와 차비를 어떻게 나눌지 정하",
        "reflection": "지난 주말에 쓴 금액부터 확인하",
        "adaptation": "남은 예산에 맞춰 1박 여행을 당일치기로 바꾸",
    },
}


def _scene(theme_id, summary):
    poles = [summary["top_pole"]] if summary.get("top_pole") else [o["pole"] for o in summary["tie_options"]]
    if summary["mode"] in ("split", "divided"):
        poles = summary["split_poles"]
    if not poles:
        return ""
    situation = CHAPTERS[theme_id]["scene"]
    actions = [SCENES[theme_id][pole] for pole in poles]
    if len(actions) == 1:
        return f"{situation} {actions[0]}는 모습이에요."
    # Give every supported action the same weight, at most two per sentence.
    sentences = ["기도 하고, ".join(actions[i:i + 2]) + "기도 해요." for i in range(0, len(actions), 2)]
    return f"{situation} {' '.join(sentences)}"


# Shared examples for a missing system-specific reading. Each describes an action
# a reader can check against a recent choice, message, task or expense.
POLE_READING = {
    "temperament": {
        "initiative": "처음 보는 물건은 설명을 듣기 전에 직접 써 보는 쪽이에요.",
        "structure": "아침에 집을 나설 준비를 늘 같은 순서로 해요.",
        "connection": "선택지가 둘이면 주변에 어느 쪽을 고를지 먼저 물어요.",
        "reflection": "결정하기 전에 두 선택의 장단점을 적어 둬요.",
        "adaptation": "비가 오기 시작하면 산책을 미루고 실내 운동으로 바꿔요.",
    },
    "relationships": {
        "initiative": "새로 만난 사람에게 다음 만남을 먼저 제안해요.",
        "structure": "친구와 매달 같은 날에 만나기로 정해요.",
        "connection": "의견이 갈리면 상대가 한 말을 내 말로 다시 확인해요.",
        "reflection": "요청을 받으면 답을 보내기 전에 할 수 있는 범위를 적어요.",
        "adaptation": "상대가 통화하기 힘든 시간에는 문자로 안부를 남겨요.",
    },
    "work": {
        "initiative": "과제를 받자마자 초안부터 만들어요.",
        "structure": "제출 전에 지난번과 같은 순서로 내용을 확인해요.",
        "connection": "초안을 팀에 보내 의견부터 받아요.",
        "reflection": "자료의 출처를 대조한 뒤 결론을 써요.",
        "adaptation": "마감이 당겨지면 과제를 작은 단위로 나눠 먼저 제출해요.",
    },
    "resources": {
        "initiative": "처음 배우는 운동에 이번 달 여가 비용을 배정해요.",
        "structure": "수입이 들어오는 날마다 정해 둔 금액을 따로 떼어 둬요.",
        "connection": "모임 비용은 참가자들과 먼저 의논해요.",
        "reflection": "물건을 사기 전에 지난 구매 기록부터 찾아요.",
        "adaptation": "교통비가 늘어난 달에는 외식비를 줄여요.",
    },
}

# Each anchor frames one observable example. The card supplies the pole label
# after the example, and chapter 06 reuses the sentence without that label.
METHOD_POLE_READING = {
    "bazi": {
        "temperament": {
            "initiative": "일간의 오행을 풀이할 때는 처음 접한 운동에 바로 도전하는 모습을 예로 들어요.",
            "structure": "일간이 가리키는 생활 습관은 쉬는 날에도 평일과 같은 시각에 일어나는 쪽이에요.",
            "connection": "일간으로 선택 방식을 풀이할 때는 결정을 내리기 전에 주변 사람의 의견을 묻는지 살펴요.",
            "reflection": "일간을 해석할 때는 물건을 사기 전에 두 제품의 사양을 대조하는 행동에 주목해요.",
            "adaptation": "일간의 오행을 기준으로 비가 오는 날에는 자전거 대신 버스로 출근하는지 짚어요.",
        },
        "relationships": {
            "initiative": "일지의 오행이 가리키는 첫 행동은 독서 모임을 새로 만들자고 먼저 제안하는 일이에요.",
            "structure": "일지의 오행이 매주 수요일에 친구와 점심 약속을 잡는 습관과 연결돼요.",
            "connection": "일지의 오행을 풀이할 때는 전화를 걸어 서로 하루를 어떻게 보냈는지 묻고 답하는 모습에 주목해요.",
            "reflection": "일지의 오행을 기준으로 답장을 쓰기 전에 지난 대화를 다시 읽는지 확인해요.",
            "adaptation": "일지의 오행 기준으로는 친구의 근무 시간이 달라지면 통화 시간을 옮기는 쪽에 가까워요.",
        },
        "work": {
            "initiative": "월지의 오행으로 보는 첫 단계는 회의를 기다리지 않고 새 시안부터 만드는 일이에요.",
            "structure": "월지의 오행을 해석할 때는 과제를 낼 때마다 같은 점검표를 쓰는 습관을 예로 들어요.",
            "connection": "월지의 오행으로 협업 방식을 풀이할 때는 팀원들과 각자 맡을 일을 의논하는지 확인해요.",
            "reflection": "월지의 오행으로 공부 습관을 짚을 때는 문제를 다시 풀기 전에 오답 노트부터 확인하는지 살펴요.",
            "adaptation": "월지의 오행이 가리키는 변화로는 마감이 앞당겨지면 작성과 검토를 나눠 맡는 경우를 꼽아요.",
        },
        "resources": {
            "initiative": "팔자에 가장 많이 나온 오행이 처음 배우는 악기의 체험 수업을 바로 결제하는 모습과 연결돼요.",
            "structure": "팔자에 가장 많이 나온 오행을 기준으로 월급날마다 같은 금액을 저축하는지 살펴요.",
            "connection": "팔자에 가장 많이 나온 오행을 토대로 모임 전에 각자 낼 회비를 의논하는 과정을 짚어요.",
            "reflection": "팔자에 가장 많이 나온 오행을 해석할 때는 결제 전에 여러 가게의 판매가를 비교하는 행동을 예로 들어요.",
            "adaptation": "팔자에 가장 많이 나온 오행이 가리키는 예산 조정은 수입이 줄어든 달에 여행비를 줄이는 방식이에요.",
        },
    },
    "ziwei": {
        "temperament": {
            "initiative": "명궁의 별이 가리키는 행동은 새 모임의 진행자를 구할 때 가장 먼저 손을 드는 일이에요.",
            "structure": "명궁의 별이 여행 중에도 아침 운동을 늘 하던 순서대로 하는 습관을 나타내요.",
            "connection": "명궁의 별이 여러 사람과 의견을 나눈 뒤에 결정을 내리는 방식을 가리켜요.",
            "reflection": "명궁의 별이 뜻하는 판단 방식은 표결 전에 제안서의 근거 자료부터 검토하는 식이에요.",
            "adaptation": "명궁의 별이 뜻하는 역할 변화로는 진행자가 빠진 날 기록 대신 사회를 맡는 경우를 꼽아요.",
        },
        "relationships": {
            "initiative": "명궁의 별이 동호회에 새로 온 사람을 먼저 식사에 초대하는 모습을 가리켜요.",
            "structure": "명궁의 별이 매달 첫 토요일을 동창 모임 날로 정해 두는 습관을 뜻해요.",
            "connection": "명궁의 별이 친구 둘의 의견이 갈릴 때 양쪽 이야기를 듣고 공통점을 짚어 주는 역할을 나타내요.",
            "reflection": "명궁의 별이 초대에 응하기 전에 달력에 적어 둔 일정을 확인하는 습관을 가리켜요.",
            "adaptation": "명궁의 별을 풀이할 때는 친구가 야근하면 저녁 약속을 주말 점심으로 옮기는 행동을 눈여겨봐요.",
        },
        "work": {
            "initiative": "화권이나 화과가 붙은 별이 새 과제를 맡겠다고 먼저 나서는 모습을 뜻해요.",
            "structure": "화권이나 화과가 붙은 별이 매주 월요일에 한 주의 마감 일정을 정리하는 습관을 나타내요.",
            "connection": "화권이나 화과가 붙은 별이 동료와 초안을 맞바꿔 읽고 수정 의견을 주고받는 방식을 가리켜요.",
            "reflection": "화권이나 화과가 붙은 별을 해석할 때는 보고서를 제출하기 전에 수치를 원자료와 대조하는지 짚어요.",
            "adaptation": "화권이나 화과가 붙은 별이 가리키는 협업 방식은 팀원이 빠지면 남은 사람끼리 일을 다시 나누는 쪽이에요.",
        },
        "resources": {
            "initiative": "화록이 붙은 별을 해석할 때는 남은 휴가에 처음 가는 도시의 숙소부터 예약하는 모습을 예로 들어요.",
            "structure": "화록이 붙은 별이 매달 생활비와 비상금을 정해 둔 비율로 나누는 습관을 가리켜요.",
            "connection": "화록이 붙은 별이 이웃끼리 공동 구매 수량과 비용을 의논하는 모습을 나타내요.",
            "reflection": "화록이 붙은 별이 이용권을 연장하기 전에 지난달 방문 횟수를 세어 보는 행동을 나타내요.",
            "adaptation": "화록이 붙은 별로 보는 회비 관리 방식은 행사가 취소되면 걷어 둔 돈을 다음 모임 예산으로 돌리는 쪽에 가까워요.",
        },
    },
    "western": {
        "temperament": {
            "initiative": "태양 별자리가 가리키는 선택은 새로 문을 연 가게에 첫날 바로 들러 보는 쪽이에요.",
            "structure": "태양 별자리가 후보가 늘어나도 처음 정한 가격 상한선을 지키는 태도를 나타내요.",
            "connection": "태양 별자리를 풀이할 때는 후보를 추리기 전에 주변에 추천을 부탁하는 모습에 주목해요.",
            "reflection": "태양 별자리로 보는 판단 방식은 새 소식을 전하기 전에 원문부터 찾아보는 모습에 가까워요.",
            "adaptation": "태양 별자리가 가리키는 변화로는 토론 중 새 근거가 나오면 처음 낸 의견을 고치는 행동을 꼽아요.",
        },
        "relationships": {
            "initiative": "금성 별자리로 첫 만남을 설명할 때 새 이웃에게 먼저 차를 마시자고 권하는 장면을 예로 들어요.",
            "structure": "금성 별자리로 보는 연락 습관은 멀리 사는 친구와 매주 같은 시간에 통화하는 쪽이에요.",
            "connection": "금성 별자리로 보는 대화의 예로 의견이 엇갈릴 때 서로의 뜻을 되묻는 장면을 꼽아요.",
            "reflection": "금성 별자리를 기준으로 약속 장소를 정하기 전에 가게 영업시간을 확인하는지 살펴요.",
            "adaptation": "금성 별자리가 가리키는 변화로는 친구가 멀리 이사하면 저녁 모임을 영상 통화로 바꾸는 경우를 꼽아요.",
        },
        "work": {
            "initiative": "수성 별자리가 가리키는 방식은 첫 회의를 기다리지 않고 직접 예시부터 만들어 보는 쪽이에요.",
            "structure": "수성 별자리로 업무 습관을 설명할 때는 회의가 끝날 때마다 같은 양식에 할 일을 적는 모습을 예로 들어요.",
            "connection": "수성 별자리를 풀이할 때는 초안을 고치기 전에 동료의 질문을 받고 의견을 나누는 과정에 주목해요.",
            "reflection": "수성 별자리가 가리키는 답변 방식은 회의 중 질문을 받으면 자료를 확인한 뒤 답하는 쪽에 가까워요.",
            "adaptation": "수성 별자리로 공부법을 설명할 때는 글로 이해하기 어려운 내용을 그림으로 옮겨 보는 경우를 꼽아요.",
        },
        "resources": {
            "initiative": "토성 별자리로 보는 지출의 한 예는 새 취미를 시작하려고 장비부터 대여하는 일이에요.",
            "structure": "토성 별자리가 가리키는 지출 습관은 매달 정해 둔 식비 한도를 지키는 쪽이에요.",
            "connection": "토성 별자리를 기준으로 함께 살 사람과 관리비를 어떻게 나눌지 상의하는 과정에 주목해요.",
            "reflection": "토성 별자리로 소비 방식을 짚을 때는 물건을 사기 전에 한 번 쓸 때 드는 비용을 따져 보는지 확인해요.",
            "adaptation": "토성 별자리로 보는 예산 조정의 예로는 교통비가 오르면 외식비를 줄이는 경우를 꼽아요.",
        },
    },
    "vedic": {
        "temperament": {
            "initiative": "달의 라시 기준으로는 단골 식당에 새 메뉴가 나온 날 바로 주문하는 모습에 가까워요.",
            "structure": "달의 라시로 평소 습관을 풀이할 때는 빈자리가 많아도 늘 앉던 자리를 고르는지 살펴요.",
            "connection": "달의 라시를 기준으로 아침에 가족과 하루 일정을 조율하는지 확인해요.",
            "reflection": "달의 라시를 해석할 때는 여행지를 고르기 전에 지난 여행 기록부터 펼쳐 보는 행동을 예로 들어요.",
            "adaptation": "달의 라시를 해석할 때 산책로가 공사 중이면 평소 걷던 길 대신 강변을 택하는지 확인해요.",
        },
        "relationships": {
            "initiative": "금성의 라시를 해석할 때는 처음 만난 사람에게 먼저 주말 산행을 제안하는 모습에 주목해요.",
            "structure": "금성의 라시 기준으로는 해마다 같은 날 친구와 만나 기념일을 챙기는 행동이 대표적이에요.",
            "connection": "금성의 라시가 가리키는 대화 방식은 친구가 추천한 책을 읽고 서로 감상을 나누는 쪽이에요.",
            "reflection": "금성의 라시로 약속을 잡는 과정을 짚을 때는 참석 여부를 알리기 전에 모임 공지를 다시 확인하는지 살펴요.",
            "adaptation": "금성의 라시로 보는 연락 방식은 상대가 통화하기 힘들 때 문자로 용건을 전하는 식이에요.",
        },
        "work": {
            "initiative": "수성의 라시로 보는 학습 습관은 설명을 기다리지 않고 새 기능부터 직접 시험하는 쪽에 가까워요.",
            "structure": "수성의 라시 기준으로는 새 단원을 시작할 때마다 앞 단원의 문제부터 푸는 습관이 대표적이에요.",
            "connection": "수성의 라시를 풀이할 때는 짝과 서로 문제를 내고 풀이를 설명해 주는 공부법에 주목해요.",
            "reflection": "수성의 라시가 가리키는 복습법은 요약문을 쓰기 전에 필기한 내용과 교재를 대조하는 방식이에요.",
            "adaptation": "수성의 라시로 연습 과정을 살필 때는 같은 문제를 두 번 틀리면 다른 풀이로 바꿔 보는지 확인해요.",
        },
        "resources": {
            "initiative": "토성의 라시가 가리키는 시간 활용법은 새로 개설된 주말 강좌에 바로 신청하는 쪽이에요.",
            "structure": "토성의 라시로 저축 습관을 풀이할 때는 매주 금요일에 남은 생활비를 모으는지 확인해요.",
            "connection": "토성의 라시를 기준으로 가족과 일정을 맞춰 함께 보낼 시간을 정하는 과정을 살펴요.",
            "reflection": "토성의 라시를 해석할 때는 생필품을 주문하기 전에 집에 몇 개나 남았는지 세어 보는 행동을 꼽아요.",
            "adaptation": "토성의 라시로 보는 일정 조정은 야근하는 날 저녁 공부를 다음 날 아침으로 옮기는 식이에요.",
        },
    },
    "qimen": {
        "temperament": {
            "initiative": "출생국 팔문이 새로 난 길을 그날 바로 걸어 보는 행동을 가리켜요.",
            "structure": "출생국 팔문을 기준으로 새 요청이 들어와도 정해 둔 순서대로 일을 마치는지 짚어요.",
            "connection": "출생국 팔문을 풀이할 때는 갈림길에 멈춰 일행과 갈 방향을 상의하는지 짚어요.",
            "reflection": "출생국 팔문을 기준으로 신청서를 내기 전에 새 공고와 이전 공고의 조건을 비교하는지 확인해요.",
            "adaptation": "출생국 팔문이 가리키는 대응 방식은 식당 앞에 줄이 길면 근처의 다른 가게로 발길을 돌리는 식이에요.",
        },
        "relationships": {
            "initiative": "출생국 팔신 기준으로는 처음 보는 사람에게 먼저 다가가 자기소개로 대화를 여는 쪽에 가까워요.",
            "structure": "출생국 팔신이 매달 둘째 금요일에 친구들과 늘 가던 단골집에 모이는 습관을 가리켜요.",
            "connection": "출생국 팔신을 해석할 때는 각자 원하는 장소를 물어 모두가 동의하는 곳으로 약속을 잡는지 짚어요.",
            "reflection": "출생국 팔신을 기준으로 친구에게 만날 시각을 알리기 전에 열차 시간표부터 확인하는 행동을 눈여겨봐요.",
            "adaptation": "출생국 팔신을 풀이할 때는 친구의 퇴근이 늦어지면 약속 장소를 회사 근처로 옮기는 경우를 예로 들어요.",
        },
        "work": {
            "initiative": "출생국 직부성 기준으로는 새 과제의 첫 발표를 자청하는 모습이 대표적이에요.",
            "structure": "출생국 직부성을 풀이할 때는 팀 과제의 진행 상황을 매일 같은 시간에 기록하는지 짚어요.",
            "connection": "출생국 직부성이 팀원들과 각자 알아낸 내용을 공유하는 방식을 가리켜요.",
            "reflection": "출생국 직부성을 기준으로 작업을 시작하기 전에 지난 과제의 오류 기록을 검토하는 습관을 눈여겨봐요.",
            "adaptation": "출생국 직부성으로 일정 관리를 설명할 때는 자료가 늦게 오면 발표 순서를 바꿔 준비하는지 살펴요.",
        },
        "resources": {
            "initiative": "출생국 직사문을 풀이할 때는 오후에 시간이 나자마자 새로 산 카메라로 첫 촬영에 나서는 모습에 주목해요.",
            "structure": "출생국 직사문을 기준으로 매주 일요일에 다음 주 생활비를 항목별로 나누는지 짚어요.",
            "connection": "출생국 직사문으로 보는 공동 지출의 한 예는 여행을 떠나기 전에 일행과 예산표를 함께 짜는 일이에요.",
            "reflection": "출생국 직사문으로 시간 배분을 풀이할 때는 새 일을 맡기 전에 지난 작업 기록부터 확인하는지 짚어요.",
            "adaptation": "출생국 직사문 기준으로는 예상 밖의 수리비가 생기면 그달 취미 예산을 줄이는 모습에 가까워요.",
        },
    },
}

# One system can have several poles when counts tie or different stars apply.
# Each reason follows "{system}에서는 ", avoiding a second locative.
MULTI_POLE_REASON = {
    ("bazi", "resources"): "팔자에 가장 많이 나온 오행이 여럿이라",
    ("ziwei", "temperament"): "명궁에 놓인 별이 여럿이라",
    ("ziwei", "relationships"): "명궁에 놓인 별이 여럿이라",
    ("ziwei", "work"): "화권과 화과가 서로 다른 별에 붙어",
}
MULTI_POLE_REASON_FALLBACK = {
    "bazi": "기준이 된 오행이 여럿이라",
    "ziwei": "근거가 된 별이 여럿이라",
    "western": "행성마다 놓인 별자리가 달라",
    "vedic": "행성마다 놓인 라시가 달라",
    "qimen": "판 위의 근거가 여럿이라",
}
MULTI_HEAD_VERB = {
    "bazi": "함께 잡혀요.",
    "ziwei": "함께 보여요.",
    "western": "함께 나타나요.",
    "vedic": "함께 드러나요.",
    "qimen": "겹쳐요.",
}

# Give readers a record or a specific decision to check against both examples.
METHOD_MULTI_SYNTHESIS = {
    ("bazi", "temperament"): "어제 아침에 집을 나서기 전 가장 먼저 한 행동과 비교해 보세요.",
    ("bazi", "relationships"): "친구와 마지막으로 나눈 문자에서 누가 먼저 연락했는지 확인해 보세요.",
    ("bazi", "work"): "지난 과제의 첫 메모에 어떤 내용이 남았는지 찾아보세요.",
    ("bazi", "resources"): "이번 달 지출 내역에 실제로 남은 행동만 표시해 보세요.",
    ("ziwei", "temperament"): "지난 모임에서 결정을 내리기 직전에 한 행동과 견줘 보세요.",
    ("ziwei", "relationships"): "최근 약속을 잡을 때 주고받은 말과 비교해 보세요.",
    ("ziwei", "work"): "최근에 맡은 과제에서 직접 한 일만 골라 보세요.",
    ("ziwei", "resources"): "지난달 일정표와 결제 기록에 나온 사례만 남겨 보세요.",
    ("western", "temperament"): "마지막으로 의견을 낸 자리에서 처음 했던 말을 적어 보세요.",
    ("western", "relationships"): "최근 만남을 제안한 메시지와 대조해 보세요.",
    ("western", "work"): "지난 회의가 끝난 뒤 처음 보낸 문서를 살펴보세요.",
    ("western", "resources"): "지난달 예산과 실제 지출의 차이를 항목별로 표시해 보세요.",
    ("vedic", "temperament"): "어제 고른 음식이나 자리를 예로 들어 비교해 보세요.",
    ("vedic", "relationships"): "마지막으로 안부를 주고받은 대화에서 실제로 한 말을 찾아보세요.",
    ("vedic", "work"): "지난번 복습을 시작할 때 펼친 자료부터 확인해 보세요.",
    ("vedic", "resources"): "지난 주말에 시간을 가장 많이 쓴 일과 대조해 보세요.",
    ("qimen", "temperament"): "최근 길을 잘못 들었을 때 처음 취한 행동을 떠올려 보세요.",
    ("qimen", "relationships"): "가장 최근에 만날 장소를 정한 대화를 다시 확인해 보세요.",
    ("qimen", "work"): "마지막 팀 과제에서 맡았던 역할과 견줘 보세요.",
    ("qimen", "resources"): "지난주에 쓴 시간과 비용을 달력에 함께 적어 보세요.",
}
METHOD_MULTI_SYNTHESIS_FALLBACK = {
    "bazi": "어제 기록에 남은 행동과 비교해 보세요.",
    "ziwei": "지난 모임에서 맡은 역할과 견줘 보세요.",
    "western": "마지막으로 의견을 낸 자리에서 한 말을 확인해 보세요.",
    "vedic": "최근에 한 선택을 하나 적고 대조해 보세요.",
    "qimen": "계획이 바뀌었을 때 가장 먼저 한 행동을 떠올려 보세요.",
}

# Replace just the anchor noun. Keep its particle intact, e.g. 별이 가리키는
# and 별을 풀이할 때는 must not both turn into 별은.
MULTI_POLE_ORDINALS = ("한쪽", "다른", "또 다른", "그다음")
MULTI_POLE_LAST = "마지막"
MULTI_POLE_ANCHORS = {
    "bazi": (r"^(?:일간(?:의 오행)?|(?:일지|월지)의 오행|팔자에 가장 많이 나온 오행)", "{o} 오행"),
    "ziwei": (r"^(?:명궁의|빌려 본|화권이나 화과가 붙은|화록이 붙은) 별", "{o} 별"),
    "western": (r"^(?:태양|금성|수성|토성) 별자리", "{o} 별자리"),
    "vedic": (r"^(?:달|금성|수성|토성)의 라시", "{o} 라시"),
    "qimen": (r"^출생국 ", "{o} "),
}

# The caveat appears only on the first contrasting single-pole card.
CAVEAT = "최근에 한 행동과 다르면 이 해석은 넘기세요."
# A single-system card opens with what that system saw ("{system}에서는 …") and
# closes with the pole it lands on. The first card to land on a pole in a chapter
# says so plainly; the lead word rotates so consecutive contrasting cards do not
# close alike. A later card landing on a pole an earlier card already named says
# "{system}도 그래서 …" (second) or "{system} 역시 …" (third and later): each
# system has its own reason, so the wording never claims "같은 이유".
FRESH_LANDINGS = ("그래서", "그런 만큼", "이 때문에", "그런 점을 보면")

# Counting scope as short labels, stated next to the values that use it.
SCOPE = {
    "bazi": "천간·지지 8글자 기준, 지장간 제외",
    "ziwei": "명궁과 사화(화록·화권·화과) 배치 기준",
    "western": "열대황도 별자리 기준",
    "vedic": "항성황도 라시 기준",
    "qimen": "출생 시각 본명 기문국(拆補·轉盤) 기준",
}
PERIOD_NOTE = "대운·세운은 이 성향 풀이에 쓰지 않았어요."

# Use the same 해요체 reason in the method panel, basis chapter and cross summary.
REASON_HAEYO = {
    "유효한 출생일·시각 형식·시간대가 필요합니다. 원문 입력을 다시 확인해 주세요.":
        "유효한 출생일·시각 형식·시간대가 필요해요. 입력한 내용을 다시 확인해 주세요.",
    "출생시각 미상으로 시간에 의존하는 계산을 제외했습니다.":
        "출생시각을 몰라서 시간에 따라 달라지는 계산은 제외했어요.",
    "전통 계산에 사용할 성별이 지정되지 않아 제외했습니다.":
        "전통 계산에 쓸 성별이 지정되지 않아 제외했어요.",
}


def reason_haeyo(reason: str) -> str:
    if reason in REASON_HAEYO:
        return REASON_HAEYO[reason]
    # ephemeris.exclusion_reason: "<known dependency> 때문에 제외했습니다."
    if reason.endswith("제외했습니다."):
        return reason[:-len("제외했습니다.")] + "제외했어요."
    return reason

BOUNDARY = (
    {"label": "입력", "text": "생년월일·출생시각 등 직접 입력한 정보"},
    {"label": "계산", "text": "입력값으로 산출한 사주 팔자·명반·별자리·기문국"},
    {"label": "해석", "text": "계산 결과를 일상 언어로 풀어낸 성향 안내 (참고용)"},
)

GLOSSARY = (
    {"term": "원국", "one_line": "태어난 순간의 사주 네 기둥, 여덟 글자를 펼쳐 놓은 표예요.",
     "detail": "년·월·일·시 기둥을 위아래 두 글자로 적은 표예요. 이 리포트는 원국에서 계산된 값만 근거로 써요."},
    {"term": "천간", "one_line": "년·월·일·시 각 기둥의 위쪽 글자예요.",
     "detail": "갑·을·병·정·무·기·경·신·임·계 열 글자예요. 일간은 이 가운데 일주 위 글자예요."},
    {"term": "지지", "one_line": "년·월·일·시 각 기둥의 아래쪽 글자예요.",
     "detail": "자·축·인·묘·진·사·오·미·신·유·술·해 열두 글자예요. 일지·월지는 이 가운데 각각 일주와 월주 아래 글자예요."},
    {"term": "일간", "one_line": "일주 위 글자로, 성향 해석의 중심이 되는 값이에요.",
     "detail": "이 리포트는 일간의 오행을 기질 장의 근거로 읽어요. 일간 하나로 사람 전체를 설명하지는 않아요."},
    {"term": "일지", "one_line": "일주 아래 글자로, 관계 장면에서 주로 봐요.",
     "detail": "일지의 오행에 따라 관계에서의 제안 문구가 달라져요. 실제 관계가 어떨지는 이 글자만으로 알 수 없어요."},
    {"term": "월지", "one_line": "월주 아래 글자로, 일과 배움의 리듬을 읽는 자리예요.",
     "detail": f"태어난 달의 지지를 오행으로 나눠 {CHAPTER_HEADING_LABEL['work']} 장의 근거로 써요."},
    {"term": "오행", "one_line": "각 글자를 목·화·토·금·수로 나눈 다섯 가지 분류예요.",
     "detail": "이 리포트의 개수는 천간 네 글자와 지지 네 글자, 모두 여덟 글자를 센 값이에요. 지지 안에 숨은 글자(지장간)는 넣지 않아요."},
    {"term": "지장간", "one_line": "지지 안에 숨어 있는 천간이에요.",
     "detail": "전통 해석에서는 지장간까지 세기도 하지만, 이 리포트의 오행 개수와 최다 항목 판정에는 넣지 않아요."},
    {"term": "십성", "one_line": "일간과 다른 글자의 관계를 열 가지 이름으로 부른 말이에요.",
     "detail": "비견·겁재·식신·상관·정재·편재·정관·편관·정인·편인이에요. 이 리포트는 십성 이름을 성격 진단으로 쓰지 않아요."},
    {"term": "명궁", "one_line": "자미두수 명반에서 ‘나’를 상징하는 자리예요.",
     "detail": "명궁에 배치된 별을 기질과 관계 장의 근거로 읽어요. 별 이름은 성격 점수가 아니에요."},
    {"term": "사화", "one_line": "자미두수의 화록·화권·화과·화기 네 별의 작용이에요.",
     "detail": f"이 리포트는 화록({CHAPTER_HEADING_LABEL['resources']}), 화권·화과({CHAPTER_HEADING_LABEL['work']})만 "
               "근거로 써요. 화기는 해석에 넣지 않아요."},
    {"term": "대운", "one_line": "전통 사주에서 인생을 10년 단위로 나눈 시기예요.",
     "detail": "이 리포트는 출생 성향만 다루므로 대운·세운을 계산하거나 해석하지 않아요. 시기를 살피려면 별도 풀이가 필요해요."},
    {"term": "기문국", "one_line": "출생 시각의 절기와 간지로 아홉 궁에 팔문·구성·팔신을 배치한 기문둔갑 판이에요.",
     "detail": "아홉 자리를 각각 궁이라고 해요. 태어난 날의 천간이 놓인 궁을 찾아 그곳의 문은 기질, 신은 관계를 읽는 데 써요."},
    {"term": "직부·직사", "one_line": "기문국에서 기준이 되는 별(직부성)과 문(직사문)이에요.",
     "detail": "일하고 배울 때의 성향은 직부성에서, 돈과 시간을 쓰는 습관은 직사문에서 살펴봐요."},
)

LIMIT_CLOSING = "{whose}실제 행동과 다른 해석은 판단 근거에서 빼세요."


def method_label(method: str, labels) -> str:
    return labels.get(method, method)


# Issue COLOR-02: every body paragraph says which reading system wrote it, so the
# web page can tint it without guessing from the sentence. Internal method ids stay
# as they are; the public value uses the product name of each system.
SYSTEM_IDS = {"bazi": "saju", "ziwei": "ziwei", "western": "western", "vedic": "vedic", "qimen": "qimen"}
CROSS = "cross"


def system_block(text: str, methods=()) -> dict:
    """One paragraph and the systems behind it.

    Exactly one system -> that system. Two or more -> ``cross`` with every system
    listed (neutral colour, one badge each). None -> ``cross`` with an empty list:
    a sentence about the whole report that no single system wrote.
    """
    included = set(methods)
    systems = [system for method, system in SYSTEM_IDS.items() if method in included]
    return {"text": text, "system": systems[0] if len(systems) == 1 else CROSS, "systems": systems}


# Particles follow the final spoken syllable, as in 사주는, 점성술은 and ‘꾸준함’과.
# Skip closing punctuation when checking for a batchim.
_QUOTE_TRAIL = "’'\"」』】》〉”"


def _particle_final(word: str) -> str:
    """Use 쪽 in 쪽(탐구), but 구 in (탐구)."""
    text = (word or "").rstrip().rstrip(_QUOTE_TRAIL)
    if text.endswith(")"):
        main = re.sub(r"(?:\([^()]*\)\s*)+$", "", text).rstrip().rstrip(_QUOTE_TRAIL)
        if "가" <= main[-1:] <= "힣":
            return main[-1]
    return text.rstrip(_QUOTE_TRAIL + ")")[-1:]


def _particle(word: str, with_batchim: str, without: str) -> str:
    final = _particle_final(word)
    if "가" <= final <= "힣":
        return with_batchim if (ord(final) - 0xAC00) % 28 else without
    return with_batchim


def _topic_particle(word: str) -> str:
    """은/는 by the word's final syllable."""
    return _particle(word, "은", "는")


def _subject_particle(word: str) -> str:
    """이/가 by the word's final syllable."""
    return _particle(word, "이", "가")


def _and_particle(word: str) -> str:
    """과/와: follows the item that comes before the conjunction."""
    return _particle(word, "과", "와")


def _with_topic_particle(word: str) -> str:
    return f"{word}{_topic_particle(word)}"


def _join_with_and(parts) -> str:
    items = [part for part in parts if part]
    if not items:
        return ""
    text = items[0]
    for item in items[1:]:
        text = f"{text}{_and_particle(text)} {item}"
    return text


def _join_poles(poles) -> str:
    return _join_with_and([f"‘{POLE_LABELS[pole]}’" for pole in poles if pole in POLE_LABELS])


def _list_poles(poles) -> str:
    """‘A’과 ‘B’ for two tied poles; ‘A’ · ‘B’ · ‘C’ beyond that, so no 과/와 chain."""
    quoted = [f"‘{POLE_LABELS[pole]}’" for pole in poles if pole in POLE_LABELS]
    return _join_with_and(quoted) if len(quoted) <= 2 else " · ".join(quoted)


def count_word(count: int) -> str:
    """두/세/네/다섯 for a tie of that many directions (digits beyond the table)."""
    return COUNT_ADNOMINAL.get(count, str(count))


def bazi_scope(pillars=None, *, time_known=False) -> str:
    """Counting scope from the pillars the calculation actually produced.

    A chart without a birth time has three pillars and six characters; saying
    "천간·지지 8글자" there would describe a chart that was never computed.
    """
    if not isinstance(pillars, int) or isinstance(pillars, bool) or not 1 <= pillars <= 4:
        return SCOPE["bazi"]
    scope = f"{2 * pillars}글자"
    if pillars < 4 and not time_known:
        scope += "(시주 제외)"
    return f"천간·지지 {scope} 기준, 지장간 제외"


def scopes_for(bazi_pillars=None, *, time_known=False) -> dict:
    scopes = dict(SCOPE)
    scopes["bazi"] = bazi_scope(bazi_pillars, time_known=time_known)
    return scopes


def glossary_for(bazi_pillars=None, *, time_known=False) -> list:
    """The glossary for the chart that was actually read (never a wider one)."""
    entries = [dict(item) for item in GLOSSARY]
    if type(bazi_pillars) is not int or not 1 <= bazi_pillars <= 3:
        return entries
    characters = {1: "두 글자", 2: "네 글자", 3: "여섯 글자"}[bazi_pillars]
    coverage = f"이 풀이에서는 확인된 {characters}만 써요."
    if not time_known:
        coverage += " 출생시각을 몰라 시주는 뺐어요."
    terms = {entry["term"]: entry for entry in entries}
    if "원국" in terms:
        terms["원국"]["one_line"] = "태어날 때의 사주 기둥을 위아래 두 글자로 적은 표예요."
        terms["원국"]["detail"] = "기둥 하나마다 천간과 지지를 한 글자씩 적어요. " + coverage
    if "오행" in terms:
        terms["오행"]["detail"] = ("천간과 지지에 드러난 글자마다 오행을 살펴봐요. "
                                  f"{coverage} 지지 안에 숨은 글자(지장간)는 세지 않아요.")
    return entries


def _has_majority(peak, system_count):
    """A split system stays in the denominator even though it casts no vote."""
    return 0 < system_count < peak * 2


def _chapter_winner(summary):
    """Use a direction in a conclusion or question only with a strict majority."""
    if summary.get("top_pole") and _has_majority(summary.get("top_count", 0), summary.get("system_count", 0)):
        return summary["top_pole"]
    return None


def _ordered_wins(wins):
    pole_order = list(POLE_LABELS)
    return sorted(wins.items(), key=lambda kv: (-len(kv[1]), pole_order.index(kv[0])))


def _summary_titles(themes) -> str:
    titles = [CHAPTER_HEADING_LABEL[theme] for theme in themes]
    # Avoid chaining 와/과 when a chapter title already contains 과.
    return ", ".join(titles) if any("과 " in title for title in titles) else _list_names(titles)


def _summary_counts(chapter, summary) -> tuple[int, int]:
    """Return (system_count, top_count) for a chapter summary block."""
    sys_n = summary.get("system_count") or len(summary.get("systems", ()))
    top_k = summary.get("top_count")
    if top_k:
        return sys_n, top_k
    majority = sum(1 for block in chapter.get("paragraph_blocks", ()) if block.get("role") == "majority")
    if majority:
        return sys_n, majority
    basis_line = summary.get("basis_line", "")
    if "개 체계 중 " in basis_line:
        head, tail = basis_line.split("개 체계 중 ", 1)
        if head.isdigit():
            count_part = tail.split("개", 1)[0]
            if count_part.isdigit():
                return int(head), int(count_part)
    return sys_n, 0


def _theme_context(themes) -> str:
    return CONTRAST_CONTEXT[themes[0]] if len(themes) == 1 else f"{_summary_titles(themes)}에서는"


def build_lead(chapters, reader_name=None, *, missing_themes=()) -> dict:
    """At least three outright wins across the theme chapters earn an overall pole."""
    theme_chapters = [chapter for chapter in chapters if chapter["id"] in CHAPTERS]
    sys_labels = {**METHOD_LABELS, "saju": METHOD_LABELS["bazi"]}
    used_systems = []
    for ch in theme_chapters:
        for sys_id in ch["paragraph_blocks"][0].get("systems", ()):
            if sys_id not in used_systems:
                used_systems.append(sys_id)
    max_systems = max((len(ch["paragraph_blocks"][0]["systems"]) for ch in theme_chapters), default=0)
    only_label = sys_labels.get(used_systems[0], used_systems[0]) if len(used_systems) == 1 else ""
    single_prefix = f"{only_label}{_instrument_particle(only_label)}만 읽으면 " if only_label else ""

    wins, divided, splits, missing = {}, [], [], []
    counts_by_theme = {}
    present = {chapter["id"] for chapter in theme_chapters}
    for chapter in theme_chapters:
        theme = chapter["id"]
        summary = chapter["paragraph_blocks"][0]
        if top := summary.get("top_pole"):
            # Older summaries store vote counts only in the cards or basis line.
            system_count, peak = _summary_counts(chapter, summary)
            if _has_majority(peak, system_count):
                counts_by_theme[theme] = (system_count, peak)
                wins.setdefault(top, []).append(theme)
            else:
                divided.append(theme)
        elif summary["mode"] in ("tie", "divided"):
            divided.append(theme)
        elif summary["mode"] == "split":
            splits.append(theme)
        else:
            missing.append(theme)
    for theme in missing_themes:
        if theme in CHAPTERS and theme not in present and theme not in missing:
            missing.append(theme)

    pole = next((p for p in wins if len(wins[p]) >= 3), None)
    kicker = f"{reader_name}님의 한 줄 요약" if reader_name else "한 줄 요약"
    ordered_wins = _ordered_wins(wins)
    chapter_order = list(CHAPTERS)
    if not ordered_wins:
        if divided or splits:
            conclusion = (f"{single_prefix}장면마다 한 방향으로 모이지 않았어요." if single_prefix
                          else "장면마다 체계들의 의견이 갈렸어요.")
        else:
            conclusion = "성향을 비교할 수 있는 장이 없어요."
    elif len(ordered_wins) == 1:
        p, themes = ordered_wins[0]
        if len(themes) == 4:
            context = "네 장면 모두에서"
        elif len(themes) == 3:
            context = "대부분의 장면에서"
        else:
            context = f"{_summary_titles(themes)}에서는"
        conclusion = f"{single_prefix}{context} {LEAD_UNITY_CLAUSE[p]}"
    elif len(ordered_wins) == 2:
        (p1, t1), (p2, t2) = ordered_wins
        if len(t1) == 3 and len(t2) == 1:
            base = f"평소엔 {LEAD_BASE_CLAUSE[p1]}, {CONTRAST_CONTEXT[t2[0]]} {LEAD_END_CLAUSE[p2]}"
        else:
            (pa, ta), (pb, tb) = sorted(ordered_wins, key=lambda kv: min(chapter_order.index(t) for t in kv[1]))
            base = f"{_theme_context(ta)} {LEAD_BASE_CLAUSE[pa]}, {_theme_context(tb)} {LEAD_END_CLAUSE[pb]}"
        conclusion = f"{single_prefix}{base}"
    elif len(ordered_wins) == 3:
        by_order = sorted(ordered_wins, key=lambda kv: min(chapter_order.index(t) for t in kv[1]))
        (pa, ta), (pb, tb), (pc, tc) = by_order
        conclusion = (f"{single_prefix}{_theme_context(ta)} {LEAD_BASE_CLAUSE[pa]}, "
                      f"{_theme_context(tb)} {LEAD_MID_END_CLAUSE[pb]} "
                      f"{_theme_context(tc)} {LEAD_END_CLAUSE[pc]}")
    else:
        by_order = sorted(ordered_wins, key=lambda kv: min(chapter_order.index(t) for t in kv[1]))
        (pa, ta), (pb, tb), (pc, tc), (pd, td) = by_order[:4]
        conclusion = (f"{single_prefix}{_theme_context(ta)} {LEAD_BASE_CLAUSE[pa]}, "
                      f"{_theme_context(tb)} {LEAD_MID_END_CLAUSE[pb]} "
                      f"{_theme_context(tc)} {LEAD_BASE_CLAUSE[pc]}, "
                      f"{_theme_context(td)} {LEAD_END_CLAUSE[pd]}")

    sentences = []
    named_prefix = f"{reader_name}님의 " if reader_name and (ordered_wins or divided or splits) else ""
    if ordered_wins:
        if max_systems == 1:
            clauses = [f"{_with_topic_particle(_summary_titles(themes))} {POLE_LABELS[p]}" for p, themes in ordered_wins]
            last_label = POLE_LABELS[ordered_wins[-1][0]]
            speaker = f"{only_label} 1개 체계가" if only_label else "1개 체계가"
            sentences.append(f"{named_prefix}{', '.join(clauses)}{_particle(last_label, '을', '를')} {speaker} 짚었어요.")
        else:
            clauses = []
            last_label = POLE_LABELS[ordered_wins[-1][0]]
            for p, themes in ordered_wins:
                subgroups = {}
                for t in themes:
                    subgroups.setdefault(counts_by_theme[t], []).append(t)
                for (sys_n, top_k), sub_themes in subgroups.items():
                    titles = _with_topic_particle(_summary_titles(sub_themes))
                    count_phrase = "1개 체계가" if sys_n == 1 else f"{sys_n}개 중 {top_k}개가"
                    clauses.append(f"{titles} {count_phrase} {POLE_LABELS[p]}")
            sentences.append(f"{named_prefix}{', '.join(clauses)}{_particle(last_label, '을', '를')} 짚었어요.")
        named_prefix = ""
    if divided:
        sentences.append(f"{named_prefix}{_with_topic_particle(_summary_titles(divided))} {DIVIDED_READING}.")
        named_prefix = ""
    if splits:
        sentences.append(f"{named_prefix}{_with_topic_particle(_summary_titles(splits))} 한 체계 안에서도 여러 방향이 함께 나왔어요.")
    if missing and (ordered_wins or divided or splits):
        sentences.append(f"{_with_topic_particle(_summary_titles(missing))} 계산 근거가 없어 뺐어요.")
    if not sentences:
        sentences.append("아래에서 체계별로 계산이 빠진 이유를 확인해 보세요.")
    return {"kicker": kicker, "pole": pole, "poles": [pole] if pole else [], "conclusion": conclusion,
            "analogy": " ".join(sentences), "boundary": [dict(item) for item in BOUNDARY]}


def method_reading(method, theme_id, pole, *, borrowed_ming=False) -> str:
    """One system's own sentence for a pole; the shared reading when the system is unknown."""
    own = METHOD_POLE_READING.get(method, {}).get(theme_id, {}).get(pole)
    if borrowed_ming and own:
        return own.replace("명궁의 별", "빌려 본 별", 1)
    return own or POLE_READING.get(theme_id, {}).get(pole, "")


def multi_pole_reason(method, theme_id, *, borrowed_ming_poles=()) -> str:
    """Why one system read several directions, in plain words from its own anchor."""
    if method == "ziwei" and len(borrowed_ming_poles) > 1:
        return "명궁에 주성이 없어 맞은편 천이궁의 별 여럿을 빌려(대궁 차성)"
    return MULTI_POLE_REASON.get((method, theme_id), MULTI_POLE_REASON_FALLBACK.get(method, "근거가 여럿이라"))


def multi_pole_synthesis(method, theme_id) -> str:
    """Closing line of one system's multi-pole card in one chapter."""
    return METHOD_MULTI_SYNTHESIS.get((method, theme_id), METHOD_MULTI_SYNTHESIS_FALLBACK.get(method, ""))


def _ordinal(index, total) -> str:
    if index >= len(MULTI_POLE_ORDINALS) - 1 and index == total - 1:
        return MULTI_POLE_LAST
    return MULTI_POLE_ORDINALS[min(index, len(MULTI_POLE_ORDINALS) - 1)]


def _vary_anchor(method, text, index, total) -> str:
    """Swap the anchor for an ordinal (한쪽 별이, 다른 오행을 ...)."""
    if method not in MULTI_POLE_ANCHORS:
        return text
    pattern, template = MULTI_POLE_ANCHORS[method]
    return re.sub(pattern, template.format(o=_ordinal(index, total)), text, count=1)


def _multi_readings(method, theme_id, poles, *, borrowed_ming_poles=(), start=0) -> list:
    """Each pole's reading in this system's voice; with two or more, each opens with
    an ordinal (한쪽 별이 / 다른 별을 …) instead of repeating the same anchor."""
    total = start + len(poles)
    readings = []
    for offset, pole in enumerate(poles):
        text = method_reading(method, theme_id, pole, borrowed_ming=pole in borrowed_ming_poles)
        if total > 1:
            text = _vary_anchor(method, text, start + offset, total)
        readings.append(text)
    return [text for text in readings if text]


def method_multi_pole_reading(method, theme_id, poles, *, borrowed_ming_poles=(), start=0) -> str:
    """Body of one system's paragraph covering several poles: each reading in that
    system's voice, then one closing line of the same system.

    With two or more readings in one card, each reading opens with an ordinal
    instead of repeating the same anchor. ``start`` counts readings of the same
    system already printed earlier in the card (the leading pole), so the extra
    poles continue the sequence with 다른 / 또 다른. A lone reading stays as is.
    """
    readings = _multi_readings(method, theme_id, poles, borrowed_ming_poles=borrowed_ming_poles, start=start)
    synthesis = multi_pole_synthesis(method, theme_id)
    return " ".join(text for text in (*readings, synthesis) if text)


def method_takeaway(claims_by_theme, method=None) -> str:
    """Summarize one named, available theme without selecting away other poles.

    With ``method`` the single-pole sentence is that system's own reading, so the
    folded method cards do not repeat one shared sentence under five names.
    """
    for theme_id, copy in CHAPTERS.items():
        claims = claims_by_theme.get(theme_id, [])
        poles = list(dict.fromkeys(c.get("pole") for c in claims
                                  if c.get("pole") in POLE_LABELS))
        if not poles:
            continue
        prefix = f"{copy['title']}에서는 "
        if len(poles) == 1:
            borrowed_ming = method == "ziwei" and bool(_borrowed_ming_poles(theme_id, claims))
            reading = method_reading(method, theme_id, poles[0], borrowed_ming=borrowed_ming)
            return prefix + reading
        joined = _join_poles(poles)
        return prefix + joined + _particle(joined, "을", "를") + " 함께 보고, 한 가지 성향으로 좁히지 않아요."
    return ""


def _evidence_for(theme, evidence_by_id):
    rows = []
    seen = set()
    for claim in theme.get("claims", []):
        for evidence_id in claim.get("evidence_ids", []):
            fact = evidence_by_id.get(evidence_id)
            # Equal displayed values may support different rules (e.g. tied
            # element counts). Keep each evidence identity for the why block.
            key = fact["id"] if fact else None
            if fact and key not in seen:
                seen.add(key)
                rows.append(fact)
    return rows


def _display_evidence(facts):
    """Group identical displayed values without losing any source IDs or rules."""
    groups = {}
    for fact in facts:
        key = fact["method"], fact["label"], fact["value"]
        groups.setdefault(key, []).append(fact["id"])
    return groups


def _basis_sentence(facts, labels, scopes) -> str:
    if not facts:
        return ""
    parts = [f"{method_label(method, labels)} {label} {value}"
             for method, label, value in _display_evidence(facts)]
    used = []
    for method in SYSTEM_IDS:
        if any(fact["method"] == method for fact in facts) and method in scopes:
            used.append(scopes[method])
    scope = " / ".join(dict.fromkeys(used))
    text = ", ".join(parts[:3])
    if len(parts) > 3:
        text += f" 외 {len(parts) - 3}개"
    # Evidence values end in a digit, a symbol or a syllable, so any copula glued
    # on would have to guess its form. The value list stands on its own instead.
    return text + (f". 계산 범위: {scope}." if scope else ".")


def _why(theme, facts, labels, scopes, split_methods):
    # First collapse identical values across IDs, then combine distinct facts
    # supporting the same reading. Each voting system occupies one list item.
    rows = {}
    for (method, label, value), ids in _display_evidence(facts).items():
        poles = tuple(dict.fromkeys(claim["pole"] for claim in theme.get("claims", [])
                                    if claim.get("method") == method and claim.get("pole") in POLE_LABELS
                                    and any(key in ids for key in claim.get("evidence_ids", []))))
        rows.setdefault((method, poles), {}).setdefault(label, []).append(value)

    positions, split_positions = [], []
    for (method, poles), values in rows.items():
        parts = [f"{label}: {' · '.join(items)}" for label, items in values.items()]
        line = f"{method_label(method, labels)} · {' / '.join(parts)}"
        if method not in split_methods and len(poles) == 1 and sum(map(len, values.values())) > 1:
            line += f" → 같은 체계의 근거라 {_list_poles(poles)} 한 표로 셌어요."
        elif poles:
            line += f" → 이 풀이의 해석 규칙에서 {_list_poles(poles)} 주제로 연결했어요."
        target = split_positions if method in split_methods else positions
        target.append(line)
    rules = []
    for claim in theme.get("claims", []):
        rule = claim.get("rule_id")
        if isinstance(rule, str) and rule not in rules:
            rules.append(rule)
    scope = " · ".join(dict.fromkeys(scopes[fact["method"]] for fact in facts if fact["method"] in scopes))
    why = {"positions": positions + split_positions, "rules": rules, "period": PERIOD_NOTE,
           "scope": scope or "계산 범위 정보가 없어요."}
    return why, len(split_positions)


def _theme_paragraphs(theme, claims, labels) -> list:
    """Name every contributing system in the summary and give it one card."""
    return [block["text"] for block in _theme_blocks(theme, claims, labels)]


def _method_poles(claims, method) -> list:
    """Poles one system read in this theme, in the order its claims came."""
    return list(dict.fromkeys(c.get("pole") for c in claims
                              if c.get("method") == method and c.get("pole") in POLE_LABELS))


def _borrowed_ming_poles(theme_id, claims) -> list:
    if theme_id not in ("temperament", "relationships"):
        return []
    prefix = "ziwei.borrowed_ming_"
    borrowed = []
    for claim in claims:
        if claim.get("method") != "ziwei":
            continue
        ids = [claim.get("id")]
        evidence_ids = claim.get("evidence_ids")
        if isinstance(evidence_ids, (list, tuple)):
            ids.extend(evidence_ids)
        if any(isinstance(identifier, str) and identifier.startswith(prefix) for identifier in ids):
            borrowed.append(claim)
    return _method_poles(borrowed, "ziwei")


def _new_landing_state() -> dict:
    """Which poles earlier single-system cards in this chapter already landed on."""
    return {"seen": Counter(), "fresh": 0}


def _landing(label, poles, state, phrase, carry=None) -> str:
    """Closing sentence of a single-system card: the pole(s) it lands on.

    ``phrase`` is the plain conclusion ("‘A’ 쪽으로 봐요."). When every pole in
    the card was already named by one earlier card, the system adds itself with
    도; by two or more, with 역시 (``carry`` is the 역시 form when it differs).
    """
    level = min(state["seen"][pole] for pole in poles) if poles else 0
    for pole in poles:
        state["seen"][pole] += 1
    if level >= 2:
        return f"{label} 역시 {carry or phrase}"
    if level == 1:
        return f"{label}도 그래서 {phrase}"
    lead = FRESH_LANDINGS[state["fresh"] % len(FRESH_LANDINGS)]
    state["fresh"] += 1
    return f"{lead} {phrase}"


def _single_pole_landing(label, pole, state) -> str:
    target = f"‘{POLE_LABELS[pole]}’"
    return _landing(label, [pole], state, f"{target} 쪽으로 봐요.", f"{target} 쪽으로 이어져요.")


def _multi_head(method, theme_id, count, labels) -> str:
    """"{system}에서는 {reason} 두 방향이 함께 보여요." — why, before which."""
    return (f"{method_label(method, labels)}에서는 {multi_pole_reason(method, theme_id)} "
            f"{count_word(count)} 방향이 {MULTI_HEAD_VERB.get(method, '함께 보여요.')}")


def _borrowed_ming_card(theme_id, claims, poles, labels, state=None) -> str:
    borrowed_poles = _borrowed_ming_poles(theme_id, claims)
    if not borrowed_poles:
        return ""
    state = state if state is not None else _new_landing_state()
    label = method_label("ziwei", labels)
    name = _with_topic_particle(label)
    title = CHAPTERS[theme_id]["title"]
    # The chapter title sits in the head so the borrowing note never repeats word
    # for word between 기질 and 관계; the pole itself waits for the last sentence.
    focus = title + _particle(title, "을", "를")
    if len(borrowed_poles) > 1:
        reason = multi_pole_reason("ziwei", theme_id, borrowed_ming_poles=borrowed_poles)
        head = f"{name} {reason} {focus} 봐요."
    else:
        head = f"{name} 명궁에 주성이 없어 맞은편 천이궁의 별을 빌려(대궁 차성) {focus} 봐요."
    if len(poles) == 1:
        body = method_reading("ziwei", theme_id, poles[0], borrowed_ming=True)
        return f"{head} {body} {_single_pole_landing(label, poles[0], state)}"
    readings = _multi_readings("ziwei", theme_id, poles, borrowed_ming_poles=borrowed_poles)
    ending = _landing(label, poles, state, f"{_list_poles(poles)} 쪽이 함께 보여요.")
    return " ".join([head, *readings, ending, multi_pole_synthesis("ziwei", theme_id)])


def _system_card(theme_id, method, poles, labels, *, also=None, state=None) -> str:
    """One paragraph for one system, however many poles it read: what the system
    saw first, the pole it lands on last.

    ``also`` is the leading pole when this system read it too: the card then reads
    both in this system's voice and closes with ‘A’과 함께 ‘B’ 쪽에서도, so every
    pole the system read sits in this one paragraph. A system holding two or more
    poles opens by saying why (its own anchor) and closes in its own voice.
    ``state`` carries the poles earlier cards in the same chapter landed on.
    """
    state = state if state is not None else _new_landing_state()
    label = method_label(method, labels)
    extra = [pole for pole in poles if pole != also]
    every = ([also] if also is not None else []) + extra
    if len(every) == 1:
        reading = method_reading(method, theme_id, every[0])
        return f"{label}에서는 {reading} {_single_pole_landing(label, every[0], state)}"
    if also is not None:
        lead = f"‘{POLE_LABELS[also]}’"
        phrase = f"{lead}{_and_particle(lead)} 함께 {_list_poles(extra)} 쪽에서도 봐요."
    else:
        phrase = f"{_list_poles(every)} 쪽을 함께 봐요."
    return " ".join([_multi_head(method, theme_id, len(every), labels),
                     *_multi_readings(method, theme_id, every),
                     _landing(label, every, state, phrase),
                     multi_pole_synthesis(method, theme_id)])


def _leading_card(theme_id, method, primary, labels, state) -> str:
    """The chapter's opening card when a single system holds the leading pole."""
    label = method_label(method, labels)
    title = CHAPTERS.get(theme_id, {}).get("title", theme_id)
    target = f"{title}의 중심을 ‘{POLE_LABELS[primary]}’"
    reading = method_reading(method, theme_id, primary)
    return f"{label}에서는 {reading} {_landing(label, [primary], state, f'{target} 쪽으로 봐요.')}"


# Solo chapters contrast the leader with a less represented alternative.
# Pairs compare the top two in order. A tied option uses the same comparison
# from its own side, so reversing the poles changes both observation and action.
SOLO_COPY = {
    "temperament": {
        ("initiative", "structure"): (
            "늘 하던 일에도 새 방법이 보이면 직접 해 봐요.",
            "새 방법을 써 본 뒤 다음에도 남길 동작과 예전대로 할 동작을 하나씩 골라 보세요."),
        ("structure", "initiative"): (
            "새 방법이 눈에 띄어도 지난번과 같은 기준으로 골라요.",
            "늘 쓰던 기준을 하나 빼고, 지난번에 고른 것과 다른 선택이 남는지 살펴보세요."),
        ("structure", "adaptation"): (
            "조건이 바뀌어도 처음 세운 기준부터 적용해요.",
            "늘 쓰던 기준을 하나 빼고, 지난번에 고른 것과 다른 선택이 남는지 살펴보세요."),
        ("connection", "reflection"): (
            "둘 중 하나를 골라야 할 때 옆 사람에게 어느 쪽이 나은지 먼저 물어요.",
            "다음번엔 상대의 답을 듣기 전에 내 쪽도 하나 골라 두세요."),
        ("reflection", "connection"): (
            "의견을 묻기 전에 어느 쪽을 왜 고를지 먼저 적어 봐요.",
            "선택에 쓴 자료에서 다시 확인할 문장을 하나 골라 출처와 함께 적어 보세요."),
        ("reflection", "initiative"): (
            "직접 시험해 보기 전에 같은 방법을 써 본 사람의 기록부터 찾아요.",
            "선택에 쓴 자료에서 다시 확인할 문장을 하나 골라 출처와 함께 적어 보세요."),
        ("adaptation", "structure"): (
            "산책길에 비가 내리면 늘 돌던 모퉁이보다 한 골목 앞에서 돌아와요.",
            "비 오는 날에도 걷고 싶다면 평소 산책길에서 처마 밑으로 이어지는 구간을 찾아보세요."),
    },
    "relationships": {
        ("initiative", "structure"): (
            "정기 모임이 아직 멀었으면 따로 보자고 먼저 연락해요.",
            "먼저 연락할 때 내가 비는 날도 하나 알려 주세요."),
        ("structure", "initiative"): (
            "새 약속을 잡을 때도 매주 친구와 통화하는 시간은 비워 둬요.",
            "다음 약속을 잡을 땐 늘 만나던 날과 이번에 더 편한 날을 하나씩 제안해 보세요."),
        ("structure", "adaptation"): (
            "만날 날짜가 바뀌어도 약속은 늘 보던 요일에 다시 잡아요.",
            "다음 약속을 잡을 땐 늘 만나던 날과 이번에 더 편한 날을 하나씩 제안해 보세요."),
        ("connection", "reflection"): (
            "다음에 언제 볼지 혼자 정하기보다 상대에게 편한 날을 먼저 물어요.",
            "다음 약속을 잡을 때 나도 언제 시간이 나는지 말해 보세요."),
        ("reflection", "connection"): (
            "같은 질문을 다시 하기 전에 지난 대화에서 답부터 찾아요.",
            "지난 대화에서 아직 답을 못 들은 얘기만 골라 물어보세요."),
        ("reflection", "initiative"): (
            "오랜만에 말을 걸 때면 지난번 대화가 어디서 끊겼는지부터 살펴요.",
            "지난 대화에서 아직 답을 못 들은 얘기만 골라 물어보세요."),
        ("adaptation", "structure"): (
            "친구의 퇴근 시간이 달라지면 늘 만나던 시간도 함께 옮겨요.",
            "바꾼 약속은 날짜와 시간을 한 줄에 써서 친구에게 보내세요."),
    },
    "work": {
        ("initiative", "structure"): (
            "과제를 받으면 배운 순서와 달라도 떠오른 풀이부터 시험해 봐요.",
            "다른 문제 하나에도 그 풀이가 통하는지 시험해 보세요."),
        ("structure", "initiative"): (
            "새 방법이 떠올라도 하던 문제는 끝까지 풀고 나서 바꿔요.",
            "늘 하던 순서에서 한 단계만 바꿔 같은 문제를 풀어 보세요."),
        ("structure", "adaptation"): (
            "제출 조건이 바뀌어도 처음 정한 순서대로 과제를 이어 가요.",
            "늘 하던 순서에서 한 단계만 바꿔 같은 문제를 풀어 보세요."),
        ("connection", "reflection"): (
            "읽을 자료가 쌓이면 동료와 누가 어느 부분을 읽을지부터 정해요.",
            "각자 맡은 대목에서 서로에게 설명할 문장을 하나씩 골라 보세요."),
        ("reflection", "connection"): (
            "동료에게 의견을 묻기 전, 인용한 문장을 원문에서 먼저 확인해요.",
            "풀이에 참고한 문장이나 식 옆에 원문 쪽수를 적어 다시 확인해 보세요."),
        ("reflection", "initiative"): (
            "새 풀이를 시험해 보기 전에 비슷한 문제에서 쓴 식을 대조해요.",
            "풀이에 참고한 문장이나 식 옆에 원문 쪽수를 적어 다시 확인해 보세요."),
        ("adaptation", "structure"): (
            "제출일이 당겨지면 공부할 순서도 그에 맞춰 다시 짜요.",
            "남은 날에 맞춰 하루에 마칠 분량을 한 줄씩 적어 보세요."),
    },
    "resources": {
        ("initiative", "structure"): (
            "매달 같은 곳에 쓰던 돈으로 이번엔 새로 할 일을 찾아봐요.",
            "이번 달에 처음 쓴 돈 중 다음 달에도 들어갈 몫을 표시해 보세요."),
        ("structure", "initiative"): (
            "새로 살 게 있어도 매달 나가는 돈부터 따로 떼어 둬요.",
            "생활비로 정해 둔 금액에서 이번 주에 쓴 돈을 빼고 남은 만큼을 확인해 보세요."),
        ("structure", "adaptation"): (
            "예정에 없던 지출이 생겨도 정해 둔 생활비 한도를 지켜요.",
            "생활비로 정해 둔 금액에서 이번 주에 쓴 돈을 빼고 남은 만큼을 확인해 보세요."),
        ("connection", "reflection"): (
            "여럿이 돈을 쓸 때는 지난 내역을 펼치기 전에 각자 낼 몫을 의논해요.",
            "함께 쓴 돈과 각자 쓴 돈을 영수증에 나눠 표시해 보세요."),
        ("reflection", "connection"): (
            "모임 비용을 나누기 전에 지난번에 얼마씩 냈는지부터 살펴요.",
            "지난 결제 내역에서 가장 많이 쓴 항목을 찾아 이번에도 그만큼 쓸지 따져 보세요."),
        ("reflection", "initiative"): (
            "같은 곳에 또 돈을 쓰기 전에 지난번엔 얼마나 쓰고 무엇을 얻었는지 돌아봐요.",
            "지난 결제 내역에서 가장 많이 쓴 항목을 찾아 이번에도 그만큼 쓸지 따져 보세요."),
        ("adaptation", "structure"): (
            "수입이 바뀌면 정해 둔 예산보다 그달 쓰임에 맞춰 다시 나눠요.",
            "금액을 바꾼 항목 옆에 원래 금액을 적어 두세요. 얼마나 바뀌었는지 보여요."),
    },
}


# With no unique runner-up, both the observation and its action stand alone.
LEADER_COPY = {
    "temperament": {
        "initiative": ("처음 보는 선택지도 직접 시도해 본 뒤에 판단해요.",
                       "작게 시험해 볼 수 있는 선택지 하나를 골라 보세요."),
        "structure": ("선택지가 달라져도 처음 정한 기준을 지키는 편이에요.",
                      "다음에 고를 때도 지키고 싶은 기준을 하나 적어 보세요."),
        "connection": ("여럿이 함께 고를 때는 다른 사람의 의견부터 들어요.",
                       "함께 고를 때 각자 원하는 조건을 하나씩 말해 보세요."),
        "reflection": ("결정하기 전에 각 선택의 장단점을 따져 봐요.",
                       "두 가지를 놓고 고민할 때는 각각의 장점을 한 줄씩 적어 보세요."),
        "adaptation": ("조건이 달라지면 그에 맞춰 선택도 바꿔요.",
                       "계획이 바뀌면 지금도 가능한 선택지를 다시 추려 보세요."),
    },
    "relationships": {
        "initiative": ("만나고 싶은 사람이 있으면 먼저 연락해 약속을 제안해요.",
                       "다음에 연락할 때는 내가 편한 날짜도 함께 알려 주세요."),
        "structure": ("약속을 정하면 그 시간을 먼저 비워 둬요.",
                      "새 약속을 잡기 전에 이미 정해 둔 일정을 확인해 보세요."),
        "connection": ("함께 결정할 때는 상대가 원하는 점부터 들어요.",
                       "다음 대화에서 상대가 중요하게 여기는 조건을 하나 물어보세요."),
        "reflection": ("다시 연락하기 전에 지난 대화에서 나눈 얘기부터 돌아봐요.",
                       "지난 대화에서 이어 가고 싶은 주제 하나를 골라 보세요."),
        "adaptation": ("서로의 사정이 달라지면 약속도 다시 조율해요.",
                       "약속을 바꿀 때는 새로 정한 날짜와 장소를 한 줄로 남겨 보세요."),
    },
    "work": {
        "initiative": ("과제를 시작할 때 떠오른 방법을 바로 시험해 봐요.",
                       "최근에 시도한 풀이 하나를 골라 다른 문제에도 적용해 보세요."),
        "structure": ("일을 시작할 때 정한 순서를 끝까지 따라가는 편이에요.",
                      "하던 일에서 다음에도 유지할 단계를 하나 표시해 보세요."),
        "connection": ("함께 할 일은 각자 맡을 부분부터 의논해요.",
                       "동료와 나눠 할 일을 적고 각자 마칠 시점을 정해 보세요."),
        "reflection": ("답을 내기 전에 근거가 된 자료부터 확인해요.",
                       "풀이에 쓴 자료에서 핵심 문장을 찾아 표시해 보세요."),
        "adaptation": ("일정이 바뀌면 남은 시간에 맞춰 할 일의 순서를 바꿔요.",
                       "마감까지 남은 시간에 끝낼 수 있는 일부터 추려 보세요."),
    },
    "resources": {
        "initiative": ("여유가 생기면 새로운 경험에 쓸 몫부터 생각해요.",
                       "해 보고 싶은 일 하나에 필요한 시간과 비용을 적어 보세요."),
        "structure": ("돈과 시간을 쓸 때는 미리 정한 한도를 지키는 편이에요.",
                      "이번 주에 쓸 수 있는 금액과 시간을 나란히 적어 보세요."),
        "connection": ("함께 쓰는 돈은 각자 낼 몫부터 의논해요.",
                       "공동 지출을 정하기 전에 각자 쓸 수 있는 금액을 확인해 보세요."),
        "reflection": ("돈과 시간을 어디에 쓸지 정하기 전에 지난 기록부터 살펴요.",
                       "지난달에 반복된 지출 하나를 골라 이번 달에도 필요한지 따져 보세요."),
        "adaptation": ("그때그때 필요한 일에 맞춰 돈과 시간을 다시 나눠요.",
                       "예상 밖의 지출이 생기면 이번 달에 미뤄도 될 항목을 골라 보세요."),
    },
}


DIRECTIONAL_COPY = {
    "temperament": {
        ("initiative", "structure"): (
            "늘 걷던 길 옆에 샛길이 보이면 그쪽으로 한번 가 봐요.",
            "내일도 그 길로 가고 싶은 이유가 있다면 한 가지만 꼽아 보세요."),
        ("structure", "initiative"): (
            "새 길이 생겨도 발길은 늘 다니던 쪽으로 향해요.",
            "시간에 여유가 있는 날엔 돌아오는 길만 바꿔 보세요."),
        ("initiative", "connection"): (
            "낯선 음식 앞에서 맛을 묻기보다 한입 먼저 먹어 봐요.",
            "함께 먹는 사람이 있다면 어떤 맛이 먼저 났는지 물어보세요."),
        ("connection", "initiative"): (
            "처음 보는 음식이면 먹어 본 사람에게 맛부터 물어요.",
            "한입 먹어 보고 들은 얘기와 달랐던 맛을 찾아보세요."),
        ("initiative", "reflection"): (
            "새 책을 고를 때 서평을 읽기보다 첫 장부터 펼쳐요.",
            "더 읽고 싶어진 문장이 있다면 그 줄에 책갈피를 꽂아 보세요."),
        ("reflection", "initiative"): (
            "처음 보는 책이면 먼저 읽은 사람이 남긴 글부터 찾아요.",
            "서평에서 눈에 띈 대목을 책에서 직접 읽어 보세요."),
        ("initiative", "adaptation"): (
            "가려던 곳이 쉬는 날이면 평소 궁금했던 다른 동네를 둘러봐요.",
            "새로 고른 곳에서도 처음 하려던 일을 할 수 있는지 살펴보세요."),
        ("adaptation", "initiative"): (
            "가려던 곳이 닫혀 있으면 아쉬워하기보다 근처부터 둘러봐요.",
            "계획이 틀어진 날, 대안을 고르기 전에 원래 왜 가려 했는지 한 번 떠올려 보세요."),
        ("structure", "connection"): (
            "여럿이 함께 고를 때도 평소 중요하게 여기는 기준부터 살펴요.",
            "함께 결정할 때 각자 꼭 지키고 싶은 조건을 하나씩 말해 보세요."),
        ("connection", "structure"): (
            "평소에 앉던 자리가 비어 있어도 일행에게 어디가 좋은지 먼저 물어요.",
            "권해 준 자리와 늘 앉던 자리 중 어디가 더 편했는지 떠올려 보세요."),
        ("structure", "reflection"): (
            "빵집에 가면 늘 사던 빵부터 집어 들어요.",
            "그 빵을 처음 골랐을 때는 무엇이 눈에 띄었는지 떠올려 보세요."),
        ("reflection", "structure"): (
            "늘 사던 빵도 지난번에 얼마나 남겼는지 떠올린 뒤 골라요.",
            "다음 장보기 목록에는 빵 옆에 몇 개 살지도 적어 보세요."),
        ("structure", "adaptation"): (
            "아침에 늦게 일어나도 준비하는 순서는 평소와 같아요.",
            "시간이 모자란 날 마지막까지 지킨 순서가 무엇인지 짚어 보세요."),
        ("adaptation", "structure"): (
            "늦잠을 잔 날은 집을 나설 시각에 맞춰 준비 순서를 바꿔요.",
            "바쁜 아침에도 빠뜨리고 싶지 않은 일을 하나 정해 두세요."),
        ("connection", "reflection"): (
            "두 가지를 놓고 고를 때 먼저 써 본 사람에게 장단점을 들어요.",
            "들은 얘기 중 직접 확인하고 싶은 대목을 하나 골라 보세요."),
        ("reflection", "connection"): (
            "두 가지를 놓고 고를 때 장단점을 적은 뒤 주변에 물어요.",
            "내가 적은 목록을 보여 주고 빠진 게 있는지 물어보세요."),
        ("connection", "adaptation"): (
            "함께 걷다 비가 오면 일행에게 더 걸을지부터 상의해요.",
            "들은 답에 맞춰 어디까지 걸을지 함께 정해 보세요."),
        ("adaptation", "connection"): (
            "함께 걷다 비가 오면 지붕이 있는 길부터 찾아요.",
            "길을 바꾸기 전에 일행에게 그 길로 가도 좋을지 물어보세요."),
        ("reflection", "adaptation"): (
            "가게가 옮겼다는 글을 읽으면 언제 쓴 글인지부터 따져요.",
            "가게가 직접 올린 안내에서 옮긴 날짜와 주소를 찾아보세요."),
        ("adaptation", "reflection"): (
            "가게가 옮겼다는 말에 지도에서 목적지부터 바꿔요.",
            "길을 나서기 전에 지도와 가게 안내에 적힌 주소를 맞춰 보세요."),
    },
    "relationships": {
        ("initiative", "structure"): (
            "다음 모임까지 한참 남았을 때 따로 만나자고 먼저 연락해요.",
            "정기 모임 전에 먼저 연락할 때 그사이에 같이 하고 싶은 일을 하나 제안해 보세요."),
        ("structure", "initiative"): (
            "친구를 만나고 싶을 때 달력에서 다음 모임 날짜부터 찾아요.",
            "모임까지 한참 남았다면 그사이 점심 약속을 제안해 보세요."),
        ("initiative", "connection"): (
            "약속을 잡을 때 가 보고 싶던 가게의 지도를 먼저 보내요.",
            "약속 장소를 제안한 뒤 상대가 가고 싶은 곳도 물어보세요."),
        ("connection", "initiative"): (
            "만날 곳을 고를 때 상대가 가 보고 싶은 곳부터 물어봐요.",
            "친구의 답을 들은 뒤 내가 생각한 약속 장소도 들려주세요."),
        ("initiative", "reflection"): (
            "오랜만에 연락할 때는 사진 한 장에 안부 한마디를 먼저 붙여 보내요.",
            "대화가 이어지면 지난번에 못다 한 얘기도 꺼내 보세요."),
        ("reflection", "initiative"): (
            "오랜만에 연락할 때는 대화창을 위로 올려 마지막으로 나눈 얘기를 다시 읽어요.",
            "지난 대화에 미처 답하지 못한 질문이 있다면 그 답부터 건네 보세요."),
        ("initiative", "adaptation"): (
            "친구가 저녁에 못 온다면 다른 날 함께 할 일을 새로 제안해요.",
            "새 약속을 잡기 전에 원래 하려던 일은 어떻게 할지 물어보세요."),
        ("adaptation", "initiative"): (
            "저녁에 만나기 어렵다면 같은 날 점심은 어떤지 바로 물어요.",
            "저녁 약속을 점심으로 옮길 때 서로 쓸 수 있는 시간이 얼마나 겹치는지 맞춰 보세요."),
        ("structure", "connection"): (
            "다음 약속을 잡을 때 늘 보던 요일을 먼저 꺼내요.",
            "늘 만나던 날 말고도 약속을 잡기 편한 날이 있는지 물어보세요."),
        ("connection", "structure"): (
            "정기 모임이라도 날짜를 잡을 땐 한 사람씩 되는 날을 확인해요.",
            "모두가 고른 요일이 있다면 다음 약속도 그날로 제안해 보세요."),
        ("structure", "reflection"): (
            "달력에 친구 생일이 뜨면 지난 대화를 읽기 전에 축하 인사부터 보내요.",
            "생일 인사를 건넨 뒤 지난 대화에서 들은 일이 어떻게 됐는지 물어보세요."),
        ("reflection", "structure"): (
            "생일 인사를 쓰기 전, 친구가 요즘 뭘 하는지 지난 대화에서 찾아요.",
            "생일이 지나도 이어 가고 싶은 얘기가 있다면 다음에 연락할 날을 적어 두세요."),
        ("structure", "adaptation"): (
            "이번 주에 만나기 어렵다면 다음 주 같은 요일을 제안해요.",
            "그날도 어렵다면 약속을 잡기 편한 다른 요일을 물어보세요."),
        ("adaptation", "structure"): (
            "늘 만나던 요일에 일이 생기면 그 주에 비는 다른 날을 골라요.",
            "다음 약속은 원래 요일에 잡아도 좋을지 물어보세요."),
        ("connection", "reflection"): (
            "나중에 보자는 말에 언제가 좋을지 그 자리에서 바로 물어요.",
            "대화에서 날짜 얘기가 나왔다면 서로 같은 날을 말하는지 짚어 보세요."),
        ("reflection", "connection"): (
            "나중에 보자는 말을 들으면 앞서 날짜 얘기가 나왔는지 대화를 다시 읽어요.",
            "지난 대화만으로 날짜를 알기 어렵다면 언제가 좋을지 물어보세요."),
        ("connection", "adaptation"): (
            "통화할 때마다 시간이 어긋나면 언제 전화하는 게 좋은지 맞춰 봐요.",
            "서로 편한 시간에 맞춰 다음에 연락할 때를 정해 보세요."),
        ("adaptation", "connection"): (
            "통화할 때마다 시간이 어긋나면 다음엔 문자를 남겨 둬요.",
            "문자로 연락할 때 통화가 더 편한지도 한번 물어보세요."),
        ("reflection", "adaptation"): (
            "만날 곳을 옮겨야 한다면 처음에 왜 그곳을 골랐는지부터 떠올려요.",
            "처음 정한 조건에 맞는 다른 약속 장소를 하나 찾아보세요."),
        ("adaptation", "reflection"): (
            "만날 곳을 옮겨야 한다면 지금 있는 곳에서 가까운 곳부터 찾아요.",
            "지난 대화에서 정한 조건이 새 장소에도 맞는지 살펴보세요."),
    },
    "work": {
        ("initiative", "structure"): (
            "새 과제를 받으면 지난번 순서를 다시 보기 전에 떠오른 방법부터 시험해요.",
            "시험한 풀이를 지난번 순서와 나란히 두고 덜 거쳐도 됐던 단계에 표시해 보세요."),
        ("structure", "initiative"): (
            "새 과제도 지난번에 쓴 순서를 펼쳐 놓고 시작해요.",
            "지난번 순서에서 이번 과제에도 그대로 쓸 첫 단계를 골라 두세요."),
        ("initiative", "connection"): (
            "여럿이 발표를 준비할 때 첫 장을 미리 만들어 가요.",
            "첫 장을 보여 주고 동료가 맡고 싶은 부분을 물어보세요."),
        ("connection", "initiative"): (
            "여럿이 발표를 준비할 때 각자 어떤 얘기를 하고 싶은지부터 모아요.",
            "팀에서 나온 얘기 하나로 발표 첫 장을 만들어 보세요."),
        ("initiative", "reflection"): (
            "문제를 읽고 떠오른 답을 여백에 먼저 써 둬요.",
            "첫 답 옆에 아직 근거를 찾지 못한 대목을 표시해 보세요."),
        ("reflection", "initiative"): (
            "문제를 읽고도 바로 답을 쓰지 않고 비슷한 문제의 풀이부터 찾아요.",
            "풀이를 덮고 내 힘으로 첫 줄을 써 보세요."),
        ("initiative", "adaptation"): (
            "발표 시간이 줄었다면 핵심만 담은 새 구성을 먼저 짜요.",
            "새 구성과 처음 계획에 모두 들어 있는 내용을 짚어 보세요."),
        ("adaptation", "initiative"): (
            "발표 시간이 줄었다면 준비한 내용에서 덜어 낼 부분부터 골라요.",
            "줄인 발표를 처음부터 말해 보고 걸린 시간을 재 보세요."),
        ("structure", "connection"): (
            "함께 하는 일도 정해 둔 순서에 맞춰 각자 맡을 부분을 나눠요.",
            "순서를 바꾸고 싶은 대목이 있는지 동료에게 물어보세요."),
        ("connection", "structure"): (
            "함께 하는 일이면 동료가 맡고 싶은 부분을 들은 뒤 순서를 짜요.",
            "각자 맡은 일을 어디에서 이어 붙일지 정해 두세요."),
        ("structure", "reflection"): (
            "틀린 문제도 배운 순서대로 첫 줄부터 다시 풀어요.",
            "지난 풀이와 처음 달라진 줄을 찾아 이유를 짚어 보세요."),
        ("reflection", "structure"): (
            "틀린 문제를 다시 풀기 전에 지난 풀이에서 어디가 어긋났는지 짚어요.",
            "틀린 줄을 고친 뒤 처음부터 같은 순서로 풀어 보세요."),
        ("structure", "adaptation"): (
            "마감이 앞당겨져도 하던 일을 마친 뒤 다음 일로 넘어가요.",
            "남은 일 중 순서를 바꿔도 되는 것에 표시해 보세요."),
        ("adaptation", "structure"): (
            "마감이 앞당겨지면 가장 오래 걸리는 일을 앞으로 옮겨요.",
            "순서를 바꿔도 끝에 꼭 남길 검토 시간을 정해 두세요."),
        ("connection", "reflection"): (
            "답이 서로 다르면 동료에게 어떻게 풀었는지부터 물어봐요.",
            "들은 풀이에서 혼자 다시 풀어 보고 싶은 줄을 짚어 보세요."),
        ("reflection", "connection"): (
            "답이 서로 다르면 두 풀이를 나란히 놓고 갈린 줄부터 비교해요.",
            "그 줄에서 왜 다른 길을 택했는지 동료에게 설명해 보세요."),
        ("connection", "adaptation"): (
            "일정이 달라지면 동료들이 어디까지 마쳤는지부터 확인해요.",
            "각자 남은 일에 맞춰 마감까지 맡을 분량을 다시 적어 보세요."),
        ("adaptation", "connection"): (
            "일정이 달라지면 작업 순서를 고쳐서 동료들에게 보여 줘요.",
            "바꾼 순서대로 끝낼 수 있는지 동료들과 일정을 맞춰 보세요."),
        ("reflection", "adaptation"): (
            "새 자료가 나오면 초안을 고치기 전에 원래 자료와 대조해요.",
            "근거가 달라진 문장만 골라 고쳐 보세요."),
        ("adaptation", "reflection"): (
            "새 자료가 나오면 초안에서 달라진 숫자부터 바꿔 봐요.",
            "바꾼 숫자의 단위와 기준일이 본문과 맞는지 살펴보세요."),
    },
    "resources": {
        ("initiative", "structure"): (
            "듣고 싶은 수업이 생기면 한 달 예산에서 수업료부터 따로 빼 둬요.",
            "다음 달에도 같은 수업을 듣는다면 생활비가 얼마나 남을지 적어 보세요."),
        ("structure", "initiative"): (
            "새 수업을 듣고 싶어도 매달 나갈 돈부터 따로 떼어 둬요.",
            "남은 돈과 시간으로 한 번 해 볼 수 있는 일을 찾아보세요."),
        ("initiative", "connection"): (
            "친구와 처음 가는 곳이면 입장료부터 직접 찾아봐요.",
            "함께 갈 사람에게 입장료를 알리고 얼마까지 쓸지 의논해 보세요."),
        ("connection", "initiative"): (
            "친구와 나들이를 계획할 때 각자 얼마까지 쓸지 먼저 상의해요.",
            "함께 정한 금액 안에서 처음 가 볼 곳을 하나씩 골라 보세요."),
        ("initiative", "reflection"): (
            "새 이용권이 나오면 써 보고 싶은 날부터 먼저 골라요.",
            "그날 한 번만 이용할 때 드는 비용도 따로 적어 보세요."),
        ("reflection", "initiative"): (
            "새 이용권을 사기 전에 지난 이용권을 몇 번이나 썼는지 세어요.",
            "한 번이라도 썼다면 낸 돈을 이용 횟수로 나눠 보세요."),
        ("initiative", "adaptation"): (
            "예정보다 일찍 끝난 날엔 근처에서 새로 해 볼 일을 찾아봐요.",
            "일찍 끝나 새로 들를 곳을 골랐다면 돌아오는 데 걸릴 시간부터 빼고 둘러볼 시간을 정해 보세요."),
        ("adaptation", "initiative"): (
            "시간이 남으면 이미 가려던 곳에 조금 더 머물러 봐요.",
            "늘어난 시간에 그곳에서 처음 해 볼 일을 한 가지 골라 보세요."),
        ("structure", "connection"): (
            "여럿이 여행을 잡아도 생활비로 빼 두는 돈은 매달 같아요.",
            "생활비를 빼고 여행에 얼마까지 쓸 수 있는지 일행에게 알려 주세요."),
        ("connection", "structure"): (
            "여행 계획을 짤 때는 일행과 숙박비를 어떻게 나눌지부터 정해요.",
            "내 몫을 빼고도 매달 쓸 돈이 얼마나 남는지 살펴보세요."),
        ("structure", "reflection"): (
            "달이 바뀌면 지난달과 같은 금액을 식비로 떼어 둬요.",
            "지난달에 식비가 가장 많이 든 날은 평소와 무엇이 달랐는지 짚어 보세요."),
        ("reflection", "structure"): (
            "다음 달 식비를 정할 때 지난달에 장을 몇 번 봤는지 세어 봐요.",
            "장을 볼 때마다 빠지지 않은 품목에는 표시를 해 두세요."),
        ("structure", "adaptation"): (
            "더 살 물건이 생겨도 정해 둔 금액을 넘기면 다음 달 목록에 적어 둬요.",
            "구매를 미룬 물건이 다음 달에도 필요한지 다시 살펴보세요."),
        ("adaptation", "structure"): (
            "지금 필요한 물건이 생기면 다른 데 쓸 돈을 옮겨 와요.",
            "이번 달에 다른 데로 옮기지 않을 돈은 따로 표시해 두세요."),
        ("connection", "reflection"): (
            "여럿이 밥을 먹고 나면 계산을 어떻게 나눌지 먼저 의논해요.",
            "각자 내기로 한 돈을 더해 영수증의 합계와 맞춰 보세요."),
        ("reflection", "connection"): (
            "여럿이 밥을 먹고 나면 영수증에서 함께 시킨 음식부터 짚어 봐요.",
            "영수증을 펴 놓고 함께 먹은 음식값을 어떻게 나눌지 물어보세요."),
        ("connection", "adaptation"): (
            "모임 비용이 늘면 다 같이 줄일 수 있는 항목을 의논해요.",
            "바꾸기로 한 금액을 모두가 보는 곳에 적어 두세요."),
        ("adaptation", "connection"): (
            "모임 비용이 늘면 내가 다른 데 쓸 돈부터 줄여요.",
            "모임에서 함께 줄일 만한 비용도 있는지 물어보세요."),
        ("reflection", "adaptation"): (
            "교통비가 모자라면 어느 날에 예상보다 더 썼는지 내역부터 확인해요.",
            "교통비가 많이 든 날의 이동 기록을 펴고 다음 주에도 반복될 구간의 비용을 따로 더해 보세요."),
        ("adaptation", "reflection"): (
            "교통비가 모자라면 남은 일정에 맞춰 이동 방법을 바꿔요.",
            "지난 이동 기록에서 예상과 실제 비용이 얼마나 달랐는지 짚어 보세요."),
    },
}


# Keep the full evidence and values in the disclosure. The visible line names
# each position once, including only stars/planets that actually yielded claims.
_SHORT_METHODS = {"western": "서양", "vedic": "베딕", "qimen": "기문"}
_SHORT_ANCHORS = {
    "일간 오행": "일간", "일지 오행": "일지", "월지 오행": "월지",
    "팔자 오행 개수의 최다 항목": "최다 오행",
    "명궁에 배치된 별": "명궁", "명궁 공궁 · 천이궁 차성": "명궁(천이궁 차성)",
    "화권의 별": "화권", "화과의 별": "화과", "화록의 별": "화록",
    "출생국 일간 낙궁의 팔문": "일간 팔문", "출생국 일간 낙궁의 팔신": "일간 팔신",
    "출생국 직부성": "직부성", "출생국 직사문": "직사문",
}


def _anchor_sentence(theme, facts, labels):
    positions = {}
    for fact in facts:
        name = fact["label"]
        short = _SHORT_ANCHORS.get(name, name.removesuffix("의 별자리"))
        positions.setdefault(fact["method"], {})[short] = None
    parts = [f"{_SHORT_METHODS.get(m, method_label(m, labels))} {'·'.join(positions[m])}"
             for m in SYSTEM_IDS if m in positions]
    if not parts:
        return ""
    return f"{CHAPTERS[theme]['title']} 장은 {'·'.join(parts)}{_particle(parts[-1], '을', '를')} 기준으로 봤어요. "


def _vote_basis(systems, ranked, leaders, split_systems, labels):
    """Name each system once, with its count or all of its uncounted directions."""
    def group(pole, *, topic=False):
        names = "·".join(method_label(m, labels) for m in systems[pole])
        suffix = _topic_particle(names) if topic else ""
        return f"{names}({len(systems[pole])}개){suffix}"

    sentences = []
    if len(leaders) > 1:
        parts = ", ".join(f"{group(p)}의 ‘{POLE_LABELS[p]}’" for p in leaders)
        sentences.append(f"{parts}{_subject_particle(parts)} 동률이에요.")
    elif leaders:
        top, = leaders
        label = POLE_LABELS[top]
        sentences.append(f"{group(top)}에서 ‘{label}’{_particle(label, '을', '를')} 1순위로 꼽았어요.")

    others = ranked[len(leaders):]
    if others:
        parts = ", ".join(f"{group(p, topic=True)} ‘{POLE_LABELS[p]}’" for p in others)
        prefix = "그 밖에 " if leaders else ""
        sentences.append(f"{prefix}{parts}{_particle(parts, '을', '를')} 짚었어요.")
    if split_systems:
        parts = ", ".join(
            f"{_with_topic_particle(method_label(m, labels))} {_list_poles(poles)} {count_word(len(poles))} 방향"
            for m, poles in split_systems
        )
        sentences.append(f"{parts}에 걸쳐 어느 쪽에도 표를 더하지 않았어요.")
    return " ".join(sentences)


def _summary_text(summary) -> str:
    basis_line = f"근거: {summary['basis_line']}" if summary["basis_line"] else ""
    return " ".join(filter(None, (summary["contrast_note"], summary["reading"], basis_line)))


def _tie_copy(theme_id, leaders):
    """Use only the tied leaders, in the same canonical order as the vote breakdown."""
    if len(leaders) == 2:
        sides = _join_with_and([f"{POLE_BEHAVIOR[theme_id][p]} ‘{POLE_LABELS[p]}’" for p in leaders])
        reading = f"{sides} 사이를 상황에 따라 오가는 편이에요."
        return reading, TIE_PRACTICE[theme_id][tuple(leaders)]

    # For three or more tied directions the evidence names each one.
    reading = CHAPTERS[theme_id]["multiway_reading"]
    template, parts = TIE_PLANS[theme_id]
    items = _list_names(parts[p] for p in leaders)
    return reading, template.format(items=items + _particle(items, "을", "를"))


def _chapter_summary(theme_id, poles_of, labels, facts):
    # Repeated claims in the same direction still give a system only one vote.
    # Split systems appear in the denominator and the evidence, but cast no vote.
    systems = {p: [] for p in POLE_LABELS}
    split_systems = []
    for method, poles in poles_of.items():
        if len(poles) == 1:
            systems[poles[0]].append(method)
        else:
            split_systems.append((method, [p for p in POLE_LABELS if p in poles]))
    counts = {p: len(group) for p, group in systems.items() if group}
    ranked = sorted(counts, key=counts.get, reverse=True)
    total = sum(counts.values())
    peak = max(counts.values(), default=0)
    leaders = [p for p in ranked if counts[p] == peak]
    top = leaders[0] if len(leaders) == 1 else None
    low = None
    options = []
    basis_line = ""
    solo_min = 3 if total >= 4 else 2 if total == 3 else 1
    if top and not _has_majority(peak, len(poles_of)):
        # Retain every vote in the detail without ranking the readings or choosing an action.
        top, leaders, ranked = None, [], list(counts)
        mode, label = "divided", "여러 방향"
        headline = label
        directions = [p for p in POLE_LABELS if any(p in poles for poles in poles_of.values())]
        basis_line = f"{_with_topic_particle(CHAPTER_HEADING_LABEL[theme_id])} {DIVIDED_READING}"
        reading, practice = CHAPTERS[theme_id]["multiway_reading"], REFLECTIONS[theme_id]
    elif not top:
        mode, label = ("tie", "동률 비교") if leaders else ("split", "여러 방향")
        for index, p in enumerate(leaders):
            # In a multi-way tie each card checks one concrete comparison.
            other = leaders[(index + 1) % len(leaders)]
            check, action = DIRECTIONAL_COPY[theme_id][p, other]
            options.append(dict(pole=p, label=POLE_LABELS[p], systems=[SYSTEM_IDS[m] for m in systems[p]],
                                reading=check, practice=action))
        if mode == "split":
            directions = [p for p in POLE_LABELS if any(p in poles for _, poles in split_systems)]
            sides = [f"{POLE_BEHAVIOR[theme_id][p]} 쪽({POLE_LABELS[p]})" for p in directions]
            practice = CHAPTERS[theme_id]["tie"].format(poles=_list_poles(directions))
            headline = "여러 방향"
            joined = _join_with_and(sides) if len(sides) <= 2 else " · ".join(sides)
            reading = (f"{joined} 방향이 한 체계 안에서 함께 나왔어요." if len(poles_of) == 1
                       else f"{joined} 방향이 나왔고, 모든 체계가 여러 방향을 함께 짚었어요.")
        else:
            headline = "갈림"
            others = ranked[len(leaders):]
            tied = "·".join(POLE_LABELS[p] for p in leaders)
            if others:
                rest = ", ".join(f"{POLE_LABELS[p]} {counts[p]}표" for p in others)
                basis_line = f"{len(poles_of)}개 체계 중 {tied} 각 {peak}표, {rest}"
            else:
                basis_line = f"{len(poles_of)}개 체계에서 {count_word(len(leaders))} 방향에 {peak}표씩"
            if theme_id == "relationships" or len(leaders) >= 3:
                if others:  # The 2:2:1 count already names all three directions.
                    basis_line += "로 해석이 갈려요"
                else:
                    basis_line += f" · {tied}{_instrument_particle(tied)} 해석이 갈려요"
            reading, practice = _tie_copy(theme_id, leaders)
    else:
        pole_label = POLE_LABELS[top]
        n_systems = len(poles_of)
        headline = pole_label
        if n_systems == 1:
            only = next(iter(poles_of))
            basis_line = f"{method_label(only, labels)} 1개 체계가 {pole_label}"
        else:
            basis_line = f"{n_systems}개 체계 중 {peak}개가 {pole_label}"
        tied_runners = len(ranked) > 2 and counts[ranked[1]] == counts[ranked[2]]
        if tied_runners:
            # Neither the comparison nor the action should depend on pole order.
            mode, label = "solo", "큰 줄기"
            reading, practice = LEADER_COPY[theme_id][top]
        elif peak >= solo_min and (len(ranked) == 1 or counts[ranked[1]] <= 1):
            mode, label = "solo", "큰 줄기"
            low = min((b for a, b in SOLO_COPY[theme_id] if a == top), key=lambda p: len(systems[p]))
            reading, practice = SOLO_COPY[theme_id][top, low]
        else:
            mode, label = "pair", "두 방향 비교"
            reading, practice = DIRECTIONAL_COPY[theme_id][top, ranked[1]]

    split_notes = [f"{_with_topic_particle(method_label(m, labels))} {count_word(len(poles))} 방향(집계 제외)"
                   for m, poles in split_systems]
    basis_line = " · ".join(filter(None, (basis_line, *split_notes)))
    basis_detail = _anchor_sentence(theme_id, facts, labels) + _vote_basis(systems, ranked, leaders, split_systems, labels)
    if low and not systems[low] and not split_systems:
        contrast = POLE_LABELS[low]
        basis_detail += f" ‘{contrast}’{_particle(contrast, '을', '를')} 1순위로 꼽은 체계는 없었어요."
    summary = dict(system_block("", poles_of), system=CROSS, role="summary", mode=mode, label=label,
                   headline=headline, top_pole=top, low_pole=low, basis_line=basis_line, basis_detail=basis_detail,
                   contrast_note="", reading=reading, practice=practice, tie_options=options,
                   top_count=peak if top else 0, system_count=len(poles_of))
    summary["text"] = _summary_text(summary)
    if mode in ("split", "divided"):
        summary["split_poles"] = directions
    # Keep the cards in canonical system order within each evidence group.
    leading = {m for p in leaders for m in systems[p]}
    split = [m for m, _ in split_systems]
    other_role = "evidence" if mode == "divided" else "minority"
    return summary, {
        "majority": [m for m in poles_of if m in leading],
        other_role: [m for m in poles_of if m not in leading and m not in split],
        "split": split,
    }


def _theme_blocks(theme, claims, labels, *, facts=(), caveat_shown=False) -> list:
    """Same paragraphs as _theme_paragraphs, each tagged with the systems that wrote it.

    A chapter never shows two single-system paragraphs for the same system: when a
    system read several poles (tied element counts, several stars in the 명궁, 화권
    and 화과 on different stars), those poles share one paragraph that says why.
    Systems follow the canonical order and each speaks in its own voice.
    """
    theme_id = theme.get("id", "")
    poles_of = {m: poles for m in SYSTEM_IDS if (poles := _method_poles(claims, m))}
    if not poles_of:
        empty = system_block("이 장은 계산된 근거가 없어 풀이에서 제외했어요.")
        return [dict(empty, role="summary", mode=None, label="큰 줄기", headline="계산 근거 없음",
                     basis_line=empty["text"], basis_detail=empty["text"], contrast_note="",
                     reading="", practice="", tie_options=[])]
    summary, groups = _chapter_summary(theme_id, poles_of, labels, facts)
    primary = summary["top_pole"]
    paragraphs = [summary]
    state = _new_landing_state()
    # Generate connective words in the same order in which the cards will be read.
    cards = [(role, m) for role, methods in groups.items() for m in methods]
    for role, method in sorted(cards, key=lambda card: card[1] in SUPPORTING_METHODS):
        poles = poles_of[method]
        if method == "ziwei" and _borrowed_ming_poles(theme_id, claims):
            text = _borrowed_ming_card(theme_id, claims, poles, labels, state)
        elif primary and role == "majority" and len(groups[role]) == 1:
            text = _leading_card(theme_id, method, primary, labels, state)
        else:
            text = _system_card(theme_id, method, poles, labels,
                                also=primary if primary in poles else None, state=state)
        if primary and role == "minority" and not caveat_shown:
            text += f" {CAVEAT}"
            caveat_shown = True
        block = dict(system_block(text, [method]), role=role)
        if method in SUPPORTING_METHODS:
            block["section_title"] = SUPPORTING_TITLE
        paragraphs.append(block)
    return paragraphs


def build_theme_chapters(themes, evidence, labels, scopes=None) -> list:
    """One readable chapter per theme, in the order the reader meets them."""
    scopes = scopes or SCOPE
    evidence_by_id = {fact["id"]: fact for fact in evidence}
    chapters = []
    wins = {}
    caveat_shown = False  # CAVEAT is said once for the whole report
    number = 2  # chapter 1 is the introduction
    for theme in themes:
        copy = CHAPTERS.get(theme["id"], {})
        claims = theme.get("claims", [])
        if not claims or not any(_method_poles(claims, m) for m in SYSTEM_IDS):
            continue
        facts = _evidence_for(theme, evidence_by_id)
        basis = _basis_sentence(facts, labels, scopes)
        blocks = _theme_blocks(theme, claims, labels, facts=facts, caveat_shown=caveat_shown)
        summary = blocks[0]
        if winner := _chapter_winner(summary):
            wins.setdefault(winner, []).append(theme["id"])
        caveat_shown = caveat_shown or any(CAVEAT in block["text"] for block in blocks)
        practice = summary.get("practice", "")
        split_systems = {block["system"] for block in blocks if block["role"] == "split"}
        split_methods = {m for m, system in SYSTEM_IDS.items() if system in split_systems}
        why, split_count = _why(theme, facts, labels, scopes, split_methods)
        chapters.append({
            "id": theme["id"], "group": "themes", "number": number,
            "title": copy.get("title", theme["title"]),
            "question": f"{CHAPTER_HEADING_LABEL[theme['id']]}: {summary['headline']}",
            "basis": basis,
            "basis_block": system_block(basis, [fact["method"] for fact in facts]),
            "paragraphs": [block["text"] for block in blocks],
            "paragraph_blocks": blocks,
            "scene": _scene(theme["id"], summary),
            "practice": practice,
            "closing": copy.get("closing", "") if claims else "",
            "claim_ids": [claim["id"] for claim in claims],
            "why": why, "why_split_count": split_count,
        })
        number += 1
    outlier = None
    contrast_note = ""
    if len(wins) == 2:
        (base_pole, base_themes), (_, other_themes) = _ordered_wins(wins)
        if len(base_themes) == 3 and len(other_themes) == 1:
            outlier = other_themes[0]
            contrast_note = f"다른 장면에선 {CONTRAST_CALLOUT_BASE[base_pole]}, 여기서만 달라져요."
    for chapter in chapters:
        summary = chapter["paragraph_blocks"][0]
        if chapter["id"] == outlier:
            summary["contrast_note"] = contrast_note
            summary["text"] = _summary_text(summary)
            chapter["paragraphs"][0] = summary["text"]
    return chapters


def _list_names(names) -> str:
    """사주와 자미두수 for two; 사주, 자미두수와 서양 점성술 for more (no 와/과 chain)."""
    items = [name for name in names if name]
    if len(items) <= 2:
        return _join_with_and(items)
    return _join_with_and([", ".join(items[:-1]), items[-1]])


def _instrument_particle(word: str) -> str:
    """으로/로: 로 after a vowel or ㄹ batchim (사주로, 점성술로), 으로 otherwise."""
    final = _particle_final(word)
    if "가" <= final <= "힣":
        batchim = (ord(final) - 0xAC00) % 28
        return "로" if batchim in (0, 8) else "으로"
    return "로"


def build_intro_chapter(used_methods, excluded_methods, reader_name=None, *, theme_count=len(CHAPTERS)) -> dict:
    if used_methods:
        if theme_count > 0:
            who = f"{reader_name}님이 " if reader_name else ""
            paragraph_text = f"{count_word(theme_count)} 장면에서 {who}어떻게 움직이는지 {count_word(len(used_methods))} 체계로 봤어요."
        else:
            paragraph_text = "성향을 비교할 수 있는 장면의 계산 근거가 없어요."
        if excluded_methods:
            names = _list_names(excluded_methods)
            paragraph_text += f" {names}{_topic_particle(names)} 계산에서 빠져서 결론에 넣지 않았어요."
    else:
        paragraph_text = "이 리포트는 계산된 체계가 없어서 성향을 단정하지 않아요."
    intro = {
        "id": "intro", "group": "start", "number": 1, "title": "이 리포트 읽는 법",
        "question": "이 리포트 읽는 법",
        "basis": "", "paragraphs": [paragraph_text],
        "scene": "", "practice": "", "closing": "전통 해석은 참고용이에요. 맞는 장만 가져가도 돼요.",
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "이 장은 요약이고, 계산 범위는 각 장의 근거에 적어 두었어요."},
    }
    return intro


def build_basis_chapter(methods, number) -> dict:
    paragraphs = []
    for method in methods:
        if method["used_in_reading"]:
            takeaway = method.get("takeaway", "")
            paragraphs.append(f"{method['label']}: " + (f"{takeaway} " if takeaway else "")
                              + method["calculation_basis"])
        else:
            paragraphs.append(f"{method['label']}: {reason_haeyo(method['reason'])}")
    return {
        "id": "basis", "group": "close", "number": number, "title": "계산 근거", "question": "이 결론은 무엇을 보고 내렸나요",
        "basis": "", "paragraphs": paragraphs, "scene": "", "practice": "",
        "closing": "숫자와 글자는 계산값이고, 그 위에 붙은 문장은 해석 규칙이에요.",
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "체계마다 역법과 황도 기준이 달라서 같은 장면도 다르게 볼 수 있어요."},
    }


def build_limit_chapter(limitations, number, reader_name=None) -> dict:
    whose = f"{reader_name}님의 " if reader_name else ""
    return {
        "id": "limits", "group": "close", "number": number, "title": "성향 분석의 한계",
        "question": "어디까지 참고하고, 어디부터 내 판단일까요",
        "basis": "", "paragraphs": list(limitations), "scene": "", "practice": "",
        "closing": LIMIT_CLOSING.format(whose=whose),
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "이 리포트는 오늘의 운세나 사건 시기를 계산하지 않아요."},
    }


def build_chapters(themes, methods, evidence, limitations, labels, scopes=None, limitation_methods=None,
                   reader_name=None) -> list:
    used = [method["label"] for method in methods if method["used_in_reading"]]
    excluded = [method["label"] for method in methods if not method["used_in_reading"]]
    theme_chapters = build_theme_chapters(themes, evidence, labels, scopes)
    intro = build_intro_chapter(used, excluded, reader_name, theme_count=len(theme_chapters))
    used_ids = [method["method"] for method in methods if method["used_in_reading"]]
    intro["paragraph_blocks"] = [system_block(text, used_ids) for text in intro["paragraphs"]]
    chapters = [intro, *theme_chapters]
    basis = build_basis_chapter(methods, len(chapters) + 1)
    # One paragraph per method, in the same order build_basis_chapter writes them.
    basis["paragraph_blocks"] = [system_block(text, [method["method"]])
                                 for text, method in zip(basis["paragraphs"], methods)]
    for block, method in zip(basis["paragraph_blocks"], methods):
        if method["used_in_reading"] and method["method"] in SUPPORTING_METHODS:
            block["section_title"] = SUPPORTING_TITLE
    chapters.append(basis)
    limits = build_limit_chapter(limitations, len(chapters) + 1, reader_name)
    owners = list(limitation_methods or [])
    owners += [()] * (len(limitations) - len(owners))
    limits["paragraph_blocks"] = [system_block(text, owner) for text, owner in zip(limits["paragraphs"], owners)]
    chapters.append(limits)
    for chapter in chapters:
        chapter.setdefault("basis_block", system_block(chapter["basis"]))
    return chapters


def build_cross_summary_parts(themes, methods, evidence) -> tuple[str, list[dict]]:
    """Compare temperament and mark each pole by its system and character offsets."""
    used = {row["method"] for row in methods if row["used_in_reading"]}
    theme = next(t for t in themes if t["id"] == "temperament")
    readings = []
    other_topics = []
    exclusions = {}
    for row in methods:
        method, label = row["method"], row["label"]
        if method not in used:
            exclusions.setdefault(row["reason"], []).append(label)
            continue
        claims = [c for c in theme["claims"] if c["method"] == method]
        if claims:
            poles = list(dict.fromkeys(c["pole"] for c in claims))
            anchors = "·".join(dict.fromkeys(evidence[key]["label"] for c in claims for key in c["evidence_ids"]))
            readings.append((f"{_with_topic_particle(label)} {anchors}에서 ", _list_poles(poles), SYSTEM_IDS[method]))
        else:
            other_topics.append(label)
    sentences = []
    highlights = []
    if readings:
        scope = f"기질 장에서 {count_word(len(readings))} 체계가 본 결과예요."
        offset = len(scope) + 1
        clauses = []
        for prefix, pole_text, system in readings:
            pole_start = offset + len(prefix)
            for match in re.finditer(r"‘[^’]+’", pole_text):
                highlights.append({"system": system, "start": pole_start + match.start(),
                                   "end": pole_start + match.end()})
            clauses.append(prefix + pole_text)
            offset = pole_start + len(pole_text) + len(", ")
        sentences.append(f"{scope} {', '.join(clauses)}{_particle(clauses[-1], '을', '를')} 짚었어요.")
    if other_topics:
        sentences.append(f"{_with_topic_particle('·'.join(other_topics))} 기질 외 다른 장의 근거로 써요.")
    for reason, labels in exclusions.items():
        # The named systems replace the generic topic in the standalone reason.
        detail = reason_haeyo(reason).removeprefix("이 체계는 ")
        sentences.append(f"{_with_topic_particle('·'.join(labels))} {detail}")
    return " ".join(sentences), highlights


def build_cross_summary(themes, methods, evidence) -> str:
    return build_cross_summary_parts(themes, methods, evidence)[0]


def cross_summary_block(text, methods, highlights=None) -> dict:
    """The cross summary compares systems, so it is always ``cross``: neutral colour,
    one badge per system the summary actually read (excluded systems get no badge)."""
    block = system_block(text, [row["method"] for row in methods if row["used_in_reading"]])
    block["system"] = CROSS
    if highlights is not None:
        block["highlights"] = list(highlights)
    return block


def render_story(report) -> str:
    """Plain-text version of the story, in the order a person reads it."""
    lead = report.get("lead") or {}
    lines = [report["title"], "출생 성향 · 계산 근거가 연결된 성찰용 해석", ""]
    if lead.get("conclusion"):
        lines.append(f"한 줄 요약: {lead['conclusion']}")
    if lead.get("analogy"):
        lines.append(lead["analogy"])
    for item in lead.get("boundary", []):
        lines.append(f"{item['label']}: {item['text']}")
    if report.get("cross_summary"):
        lines.extend(["", report["cross_summary"]])
    if supporting := report.get("supporting_summary_block"):
        lines.extend(["", supporting["section_title"], supporting["text"]])
    for chapter in report.get("chapters", []):
        lines.extend(["", f"{chapter['number']}. {chapter['question']}"])
        # Same order as the screen: the reading first, the natal basis last.
        blocks = chapter.get("paragraph_blocks", [])
        supporting = [b["text"] for b in blocks if b.get("section_title")]
        if supporting:
            lines.extend(b["text"] for b in blocks if not b.get("section_title"))
        else:
            lines.extend(chapter.get("paragraphs", []))
        if chapter.get("scene"):
            lines.append(f"생활 장면 예시 — {chapter['scene']}")
        if chapter.get("practice"):
            label = "해 볼 것" if blocks and blocks[0].get("role") == "summary" else "실천 제안"
            lines.append(f"{label} — {chapter['practice']}")
        if chapter.get("closing"):
            lines.append(chapter["closing"])
        if supporting:
            lines.extend([SUPPORTING_TITLE, *supporting])
        if chapter.get("basis"):
            lines.append(f"원국 근거 — {chapter['basis']}")
    lines.extend(["", "해석의 계산 근거"])
    written = set()
    for theme in report.get("themes", []):
        for claim in theme.get("claims", []):
            if claim["text"] in written:
                # Tied element counts can produce the same sentence twice; show it once.
                continue
            written.add(claim["text"])
            lines.append(claim["text"])
    for (method, label, value), ids in _display_evidence(report.get("evidence", [])).items():
        anchors = " ".join(f"[{key}]" for key in ids)
        lines.append(f"{anchors} {report_method_label(method)} · {label}: {value}")
    if not any(chapter["id"] == "limits" for chapter in report.get("chapters", [])):
        # The limits chapter already carries these sentences; never print them twice.
        lines.extend(["", "성향 분석의 한계", *report.get("limitations", [])])
    return "\n".join(lines)


def report_method_label(method: str) -> str:
    return METHOD_LABELS.get(method, method)
