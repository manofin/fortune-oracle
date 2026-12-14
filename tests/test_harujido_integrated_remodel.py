"""Count distinct systems, verify directional chapter copy and lint every variant."""
from itertools import combinations, permutations

import pytest

from _harujido_copy import ACCIDENT, check_copy, check_narrative

from hermes_ext.harujido import reading_narrative as story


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
    assert block["basis_line"] == block["text"] and not block["practice"] and not block["tie_options"]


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
        assert "‘꾸준함’" in block["basis_line"]  # canonical runner-up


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
    for option, source in zip(tied["tie_options"], [ab, ba]):
        assert (option["reading"], option["practice"]) == (source["reading"], source["practice"])
        assert len(option["systems"]) == 2
        assert option["reading"] in tied["text"] and option["practice"] in tied["text"]


@pytest.mark.parametrize("top, first, second, cues", [
    ("structure", "initiative", "adaptation", ("새 방법", "조건이 바뀌어도")),
    ("reflection", "connection", "initiative", ("의견을 묻기", "시험해 보기")),
])
def test_contrast_selects_matching_behavior(top, first, second, cues):
    for other, expected, cue in [(second, first, cues[0]), (first, second, cues[1]), (None, first, cues[0])]:
        poles = [top] * 3
        if other:
            poles.append(other)
        block = summary(*poles)
        assert block["low_pole"] == expected and cue in block["reading"]
        assert f"‘{story.POLE_LABELS[expected]}’" in block["basis_line"].split(". ")[-1]
        assert block["basis_line"].endswith("1순위로 꼽은 체계는 없었어요.")
        if other:
            assert f"베딕 점성술(1개)은 ‘{story.POLE_LABELS[other]}’" in block["basis_line"]
    block = summary(top, top, top, first, second)
    assert f"베딕 점성술(1개)은 ‘{story.POLE_LABELS[first]}’" in block["basis_line"]
    assert f"기문둔갑(1개)은 ‘{story.POLE_LABELS[second]}’" in block["basis_line"]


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
    text = "\n".join(line for block in blocks for line in block)
    for line in text.splitlines():
        check_copy(line)
        check_narrative(line)
    for banned in story.POLE_LABELS:
        assert banned not in text
    for phrase in ("축", "비중", "쉬워요", "중심이고", "쪽으로 나와요"):
        assert text.count(phrase) <= 1

    forbidden = {
        "temperament": ("마감", "약속", "지출", "예산"),
        "relationships": ("도구", "절차", "과제", "예산"),
        "work": ("약속", "거절", "만남", "지출"),
        "resources": ("도구", "절차", "과제", "거절"),
    }
    for word in forbidden[theme]:
        assert word not in text
    for other in story.CHAPTERS.keys() - {theme}:
        other_blocks = [*story.SOLO_COPY[other].values(), *story.DIRECTIONAL_COPY[other].values()]
        assert set(text.splitlines()).isdisjoint(line for block in other_blocks for line in block)
