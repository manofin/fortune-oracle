"""Count distinct systems, verify directional chapter copy and lint every variant."""
from itertools import combinations, permutations
import re

import pytest

from hermes_ext.fortune_oracle import reading_narrative as story


def summary(*poles, repeat=None):
    claims = [{"method": method, "pole": pole, "id": str(i)}
              for i, (method, pole) in enumerate(zip(story.SYSTEM_IDS, poles))]
    if repeat is not None:
        claims.extend([claims[repeat]] * 3)
    chapter, = story.build_theme_chapters([{"id": "work", "title": "일", "claims": claims}],
                                          [], story.METHOD_LABELS)
    block = chapter["paragraph_blocks"][0]
    assert block["text"] == chapter["paragraphs"][0] and block["practice"] == chapter["practice"]
    return block


def test_empty_chapter_has_no_verdict_or_action():
    block = summary()
    assert block["mode"] is None and block["systems"] == []
    assert block["basis_line"] == block["text"] and not block["practice"] and not block["tie_options"]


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
        assert "‘꾸준함’을 1순위로" in block["basis_line"]  # canonical runner-up


@pytest.mark.parametrize("a,b", list(combinations(story.POLE_LABELS, 2)))
def test_directional_pairs_and_weighted_ties(a, b):
    ab = summary(a, a, a, b, b)
    ba = summary(a, a, b, b, b)
    assert ab["mode"] == ba["mode"] == "pair"
    assert ab["reading"] != ba["reading"]
    assert ab["practice"] != ba["practice"]
    # Repeated claims rank B first, but leave its distinct-system count at two.
    tied = summary(a, a, b, b, repeat=2)
    assert tied["mode"] == "tie"
    assert [o["pole"] for o in tied["tie_options"]] == [b, a]
    for option, source in zip(tied["tie_options"], [ba, ab]):
        assert (option["reading"], option["practice"]) == (source["reading"], source["practice"])
        assert len(option["systems"]) == 2
        assert option["reading"] in tied["text"] and option["practice"] in tied["text"]


@pytest.mark.parametrize("top, first, second, cues", [
    ("structure", "initiative", "adaptation", ("새 방법", "조건이 바뀌어도")),
    ("reflection", "connection", "initiative", ("의견을 묻기", "시험해 볼")),
])
def test_contrast_selects_matching_behavior(top, first, second, cues):
    for other, expected, cue in [(second, first, cues[0]), (first, second, cues[1]), (None, first, cues[0])]:
        poles = [top] * 3
        if other:
            poles.append(other)
        block = summary(*poles)
        assert block["low_pole"] == expected and cue in block["reading"]
        assert f"‘{story.POLE_LABELS[expected]}’" in block["basis_line"].split(". ")[1]
        assert block["basis_line"].endswith("1순위로 꼽은 체계는 없었어요.")
    block = summary(top, top, top, first, second)
    assert block["basis_line"].endswith("1개(베딕 점성술)로 적었어요.")


ACCIDENT = re.compile(r"(?:교통사고|(?<![가-힣])사고(?=수|[가를는로의에도]|\s|[^\w]|$))")


@pytest.mark.parametrize("word, banned", [
    ("사고방식", False), ("사고력", False), ("사고수", True), ("사고가", True),
    ("사고 유형", True), ("교통사고", True),
])
def test_accident_guard(word, banned):
    assert bool(ACCIDENT.search(word)) == banned


def test_reviewed_copy_inventory():
    assert len(story.SOLO_COPY) == 7
    assert set(story.DIRECTIONAL_COPY) == set(permutations(story.POLE_LABELS, 2))
    blocks = [*story.SOLO_COPY.values(), *story.DIRECTIONAL_COPY.values()]
    assert len({practice for _, practice in blocks}) == 25
    text = "\n".join(line for block in blocks for line in block)
    for banned in ("수록", "다 보면", "늘면서", "기운", "흐름", "호흡", "판을 연다", "판 전체", "밀도",
                   "공통으로", "마음", "불안", "부담", "15분", "5분", "20분", "구조예요", "동시에 짚었어요",
                   "함께 작동해요", "0개로 하위권", *story.POLE_LABELS):
        assert banned not in text
    assert not ACCIDENT.search(text)
    for phrase in ("축", "비중", "쉬워요", "중심이고", "쪽으로 나와요"):
        assert text.count(phrase) <= 1
