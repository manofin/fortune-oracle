"""Long-form reading story built from already computed natal claims.

This module only arranges text. It never calculates a chart, never reads a
profile and never invents an event. Every sentence here is either

* a statement about what the rule engine read (with its counting scope), or
* a conditional everyday example (``혹시 요즘 …라면``) that the reader may
  recognise or discard, or
* an action/comfort suggestion attached to that chapter.

The vocabulary is a versioned interpretation policy, not a measurement. The
same honesty rules as ``integrated_report`` apply: no certainty words such as
"반드시" or "100%", no forecast of events, and the counting scope (the
characters actually computed, no hidden stems) is stated in the sentence that
uses it. A theme's most frequent reading is a count of sentences, not a
measurement of strength, so a tie is reported as a tie and each system keeps
credit for the reading it actually made.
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

# One-line conclusion and one everyday example for the dominant theme of the chart,
# written to the reader in warm 해요체.
# ``trait`` keeps the hedge "~분인 것 같아요" (an impression, not a measurement) and
# ``scene`` is an adnominal clause that ends either "~사람이 바로 OO님 같은 분이에요"
# when the reader gave a display name, or "~편에 가까워요" when they did not.
POLE_LEAD = {
    "initiative": {
        "keywords": "‘새 시도’와 ‘추진력’",
        "trait": "계획을 오래 다듬기보다 먼저 해 보면서 방향을 잡아 가는 분인 것 같아요.",
        "scene": "새 운동을 고를 때 후기를 끝까지 읽기보다 체험 수업부터 가 보는",
    },
    "structure": {
        "keywords": "‘꾸준함’과 ‘안정감’",
        "trait": "한 번 정한 순서와 기준을 지키며 같은 일을 차곡차곡 쌓아 가는 분인 것 같아요.",
        "scene": "매일 비슷한 시간에 일어나 같은 순서로 하루를 시작해야 마음이 놓이는",
    },
    "connection": {
        "keywords": "‘소통’과 ‘조율’",
        "trait": "혼자 결론을 내기보다 사람과 이야기하며 맞춰 갈 때 힘이 나는 분인 것 같아요.",
        "scene": "고민이 생기면 혼자 붙잡고 있기보다 친구에게 이야기하다가 생각이 정리되는",
    },
    "reflection": {
        "keywords": "‘탐구’와 ‘성찰’",
        "trait": "바로 답하기보다 혼자 생각을 정리한 뒤에 움직이는 분인 것 같아요.",
        "scene": "단체 대화방에 바로 답하기보다 생각을 정리해 두었다가 한 번에 답하는",
    },
    "adaptation": {
        "keywords": "‘학습’과 ‘유연함’",
        "trait": "상황에 따라 새로 배우고 적용하는 데 큰 어려움이 없는 분인 것 같아요.",
        "scene": "회사에서 쓰던 업무 도구가 바뀌어도 며칠 만에 금세 익숙해지는",
    },
}

# A tie is not a winner: name every tied theme and say plainly that none was chosen.
# ``{count}`` is the number of tied directions (두/세/네/다섯), never a fixed "두".
TIE_LEAD = {
    "conclusion": "{opening}생년월일로 풀어 보니 {listed} {count} 흐름이 같은 만큼 자주 보여요. "
                  "하나만 대표로 고르지 않고 {count} 흐름을 함께 볼게요.",
    "analogy": "{count} 흐름 중 어느 쪽이 {whom} 더 맞는지는 최근 일주일의 장면 몇 개를 떠올려 보면 직접 고를 수 있어요.",
}
COUNT_ADNOMINAL = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"}

NEUTRAL_LEAD = {
    "conclusion": "{opening}생년월일로는 아직 한 줄로 정리할 만큼 계산된 근거가 모이지 않았어요. "
                  "지금은 계산된 값과 한계를 함께 보는 편이 좋아요.",
    "analogy": "아래 장마다 계산된 값과 계산하지 못한 값을 나눠서 보여 드릴게요.",
}


def lead_copy(pole, reader_name=None) -> dict:
    """Conclusion and analogy for one pole, addressed to the reader by name only if given."""
    copy = POLE_LEAD[pole]
    opening = f"{reader_name}님의 " if reader_name else ""
    keywords = copy["keywords"]
    analogy = (f"{copy['scene']} 사람이 바로 {reader_name}님 같은 분이에요." if reader_name
               else f"{copy['scene']} 편에 가까워요.")
    return {"conclusion": f"{opening}생년월일로 풀어 보니 {keywords}{_subject_particle(keywords)} 가장 먼저 보여요. "
                          f"{copy['trait']}",
            "analogy": analogy}


def neutral_copy(reader_name=None) -> dict:
    opening = f"{reader_name}님의 " if reader_name else ""
    return {"conclusion": NEUTRAL_LEAD["conclusion"].format(opening=opening), "analogy": NEUTRAL_LEAD["analogy"]}


# Chapter copy. The question form is what a reader actually asks before reading.
CHAPTERS = {
    "temperament": {
        "title": "기질",
        "question": "내 성향은 타고난 건지, 환경이 만든 건지",
        "closing": "설명보다 직접 적어 본 장면 하나가 더 정확한 단서가 돼요.",
    },
    "relationships": {
        "title": "관계",
        "question": "가까워지는 방식에도 나만의 속도가 있을까요",
        "closing": "가까움은 한 번에 정해지지 않아요. 작은 확인이 쌓이면서 만들어져요.",
    },
    "work": {
        "title": "일·학습",
        "question": "일이 잘 풀리는 사람은 뭐가 다를까요",
        "closing": "나에게 잘 맞는 방식은 재능보다 먼저, 여러 번 해 본 경험에서 보여요.",
    },
    "resources": {
        "title": "자원 관리",
        "question": "돈과 시간은 어디로 새고 있을까요",
        "closing": "아끼는 것보다 먼저, 어디에 쓰고 있는지 아는 데서 시작해요.",
    },
}

# Everyday scene and one action per theme *and* computed pole: two readers whose
# charts point at different poles must not receive the same page. Each scene opens
# with the conditional example form, then says in plain present tense how that
# reading would show up, without narrating what "this chapter" contains.
SCENES = {
    "temperament": {
        "initiative": ("혹시 요즘 처음 해 보는 일에 마음이 가거나, 같은 자리에 오래 있으면 답답한 날이 있나요? "
                       "새로 시작할 때 기운이 살아나는 편이라서일 수 있어요. "
                       "그 느낌이 최근 경험과 맞는지 한번 견줘 보세요."),
        "structure": ("혹시 요즘 정해 둔 순서가 흐트러져서 하루가 흔들린 적이 있나요? "
                      "반복되는 규칙 안에서 마음이 놓이는 편이면 그런 날이 유독 버겁게 느껴질 수 있어요."),
        "connection": ("혹시 요즘 사람을 만나고 오면 기운이 나고, 혼자 오래 있으면 처지나요? "
                       "사람과 주고받는 자리에서 편해지는 편이라서일 수 있어요."),
        "reflection": ("혹시 요즘 말을 고르느라 답이 늦어지거나, 혼자 정리할 시간이 없어 답답했나요? "
                       "혼자 생각을 정리해야 다음 걸음이 편한 편이라서일 수 있어요."),
        "adaptation": ("혹시 요즘 하던 방식이 갑자기 바뀌어 며칠 적응하느라 힘들었나요? "
                       "힘들어도 배우면서 결국 자리를 잡는 편인지, 지난번 변화를 떠올려 보세요."),
        "tie": ("혹시 요즘 어떤 자리가 편했는지 한마디로 말하기 어려운 날이 있었나요? "
                "이 주제의 계산 결과도 한쪽으로 기울지 않아요."),
    },
    "relationships": {
        "initiative": ("혹시 요즘 연락을 기다리다가 먼저 보내지 못해 아쉬운 날이 있었나요? "
                       "마음이 있을 때 먼저 말을 꺼내면 관계가 더 쉽게 풀리는 편인지 떠올려 보세요."),
        "structure": ("혹시 요즘 만날 때마다 시간이 달라져서 약속 잡기가 어려웠나요? "
                      "정해 둔 요일이나 자리처럼 반복되는 약속이 관계를 붙잡아 주는 편이면, 약속이 흔들릴 때 거리가 더 멀게 느껴질 수 있어요."),
        "connection": ("혹시 요즘 상대의 말을 듣다가 내 이야기는 미뤄 둔 날이 있었나요? "
                       "듣고 맞춰 주는 데서 만족을 얻는 편이면 내 이야기가 뒤로 밀리기 쉬워요."),
        "reflection": ("혹시 요즘 대화가 길어질수록 말수가 줄어드는 자신을 봤나요? "
                       "가까운 사이에서도 혼자 정리할 시간이 필요한 편이라서일 수 있어요."),
        "adaptation": ("혹시 요즘 친구마다 말투와 대화 방식을 바꿔 가며 맞추고 있나요? "
                       "상대에 맞춰 방식을 바꾸는 게 어렵지 않은 편이면 그게 자연스러울 수 있어요."),
        "tie": ("혹시 요즘 가까운 사람과의 거리감이 달라졌는데 이유를 하나로 말하기 어렵나요? "
                "이 주제도 {count} 관점이 함께 나와서 한쪽으로 정하지 않아요."),
    },
    "work": {
        "initiative": ("혹시 요즘 해야 할 일은 많은데 시작이 자꾸 밀리나요? "
                       "새 일을 먼저 시작해야 추진력이 붙는 편이면, 첫걸음을 작게 떼는 쪽이 도움이 될 수 있어요."),
        "structure": ("혹시 요즘 일을 벌여 놓고 마무리에서 지치나요? "
                      "정한 절차대로 끝까지 마무리할 때 성과가 남는 편이면, 벌여 둔 일이 많을수록 더 지칠 수 있어요."),
        "connection": ("혹시 요즘 혼자 결정하다 보니 확신이 서지 않았나요? "
                       "함께 일하고 의견을 주고받을 때 더 나아지는 편이라서일 수 있어요."),
        "reflection": ("혹시 요즘 회의가 많은 주에 집중이 흐트러졌나요? "
                       "혼자 몰입하는 시간이 있어야 일이 깊어지는 편이라서일 수 있어요."),
        "adaptation": ("혹시 요즘 맡은 일이 바뀌어서 다시 익히느라 시간이 걸렸나요? "
                       "일이 바뀌어도 빨리 익혀 자리를 잡는 편인지, 지난번 변화를 떠올려 보세요."),
        "tie": ("혹시 요즘 일이 풀리는 날과 막히는 날의 차이를 설명하기 어렵나요? "
                "이 주제도 {count} 관점이 함께 나와서 한쪽으로 정하지 않아요."),
    },
    "resources": {
        "initiative": ("혹시 요즘 새로운 시도에 쓴 시간은 아깝지 않았나요? "
                       "새로운 일에 시간을 쓸 때 덜 지치는 편이라서일 수 있어요."),
        "structure": ("혹시 요즘 계획 없이 쓴 돈 때문에 마음이 불편했나요? "
                      "미리 정한 계획 안에서 쓸 때 마음이 놓이는 편이라서일 수 있어요."),
        "connection": ("혹시 요즘 사람과 보낸 시간은 기억나는데 혼자 쓴 시간은 잘 기억나지 않나요? "
                       "사람과 나누는 데 쓰는 시간이 아깝지 않은 편이라서일 수 있어요."),
        "reflection": ("혹시 요즘 쉬는 날에도 해야 할 일이 머리를 떠나지 않아 지출까지 늘었나요? "
                       "혼자 회복하는 시간과 쓰는 돈이 어떻게 이어지는지 한번 돌아봐도 좋아요."),
        "adaptation": ("혹시 요즘 갑자기 생긴 지출 때문에 계획을 몇 번이나 다시 세웠나요? "
                       "상황에 따라 계획을 바꾸는 게 답답하지 않은 편이면, 그런 날도 크게 흔들리지 않았을 수 있어요."),
        "tie": ("혹시 요즘 쓴 돈과 시간이 어디로 갔는지 한 가지로 설명하기 어렵나요? "
                "이 주제의 계산 결과도 {count} 방향으로 나뉘어요."),
    },
}

# Plain reading for each theme and pole. Everyday words, no jargon first, and each
# sentence describes a habit or a scene instead of asserting the reader's character.
# Endings vary (~편이에요 is one choice among many) so consecutive cards don't chime.
POLE_READING = {
    "temperament": {
        "initiative": "새로운 자리나 처음 해 보는 일에서 기운이 살아나요.",
        "structure": "한 번 정한 규칙을 지키며 오래 해 온 일에서 안정감을 얻어요.",
        "connection": "사람과 이야기를 나누고 맞춰 가는 자리에서 마음이 편해져요.",
        "reflection": "혼자 정리하는 시간이 있어야 다음 걸음이 가벼워져요.",
        "adaptation": "상황이 바뀌어도 배우면서 자리를 잡아 가는 편이에요.",
    },
    "relationships": {
        "initiative": "마음이 있으면 먼저 말을 꺼낼 때 관계가 쉽게 풀려요.",
        "structure": "약속과 반복되는 만남이 관계를 오래 붙잡아 줘요.",
        "connection": "상대의 말을 듣고 맞춰 주는 데서 관계의 만족을 얻는 편이에요.",
        "reflection": "가까운 사이에서도 혼자 정리할 시간이 필요해요.",
        "adaptation": "상대에 맞춰 대화 방식을 바꾸는 게 어렵지 않아요.",
    },
    "work": {
        "initiative": "새로운 일을 먼저 시작할 때 추진력이 붙어요.",
        "structure": "정해진 절차를 지키며 끝까지 마무리할 때 성과가 남아요.",
        "connection": "함께 일하고 의견을 주고받을 때 결과가 더 나아지는 편이에요.",
        "reflection": "혼자 몰입하는 시간이 있어야 일이 깊어져요.",
        "adaptation": "일이 바뀌어도 빨리 익혀 자리를 잡아요.",
    },
    "resources": {
        "initiative": "새로운 시도에 시간을 쓸 때 덜 지쳐요.",
        "structure": "미리 정한 계획 안에서 쓸 때 마음이 놓이는 편이에요.",
        "connection": "사람과 나누는 데 쓰는 시간이 아깝지 않아요.",
        "reflection": "혼자 회복하는 시간과 소비가 어떤 관계인지, 최근 경험을 한번 돌아봐도 좋아요.",
        "adaptation": "상황에 따라 계획을 바꾸는 게 답답하지 않은 편이에요.",
    },
}

# Each system's own voice for the same theme and pole. ``POLE_READING`` above stays
# the shared wording for sentences where several systems agree; a paragraph written
# by one system uses its own row here, so two systems never print the same sentence
# with only the name swapped. Each row starts from the value that system computed
# (사주: 일간·일지·월지·팔자 오행, 자미두수: 명궁의 별·화권·화과·화록,
# 서양 점성술: 열대황도의 태양·금성·수성·토성, 베딕 점성술: 항성황도 라시의
# 달·금성·수성·토성, 기문둔갑: 출생국의 팔문·팔신·직부성·직사문).
# Endings: within one theme an ending (its last word, e.g. "편이에요.") belongs to
# at most two systems, and to at most two poles of one system, because any three
# systems can sit next to each other in a chapter and a multi-pole card prints a
# system's readings back to back. Never end on 봐요/보여요, the landing and head words.
METHOD_POLE_READING = {
    "bazi": {
        "temperament": {
            "initiative": "일간에 앞으로 나아가는 기운이 있어서, 하고 싶은 일이 생기면 그날 안에 손을 대 보는 편이에요.",
            "structure": "일간이 단단히 버티는 기운이라, 아침 루틴이나 식사 시간처럼 생활의 박자가 일정한 날 몸과 마음이 한결 편해요.",
            "connection": "일간의 기운이 다른 기운과 섞일 때 살아나는 쪽이라, 누군가와 함께하는 일정이 있는 날 컨디션이 좋아요.",
            "reflection": "일간의 기운이 안으로 깊어지는 쪽이라, 큰 결정을 앞두면 하룻밤 자고 나서 정하는 습관이 몸에 배어 있어요.",
            "adaptation": "일간에 뻗어 자라는 기운이 있어서, 낯선 환경에서도 처음의 어색함이 지나면 그 자리의 방식을 금세 익혀 가요.",
        },
        "relationships": {
            "initiative": "일지의 기운이 가까운 사람에게 먼저 다가가는 쪽이라, 보고 싶은 사람이 있으면 약속을 먼저 잡아야 마음이 놓여요.",
            "structure": "일지의 기운이 곁을 단단히 지키는 쪽이라, 자주 바뀌는 만남보다 오래 알고 지낸 몇 사람과의 꾸준한 연락에서 힘을 얻는 편이에요.",
            "connection": "일지의 기운이 서로 주고받는 쪽이라, 대화를 시작하면 내 이야기보다 상대의 하루가 어땠는지 먼저 묻게 돼요.",
            "reflection": "일지의 기운이 고요하게 머무는 쪽이라, 아무리 가까운 사이여도 혼자 있는 저녁이 있어야 다음 만남이 더 반가워요.",
            "adaptation": "일지의 기운이 유연하게 뻗는 쪽이라, 만나는 사람에 따라 대화 주제와 말투를 자연스럽게 바꿔 가요.",
        },
        "work": {
            "initiative": "월지의 계절 기운이 뜨겁게 움직이는 쪽이라, 일을 받으면 계획서보다 시안 하나를 먼저 만들어 보면서 속도가 붙어요.",
            "structure": "월지의 계절 기운이 단단히 다지는 쪽이라, 같은 업무를 반복하면서 나만의 순서와 체크리스트를 만들어 가요.",
            "connection": "월지의 계절 기운이 서로 통하는 쪽이라, 혼자 끙끙대기보다 옆자리 동료와 짧게 의견을 나누면 일이 풀리는 편이에요.",
            "reflection": "월지의 계절 기운이 안으로 모이는 쪽이라, 마감이 촉박해도 조용한 시간대를 골라 한 번에 몰아서 끝내요.",
            "adaptation": "월지의 계절 기운이 새로 돋아나는 쪽이라, 업무 도구나 담당이 바뀌어도 하나씩 시험해 보다 보면 금세 손에 익어요.",
        },
        "resources": {
            "initiative": "팔자 오행에 뜨겁게 움직이는 기운이 많아, 배우고 싶은 것이 생기면 수강료나 장비에 먼저 돈을 쓰는 편이에요.",
            "structure": "팔자 오행에 단단히 쌓는 기운이 많아, 월급날 저축부터 떼어 두는 식의 정해진 순서가 있을 때 마음이 놓여요.",
            "connection": "팔자 오행에 서로 어울리는 기운이 많아, 혼자 쓰는 돈보다 함께 밥을 사거나 선물을 고를 때 쓰는 돈은 덜 아까워요.",
            "reflection": "팔자 오행에 차분히 가라앉는 기운이 많아, 사고 싶은 물건도 장바구니에 담아 두고 며칠 묵힌 뒤에 골라요.",
            "adaptation": "팔자 오행에 뻗어 자라는 기운이 많아, 수입이나 일정이 바뀌면 계획을 새로 짜는 일이 크게 부담스럽지 않아요.",
        },
    },
    "ziwei": {
        "temperament": {
            "initiative": "명궁의 별이 앞에 서는 태도를 보여 줘서, 모임에서 첫마디를 꺼내는 역할을 자주 맡게 돼요.",
            "structure": "명궁의 별이 자리를 지키는 태도를 보여 줘서, 맡은 역할을 끝까지 책임지는 사람으로 기억되는 일이 많아요.",
            "connection": "명궁의 별이 사람을 모으는 태도를 보여 줘서, 처음 만난 자리에서도 분위기를 부드럽게 만드는 쪽에 서 있어요.",
            "reflection": "명궁의 별이 속을 다 드러내지 않는 태도를 보여 줘서, 겉으로는 담담해 보여도 속으로는 여러 경우를 따져 보는 편이에요.",
            "adaptation": "명궁의 별이 판을 새로 짜는 태도를 보여 줘서, 계획이 흔들려도 다른 방법을 찾아내는 쪽에 마음이 가요.",
        },
        "relationships": {
            "initiative": "명궁의 별이 관계를 앞장서 이끄는 태도라, 친구들 사이에서 여행이나 모임 계획을 먼저 꺼내는 일이 많아요.",
            "structure": "명궁의 별이 신의를 중시하는 태도라, 한 번 한 약속을 지키는 사람에게 마음이 열려요.",
            "connection": "명궁의 별이 사람 사이를 잇는 태도라, 서로 모르는 친구들을 소개해 주거나 다툼을 중재하는 일을 자주 맡아요.",
            "reflection": "명궁의 별이 말을 아끼는 태도라, 친해지기까지 시간이 걸려도 한번 마음을 열면 깊은 이야기를 나누는 사이로 남아요.",
            "adaptation": "명궁의 별이 관계의 틀을 새로 짜는 태도라, 오래된 사이에서도 만나는 방식이 바뀌면 그에 맞춰 거리를 다시 잡아요.",
        },
        "work": {
            "initiative": "화권이나 화과가 붙은 별이 앞장서는 태도라, 누가 맡을지 애매한 일을 먼저 가져가요.",
            "structure": "화권이나 화과가 붙은 별이 책임을 지키는 태도라, 화려한 기획보다 마감과 품질을 챙기는 일에서 인정받아요.",
            "connection": "화권이나 화과가 붙은 별이 사람을 돕는 태도라, 내 몫을 끝낸 뒤 동료의 일을 거들면서 팀 안에서 자리를 넓혀 가요.",
            "reflection": "화권이나 화과가 붙은 별이 깊이 따지는 태도라, 남들이 넘어간 세부를 다시 살펴 문제를 미리 찾아내는 일이 많아요.",
            "adaptation": "화권이나 화과가 붙은 별이 배우고 넓히는 태도라, 맡은 일 밖의 새 기술도 필요하면 따로 시간을 내서 익혀 둬요.",
        },
        "resources": {
            "initiative": "화록이 붙은 별이 새 일을 여는 성격이라, 처음 해 보는 경험에 쓰는 돈과 시간은 아깝다는 생각이 덜 들어요.",
            "structure": "화록이 붙은 별이 지키고 모으는 성격이라, 고정 지출과 비상금을 따로 나눠 관리하는 방식이 잘 맞아요.",
            "connection": "화록이 붙은 별이 사람과 어울리는 성격이라, 모임이나 관계에 쓴 시간이 다른 기회로 이어질 때가 많아요.",
            "reflection": "화록이 붙은 별이 안을 돌보는 성격이라, 남에게 보이는 소비보다 혼자 쉬는 공간이나 취미에 쓰는 돈을 아끼지 않아요.",
            "adaptation": "화록이 붙은 별이 흐름을 바꾸는 성격이라, 돈과 시간이 한곳에 오래 머물기보다 여러 곳을 돌며 쓰여요.",
        },
    },
    "western": {
        "temperament": {
            "initiative": "태양 별자리가 적극적인 표현에 힘을 실어 줘서, 좋아하는 것을 숨기기보다 먼저 말하고 보여 줄 때 마음이 편해요.",
            "structure": "태양 별자리가 차분하게 중심을 잡아 줘서, 말을 아끼더라도 약속한 것은 행동으로 지켜 내요.",
            "connection": "태양 별자리가 비추는 건 대화를 즐기는 모습이라, 내 생각도 누군가에게 이야기할 때 더 또렷해져요.",
            "reflection": "태양 별자리가 한 가지를 깊이 파고드는 쪽에 힘을 보태서, 관심 있는 주제가 생기면 넓게 훑기보다 하나를 오래 붙들어요.",
            "adaptation": "태양 별자리가 가리키는 호기심은 한곳에 머무르지 않아, 재미있는 소식을 들으면 주변에도 얼른 전해 주고 싶어요.",
        },
        "relationships": {
            "initiative": "금성 별자리가 솔직한 표현을 북돋아서, 마음이 가는 사람에게 좋다고 먼저 말할 때 관계가 편하게 풀려요.",
            "structure": "금성 별자리가 보여 주는 친밀감은 천천히 자라서, 처음엔 조금 거리를 두다가 믿음이 쌓일수록 애정 표현이 늘어요.",
            "connection": "금성 별자리가 관계의 균형에 무게를 둬서, 의견이 엇갈리면 한쪽만 서운하지 않게 말을 고르는 편이에요.",
            "reflection": "금성 별자리가 가리키는 애정 표현은 조심스러워서, 좋아하는 마음도 말보다 글이나 작은 행동으로 먼저 전해요.",
            "adaptation": "금성 별자리가 낯선 만남에도 마음을 열어 줘서, 여러 모임을 오가며 서로 다른 사람들과 어울릴 때 즐거움이 커요.",
        },
        "work": {
            "initiative": "수성 별자리가 생각을 곧장 말로 옮기게 해서, 아이디어가 떠오르면 메모하기 전에 동료에게 먼저 들려줘요.",
            "structure": "수성 별자리가 생각을 차근차근 정리하는 습관을 비춰서, 회의 내용을 표나 목록으로 옮겨 두면 다음 일로 마음 편히 넘어가요.",
            "connection": "수성 별자리가 대화를 거치며 생각을 다듬어 줘서, 초안을 혼자 붙들기보다 누군가에게 설명하면서 빈 곳을 찾아요.",
            "reflection": "수성 별자리가 비추는 신중함 덕에, 회의 중에 떠오른 생각도 한 번 더 정리한 뒤 글로 전할 때가 많아요.",
            "adaptation": "수성 별자리가 생각의 갈래를 여러 개 열어 둬서, 두세 가지 일을 번갈아 할 때 오히려 지루함이 덜해요.",
        },
        "resources": {
            "initiative": "토성 별자리가 가리키는 지출 기준은 예산을 미리 짤 때보다 직접 돈을 써 본 뒤에 한결 또렷해져요.",
            "structure": "토성 별자리가 기준과 한도를 분명히 세워 줘서, 이번 달 쓸 돈의 상한을 정해 두면 오히려 마음이 가벼워요.",
            "connection": "토성 별자리가 책임을 함께 나누는 쪽에 무게를 둬서, 여럿이 함께 쓰는 돈은 각자 얼마씩 낼지 미리 정하면 편해요.",
            "reflection": "토성 별자리가 스스로의 한계를 조용히 비춰 줘서, 유난히 피곤한 날 돈을 더 썼다면 다음 달 예산을 짤 때 그 점도 생각해요.",
            "adaptation": "토성 별자리가 강조하는 기준에도 고칠 여지가 있어, 지난달 가계부를 보고 이번 달 규칙을 조금씩 바꿔요.",
        },
    },
    "vedic": {
        "temperament": {
            "initiative": "달의 라시가 새로운 일을 반기는 마음을 비춰서, 하루가 지루할 때도 새 계획을 세우다 보면 기분이 살아나요.",
            "structure": "달의 라시가 가리키는 편안함은 단골 카페에 들러 늘 앉던 자리를 찾았을 때의 안도감과 닮았어요.",
            "connection": "달의 라시가 가까운 사람과 나누는 정에 무게를 둬서, 하루 끝에 짧게라도 안부를 주고받으면 마음의 짐이 한결 줄어요.",
            "reflection": "달의 라시가 비추는 감정은 오래 남아서, 서운한 일이 있으면 바로 말하기보다 혼자 마음을 정리할 시간을 찾아요.",
            "adaptation": "달의 라시가 변화에 적응하는 힘을 보여 줘서, 이사하거나 직장을 옮긴 뒤에도 며칠 지나면 마음이 제자리를 잡아요.",
        },
        "relationships": {
            "initiative": "금성의 라시가 마음을 표현하는 데 힘을 보태서, 관심 가는 사람에게는 작은 선물을 건네거나 먼저 메시지를 보내요.",
            "structure": "금성의 라시가 가리키는 애정은 매년 생일을 기억하고 기념일을 함께 챙기는 사이에 차곡차곡 쌓여요.",
            "connection": "금성의 라시가 함께 있는 시간에 무게를 실어서, 특별한 이벤트보다 같이 밥 먹고 걷는 평범한 시간에 정이 깊어져요.",
            "reflection": "금성의 라시가 비추는 정은 천천히 깊어져서, 넓은 인맥보다 속 이야기를 나눌 한두 사람이 더 소중해요.",
            "adaptation": "금성의 라시가 상대의 속도에 맞추는 여유를 보여 줘서, 친구에게서 연락이 뜸해져도 크게 서운해하지 않아요.",
        },
        "work": {
            "initiative": "수성의 라시가 손으로 먼저 익히는 습관을 비춰서, 새 도구를 받으면 설명서를 다 읽기 전에 몇 군데 직접 눌러 보며 감을 잡아요.",
            "structure": "수성의 라시가 꾸준한 반복에 힘을 실어 줘서, 한 분야를 오래 붙잡고 기본기를 다지는 데 시간을 아끼지 않아요.",
            "connection": "수성의 라시가 가리키는 배움은 서로 묻고 답할 때 깊어져서, 짝을 지어 복습하면 혼자 공부할 때보다 집중이 오래가요.",
            "reflection": "수성의 라시가 혼자 되새기는 시간에 무게를 둬서, 새로 배운 내용을 노트에 다시 적어 보며 내 것으로 만들어요.",
            "adaptation": "수성의 라시가 상황에 맞춰 배우는 습관을 비춰서, 처음 맡은 일은 앞사람이 하던 대로 따라 해 본 뒤 내 방식으로 고치는 편이에요.",
        },
        "resources": {
            "initiative": "토성의 라시가 돈 쓸 때의 망설임을 덜어 줘서, 돈을 모아 둘 때보다 필요한 곳에 제때 쓸 때 마음이 개운해요.",
            "structure": "토성의 라시가 꾸준히 아끼는 습관을 비춰서, 매일 조금씩 저축하고 그 기록을 들여다볼 때 안심이 돼요.",
            "connection": "토성의 라시가 가리키는 우선순위에는 가까운 사람이 있어서, 바쁜 주에도 가족이나 친구를 만날 시간만큼은 남겨 둬요.",
            "reflection": "토성의 라시가 비추는 건 덜어 내는 습관이라, 새 물건을 들일 때보다 안 쓰는 물건을 정리할 때 여유가 생겨요.",
            "adaptation": "토성의 라시가 가리키는 살림 방식엔 융통성이 있어, 갑자기 지출이 생겨도 다른 항목을 덜어 내며 균형을 맞춰 가요.",
        },
    },
    "qimen": {
        "temperament": {
            "initiative": "출생국 팔문이 문을 열고 나서는 쪽이라, 고민이 길어질 때 일단 밖으로 나가 움직이면서 답을 찾아요.",
            "structure": "출생국 팔문이 지키고 다지는 쪽이라, 낯선 일이 생겨도 먼저 할 일 목록부터 세우고 하나씩 처리해 나가요.",
            "connection": "출생국 팔문이 쉬어 가며 어울리는 쪽이라, 막힌 일이 있을 때 사람을 만나 숨을 돌리고 나면 대응할 방법이 떠올라요.",
            "reflection": "출생국 팔문이 닫아 두고 살피는 쪽이라, 상황이 어수선할 때는 바로 나서기보다 한발 물러서서 흐름이 가라앉기를 기다려요.",
            "adaptation": "출생국 팔문이 변화에 빠르게 반응하는 쪽이라, 예상 밖의 일이 생기면 계획을 붙들기보다 그 자리에서 대응 방법을 바꿔요.",
        },
        "relationships": {
            "initiative": "출생국 팔신이 앞에 나서 길을 트는 쪽이라, 어색한 자리에서 먼저 인사를 건네 분위기를 바꾸는 역할을 맡을 때가 있어요.",
            "structure": "출생국 팔신이 받치고 지키는 쪽이라, 관계에서 눈에 띄는 역할보다 뒤에서 필요한 것을 챙겨 주는 자리가 더 편해요.",
            "connection": "출생국 팔신이 어울려 화합하는 쪽이라, 의견이 갈릴 때 양쪽 이야기를 모아 함께 갈 수 있는 방법을 찾아요.",
            "reflection": "출생국 팔신이 감추고 살피는 쪽이라, 새로운 사람을 만나면 바로 가까워지기보다 상대가 어떤 사람인지 천천히 알아 가요.",
            "adaptation": "출생국 팔신이 변화에 따라 모양을 바꾸는 쪽이라, 상대의 반응이 달라지면 다가가는 방식도 곧바로 고쳐요.",
        },
        "work": {
            "initiative": "출생국 직부성이 앞으로 밀고 나가는 쪽이라, 일이 막혀 있을 때 새 길을 내는 첫 시도를 자주 맡아요.",
            "structure": "출생국 직부성이 기반을 받치는 쪽이라, 팀에서 흔들리는 일정을 붙잡고 기준을 세우는 역할이 손에 맞아요.",
            "connection": "출생국 직부성이 협력을 여는 쪽이라, 부서나 팀 사이에서 필요한 사람을 이어 주는 일이 자연스럽게 돌아와요.",
            "reflection": "출생국 직부성이 숨을 고르고 살피는 쪽이라, 일의 판이 커질수록 한 걸음 떨어져 전체 그림부터 그려요.",
            "adaptation": "출생국 직부성이 흐름을 바꾸는 쪽이라, 계획이 틀어지면 원래 안을 고집하기보다 다른 방법을 빠르게 찾아 나가요.",
        },
        "resources": {
            "initiative": "출생국 직사문이 문을 여는 쪽이라, 시간과 돈을 쓸 때 새로운 기회가 보이는 곳에 먼저 발을 들이는 편이에요.",
            "structure": "출생국 직사문이 지키고 거두는 쪽이라, 무언가를 시작하기 전에 들어갈 시간과 비용을 미리 계산해 둬요.",
            "connection": "출생국 직사문이 사람과 쉬어 가는 쪽이라, 바쁜 주간일수록 누군가와 쉬는 시간에 돈과 시간을 쓰면 다시 힘이 나요.",
            "reflection": "출생국 직사문이 안으로 거두어 두는 쪽이라, 돈과 시간을 쓰기 전에 꼭 필요한지 한 번 더 따지고 나서 움직여요.",
            "adaptation": "출생국 직사문이 갑작스러운 변화에 반응하는 쪽이라, 예정에 없던 일정이 생기면 쓸 시간과 돈의 순서를 그 자리에서 다시 짜요.",
        },
    },
}

# One system reading two or more poles in a chapter is not a contradiction. It
# comes from the calculation itself, so the paragraph says which anchor produced it:
# tied element counts, several stars in the 명궁, or 화권 and 화과 on different stars.
# Each reason follows "{system}에서는 ", so none of them opens with a second 에서.
MULTI_POLE_REASON = {
    ("bazi", "resources"): "팔자 오행 가운데 여러 기운이 나란히 가장 많아",
    ("ziwei", "temperament"): "명궁에 놓인 별이 여럿이라",
    ("ziwei", "relationships"): "명궁에 놓인 별이 여럿이라",
    ("ziwei", "work"): "화권과 화과가 서로 다른 별에 붙어",
}
# Per system, so two systems with several readings in one chapter never open
# their cards with the same clause.
MULTI_POLE_REASON_FALLBACK = {
    "bazi": "여러 기운이 나란히 잡혀",
    "ziwei": "근거가 된 별이 여럿이라",
    "western": "행성마다 놓인 별자리가 달라",
    "vedic": "행성마다 놓인 라시가 달라",
    "qimen": "판 위의 근거가 여럿이라",
}
# Verb closing each system's multi-pole head, so three multi-pole cards in a row
# never open on the same ending. None of these ends a METHOD_POLE_READING row.
MULTI_HEAD_VERB = {
    "bazi": "함께 잡혀요.",
    "ziwei": "함께 보여요.",
    "western": "함께 나타나요.",
    "vedic": "함께 드러나요.",
    "qimen": "겹쳐요.",
}
# Closing line of a system's multi-pole paragraph, in that system's own terms and
# for that chapter, so two chapters never end a multi-pole card the same way.
METHOD_MULTI_SYNTHESIS = {
    ("bazi", "temperament"): "기운이 여럿 겹친 만큼, 쉬는 날과 바쁜 날에 앞에 서는 쪽이 바뀔 수 있어요.",
    ("bazi", "relationships"): "가까운 사이에서도 만나는 사람에 따라 먼저 드러나는 기운이 달라질 수 있어요.",
    ("bazi", "work"): "맡은 일의 성격에 따라 어느 기운이 앞에 서는지 달라질 수 있어요.",
    ("bazi", "resources"): "어느 기운이 앞에 서는지는 그 주의 생활 리듬에 따라 달라질 수 있어요.",
    ("ziwei", "temperament"): "별마다 드러나는 태도가 달라서, 자리에 따라 어느 태도가 먼저 나오는지 견줘 볼 수 있어요.",
    ("ziwei", "relationships"): "누구와 함께 있느냐에 따라 어느 별의 태도가 먼저 나오는지 달라질 수 있어요.",
    ("ziwei", "work"): "일의 무게가 클 때와 가벼울 때 앞에 서는 별이 바뀌는지 지켜볼 만해요.",
    ("ziwei", "resources"): "돈과 시간을 쓰는 자리마다 어느 별의 성격이 먼저 움직이는지 견줘 볼 수 있어요.",
    ("western", "temperament"): "행성마다 표현하는 결이 겹쳐 있어서, 말할 때와 행동할 때 다른 쪽이 드러날 수 있어요.",
    ("western", "relationships"): "처음 만난 사이와 오래된 사이에서 다른 결이 먼저 나올 수 있어요.",
    ("western", "work"): "혼자 하는 일과 함께 하는 일에서 앞에 서는 결이 달라질 수 있어요.",
    ("western", "resources"): "큰 지출과 일상 지출에서 기준이 다르게 작동할 수 있어요.",
    ("vedic", "temperament"): "마음의 습관이 한쪽으로만 흐르지 않아서, 편한 날과 지친 날에 다른 쪽이 나올 수 있어요.",
    ("vedic", "relationships"): "마음을 쓰는 방식이 여러 갈래라서, 가까운 정도에 따라 다른 모습이 나올 수 있어요.",
    ("vedic", "work"): "배우는 내용이 낯선지 익숙한지에 따라 손이 가는 습관이 바뀔 수 있어요.",
    ("vedic", "resources"): "형편이 넉넉한 달과 빠듯한 달에 다른 습관이 앞에 설 수 있어요.",
    ("qimen", "temperament"): "판 위의 움직임이 한 방향이 아니라서, 급할 때와 여유 있을 때 대응이 달라질 수 있어요.",
    ("qimen", "relationships"): "팔신이 가리키는 결이 여럿이라, 자리의 분위기에 따라 다가가는 방식이 달라질 수 있어요.",
    ("qimen", "work"): "판의 흐름이 바뀌면 일에서 맡는 역할도 함께 바뀔 수 있어요.",
    ("qimen", "resources"): "일정이 빡빡한 주와 한가한 주에 시간과 돈을 쓰는 순서가 달라질 수 있어요.",
}
# Used only when a caller passes a theme outside the four chapters.
METHOD_MULTI_SYNTHESIS_FALLBACK = {
    "bazi": "어느 기운이 앞에 서는지는 생활 리듬에 따라 달라질 수 있어요.",
    "ziwei": "별마다 드러나는 태도가 달라서, 자리에 따라 먼저 나오는 쪽이 바뀔 수 있어요.",
    "western": "행성마다 결이 겹쳐 있어서, 장면에 따라 다른 쪽이 드러날 수 있어요.",
    "vedic": "마음의 습관이 한쪽으로만 흐르지 않아서, 날에 따라 다른 쪽이 나올 수 있어요.",
    "qimen": "판 위의 움직임이 한 방향이 아니라서, 때에 따라 대응이 달라질 수 있어요.",
}

# Inside one multi-pole card every reading would otherwise open with the same anchor
# (명궁의 별이 … 명궁의 별이 …). The card head already names the anchor, so each
# reading after it opens with an ordinal instead: 한쪽 별은 / 다른 별은 / 또 다른 별은.
MULTI_POLE_ORDINALS = ("한쪽", "다른", "또 다른", "그다음")
MULTI_POLE_LAST = "마지막"
MULTI_POLE_ANCHORS = {
    "bazi": (
        (r"^일간에 (.+?) 기운이 있어서, ", r"{o} 기운은 \1 쪽이라, "),
        (r"^일간이 (.+?) 기운이라, ", r"{o} 기운은 \1 쪽이라, "),
        (r"^팔자 오행에 (.+?) 기운이 많아, ", r"{o} 기운은 \1 쪽이라, "),
        (r"^(?:일간의|일지의|월지의 계절) 기운이 ", "{o} 기운은 "),
    ),
    "ziwei": ((r"^(?:명궁의|빌려 본|화권이나 화과가 붙은|화록이 붙은) 별이 ", "{o} 별은 "),),
    "western": ((r"^(?:태양|금성|수성|토성) 별자리가 ", "{o} 별자리가 "),),
    "vedic": (
        (r"^(?:달|금성|수성|토성)의 라시가 ", "{o} 라시가 "),
    ),
    "qimen": ((r"^출생국 (팔문|팔신|직부성|직사문)이 ", r"{o} \1은 "),),
}

# The caveat is explained once per report, on the first single-pole card that reads
# a theme another way than the leading side. A multi-pole card already closes with
# its own synthesis line, so the caveat never rides on one.
CAVEAT = "둘 중 하나만 맞는 건 아니에요. 상황마다 어느 쪽이 더 편한지 살펴보세요."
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
    "근사 계산은 통합 해석의 근거에 포함하지 않습니다.":
        "근사 계산이라 통합 해석의 근거에는 넣지 않았어요.",
    "계산 엔진·자료를 사용할 수 없거나 현재 해석 규칙에 필요한 계산값이 부족합니다.":
        "계산 엔진이나 자료를 쓸 수 없거나, 지금 해석 규칙에 필요한 계산값이 부족해요.",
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
    {"term": "천간", "one_line": "각 기둥의 위쪽 글자로, 하늘의 기운을 나타내요.",
     "detail": "갑·을·병·정·무·기·경·신·임·계 열 글자예요. 일간은 이 가운데 일주 위 글자예요."},
    {"term": "지지", "one_line": "각 기둥의 아래쪽 글자로, 계절과 땅의 기운을 나타내요.",
     "detail": "자·축·인·묘·진·사·오·미·신·유·술·해 열두 글자예요. 일지·월지는 이 가운데 각각 일주와 월주 아래 글자예요."},
    {"term": "일간", "one_line": "일주 위 글자로, 성향 해석의 중심이 되는 값이에요.",
     "detail": "이 리포트는 일간의 오행을 기질 장의 근거로 읽어요. 일간 하나로 사람 전체를 설명하지는 않아요."},
    {"term": "일지", "one_line": "일주 아래 글자로, 관계 장면에서 주로 봐요.",
     "detail": "일지의 오행에 따라 관계에서의 제안 문구가 달라져요. 실제 관계가 어떨지는 이 글자만으로 알 수 없어요."},
    {"term": "월지", "one_line": "월주 아래 글자로, 일과 배움의 리듬을 읽는 자리예요.",
     "detail": "태어난 달의 계절 기운을 담고 있어, 일·학습 장의 근거로 써요."},
    {"term": "오행", "one_line": "목·화·토·금·수 다섯 기운과 그 개수예요.",
     "detail": "이 리포트의 개수는 천간 네 글자와 지지 네 글자, 모두 여덟 글자를 센 값이에요. 지지 안에 숨은 글자(지장간)는 넣지 않아요."},
    {"term": "지장간", "one_line": "지지 안에 숨어 있는 천간이에요.",
     "detail": "전통 해석에서는 지장간까지 세기도 하지만, 이 리포트의 오행 개수와 최다 항목 판정에는 넣지 않아요."},
    {"term": "십성", "one_line": "일간과 다른 글자의 관계를 열 가지 이름으로 부른 말이에요.",
     "detail": "비견·겁재·식신·상관·정재·편재·정관·편관·정인·편인이에요. 이 리포트는 십성 이름을 성격 진단으로 쓰지 않아요."},
    {"term": "명궁", "one_line": "자미두수 명반에서 ‘나’를 상징하는 자리예요.",
     "detail": "명궁에 배치된 별을 기질과 관계 장의 근거로 읽어요. 별 이름은 성격 점수가 아니에요."},
    {"term": "사화", "one_line": "자미두수의 화록·화권·화과·화기 네 별의 작용이에요.",
     "detail": "이 리포트는 화록(자원), 화권·화과(일·학습)만 근거로 써요. 화기는 해석에 넣지 않아요."},
    {"term": "대운", "one_line": "10년 단위로 바뀌는 큰 흐름이에요.",
     "detail": "이 리포트는 출생 성향만 다루므로 대운·세운을 계산하거나 해석하지 않아요. 시기를 살피려면 별도 풀이가 필요해요."},
    {"term": "기문국", "one_line": "출생 시각의 절기와 간지로 아홉 궁에 팔문·구성·팔신을 배치한 기문둔갑 판이에요.",
     "detail": "아홉 자리를 각각 궁이라고 해요. 태어난 날의 천간이 놓인 궁을 찾아 그곳의 문은 기질, 신은 관계를 읽는 데 써요."},
    {"term": "직부·직사", "one_line": "기문국에서 일의 방향을 이끄는 직부성(별)과 실행 흐름을 맡는 직사문(문)이에요.",
     "detail": "일하고 배울 때의 성향은 직부성에서, 돈과 시간을 쓰는 습관은 직사문에서 살펴봐요."},
)

LIMIT_CLOSING = "읽고 나서 {whose}마음에 남는 문장 하나만 가져가세요. 나머지는 {whose}판단에 맡길게요."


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
# Skip the closing quote when checking for a batchim.
_QUOTE_TRAIL = "’'\"」』】》〉”"


def _particle(word: str, with_batchim: str, without: str) -> str:
    final = (word or "").rstrip(_QUOTE_TRAIL)[-1:]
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


def _pole_weights(claims):
    weights, order = {}, []
    for claim in claims:
        pole = claim.get("pole")
        if pole not in POLE_LABELS:
            continue
        if pole not in weights:
            weights[pole] = 0
            order.append(pole)
        weights[pole] += 1
    return weights, order


def dominant_poles(claims) -> list:
    """Every pole with the highest number of claims, in first-seen order.

    A claim is one sentence, not one vote on how strong a trait is, so equal
    counts are reported together instead of letting input order pick a winner.
    """
    weights, order = _pole_weights(claims)
    if not weights:
        return []
    peak = max(weights.values())
    return [pole for pole in order if weights[pole] == peak]


def dominant_pole(claims) -> str | None:
    leaders = dominant_poles(claims)
    return leaders[0] if len(leaders) == 1 else None


def build_lead(claims, reader_name=None) -> dict:
    """Lead conclusion and analogy. ``reader_name`` is an already cleaned display name or None."""
    leaders = dominant_poles(claims)
    pole = None
    if not leaders:
        story = neutral_copy(reader_name)
    elif len(leaders) > 1:
        count = count_word(len(leaders))
        listed = ", ".join(f"‘{POLE_WORDS[pole]}’" for pole in leaders)
        opening = f"{reader_name}님의 " if reader_name else ""
        whom = f"{reader_name}님께" if reader_name else "내게"
        story = {"conclusion": TIE_LEAD["conclusion"].format(opening=opening, listed=listed, count=count),
                 "analogy": TIE_LEAD["analogy"].format(count=count, whom=whom)}
    else:
        pole = leaders[0]
        story = lead_copy(pole, reader_name) if pole in POLE_LEAD else neutral_copy(reader_name)
    return {"pole": pole, "poles": leaders, "conclusion": story["conclusion"], "analogy": story["analogy"],
            "boundary": [dict(item) for item in BOUNDARY]}


def method_reading(method, theme_id, pole, *, borrowed_ming=False) -> str:
    """One system's own sentence for a pole; the shared reading when the system is unknown."""
    own = METHOD_POLE_READING.get(method, {}).get(theme_id, {}).get(pole)
    if borrowed_ming and own:
        return own.replace("명궁의 별이", "빌려 본 별이", 1)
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
    """Swap the reading's anchor subject for an ordinal (한쪽 별은, 다른 기운은 ...)."""
    for pattern, template in MULTI_POLE_ANCHORS.get(method, ()):
        if re.match(pattern, text):
            return re.sub(pattern, template.replace("{o}", _ordinal(index, total)), text, count=1)
    return text


def _multi_readings(method, theme_id, poles, *, borrowed_ming_poles=(), start=0) -> list:
    """Each pole's reading in this system's voice; with two or more, each opens with
    an ordinal (한쪽 별은 / 다른 별은 …) instead of repeating the same anchor."""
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


def _basis_sentence(theme, evidence_by_id, labels, scopes) -> str:
    facts = _evidence_for(theme, evidence_by_id)
    if not facts:
        return ""
    parts, seen = [], set()
    for fact in facts:
        method = fact["method"]
        display_key = (method, fact["label"], fact["value"])
        if display_key in seen:
            continue
        seen.add(display_key)
        parts.append(f"{method_label(method, labels)} {fact['label']} {fact['value']}")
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


def _why(theme, evidence_by_id, labels, scopes) -> dict:
    facts = _evidence_for(theme, evidence_by_id)
    positions = []
    for fact in facts:
        poles = list(dict.fromkeys(claim.get("pole") for claim in theme.get("claims", [])
                                  if fact["id"] in claim.get("evidence_ids", [])
                                  and claim.get("pole") in POLE_LABELS))
        line = f"{method_label(fact['method'], labels)} · {fact['label']}: {fact['value']}"
        if poles:
            line += f" → 이 풀이의 해석 규칙에서 {_join_poles(poles)} 주제로 연결했어요."
        positions.append(line)
    rules = []
    for claim in theme.get("claims", []):
        rule = claim.get("rule_id")
        if isinstance(rule, str) and rule not in rules:
            rules.append(rule)
    return {"positions": positions, "rules": rules, "period": PERIOD_NOTE,
            "scope": " · ".join(dict.fromkeys(scopes[fact["method"]] for fact in facts
                                              if fact["method"] in scopes)) or "계산 범위 정보가 없어요."}


def _system_keys(claims, pole=None) -> list:
    return [m for m in SYSTEM_IDS
            if any(c.get("method") == m and (pole is None or c.get("pole") == pole) for c in claims)]


def _theme_paragraphs(theme, claims, labels) -> list:
    """Attribute every reading to the systems that actually made it.

    The opening sentence names only the systems whose own claim is the most
    frequent pole. Systems that read the same theme another way (or a second
    way) keep their own sentence, so no perspective disappears from the body.
    """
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


def _leading_card(theme_id, method, primary, extra, labels, state) -> str:
    """The chapter's opening card when a single system holds the leading pole."""
    label = method_label(method, labels)
    title = CHAPTERS.get(theme_id, {}).get("title", theme_id)
    target = f"{title}의 중심을 ‘{POLE_LABELS[primary]}’"
    if not extra:
        reading = method_reading(method, theme_id, primary)
        return f"{label}에서는 {reading} {_landing(label, [primary], state, f'{target} 쪽으로 봐요.')}"
    every = [primary, *extra]
    phrase = f"{target} 쪽에 두고, {_list_poles(extra)} 쪽도 함께 봐요."
    return " ".join([_multi_head(method, theme_id, len(every), labels),
                     *_multi_readings(method, theme_id, every),
                     _landing(label, every, state, phrase),
                     multi_pole_synthesis(method, theme_id)])


def _has_multi_synthesis(text) -> bool:
    return any(line in text for line in (*METHOD_MULTI_SYNTHESIS.values(),
                                         *METHOD_MULTI_SYNTHESIS_FALLBACK.values()))


SOLO_COPY = {
    ("initiative", "structure"): (
        "준비를 다 끝내기 전에 착수부터 해요. 시작만 해 두고 끝내지 않은 일이 여러 개 남아요.",
        "벌여 둔 일 가운데 하나를 골라 끝내는 날짜를 정해 보세요.",
    ),
    ("structure", "initiative"): (
        "정해 둔 순서를 끝까지 지켜요. 비효율을 발견해도 새 방법을 먼저 제안하는 일은 드물어요.",
        "매주 반복하는 작업 하나만 골라 단계를 하나 줄여 보세요.",
    ),
    ("structure", "adaptation"): (
        "중간에 조건이 바뀌어도 처음 정한 절차대로 마쳐요. 도구를 바꿔야 할 때에도 쓰던 것을 오래 붙잡아요.",
        "매주 반복하는 작업 하나만 골라 단계를 하나 줄여 보세요.",
    ),
    ("connection", "reflection"): (
        "혼자 자료를 읽기 전에 상대에게 의견부터 물어요. 결론을 낼 때도 내 메모보다 대화에서 나온 제안을 먼저 꺼내요.",
        "누군가와 상의하기 전에 내가 정한 조건 한 줄을 먼저 적어 두세요.",
    ),
    ("reflection", "connection"): (
        "의견을 묻기 전에 혼자 자료를 대조해요. 확인을 마친 뒤에야 다른 사람에게 결론을 들려줘요.",
        "알아보는 자료의 범위를 먼저 정하고, 다 읽은 뒤에는 바로 질문이나 실행으로 옮겨 보세요.",
    ),
    ("reflection", "initiative"): (
        "시작할 조건을 먼저 조사해요. 손으로 시험해 볼 수 있는 일도 자료 확인이 끝날 때까지 미뤄요.",
        "알아보는 자료의 범위를 먼저 정하고, 다 읽은 뒤에는 바로 질문이나 실행으로 옮겨 보세요.",
    ),
    ("adaptation", "structure"): (
        "조건이 달라지면 쓰던 도구부터 바꿔요. 도중에 방식을 여러 번 틀어 결과물이 서로 다른 형태로 남아요.",
        "이번 주에 바꾸지 않고 지킬 기준 하나를 먼저 못박아 두세요.",
    ),
}


DIRECTIONAL_COPY = {
    ("initiative", "structure"): (
        "새 일을 빨리 시작하지만 같은 절차를 반복하는 단계에서 진도가 떨어져요.",
        "새 일을 시작할 때 시험 기간의 종료일을 먼저 정해 두세요.",
    ),
    ("structure", "initiative"): (
        "기존 방식 전체를 바꾸기보다 익숙한 절차에서 한 단계만 고쳐 써요.",
        "유지 중인 방식 전체를 갈지 말고, 한 단계만 새 방법으로 시험해 보세요.",
    ),
    ("initiative", "connection"): (
        "먼저 안건을 정한 뒤 관련자에게 알려요. 상대가 의견을 낼 때는 이미 실행을 시작한 경우가 많아요.",
        "실행으로 넘기기 전에 관련자 한 사람에게만 먼저 의견을 물어보세요.",
    ),
    ("connection", "initiative"): (
        "제안을 꺼내기 전에 사람들의 의견부터 모아요. 모두의 동의를 기다리다 시작 시점을 놓쳐요.",
        "의견을 다 모으지 못했더라도 합의된 범위부터 먼저 시작해 보세요.",
    ),
    ("initiative", "reflection"): (
        "손으로 먼저 시험한 뒤 원인을 살펴요. 뒤늦게 찾은 조건 때문에 같은 부분을 다시 고치는 일이 잦아요.",
        "바로 시작하되, 첫 결과만 보고 빠져 있던 조건 하나를 기록해 두세요.",
    ),
    ("reflection", "initiative"): (
        "실행보다 조사에 시간을 더 쓰는 편이라 착수가 늦게 나와요.",
        "자료 조사를 마칠 마감 시각을 정해 두고, 그 시각이 되면 바로 첫 단계를 실행하세요.",
    ),
    ("initiative", "adaptation"): (
        "먼저 시작한 일을 끝내기 전에 다음 주제를 열어 마무리가 밀려요.",
        "진행 중인 일 가운데 이번 주에 끝낼 하나만 남기고 나머지는 보류로 표시하세요.",
    ),
    ("adaptation", "initiative"): (
        "새 일을 벌이기보다 하던 일의 계획을 고쳐요. 외부 조건이 바뀌면 작업을 멈추고 순서부터 다시 짜요.",
        "계획을 수정하더라도 이번 주에 끝낼 목표 하나는 바꾸지 말고 유지해 보세요.",
    ),
    ("structure", "connection"): (
        "일정을 먼저 확정하고 남은 시간 안에서 약속을 잡아요. 예외 요청에는 짧게 거절하는 편이에요.",
        "거절이 필요할 때는 안 되는 이유 대신 가능한 날짜를 바로 제안해 보세요.",
    ),
    ("connection", "structure"): (
        "요청이 들어오면 거절보다 수락을 먼저 해서 원래 잡아 둔 작업 시간이 줄어요.",
        "새 요청을 수락하기 전에 지금 잡힌 일정표부터 확인하고 답해 보세요.",
    ),
    ("structure", "reflection"): (
        "평소 작업 순서대로 세부 수정을 이어 가요. 결과가 제출 기준에 맞는지는 마지막에 확인해요.",
        "작업을 이어 가기 전에 최종 제출 기준을 다시 한 번 확인해 보세요.",
    ),
    ("reflection", "structure"): (
        "초안을 넘기기 전에 기준을 계속 올려서 공유 날짜가 뒤로 밀려요.",
        "완벽히 다듬기 전에 초안 상태에서 먼저 공유할 날짜를 정해 두세요.",
    ),
    ("structure", "adaptation"): (
        "절차가 막혀도 다른 도구로 바꾸기 전에 원래 방식으로 다시 해 봐요.",
        "최근에 막혔던 절차 하나만 골라 다른 도구나 순서로 바꿔 써 보세요.",
    ),
    ("adaptation", "structure"): (
        "예외가 생기면 기본 규칙도 바로 고쳐요. 주말에 펼쳐 본 일정표가 처음 계획과 자주 달라요.",
        "예외를 두지 않고 지킬 규칙 하나만 종이에 적어 고정해 두세요.",
    ),
    ("connection", "reflection"): (
        "막힌 문제를 말로 설명하며 답을 찾아요. 혼자 결론을 써야 하는 과제는 뒤로 미뤄요.",
        "막힌 주제는 혼자 적기 전에 동료나 지인에게 한 번 설명해 보세요.",
    ),
    ("reflection", "connection"): (
        "사람과 대화는 무리 없이 해내지만, 결정은 혼자 정리한 뒤에 내리는 편이에요.",
        "중요한 결정이 있는 주에는 약속 다음 날에 혼자 정리할 시간을 따로 비워 두세요.",
    ),
    ("connection", "adaptation"): (
        "조건을 새로 제안하기보다 상대가 꺼낸 안에 먼저 동의해요. 미리 적어 둔 요구 사항도 말하지 않고 넘어가요.",
        "대화 전에 내가 꼭 확인할 조건 한 가지를 메모해 두고 먼저 물어보세요.",
    ),
    ("adaptation", "connection"): (
        "상대가 달라지면 설명 방식부터 바꿔요. 같은 합의를 두고도 사람마다 다른 안내를 받는 일이 생겨요.",
        "합의한 내용은 대화가 끝난 뒤 같은 문장으로 짧게 공유해 두세요.",
    ),
    ("reflection", "adaptation"): (
        "한 주제를 파면서 관련 자료를 계속 덧붙이다 보니 결론을 닫는 시점이 늦어져요.",
        "자료를 더 찾기 전에 지금 모은 근거만으로 결론 한 줄을 먼저 써 보세요.",
    ),
    ("adaptation", "reflection"): (
        "여러 분야의 자료를 훑고 당장 쓸 방법부터 골라요. 예외 조건을 확인하기 전에 다음 주제로 넘어가요.",
        "새로 도입할 방법 하나를 골랐다면, 실제로 적용하기 전에 예외 조건을 한 번 확인해 보세요.",
    ),
}


def _chapter_summary(claims, labels):
    methods = _system_keys(claims)
    systems = {p: _system_keys(claims, p) for p in POLE_LABELS}
    weights, _ = _pole_weights(claims)
    # Stable sorting retains canonical POLE_LABELS order when both counts match.
    ranked = sorted((p for p in POLE_LABELS if systems[p]),
                    key=lambda p: (-len(systems[p]), -weights[p]))
    if not ranked:
        return None, []
    top = ranked[0]
    total = len(methods)
    peak = len(systems[top])
    leaders = [p for p in ranked if len(systems[p]) == peak]

    def names(p):
        return "·".join(method_label(m, labels) for m in systems[p])

    def object_label(p):
        label = POLE_LABELS[p]
        return f"‘{label}’{_particle(label, '을', '를')}"

    low = None
    options = []
    reading = ""
    solo_min = 3 if total >= 4 else 2 if total == 3 else 1
    if len(leaders) > 1:
        mode, label = "tie", "동률 비교"
        headline = _list_poles(leaders)
        parts = ", ".join(f"{names(p)}({peak}개)의 ‘{POLE_LABELS[p]}’" for p in leaders)
        basis = (f"{parts}{_subject_particle(POLE_LABELS[leaders[-1]])} 같은 수로 나와 어느 한쪽을 앞서 두지 않았어요. "
                 "최근 한 주 동안 내가 먼저 택한 행동이 아래 기준 중 어느 쪽에 가까웠는지 확인해 보세요.")
        for index, p in enumerate(leaders):
            # In a multi-way tie each card checks one concrete comparison.
            other = leaders[(index + 1) % len(leaders)]
            check, action = DIRECTIONAL_COPY[p, other]
            options.append(dict(pole=p, label=POLE_LABELS[p], systems=[SYSTEM_IDS[m] for m in systems[p]],
                                reading=check, practice=action))
        practice = f"지난주 결정 하나를 골라 {_list_poles(leaders)} 중 어느 행동을 먼저 했는지 적어 보세요."
        badges = [m for m in methods if any(m in systems[p] for p in leaders)]
    elif peak >= solo_min and (len(ranked) == 1 or len(systems[ranked[1]]) <= 1):
        mode, label = "solo", "큰 줄기"
        low = min((b for a, b in SOLO_COPY if a == top), key=lambda p: len(systems[p]))
        reading, practice = SOLO_COPY[top, low]
        headline = f"‘{POLE_LABELS[top]}’ 우세"
        basis = f"{total}개 체계 중 {peak}개({names(top)})가 {object_label(top)} 1순위로 꼽았어요. "
        contrast = f"{len(systems[low])}개({names(low)})로 적었어요." if systems[low] else "없었어요."
        basis += f"{object_label(low)} 1순위로 꼽은 체계는 {contrast}"
        badges = systems[top]
    else:
        second = ranked[1]
        mode, label = "pair", "두 방향 비교"
        headline = f"‘{POLE_LABELS[top]}’ 우세"
        reading, practice = DIRECTIONAL_COPY[top, second]
        basis = (f"{names(top)}({peak}개)에서는 ‘{POLE_LABELS[top]}’, "
                 f"{names(second)}({len(systems[second])}개)에서는 {object_label(second)} 1순위로 꼽았어요. "
                 f"‘{POLE_LABELS[top]}’ 쪽 체계가 더 많아요.")
        badges = [m for m in methods if m in systems[top] or m in systems[second]]
    checks = [f"‘{o['label']}’에 가까울 때: {o['reading']} {o['practice']}" for o in options]
    text = " ".join([basis, reading] if reading else [basis, *checks])
    return dict(system_block(text, badges), system=CROSS, role="summary", mode=mode, label=label,
                headline=headline, top_pole=top if mode != "tie" else None, low_pole=low,
                basis_line=basis, reading=reading, practice=practice, tie_options=options), leaders


def _theme_blocks(theme, claims, labels, *, caveat_shown=False) -> list:
    """Same paragraphs as _theme_paragraphs, each tagged with the systems that wrote it.

    A chapter never shows two single-system paragraphs for the same system: when a
    system read several poles (tied element counts, several stars in the 명궁, 화권
    and 화과 on different stars), those poles share one paragraph that says why.
    Systems follow the canonical order and each speaks in its own voice.
    """
    theme_id = theme.get("id", "")
    summary, leaders = _chapter_summary(claims, labels)
    if not leaders:
        empty = system_block("이 주제는 지금 계산된 근거가 없어서 풀이하지 않았어요. 결론을 지어내지 않고 비워 둘게요.")
        return [dict(empty, role="summary", mode=None, label="큰 줄기", headline="아직 계산된 근거가 없어요",
                     basis_line=empty["text"], reading="", practice="", tie_options=[])]
    methods = _system_keys(claims)
    poles_of = {method: _method_poles(claims, method) for method in methods}
    leading = [method for method in methods if set(leaders).intersection(poles_of[method])]
    minority = [method for method in methods if method not in leading]
    primary = leaders[0] if len(leaders) == 1 else None
    paragraphs = [summary]
    state = _new_landing_state()
    for method in [*leading, *minority]:
        poles = poles_of[method]
        extra = [pole for pole in poles if pole != primary]
        if method == "ziwei" and _borrowed_ming_poles(theme_id, claims):
            text = _borrowed_ming_card(theme_id, claims, poles, labels, state)
        elif primary and leading == [method]:
            text = _leading_card(theme_id, method, primary, extra, labels, state)
        else:
            text = _system_card(theme_id, method, extra, labels,
                                also=primary if primary in poles else None, state=state)
        if primary and not caveat_shown and extra and not _has_multi_synthesis(text):
            text += f" {CAVEAT}"
            caveat_shown = True
        paragraphs.append(dict(system_block(text, [method]), role="majority" if method in leading else "minority"))
    return paragraphs


def build_theme_chapters(themes, evidence, labels, scopes=None) -> list:
    """One readable chapter per theme, in the order the reader meets them."""
    scopes = scopes or SCOPE
    evidence_by_id = {fact["id"]: fact for fact in evidence}
    chapters = []
    caveat_shown = False  # CAVEAT is said once for the whole report
    number = 2  # chapter 1 is the introduction
    for theme in themes:
        copy = CHAPTERS.get(theme["id"], {})
        claims = theme.get("claims", [])
        blocks = _theme_blocks(theme, claims, labels, caveat_shown=caveat_shown)
        summary = blocks[0]
        caveat_shown = caveat_shown or any(CAVEAT in block["text"] for block in blocks)
        key = summary.get("top_pole") or "tie"
        count = count_word(len(summary.get("tie_options", [])))
        practice = summary.get("practice", "")
        chapters.append({
            "id": theme["id"], "group": "themes", "number": number,
            "title": copy.get("title", theme["title"]),
            "question": copy.get("question", theme["title"]),
            "basis": _basis_sentence(theme, evidence_by_id, labels, scopes),
            "basis_block": system_block(_basis_sentence(theme, evidence_by_id, labels, scopes),
                                        [fact["method"] for fact in _evidence_for(theme, evidence_by_id)]),
            "paragraphs": [block["text"] for block in blocks],
            "paragraph_blocks": blocks,
            "scene": SCENES.get(theme["id"], {}).get(key, "").format(count=count) if claims else "",
            "practice": practice,
            "closing": copy.get("closing", "") if claims else "",
            "claim_ids": [claim["id"] for claim in claims],
            "why": _why(theme, evidence_by_id, labels, scopes),
        })
        number += 1
    return chapters


def _list_names(names) -> str:
    """사주와 자미두수 for two; 사주, 자미두수와 서양 점성술 for more (no 와/과 chain)."""
    items = [name for name in names if name]
    if len(items) <= 2:
        return _join_with_and(items)
    return _join_with_and([", ".join(items[:-1]), items[-1]])


def _instrument_particle(word: str) -> str:
    """으로/로: 로 after a vowel or ㄹ batchim (사주로, 점성술로), 으로 otherwise."""
    final = (word or "").rstrip(_QUOTE_TRAIL)[-1:]
    if "가" <= final <= "힣":
        batchim = (ord(final) - 0xAC00) % 28
        return "로" if batchim in (0, 8) else "으로"
    return "로"


def build_intro_chapter(used_methods, excluded_methods, reader_name=None) -> dict:
    used = _list_names(used_methods)
    paragraph_text = (f"{used}{_instrument_particle(used)} 계산한 값을 기질·관계·일·자원 관리 네 장의 성향 안내로 풀어 볼게요." if used
                      else "이 리포트는 계산된 체계가 없어서 성향을 단정하지 않아요.")
    if excluded_methods:
        names = _list_names(excluded_methods)
        paragraph_text += (f" {names}{_topic_particle(names)} 계산에서 빠져서 "
                           "결론에 넣지 않았어요.")
    paragraph_text += " 직접 입력한 정보, 그것으로 계산한 결과, 그 결과를 풀어 쓴 안내는 입력·계산·해석 세 줄로 나눠 두었어요."
    whose = f"{reader_name}님의" if reader_name else "내"
    intro = {
        "id": "intro", "group": "start", "number": 1, "title": "한 줄 결론",
        "question": "이 리포트, 어디서부터 읽으면 좋을까요",
        "basis": "", "paragraphs": [paragraph_text],
        "scene": "", "practice": "", "closing": f"결론이 {whose} 경험과 맞지 않는다고 느껴져도 괜찮아요. 그 어긋남이 각 장에서 직접 확인해 볼 단서가 돼요.",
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
    whose = f"{reader_name}님 " if reader_name else ""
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
    intro = build_intro_chapter(used, excluded, reader_name)
    used_ids = [method["method"] for method in methods if method["used_in_reading"]]
    intro["paragraph_blocks"] = [system_block(text, used_ids) for text in intro["paragraphs"]]
    chapters = [intro]
    chapters.extend(build_theme_chapters(themes, evidence, labels, scopes))
    basis = build_basis_chapter(methods, len(chapters) + 1)
    # One paragraph per method, in the same order build_basis_chapter writes them.
    basis["paragraph_blocks"] = [system_block(text, [method["method"]])
                                 for text, method in zip(basis["paragraphs"], methods)]
    chapters.append(basis)
    limits = build_limit_chapter(limitations, len(chapters) + 1, reader_name)
    owners = list(limitation_methods or [])
    owners += [()] * (len(limitations) - len(owners))
    limits["paragraph_blocks"] = [system_block(text, owner) for text, owner in zip(limits["paragraphs"], owners)]
    chapters.append(limits)
    for chapter in chapters:
        chapter.setdefault("basis_block", system_block(chapter["basis"]))
    return chapters


def build_cross_summary(themes, methods, evidence):
    """Compare the requested systems on the theme with the most shared evidence."""
    used = {row["method"] for row in methods if row["used_in_reading"]}
    theme = max(themes, key=lambda t: len({c["method"] for c in t["claims"]} & used))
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
            quoted = [f"‘{POLE_LABELS[pole]}’" for pole in poles if pole in POLE_LABELS]
            angle = quoted[0] if len(quoted) == 1 else f"{', '.join(quoted)} {count_word(len(quoted))}"
            readings.append(f"{_with_topic_particle(label)} {anchors}에서 {angle} 흐름을")
        else:
            other_topics.append(label)
    sentences = []
    title = theme["title"]
    if len(readings) > 1:
        sentences.append(f"같은 {title}{_particle(title, '을', '를')} 두고도 체계마다 보는 자리가 달라요. "
                         + ", ".join(readings) + " 봐요.")
    elif readings:
        sentences.append(f"{title} 풀이에서 {readings[0]} 봐요.")
    if other_topics:
        sentences.append(f"{_with_topic_particle('·'.join(other_topics))} 이 주제 대신 다른 장의 근거로 써요.")
    for reason, labels in exclusions.items():
        sentences.append(f"{_with_topic_particle('·'.join(labels))} {reason_haeyo(reason)}")
    return " ".join(sentences)


def cross_summary_block(text, methods) -> dict:
    """The cross summary compares systems, so it is always ``cross``: neutral colour,
    one badge per system the summary actually read (excluded systems get no badge)."""
    block = system_block(text, [row["method"] for row in methods if row["used_in_reading"]])
    block["system"] = CROSS
    return block


def render_story(report) -> str:
    """Plain-text version of the story, in the order a person reads it."""
    lead = report.get("lead") or {}
    lines = [report["title"], "출생 성향 · 계산 근거가 연결된 성찰용 해석", ""]
    if report.get("cross_summary"):
        lines.extend([report["cross_summary"], ""])
    if lead.get("conclusion"):
        lines.append(f"한 줄 결론: {lead['conclusion']}")
    if lead.get("analogy"):
        lines.append(lead["analogy"])
    for item in lead.get("boundary", []):
        lines.append(f"{item['label']}: {item['text']}")
    for chapter in report.get("chapters", []):
        lines.extend(["", f"{chapter['number']}. {chapter['question']}"])
        # Same order as the screen: the reading first, the natal basis last.
        blocks = chapter.get("paragraph_blocks", [])
        if blocks and blocks[0].get("role") == "summary":
            lines.append(blocks[0]["headline"])
        lines.extend(chapter.get("paragraphs", []))
        if chapter.get("scene"):
            lines.append(f"생활 장면 예시 — {chapter['scene']}")
        if chapter.get("practice"):
            lines.append(f"실천 제안 — {chapter['practice']}")
        if chapter.get("closing"):
            lines.append(chapter["closing"])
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
    for evidence in report.get("evidence", []):
        label = report_method_label(evidence["method"])
        lines.append(f"[{evidence['id']}] {label} · {evidence['label']}: {evidence['value']}")
    if not any(chapter["id"] == "limits" for chapter in report.get("chapters", [])):
        # The limits chapter already carries these sentences; never print them twice.
        lines.extend(["", "성향 분석의 한계", *report.get("limitations", [])])
    return "\n".join(lines)


def report_method_label(method: str) -> str:
    return METHOD_LABELS.get(method, method)
