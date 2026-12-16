"""Count distinct systems, verify directional chapter copy and lint every variant."""
from collections import Counter
from itertools import combinations, permutations

import pytest

from integrated_invariants import BAD_PROSE
from _harujido_copy import ACCIDENT, check_copy, check_narrative

from hermes_ext.harujido import reading_narrative as story


FORBIDDEN = {
    "temperament": ("마감", "약속", "지출", "예산"),
    "relationships": ("도구", "절차", "과제", "예산"),
    "work": ("약속", "거절", "만남", "지출"),
    "resources": ("도구", "절차", "과제", "거절"),
}


def summary(*poles, repeat=None, theme="work"):
    claims = [{"method": method, "pole": pole, "id": str(i)}
              for i, (method, pole) in enumerate(zip(story.SYSTEM_IDS, poles))]
    if repeat is not None:
        claims.extend([claims[repeat]] * 3)
    chapter, = story.build_theme_chapters([{"id": theme, "title": theme, "claims": claims}],
                                          [], story.METHOD_LABELS)
    block = chapter["paragraph_blocks"][0]
    assert block["text"] == chapter["paragraphs"][0] and block["practice"] == chapter["practice"]
    return block


def test_empty_chapter_has_no_verdict_or_action():
    block = summary()
    assert block["mode"] is None and block["systems"] == []
    assert block["headline"] == "계산 근거 없음" and not block["contrast_note"]
    assert block["basis_detail"] == block["basis_line"] == block["text"] and not block["practice"] and not block["tie_options"]


def test_relationship_practices_address_contact_conversation_or_plans():
    # Tie options reuse the directional pairs, with a separate prompt above them.
    theme = "relationships"
    tied = summary(*story.POLE_LABELS, theme=theme)
    practices = [tied["practice"]]
    for table in (story.SOLO_COPY, story.DIRECTIONAL_COPY):
        practices.extend(action for _, action in table[theme].values())
    for practice in practices:
        assert any(word in practice for word in ("연락", "대화", "약속")), practice


@pytest.mark.parametrize("theme", story.CHAPTERS)
def test_scene_asks_about_each_supported_choice_without_inventing_another(theme):
    voices = story.SCENES[theme]
    for size in range(1, len(voices) + 1):
        for poles in combinations(voices, size):
            block = summary(*poles, theme=theme)
            scene = story._scene(theme, block)
            assert scene.count("“") == scene.count("”") == size
            assert [p for p, line in voices.items() if f"“{line}”" in scene] == list(poles)
            assert scene.endswith("했나요?")
            if size > 1:
                split = dict(mode="split", tie_options=[], split_poles=list(poles))
                assert story._scene(theme, split) == scene


@pytest.mark.parametrize("poles, mode", [
    (("initiative", "initiative", "connection", "reflection", "structure"), "pair"),
    (("initiative", "initiative", "initiative", "connection", "structure"), "solo"),
    (("initiative", "initiative", "connection", "structure"), "pair"),
    (("initiative", "initiative", "connection"), "solo"),
    (("initiative", "connection"), "tie"),
    (tuple(story.POLE_LABELS), "tie"),
])
def test_solo_threshold_and_tied_runners(poles, mode):
    block = summary(*poles)
    assert block["mode"] == mode
    if len(set(poles)) == 5:
        assert [o["pole"] for o in block["tie_options"]] == list(story.POLE_LABELS)
    if mode == "pair":
        assert (block["reading"], block["practice"]) == story.DIRECTIONAL_COPY["work"]["initiative", "structure"]
        assert block["basis_line"] == f"{len(poles)}개 체계 중 2개가 새 시도"
        assert "‘꾸준함’" in block["basis_detail"]  # canonical runner-up


@pytest.mark.parametrize("a,b", list(combinations(story.POLE_LABELS, 2)))
@pytest.mark.parametrize("theme", story.CHAPTERS)
def test_directional_pairs_and_repeated_claims_in_ties(theme, a, b):
    ab = summary(a, a, a, b, b, theme=theme)
    ba = summary(a, a, b, b, b, theme=theme)
    assert ab["mode"] == ba["mode"] == "pair"
    assert (ab["reading"], ab["practice"]) == story.DIRECTIONAL_COPY[theme][a, b]
    assert (ba["reading"], ba["practice"]) == story.DIRECTIONAL_COPY[theme][b, a]
    assert ab["reading"] != ba["reading"]
    assert ab["practice"] != ba["practice"]
    # Repeating a claim cannot change the count, order or examples for a tie.
    tied = summary(a, a, b, b, repeat=2, theme=theme)
    assert tied["mode"] == "tie"
    assert tied == summary(a, a, b, b, theme=theme)
    assert [o["pole"] for o in tied["tie_options"]] == [a, b]
    assert not tied["basis_line"]
    assert tied["reading"].endswith("반반으로 나왔어요.")
    assert tied["practice"] == story.TIE_SELF_CHECK[theme][a, b]
    for option, source in zip(tied["tie_options"], [ab, ba]):
        assert (option["reading"], option["practice"]) == (source["reading"], source["practice"])
        assert len(option["systems"]) == 2
        assert option["reading"] not in tied["text"] and option["practice"] not in tied["text"]


@pytest.mark.parametrize("top, first, second, cues", [
    ("structure", "initiative", "adaptation", ("하던 문제", "제출 조건이 바뀌어도")),
    ("reflection", "connection", "initiative", ("의견을 묻기", "시험해 보기")),
])
def test_contrast_selects_matching_behavior(top, first, second, cues):
    for other, expected, cue in [(second, first, cues[0]), (first, second, cues[1]), (None, first, cues[0])]:
        poles = [top] * 3
        if other:
            poles.append(other)
        block = summary(*poles)
        assert block["low_pole"] == expected and cue in block["reading"]
        assert f"‘{story.POLE_LABELS[expected]}’" in block["basis_detail"].split(". ")[-1]
        assert block["basis_detail"].endswith("1순위로 꼽은 체계는 없었어요.")
        if other:
            assert f"베딕 점성술(1개)은 ‘{story.POLE_LABELS[other]}’" in block["basis_detail"]
    block = summary(top, top, top, first, second)
    assert f"베딕 점성술(1개)은 ‘{story.POLE_LABELS[first]}’" in block["basis_detail"]
    assert f"기문둔갑(1개)은 ‘{story.POLE_LABELS[second]}’" in block["basis_detail"]


@pytest.mark.parametrize("word, banned", [
    ("사고방식", False), ("사고력", False), ("사고수", True), ("사고가", True),
    ("사고 유형", True), ("교통사고", True),
])
def test_accident_guard(word, banned):
    assert bool(ACCIDENT.search(word)) == banned


@pytest.mark.parametrize("theme", story.CHAPTERS)
def test_reviewed_copy_inventory(theme):
    assert len(story.SOLO_COPY[theme]) == 7
    assert set(story.DIRECTIONAL_COPY[theme]) == set(permutations(story.POLE_LABELS, 2))
    blocks = [*story.SOLO_COPY[theme].values(), *story.DIRECTIONAL_COPY[theme].values()]
    assert len({practice for _, practice in blocks}) == 25
    for reading, _ in blocks:
        assert reading.endswith("요.") and not reading.endswith("?"), reading
        assert "?" not in reading and reading.count(".") == 1, reading
    text = "\n".join(line for block in blocks for line in block)
    for line in text.splitlines():
        check_copy(line)
        check_narrative(line)
    for banned in (*story.POLE_LABELS, *story.POLE_LABELS.values()):
        assert banned not in text
    for phrase in ("축", "비중", "쉬워요", "중심이고", "쪽으로 나와요"):
        assert text.count(phrase) <= 1

    for word in FORBIDDEN[theme]:
        assert word not in text
    for other in story.CHAPTERS.keys() - {theme}:
        other_blocks = [*story.SOLO_COPY[other].values(), *story.DIRECTIONAL_COPY[other].values()]
        assert set(text.splitlines()).isdisjoint(line for block in other_blocks for line in block)


def test_declarative_endings_stay_single_sentence_and_varied():
    all_readings = [
        line
        for table in (story.SOLO_COPY, story.DIRECTIONAL_COPY)
        for entries in table.values()
        for line, _ in entries.values()
    ]
    assert len(all_readings) == 108
    assert all("?" not in line and line.endswith("요.") and line.count(".") == 1 for line in all_readings)
    assert sum(line.endswith(("편이에요.", "쪽이에요.")) for line in all_readings) <= 20

    for pole in story.POLE_LABELS:
        solo_readings = [
            line for theme in story.CHAPTERS
            for (top, _), (line, _) in story.SOLO_COPY[theme].items()
            if top == pole
        ]
        assert Counter(line.split()[-1] for line in solo_readings).most_common(1)[0][1] <= 2

        dir_readings = [
            line for theme in story.CHAPTERS
            for (top, _), (line, _) in story.DIRECTIONAL_COPY[theme].items()
            if top == pole
        ]
        assert Counter(line.split()[-1] for line in dir_readings).most_common(1)[0][1] <= 4


@pytest.mark.parametrize("poles, expected_headline, expected_basis", [
    (("adaptation",), "유연함", "사주 1개 체계가 유연함"),
    (("adaptation", ("initiative", "structure")), "갈림", "2개 체계 중 1개가 유연함"),
    (("adaptation", "adaptation"), "유연함", "2개 체계 중 2개가 유연함"),
    (("adaptation", "adaptation", "initiative"), "유연함", "3개 체계 중 2개가 유연함"),
    (("adaptation", ("initiative", "structure"), ("connection", "reflection")), "갈림", "3개 체계 중 1개가 유연함"),
    (("adaptation", "adaptation", "initiative", "structure"), "갈림", "4개 체계 중 2개가 유연함"),
    (("adaptation", "adaptation", "adaptation", "initiative"), "유연함", "4개 체계 중 3개가 유연함"),
    (("adaptation", "adaptation", "initiative", "structure", "connection"), "갈림", "5개 체계 중 2개가 유연함"),
    (("adaptation", "adaptation", "adaptation", "initiative", "structure"), "유연함", "5개 체계 중 3개가 유연함"),
])
def test_strict_majority_headline_and_basis_line(poles, expected_headline, expected_basis):
    claims = [
        {"method": method, "pole": pole, "id": f"{i}-{pole}"}
        for i, (method, vote) in enumerate(zip(story.SYSTEM_IDS, poles))
        for pole in ((vote,) if isinstance(vote, str) else vote)
    ]
    chapter, = story.build_theme_chapters([{"id": "temperament", "title": "temperament", "claims": claims}],
                                          [], story.METHOD_LABELS)
    block = chapter["paragraph_blocks"][0]
    assert block["headline"] == expected_headline
    assert chapter["question"] == f"선택 앞에서: {expected_headline}"
    assert block["basis_line"] == expected_basis
    assert "갈림" not in block["basis_line"]

def test_tie_self_check_inventory():
    assert set(story.TIE_SELF_CHECK) == set(story.CHAPTERS)
    entries = []
    for theme, prompts in story.TIE_SELF_CHECK.items():
        assert list(prompts) == list(combinations(story.POLE_LABELS, 2))
        for prompt in prompts.values():
            check_copy(prompt)
            check_narrative(prompt)
            assert not BAD_PROSE.search(prompt) and "—" not in prompt and "–" not in prompt
            assert prompt.count(".") == 2 and prompt.endswith("그 답이 이 장의 결과예요.")
            assert not any(word in prompt for word in (*FORBIDDEN[theme], *story.POLE_LABELS.values()))
            if theme == "relationships":
                assert any(word in prompt for word in ("연락", "대화", "약속"))
        entries.extend(prompts.values())
    assert len(set(entries)) == 40


def pop_themes():
    votes = {
        "temperament": ("adaptation", "initiative", "adaptation", "connection", "reflection"),
        "relationships": ("structure", ("connection", "adaptation"), "adaptation", "structure", "adaptation"),
        "work": ("structure", "initiative", "structure", "reflection", "structure"),
        "resources": ("adaptation", "reflection", "adaptation", "initiative", "adaptation"),
    }
    return [
        dict(id=theme, title=story.CHAPTERS[theme]["title"], claims=[
            dict(id=f"{theme}-{method}-{pole}", method=method, pole=pole)
            for method, vote in zip(story.SYSTEM_IDS, poll, strict=True)
            for pole in ((vote,) if isinstance(vote, str) else vote)
        ])
        for theme, poll in votes.items()
    ]


def test_pop_pattern_has_one_outlier_and_a_tied_relationship_chapter():
    methods = [dict(method=method, label=label, used_in_reading=True, status="ready",
                    reason="계산된 출생 자료를 해석에 사용했어요.", calculation_basis="출생 자료를 사용했어요.")
               for method, label in story.METHOD_LABELS.items()]
    chapters = story.build_chapters(pop_themes(), methods, [], [], story.METHOD_LABELS, reader_name="Pop")
    lead = story.build_lead(chapters, "Pop")
    assert lead["kicker"] == "Pop님의 한 줄 요약"
    assert lead["conclusion"] == "평소엔 상황에 맞춰 움직이고, 맡은 일 앞에서는 끝까지 가는 사람."
    assert lead["analogy"] == "Pop님의 기질은 5개 중 2개가 유연함, 돈과 시간은 5개 중 3개가 유연함, 일과 공부는 5개 중 3개가 꾸준함을 짚었어요. 관계는 체계마다 의견이 갈렸어요."
    assert lead["pole"] is None and lead["poles"] == []
    intro, temperament, relationships, work, resources = chapters[:5]
    assert intro["title"] == intro["question"] == "이 리포트 읽는 법"
    assert intro["paragraphs"] == ["네 장면에서 Pop님이 어떻게 움직이는지 다섯 체계로 봤어요."]
    assert intro["closing"] == "전통 해석은 참고용이에요. 맞는 장만 가져가도 돼요."
    summaries = [chapter["paragraph_blocks"][0] for chapter in chapters[1:5]]
    assert [chapter["question"] for chapter in (temperament, relationships, work, resources)] == [
        "선택 앞에서: 갈림", "관계: 체계마다 갈림", "일과 공부: 꾸준함", "돈과 시간: 유연함",
    ]
    assert [block["basis_line"] for block in summaries] == [
        "5개 체계 중 2개가 유연함", "", "5개 체계 중 3개가 꾸준함", "5개 체계 중 3개가 유연함",
    ]
    assert [block["contrast_note"] for block in summaries] == [
        "", "", "다른 장면에선 유연한데, 여기서만 달라져요.", "",
    ]
    assert summaries[2]["text"].startswith(summaries[2]["contrast_note"] + " ")
    assert relationships["paragraphs"][0] == "약속을 지키는 쪽(꾸준함)과 사정에 맞추는 쪽(유연함)이 반반으로 나왔어요."
    assert relationships["practice"] == (
        "최근 약속이 틀어졌을 때 원래 날을 지키자고 했는지, 다른 날을 찾았는지 떠올려 보세요. "
        "그 답이 이 장의 결과예요."
    )
