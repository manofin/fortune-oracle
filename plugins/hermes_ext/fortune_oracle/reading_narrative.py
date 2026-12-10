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

POLE_LABELS = {
    "initiative": "표현과 새로운 시도",
    "structure": "일관성과 안정",
    "connection": "교류와 조율",
    "reflection": "내면 탐색과 숙고",
    "adaptation": "학습과 유연한 전환",
}
METHOD_LABELS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}

# One-line conclusion and one everyday example for the dominant theme of the chart,
# written to the reader in warm 해요체. Short everyday keywords replace the policy
# labels here; the chapters keep the labels so the evidence stays traceable.
# ``trait`` keeps the hedge "~분으로 보여요" (an impression, not a measurement) and
# ``scene`` is an adnominal clause that ends either "~사람이 바로 OO님 같은 분이에요"
# when the reader gave a display name, or "~편에 가까워요" when they did not.
POLE_LEAD = {
    "initiative": {
        "keywords": "‘새 시도’와 ‘추진력’",
        "trait": "계획을 오래 다듬기보다 먼저 해 보면서 방향을 잡아 가는 분으로 보여요.",
        "scene": "새 운동을 고를 때 후기를 끝까지 읽기보다 체험 수업부터 가 보는",
    },
    "structure": {
        "keywords": "‘꾸준함’과 ‘안정감’",
        "trait": "한 번 정한 순서와 기준을 지키며 같은 일을 차곡차곡 쌓아 가는 분으로 보여요.",
        "scene": "매일 비슷한 시간에 일어나 같은 순서로 하루를 시작해야 마음이 놓이는",
    },
    "connection": {
        "keywords": "‘소통’과 ‘조율’",
        "trait": "혼자 결론을 내기보다 사람과 이야기하며 맞춰 갈 때 힘이 나는 분으로 보여요.",
        "scene": "고민이 생기면 혼자 붙잡고 있기보다 친구에게 이야기하다가 생각이 정리되는",
    },
    "reflection": {
        "keywords": "‘깊은 생각’과 ‘성찰’",
        "trait": "바로 답하기보다 혼자 생각을 정리한 뒤에 움직이는 분으로 보여요.",
        "scene": "단체 대화방에 바로 답하기보다 생각을 정리해 두었다가 한 번에 답하는",
    },
    "adaptation": {
        "keywords": "‘학습’과 ‘유연함’",
        "trait": "상황에 따라 새로 배우고 적용하는 데 큰 어려움이 없는 분으로 보여요.",
        "scene": "회사에서 쓰던 업무 도구가 바뀌어도 며칠 만에 금세 익숙해지는",
    },
}
# One short keyword per pole, used when several poles tie and are listed together.
POLE_WORDS = {"initiative": "새 시도", "structure": "꾸준함", "connection": "소통",
              "reflection": "깊은 생각", "adaptation": "유연함"}

# A tie is not a winner: name every tied theme and say plainly that none was chosen.
# ``{count}`` is the number of tied directions (두/세/네/다섯), never a fixed "두".
TIE_LEAD = {
    "conclusion": "{opening}생년월일로 풀어 보니 {listed} {count} 흐름이 같은 만큼 자주 보여요. "
                  "하나만 대표로 고르지 않고 {count} 흐름을 함께 볼게요.",
    "analogy": "{count} 흐름 중 어느 쪽이 {whom} 더 맞는지는 최근 일주일의 장면 몇 개를 떠올려 보면 직접 고를 수 있어요.",
}
# Adnominal counts for 2-5 tied directions, and the bare number nouns used when a
# tie is split between systems ("사주에서 셋, 자미두수에서 하나예요").
COUNT_ADNOMINAL = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"}
COUNT_NOUN = {1: "하나", 2: "둘", 3: "셋", 4: "넷", 5: "다섯"}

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

PRACTICES = {
    "temperament": {
        "initiative": "이번 주에 미뤄 둔 작은 일 하나를 첫걸음만 시작해 보세요. 잘 되면 계속하고, 아니면 멈춰도 충분해요.",
        "structure": "오늘 한 번, 하루에 지키고 싶은 순서 하나를 정해 그대로 해 보세요. 지키지 못해도 다음 날 다시 정하면 돼요.",
        "connection": "오늘 만나는 사람 한 명에게 짧게라도 먼저 말을 걸어 보세요. 말을 꺼내는 것만으로 내게 편한 자리인지 알 수 있어요.",
        "reflection": "오늘 10분만 혼자 정리하는 시간을 두고, 머리에 남은 일을 한 줄씩 적어 보세요. 적고 나서 무엇이 남는지 보면 돼요.",
        "adaptation": "이번 주에 달라진 일 하나를 골라, 예전 방식과 지금 방식을 한 줄씩 적어 보세요. 달라진 점이 보이면 그게 내가 익힌 방식이에요.",
        "tie": ("이번 주에 편했던 날과 불편했던 날을 한 줄씩 적어 보세요. 다 적은 뒤에는 {poles} 중 어느 쪽이 "
                "그 장면에 맞았는지 표시해 보세요. 맞는 설명이 없으면 그렇게 남겨도 돼요."),
    },
    "relationships": {
        "initiative": "다음 대화에서 한 번만 먼저 안부를 물어보세요. 상대의 반응을 보며 내 속도를 조절하면 돼요.",
        "structure": "가까운 사람과 정기적으로 만날 날 하나를 정해 보세요. 지키지 못해도 다음 약속을 다시 잡으면 돼요.",
        "connection": "다음 대화에서 한 번만, 상대가 중요하게 보는 점을 물어보세요. 내 방식을 설명하기 전에 상대의 기준을 듣는 것만으로도 대화의 온도가 달라져요.",
        "reflection": "답이 늦어질 것 같으면 짧게 알리고, 생각할 시간을 요청해 보세요. 기다리는 쪽도 이유를 알면 덜 불안해요.",
        "adaptation": "요즘 자주 만나는 사람 한 명과는 평소와 다른 방식으로 대화를 시작해 보세요. 맞지 않으면 원래 방식으로 돌아가면 돼요.",
        "tie": "다음 대화 뒤에 내가 먼저 말을 꺼냈는지, 상대에게 맞춘 날이었는지 한 줄로 적어 보세요. 둘 중 어느 쪽이었는지 보이면 돼요.",
    },
    "work": {
        "initiative": "이번 주 과제 하나는 완성보다 첫걸음에 초점을 두고 시작해 보세요. 시작한 뒤에 방향을 고쳐도 늦지 않아요.",
        "structure": "이번 주 과제 하나에만 순서를 정해 끝까지 해 보세요. 잘 맞으면 다음 과제에도 그대로 써 보면 돼요.",
        "connection": "이번 주에 한 번, 혼자 정하던 일을 누군가에게 물어보세요. 답을 그대로 따르기보다 관점을 하나 더 받아 보는 거예요.",
        "reflection": "이번 주에 집중할 시간을 30분만 따로 비워 두세요. 그 시간에 무엇이 정리되는지 적어 보면 돼요.",
        "adaptation": "이번 주에 익힌 일 하나를 한 줄로 적어 보세요. 그 문장이 다음에 비슷한 일이 왔을 때 쓸 기준이 돼요.",
        "tie": "이번 주 과제 하나를 시작 방식과 마무리 방식으로 나눠 적어 보세요. 어느 쪽이 더 수월했는지 보면 돼요.",
    },
    "resources": {
        "initiative": "이번 주에 새로 시작한 일에 쓴 시간을 함께 적어 보세요. 아깝지 않았는지가 다음 선택의 기준이 돼요.",
        "structure": "이번 주에 한 번, 쓸 돈과 쓸 시간을 미리 정해 두고 그 안에서 써 보세요. 넘겨도 다음 주에 다시 정하면 돼요.",
        "connection": "이번 주에 사람과 보낸 시간과 혼자 보낸 시간을 나란히 적어 보세요. 어느 쪽이 회복에 도움이 됐는지 보이면 충분해요.",
        "reflection": "이번 주에 한 번, 소비를 적기 전에 그날의 피로를 한 줄로 적어 보세요. 둘을 같이 보면 어떤 날에 지출이 늘었는지 알 수 있어요.",
        "adaptation": "이번 주에 계획이 달라진 날을 하나 골라, 무엇을 달리했는지 적어 보세요. 그 이유가 남으면 다음 계획에 쓸 수 있어요.",
        "tie": ("이번 주에는 지출을 적을 때 그날 일정도 한 줄 붙여 보세요. 다 적은 뒤에는 위 {count} 방향 {poles} 중 "
                "어느 쪽이 그 기록에 맞았는지 표시해 보세요. 맞는 설명이 없으면 그렇게 남겨도 돼요."),
    },
}

# Plain reading for each theme and pole. Everyday words, no jargon first, and each
# sentence describes the side of the theme ("~편이에요") instead of asserting the
# reader's character.
POLE_READING = {
    "temperament": {
        "initiative": "새로운 자리나 처음 해 보는 일에서 기운이 살아나는 편이에요.",
        "structure": "한 번 정한 규칙을 지키며 오래 해 온 일에서 안정감을 얻는 편이에요.",
        "connection": "사람과 이야기를 나누고 맞춰 가는 자리에서 편해지는 편이에요.",
        "reflection": "혼자 정리하는 시간이 있어야 다음 걸음이 편해지는 편이에요.",
        "adaptation": "상황이 바뀌어도 배우면서 자리를 잡아 가는 편이에요.",
    },
    "relationships": {
        "initiative": "마음이 있으면 먼저 말을 꺼낼 때 관계가 쉽게 풀리는 편이에요.",
        "structure": "약속과 반복되는 만남이 관계를 오래 붙잡아 주는 편이에요.",
        "connection": "상대의 말을 듣고 맞춰 주는 데서 관계의 만족을 얻는 편이에요.",
        "reflection": "가까운 사이에서도 혼자 정리할 시간이 필요한 편이에요.",
        "adaptation": "상대에 맞춰 대화 방식을 바꾸는 게 어렵지 않은 편이에요.",
    },
    "work": {
        "initiative": "새로운 일을 먼저 시작할 때 추진력이 붙는 편이에요.",
        "structure": "정해진 절차를 지키며 끝까지 마무리할 때 성과가 남는 편이에요.",
        "connection": "함께 일하고 의견을 주고받을 때 더 나아지는 편이에요.",
        "reflection": "혼자 몰입하는 시간이 있어야 일이 깊어지는 편이에요.",
        "adaptation": "일이 바뀌어도 빨리 익혀 자리를 잡는 편이에요.",
    },
    "resources": {
        "initiative": "새로운 시도에 시간을 쓸 때 덜 지치는 편이에요.",
        "structure": "미리 정한 계획 안에서 쓸 때 마음이 놓이는 편이에요.",
        "connection": "사람과 나누는 데 쓰는 시간이 아깝지 않은 편이에요.",
        "reflection": "혼자 회복하는 시간과 소비가 어떤 관계인지, 최근 경험을 한번 돌아봐도 좋아요.",
        "adaptation": "상황에 따라 계획을 바꾸는 게 답답하지 않은 편이에요.",
    },
}

# The full caveat is explained once; later chapters keep the note to one line.
# ``{methods}`` already carries its 은/는 particle, ``{also}`` is 에서도 only when the
# same system also read the leading pole, and 으로 when this is its only reading.
DIFFERENCE_NOTE = "{methods} 이 주제를 ‘{pole}’ 쪽{also} 봐요."
DIFFERENCE_FIRST = ("{methods} 이 주제를 ‘{pole}’ 쪽{also} 봐요. 둘 중 하나만 맞는 건 아니에요. "
                    "상황마다 어느 쪽이 더 편한지 살펴보세요.")
# Inside a tie no pole leads, so each system's own reading is stated on its own line.
SYSTEM_READ = "{methods} ‘{pole}’ 쪽으로 봐요."

# Counting scope as short labels, stated next to the values that use it.
SCOPE = {
    "bazi": "천간·지지 8글자 기준, 지장간 제외",
    "ziwei": "명궁과 사화(화록·화권·화과) 배치 기준",
    "western": "열대황도 별자리 기준",
    "vedic": "항성황도 라시 기준",
    "qimen": "출생 시각 본명 기문국(拆補·轉盤) 기준",
}
PERIOD_NOTE = "대운·세운은 이 성향 풀이에 쓰지 않았어요."

# The cross summary speaks 해요체; the per-method reasons stay as the methods panel
# shows them, so the known ones are restated here in the same voice.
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
    {"term": "원국", "one_line": "태어난 순간의 사주 네 기둥, 여덟 글자를 펼쳐 놓은 표입니다.",
     "detail": "년·월·일·시 기둥을 위아래 두 글자로 적은 표입니다. 이 리포트는 원국에서 계산된 값만 근거로 씁니다."},
    {"term": "천간", "one_line": "각 기둥의 위쪽 글자로, 하늘의 기운을 나타냅니다.",
     "detail": "갑·을·병·정·무·기·경·신·임·계 열 글자입니다. 일간은 이 가운데 일주 위 글자입니다."},
    {"term": "지지", "one_line": "각 기둥의 아래쪽 글자로, 계절과 땅의 기운을 나타냅니다.",
     "detail": "자·축·인·묘·진·사·오·미·신·유·술·해 열두 글자입니다. 일지·월지는 이 가운데 각각 일주와 월주 아래 글자입니다."},
    {"term": "일간", "one_line": "일주 위 글자로, 성향 해석의 중심이 되는 값입니다.",
     "detail": "이 리포트는 일간의 오행을 기질 장의 근거로 읽습니다. 일간 하나로 사람 전체를 설명하지는 않습니다."},
    {"term": "일지", "one_line": "일주 아래 글자로, 관계 장면에서 주로 봅니다.",
     "detail": "일지의 오행에 따라 관계에서의 제안 문구가 달라집니다. 관계의 성공이나 실패를 판정하지는 않습니다."},
    {"term": "월지", "one_line": "월주 아래 글자로, 일과 배움의 리듬을 읽는 자리입니다.",
     "detail": "태어난 달의 계절 기운을 담고 있어, 일·학습 장의 근거로 씁니다."},
    {"term": "오행", "one_line": "목·화·토·금·수 다섯 기운과 그 개수입니다.",
     "detail": "이 리포트의 개수는 천간 네 글자와 지지 네 글자, 모두 여덟 글자를 센 값입니다. 지지 안에 숨은 글자(지장간)는 넣지 않습니다."},
    {"term": "지장간", "one_line": "지지 안에 숨어 있는 천간입니다.",
     "detail": "전통 해석에서는 지장간까지 세기도 하지만, 이 리포트의 오행 개수와 최다 항목 판정에는 넣지 않습니다."},
    {"term": "십성", "one_line": "일간과 다른 글자의 관계를 열 가지 이름으로 부른 것입니다.",
     "detail": "비견·겁재·식신·상관·정재·편재·정관·편관·정인·편인입니다. 이 리포트는 십성 이름을 성격 진단으로 쓰지 않습니다."},
    {"term": "명궁", "one_line": "자미두수 명반에서 ‘나’를 상징하는 자리입니다.",
     "detail": "명궁에 배치된 별을 기질과 관계 장의 근거로 읽습니다. 별 이름은 성격 점수가 아닙니다."},
    {"term": "사화", "one_line": "자미두수의 화록·화권·화과·화기 네 별의 작용입니다.",
     "detail": "이 리포트는 화록(자원), 화권·화과(일·학습)만 근거로 씁니다. 화기는 해석에 넣지 않습니다."},
    {"term": "대운", "one_line": "10년 단위로 바뀌는 큰 흐름입니다.",
     "detail": "이 리포트는 출생 성향만 다루므로 대운·세운을 계산하거나 해석하지 않습니다. 시기 예측이 필요하면 별도 풀이가 필요합니다."},
    {"term": "기문국", "one_line": "출생 시각의 절기와 간지로 아홉 궁에 팔문·구성·팔신을 배치한 기문둔갑 판입니다.",
     "detail": "아홉 자리를 각각 궁이라고 해요. 태어난 날의 천간이 놓인 궁을 찾아 그곳의 문은 기질, 신은 관계를 읽는 데 써요."},
    {"term": "직부·직사", "one_line": "기문국에서 일의 방향을 이끄는 직부성(별)과 실행 흐름을 맡는 직사문(문)입니다.",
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


# Particle helpers: these names may or may not end in a batchim (사주 vs 점성술),
# so a fixed 는/와 glued onto them prints "서양 점성술는" or "‘일관성과 안정’와".
# A quoted label closes with ’, so the closing quote is skipped when looking at
# the final syllable.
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


def bazi_scope(pillars=None) -> str:
    """Counting scope from the pillars the calculation actually produced.

    A chart without a birth time has three pillars and six characters; saying
    "천간·지지 8글자" there would describe a chart that was never computed.
    """
    if not isinstance(pillars, int) or isinstance(pillars, bool) or not 1 <= pillars <= 4:
        return SCOPE["bazi"]
    words = {4: "8글자", 3: "6글자(시주 제외)", 2: "4글자(일·시주 제외)", 1: "2글자(월·일·시주 제외)"}
    return f"천간·지지 {words[pillars]} 기준, 지장간 제외"


def scopes_for(bazi_pillars=None) -> dict:
    scopes = dict(SCOPE)
    scopes["bazi"] = bazi_scope(bazi_pillars)
    return scopes


def glossary_for(bazi_pillars=None) -> list:
    """The glossary for the chart that was actually read (never a wider one)."""
    entries = [dict(item) for item in GLOSSARY]
    if not isinstance(bazi_pillars, int) or isinstance(bazi_pillars, bool) or bazi_pillars >= 4:
        return entries
    characters = f"{2 * bazi_pillars}글자"
    terms = {entry["term"]: entry for entry in entries}
    if "원국" in terms:
        terms["원국"]["one_line"] = "태어난 순간의 사주 기둥을 위아래 두 글자로 적은 표입니다."
        terms["원국"]["detail"] = ("년·월·일 세 기둥을 위아래 두 글자로 적은 표입니다. "
                                  "출생시각을 몰라 시주를 제외한 여섯 글자만 근거로 씁니다.")
    if "오행" in terms:
        terms["오행"]["detail"] = ("이 리포트의 개수는 천간과 지지의 글자를 센 값입니다. "
                                  f"출생시각을 몰라 시주를 제외한 {characters}를 세었습니다. "
                                  "지지 안에 숨은 글자(지장간)는 넣지 않습니다.")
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


def method_takeaway(claims_by_theme) -> str:
    """Summarize one named, available theme without selecting away other poles."""
    for theme_id, copy in CHAPTERS.items():
        claims = claims_by_theme.get(theme_id, [])
        poles = list(dict.fromkeys(c.get("pole") for c in claims
                                  if c.get("pole") in POLE_LABELS))
        if not poles:
            continue
        prefix = f"이번 {copy['title']} 풀이에서는 "
        if len(poles) == 1:
            return prefix + POLE_READING[theme_id][poles[0]]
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


def _system_names(claims, labels, pole=None) -> list:
    return [method_label(m, labels) for m in _system_keys(claims, pole)]


def _tie_makeup(claims, leaders, labels) -> str:
    """Say whether a tie came from one system or from several, using the claims only.

    One system reading several tied poles (e.g. 사주 with three equally frequent
    elements) is a different situation from two systems disagreeing, so the
    sentence counts the tied directions each system actually read.
    """
    per_system = [(method_label(m, labels), len([p for p in leaders if any(
        c.get("method") == m and c.get("pole") == p for c in claims)])) for m in _system_keys(claims)]
    per_system = [(name, n) for name, n in per_system if n]
    if len(per_system) == 1:
        name = per_system[0][0]
        return f"{count_word(len(leaders))} 방향 모두 {name} 안에서 나와요."
    if all(n == 1 for _, n in per_system) and len(per_system) == len(leaders):
        return f"{count_word(len(per_system))} 체계가 서로 다른 쪽을 봐요."
    listed = ", ".join(f"{name}에서 {COUNT_NOUN.get(n, str(n))}" for name, n in per_system)
    return listed + ("예요." if _particle(listed, "이", "") == "" else "이에요.")


def _theme_paragraphs(theme, claims, labels) -> list:
    """Attribute every reading to the systems that actually made it.

    The opening sentence names only the systems whose own claim is the most
    frequent pole. Systems that read the same theme another way (or a second
    way) keep their own sentence, so no perspective disappears from the body.
    """
    return [block["text"] for block in _theme_blocks(theme, claims, labels)]


def _theme_blocks(theme, claims, labels) -> list:
    """Same paragraphs as _theme_paragraphs, each tagged with the systems that wrote it."""
    theme_id = theme.get("id", "")
    title = CHAPTERS.get(theme_id, {}).get("title", theme.get("title", ""))
    readings = POLE_READING.get(theme_id, {})
    if not claims:
        return [system_block("이 주제는 지금 계산된 근거가 없어서 풀이하지 않았어요. 결론을 지어내지 않고 비워 둘게요.")]
    weights, order = _pole_weights(claims)
    leaders = [pole for pole in order if weights[pole] == max(weights.values())]
    primary = leaders[0] if len(leaders) == 1 else None
    paragraphs = []
    if primary:
        named = "·".join(_system_names(claims, labels, primary))
        paragraphs.append(system_block(f"{named}{_topic_particle(named)} {title}의 중심을 "
                          f"‘{POLE_LABELS[primary]}’ 쪽으로 봐요. {readings.get(primary, '')}".rstrip(),
                          _system_keys(claims, primary)))
    else:
        paragraphs.append(system_block(
            f"이 주제에서는 {count_word(len(leaders))} 방향이 같은 횟수로 나와서 하나만 대표로 고르지 않았어요. "
            f"{_tie_makeup(claims, leaders, labels)}",
            [m for pole in leaders for m in _system_keys(claims, pole)]))
        for pole in leaders:
            for key in _system_keys(claims, pole):
                name = method_label(key, labels)
                line = SYSTEM_READ.format(methods=_with_topic_particle(name), pole=POLE_LABELS[pole])
                reading = readings.get(pole, "")
                paragraphs.append(system_block(f"{line} {reading}".rstrip(), [key]))
        # Borrowed from the limits chapter: the reader, not the calculation, decides.
        paragraphs.append(system_block(f"{count_word(len(leaders))} 방향 중 어느 쪽이 내게 맞는지는 계산이 정해 주지 않아요. "
                          "아래 기록으로 직접 확인해 보세요."))
    first_caveat = True
    for pole in order:
        if pole in leaders:
            continue
        keys = _system_keys(claims, pole)
        if not keys:
            continue
        named = "·".join(method_label(m, labels) for m in keys)
        # 에서도 only when these systems also read the leading side.
        also = "에서도" if any(c.get("method") in keys and c.get("pole") in leaders for c in claims) else "으로"
        template = DIFFERENCE_FIRST if first_caveat else DIFFERENCE_NOTE
        paragraphs.append(system_block(
            template.format(methods=_with_topic_particle(named), pole=POLE_LABELS[pole], also=also), keys))
        first_caveat = False
    return paragraphs


def build_theme_chapters(themes, evidence, labels, scopes=None) -> list:
    """One readable chapter per theme, in the order the reader meets them."""
    scopes = scopes or SCOPE
    evidence_by_id = {fact["id"]: fact for fact in evidence}
    chapters = []
    number = 2  # chapter 1 is the introduction
    for theme in themes:
        copy = CHAPTERS.get(theme["id"], {})
        claims = theme.get("claims", [])
        leaders = dominant_poles(claims)
        pole = leaders[0] if len(leaders) == 1 else None
        # A tied theme has no single pole, so it carries the tie scene instead of
        # borrowing one side's example.
        key = pole or "tie"
        count = count_word(len(leaders))
        blocks = _theme_blocks(theme, claims, labels)
        practice = PRACTICES.get(theme["id"], {}).get(key, "").format(
            count=count, poles=_list_poles(leaders)
        ) if claims else ""
        if theme.get("differences"):
            poles = list(dict.fromkeys(c["pole"] for c in claims if c.get("pole") in POLE_LABELS))
            practice += (f" 해 본 뒤에는 {_list_poles(poles)} 중 어느 관점이 그 장면에 맞았는지도 "
                         "짧게 적어 보세요. 맞는 설명이 없으면 그렇게 남겨도 돼요.")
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
        paragraph_text += (f" {names}{_topic_particle(names)} 이번 계산에서 빠져서 "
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
