"""Long-form reading story built from already computed natal claims.

This module only arranges text. It never calculates a chart, never reads a
profile and never invents an event. Every sentence here is either

* a statement about what the rule engine read (with its counting scope), or
* a conditional everyday example (``혹시 요즘 …라면``) that the reader may
  recognise or discard, or
* an action/comfort suggestion attached to that chapter.

The vocabulary is a versioned interpretation policy, not a measurement. The
same honesty rules as ``integrated_report`` apply: no certainty words such as
"반드시" or "100%", no forecast of events, and the counting scope (eight
characters, no hidden stems) is stated in the sentence that uses it.
"""
from __future__ import annotations

POLE_LABELS = {
    "initiative": "표현과 새로운 시도",
    "structure": "일관성과 안정",
    "connection": "교류와 조율",
    "reflection": "내면 탐색과 숙고",
    "adaptation": "학습과 유연한 전환",
}
METHOD_LABELS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술"}

# One-line conclusion and one easy image for the dominant theme of the chart.
POLE_LEAD = {
    "initiative": {
        "conclusion": "당신은 가만히 있는 것보다 작게라도 움직이며 배우는 쪽에 가깝습니다.",
        "analogy": "봄의 새순이 흙을 밀고 올라오듯, 시작한 일이 방향을 알려 주는 방식입니다.",
    },
    "structure": {
        "conclusion": "당신의 중심에는 흔들리지 않으려는 기준과 꾸준함이 있습니다.",
        "analogy": "매일 같은 자리에 놓인 물그릇처럼, 반복이 쌓여 단단해지는 쪽입니다.",
    },
    "connection": {
        "conclusion": "당신은 사람과 주고받는 온도에서 힘을 얻는 쪽입니다.",
        "analogy": "여러 등불이 서로의 밤을 밝히듯, 곁에 있는 사람과 함께 밝아지는 방식입니다.",
    },
    "reflection": {
        "conclusion": "당신은 빠르게 답하기보다 조용히 살피고 깊이 생각하는 힘을 가진 쪽입니다.",
        "analogy": "겨울의 작은 등불처럼, 크게 타오르기보다 오래 곁을 비추는 방식입니다.",
    },
    "adaptation": {
        "conclusion": "당신은 상황이 바뀌면 배우고 방향을 트는 데 강점이 있는 쪽입니다.",
        "analogy": "계절에 따라 물길을 바꾸는 강처럼, 흐름을 읽고 모양을 바꾸는 방식입니다.",
    },
}

NEUTRAL_LEAD = {
    "conclusion": "지금은 한 줄로 단정하기보다, 계산된 근거와 한계를 함께 보는 편이 맞습니다.",
    "analogy": "지도 없이 걷기보다, 지금 아는 길부터 표시해 두는 쪽입니다.",
}

# Chapter copy. The question form is what a reader actually asks before reading.
CHAPTERS = {
    "temperament": {
        "title": "기질",
        "question": "내 성향은 타고난 건지, 환경이 만든 건지",
        "scene": ("혹시 요즘 사람이 많은 자리에서 기운이 빠지거나, 반대로 혼자 있는 시간이 길어지면 "
                  "답답해진다면? 그 차이는 성격의 좋고 나쁨이 아니라, 어떤 환경에서 내 방식이 편해지는지의 문제일 수 있습니다."),
        "practice": ("오늘 한 번, 내가 편했던 순간과 불편했던 순간을 한 줄씩 적어 보세요. "
                     "성향은 고쳐야 할 결함이 아니라, 나에게 맞는 자리를 고르는 기준입니다."),
        "closing": "설명보다 오늘 편했던 장면 하나가 더 정확한 단서입니다.",
    },
    "relationships": {
        "title": "관계",
        "question": "가까워지는 방식에도 나만의 속도가 있을까요",
        "scene": ("혹시 요즘 연락을 기다리다가 먼저 보내지 못했거나, 반대로 답장이 늦어지는 친구에게 "
                  "서운함을 삼킨 적이 있다면? 관계의 장면은 그 속도를 돌아보자는 제안입니다."),
        "practice": ("다음 대화에서 한 번만, 상대가 중요하게 보는 점을 물어보세요. "
                     "내 방식을 설명하기 전에 상대의 기준을 듣는 것만으로도 대화의 온도가 달라집니다."),
        "closing": "가까움은 한 번에 정해지지 않고, 작은 확인이 쌓여 만들어집니다.",
    },
    "work": {
        "title": "일·학습",
        "question": "일이 잘 풀리는 사람은 뭐가 다를까요",
        "scene": ("혹시 요즘 해야 할 일은 많은데 시작이 자꾸 밀리거나, 반대로 일을 벌여 놓고 "
                  "마무리에서 지친다면? 이 장은 나에게 맞는 일의 리듬을 살펴봅니다."),
        "practice": ("이번 주 과제 하나에만 이 리듬을 시험해 보세요. 잘 맞으면 다음 과제에도 그대로 써 보고, "
                     "맞지 않으면 방법을 바꾸는 것으로 충분합니다."),
        "closing": "잘 맞는 방식은 재능보다 먼저, 반복해 본 경험에서 드러납니다.",
    },
    "resources": {
        "title": "자원 관리",
        "question": "돈과 시간은 어디로 새고 있을까요",
        "scene": ("혹시 요즘 월급은 그대로인데 통장은 비어 있고, 쉬는 날에도 해야 할 일이 머릿속을 "
                  "떠나지 않는다면? 이 장은 시간과 에너지를 어디에 쓰는지 돌아보게 합니다."),
        "practice": ("이번 주에 한 번, 시간과 돈을 쓴 곳을 세어 보세요. 줄일 것 하나를 정하는 것보다, "
                     "지금 남아 있는 것 하나를 알아차리는 편이 오래 갑니다."),
        "closing": "아끼는 것보다 먼저, 어디에 쓰고 있는지 아는 것이 출발점입니다.",
    },
}

# Plain reading for each theme and pole. Everyday words, no jargon first.
POLE_READING = {
    "temperament": {
        "initiative": "새로운 자리나 처음 해 보는 일에서 오히려 기운이 살아나는 편입니다.",
        "structure": "한 번 정한 규칙을 지키며 오래 해 온 일에서 안정감을 얻는 편입니다.",
        "connection": "사람과 이야기를 나누고 조율할 때 내 장점이 드러나는 편입니다.",
        "reflection": "혼자 정리하는 시간이 있어야 다음 걸음이 편해지는 편입니다.",
        "adaptation": "상황이 바뀌어도 배우면서 자리를 잡아 가는 편입니다.",
    },
    "relationships": {
        "initiative": "마음이 있으면 먼저 말을 꺼내는 쪽이 관계를 풀어 가기 쉽다고 봤습니다.",
        "structure": "약속과 반복되는 자리가 관계를 오래 붙잡아 준다고 봤습니다.",
        "connection": "상대의 말을 듣고 맞춰 주는 데서 관계의 만족을 얻는 편입니다.",
        "reflection": "관계에서도 혼자 정리할 시간이 필요한 편입니다.",
        "adaptation": "상대에 맞춰 방식을 바꾸는 것이 어렵지 않은 편입니다.",
    },
    "work": {
        "initiative": "새로운 일을 먼저 시작할 때 추진력이 살아나는 편입니다.",
        "structure": "정해진 절차를 지키며 끝까지 마무리할 때 성과가 남는 편입니다.",
        "connection": "함께 일하고 피드백을 주고받을 때 더 나아지는 편입니다.",
        "reflection": "혼자 몰입하는 시간이 있어야 깊어지는 일에 맞는 편입니다.",
        "adaptation": "일이 바뀌어도 빨리 익혀 자리를 잡는 편입니다.",
    },
    "resources": {
        "initiative": "새로운 시도에 시간을 쓸 때 덜 지치는 편입니다.",
        "structure": "정해진 계획 안에서 쓸 때 마음이 놓이는 편입니다.",
        "connection": "사람과 나누는 데 쓰는 시간이 아깝지 않은 편입니다.",
        "reflection": "혼자 회복하는 시간을 확보해야 다음 지출이 줄어드는 편입니다.",
        "adaptation": "상황에 따라 계획을 바꾸는 쪽이 답답하지 않은 편입니다.",
    },
}

# The full caveat is explained once; later chapters keep the note to one line.
DIFFERENCE_NOTE = "{methods}는 ‘{pole}’ 쪽도 함께 봅니다."
DIFFERENCE_FIRST = ("{methods}는 ‘{pole}’ 쪽도 함께 보라고 합니다. 둘 중 하나를 고르라는 뜻이 아니라, "
                    "상황에 따라 어느 쪽이 더 편한지 살펴보라는 신호입니다.")

# Counting scope, stated in the sentence that uses the value.
SCOPE = {
    "bazi": "천간·지지 8글자 기준이며 지장간은 세지 않았습니다",
    "ziwei": "명궁과 사화(화록·화권·화과) 배치 기준입니다",
    "western": "열대황도 별자리 기준입니다",
    "vedic": "항성황도 라시 기준입니다",
}
PERIOD_NOTE = "대운·세운은 이 성향 풀이에 쓰지 않았습니다."

BOUNDARY = (
    {"label": "입력", "text": "생년월일·출생시각·시간대처럼 내가 직접 넣은 항목"},
    {"label": "계산", "text": "사주 팔자, 자미두수 명반처럼 계산 엔진이 만든 값"},
    {"label": "해석", "text": "그 값에 붙인 성향 주제와 제안 — 내가 가져갈지 정하는 문장"},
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
)

LIMIT_CLOSING = "읽고 나서 마음에 남는 문장 하나만 가져가세요. 나머지는 내 판단의 몫으로 남겨 둡니다."


def method_label(method: str, labels) -> str:
    return labels.get(method, method)


def _topic_particle(word: str) -> str:
    """Pick 은/는 by the final Hangul syllable; a safe join for lists of names."""
    final = word[-1:] or ""
    if "가" <= final <= "힣":
        return "은" if (ord(final) - 0xAC00) % 28 else "는"
    return "은"


def term_lookup():
    return {item["term"]: item for item in GLOSSARY}


def _scope_suffix(method: str) -> str:
    return f"({SCOPE[method]})" if method in SCOPE else ""


def _pole_weights(claims):
    weights, order = {}, []
    for claim in claims:
        pole = claim.get("pole")
        if pole not in POLE_LABELS:
            continue
        if pole not in weights:
            weights[pole], _ = 0, order.append(pole)
        weights[pole] += 1
    return weights, order


def dominant_pole(claims) -> str | None:
    weights, order = _pole_weights(claims)
    if not weights:
        return None
    return max(order, key=lambda pole: (weights[pole], -order.index(pole)))


def build_lead(claims) -> dict:
    pole = dominant_pole(claims)
    story = POLE_LEAD.get(pole, NEUTRAL_LEAD) if claims else NEUTRAL_LEAD
    return {"pole": pole, "conclusion": story["conclusion"], "analogy": story["analogy"],
            "boundary": [dict(item) for item in BOUNDARY]}


def _evidence_for(theme, evidence_by_id):
    rows = []
    seen = set()
    for claim in theme.get("claims", []):
        for evidence_id in claim.get("evidence_ids", []):
            fact = evidence_by_id.get(evidence_id)
            key = (fact["label"], fact["value"]) if fact else None
            if fact and key not in seen:
                seen.add(key)
                rows.append(fact)
    return rows


def _basis_sentence(theme, evidence_by_id, labels) -> str:
    facts = _evidence_for(theme, evidence_by_id)
    if not facts:
        return ""
    parts, seen = [], set()
    for fact in facts:
        method = fact["method"]
        if fact["id"] in seen:
            continue
        seen.add(fact["id"])
        parts.append(f"{method_label(method, labels)} {fact['label']} {fact['value']}")
    scopes = []
    for method in ("bazi", "ziwei", "western", "vedic"):
        if any(fact["method"] == method for fact in facts) and method in SCOPE:
            scopes.append(SCOPE[method])
    scope = " / ".join(dict.fromkeys(scopes))
    text = ", ".join(parts[:3])
    if len(parts) > 3:
        text += f" 외 {len(parts) - 3}개"
    return text + (f"입니다. {scope}." if scope else "입니다.")


def _why(theme, evidence_by_id, labels) -> dict:
    positions = [f"{method_label(fact['method'], labels)} · {fact['label']}: {fact['value']}"
                 for fact in _evidence_for(theme, evidence_by_id)]
    rules = []
    for claim in theme.get("claims", []):
        rule = claim.get("rule_id")
        if isinstance(rule, str) and rule not in rules:
            rules.append(rule)
    return {"positions": positions[:8], "rules": rules[:8], "period": PERIOD_NOTE,
            "scope": " · ".join(dict.fromkeys(SCOPE[fact["method"]] for fact in _evidence_for(theme, evidence_by_id)
                                              if fact["method"] in SCOPE)) or "계산 범위 정보가 없습니다."}


def build_theme_chapters(themes, decisions, evidence, labels) -> list:
    """One readable chapter per theme, in the order the reader meets them."""
    evidence_by_id = {fact["id"]: fact for fact in evidence}
    chapters = []
    explained = False
    number = 2  # chapter 1 is the introduction
    for theme in themes:
        copy = CHAPTERS.get(theme["id"], {})
        claims = theme.get("claims", [])
        paragraphs = []
        if claims:
            weights, order = _pole_weights(claims)
            primary = dominant_pole(claims)
            methods = [method_label(m, labels) for m in ("bazi", "ziwei", "western", "vedic")
                       if any(c["method"] == m for c in claims)]
            paragraphs.append(f"{'·'.join(methods)}에서 {copy.get('title', theme['title'])}의 중심을 "
                              f"‘{POLE_LABELS[primary]}’ 쪽으로 읽었습니다. "
                              f"{POLE_READING[theme['id']][primary]}")
            others = [pole for pole in order if pole != primary]
            if others and theme.get("differences"):
                other = others[0]
                other_methods = [method_label(m, labels) for m in ("bazi", "ziwei", "western", "vedic")
                                 if any(c["method"] == m and c.get("pole") == other for c in claims)]
                if other_methods:
                    template = DIFFERENCE_FIRST if not explained else DIFFERENCE_NOTE
                    paragraphs.append(template.format(methods="·".join(other_methods),
                                                      pole=POLE_LABELS[other]))
                    explained = True
        else:
            paragraphs.append("이 주제는 지금 계산된 근거가 없어 해석하지 않았습니다. "
                              "결론을 지어내지 않고 비워 둡니다.")
        chapters.append({
            "id": theme["id"], "group": "themes", "number": number,
            "title": copy.get("title", theme["title"]),
            "question": copy.get("question", theme["title"]),
            "basis": _basis_sentence(theme, evidence_by_id, labels),
            "paragraphs": paragraphs,
            "scene": copy.get("scene", "") if claims else "",
            "practice": copy.get("practice", "") if claims else "",
            "closing": copy.get("closing", "") if claims else "",
            "claim_ids": [claim["id"] for claim in claims],
            "why": _why(theme, evidence_by_id, labels),
        })
        number += 1
    return chapters


def build_intro_chapter(lead, used_methods, excluded_methods) -> dict:
    paragraph = lead["conclusion"]
    used = "·".join(used_methods) if used_methods else ""
    paragraph_text = (f"이 리포트는 {used}의 계산값을 성향 주제로 옮긴 글입니다. "
                      if used_methods else "이 리포트는 계산된 체계가 없어 성향을 단정하지 않습니다. ")
    if excluded_methods:
        names = ", ".join(excluded_methods)
        paragraph_text += f"{names}{_topic_particle(excluded_methods[-1])} 이번 계산에서 제외되어 결론에 넣지 않았습니다."
    paragraph_text += " 계산과 해석 사이의 경계는 아래 세 줄로 구분해 두었습니다."
    intro = {
        "id": "intro", "group": "start", "number": 1, "title": "한 줄 결론",
        "question": "이 리포트, 어디서부터 읽으면 좋을까요",
        "basis": "", "paragraphs": [paragraph_text],
        "scene": "", "practice": "", "closing": "결론이 맞지 않다고 느껴지면, 그 느낌부터 근거로 삼아도 괜찮습니다.",
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "이 장은 요약이며, 계산 범위는 각 장의 근거에 적었습니다."},
    }
    return intro


def build_basis_chapter(methods, number) -> dict:
    paragraphs = []
    for method in methods:
        if method["used_in_reading"]:
            paragraphs.append(f"{method['label']}: {method['calculation_basis']}")
        else:
            paragraphs.append(f"{method['label']}: {method['reason']}")
    return {
        "id": "basis", "group": "close", "number": number, "title": "계산 근거", "question": "이 결론은 무엇을 보고 내렸나요",
        "basis": "", "paragraphs": paragraphs, "scene": "", "practice": "",
        "closing": "숫자와 글자는 계산값이고, 그 위에 붙은 문장은 해석 규칙입니다.",
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "체계마다 역법과 황도 기준이 달라 같은 장면도 다르게 읽힐 수 있습니다."},
    }


def build_limit_chapter(limitations, number) -> dict:
    return {
        "id": "limits", "group": "close", "number": number, "title": "읽기 전에 알아둘 점",
        "question": "어디까지 믿고, 어디부터 내 판단일까요",
        "basis": "", "paragraphs": list(limitations), "scene": "", "practice": "", "closing": LIMIT_CLOSING,
        "claim_ids": [], "why": {"positions": [], "rules": [], "period": PERIOD_NOTE,
                                 "scope": "이 리포트는 오늘의 운세나 사건 시기를 계산하지 않습니다."},
    }


def build_chapters(themes, methods, evidence, limitations, labels) -> list:
    lead = build_lead([claim for theme in themes for claim in theme.get("claims", [])])
    used = [method["label"] for method in methods if method["used_in_reading"]]
    excluded = [method["label"] for method in methods if not method["used_in_reading"]]
    chapters = [build_intro_chapter(lead, used, excluded)]
    chapters.extend(build_theme_chapters(themes, None, evidence, labels))
    chapters.append(build_basis_chapter(methods, len(chapters) + 1))
    chapters.append(build_limit_chapter(limitations, len(chapters) + 1))
    return chapters


def render_story(report) -> str:
    """Plain-text version of the story, in the order a person reads it."""
    lead = report.get("lead") or {}
    lines = [report["title"], "출생 성향 · 계산 근거가 연결된 성찰용 해석", ""]
    if lead.get("conclusion"):
        lines.append(f"한 줄 결론: {lead['conclusion']}")
    if lead.get("analogy"):
        lines.append(lead["analogy"])
    for item in lead.get("boundary", []):
        lines.append(f"{item['label']}: {item['text']}")
    for chapter in report.get("chapters", []):
        lines.extend(["", f"{chapter['number']}. {chapter['question']}"])
        if chapter.get("basis"):
            lines.append(f"원국 근거 — {chapter['basis']}")
        lines.extend(chapter.get("paragraphs", []))
        if chapter.get("scene"):
            lines.append(f"생활 장면 예시 — {chapter['scene']}")
        if chapter.get("practice"):
            lines.append(f"해볼 일 — {chapter['practice']}")
        if chapter.get("closing"):
            lines.append(chapter["closing"])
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
        lines.extend(["", "읽기 전에 알아둘 점", *report.get("limitations", [])])
    return "\n".join(lines)


def report_method_label(method: str) -> str:
    return METHOD_LABELS.get(method, method)
