"""Count distinct systems, verify directional chapter copy and lint every variant."""
from collections import Counter
from itertools import combinations, permutations

import pytest

from integrated_invariants import BAD_PROSE, QUOTED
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
    assert story.build_theme_chapters([{"id": "work", "title": "work", "claims": []}],
                                      [], story.METHOD_LABELS) == []
    block, = story._theme_blocks({"id": "work", "title": "work"}, [], story.METHOD_LABELS)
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
def test_scene_describes_each_supported_choice_without_inventing_another(theme):
    voices = story.SCENES[theme]
    for size in range(1, len(voices) + 1):
        for poles in combinations(voices, size):
            block = summary(*poles, theme=theme)
            scene = story._scene(theme, block)
            assert not any(mark in scene for mark in "?？“”")
            assert scene.startswith(story.CHAPTERS[theme]["scene"] + " ")
            assert [p for p, line in voices.items() if line in scene] == list(poles)
            assert scene.endswith("요.")
            if size == 1:
                assert scene.endswith("는 모습이에요.")
            else:
                assert scene.count("기도") == size
                assert all(sentence.count("기도") <= 2 for sentence in scene.split(". "))
                split = dict(mode="split", tie_options=[], split_poles=list(poles))
                assert story._scene(theme, split) == scene


@pytest.mark.parametrize("poles, mode", [
    (("initiative", "initiative", "connection", "reflection", "structure"), "divided"),
    (("initiative", "initiative", "initiative", "connection", "structure"), "solo"),
    (("initiative", "initiative", "connection", "structure"), "divided"),
    (("initiative", "initiative", "connection"), "solo"),
    (("initiative", "connection"), "tie"),
    (tuple(story.POLE_LABELS), "tie"),
])
def test_solo_threshold_and_tied_runners(poles, mode):
    block = summary(*poles)
    assert block["mode"] == mode
    if len(set(poles)) == 5:
        assert [o["pole"] for o in block["tie_options"]] == list(story.POLE_LABELS)
    if mode == "solo" and len(set(poles)) >= 3:
        assert block["low_pole"] is None
        assert block["basis_line"] == f"{len(poles)}개 체계 중 {poles.count('initiative')}개가 새 시도"
        assert "‘꾸준함’" in block["basis_detail"]  # Keep every vote in the detail.


@pytest.mark.parametrize("theme", story.CHAPTERS)
@pytest.mark.parametrize("leader", story.POLE_LABELS)
def test_tied_runners_cannot_change_the_leaders_reading_or_action(theme, leader):
    others = [p for p in story.POLE_LABELS if p != leader]
    reading, action = story.LEADER_COPY[theme][leader]
    for sentence in (reading, action):
        check_copy(sentence)
        check_narrative(sentence)
        assert not any(word in sentence for word in (*FORBIDDEN[theme], "창가", "그 풀이", "?", "표가"))
    assert reading.endswith("요.") and reading.count(".") == 1
    for a, b in permutations(others, 2):
        block = summary(leader, a, leader, b, theme=theme)
        assert block["mode"] == "divided" and block["low_pole"] is block["top_pole"] is None
        assert block["reading"] == story.CHAPTERS[theme]["multiway_reading"]
        assert block["practice"] == story.REFLECTIONS[theme]
        assert block["headline"] == "여러 방향" and not block["tie_options"]
        assert "1순위" not in block["basis_detail"] and "그 밖에" not in block["basis_detail"]
        assert set(block["split_poles"]) == {leader, a, b}
        check_copy(block["reading"])
        check_narrative(block["reading"])
        majority = summary(leader, a, leader, b, leader, theme=theme)
        assert majority["headline"] == story.POLE_LABELS[leader]
        assert (majority["reading"], majority["practice"]) == (reading, action)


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
    assert tied["basis_line"].split(" · ")[0] == "4개 체계에서 두 방향에 2표씩"
    assert_tie(tied, theme, (a, b))
    assert tied["practice"] == story.TIE_PRACTICE[theme][a, b]
    # A 2:2:1 result must keep the fifth vote in the evidence alone.
    for third in set(story.POLE_LABELS) - {a, b}:
        extra = summary(third, b, b, a, a, theme=theme)
        assert f"{story.POLE_LABELS[third]} 1표" in extra["basis_line"]
        assert (extra["reading"], extra["practice"]) == (tied["reading"], tied["practice"])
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
    (("adaptation", ("initiative", "structure")), "여러 방향", "기질은 체계마다 의견이 갈렸어요 · 자미두수는 두 방향(집계 제외)"),
    (("adaptation", "adaptation"), "유연함", "2개 체계 중 2개가 유연함"),
    (("adaptation", "adaptation", "initiative"), "유연함", "3개 체계 중 2개가 유연함"),
    (("adaptation", ("initiative", "structure"), ("connection", "reflection")), "여러 방향",
     "기질은 체계마다 의견이 갈렸어요 · 자미두수는 두 방향(집계 제외) · 서양 점성술은 두 방향(집계 제외)"),
    (("adaptation", "adaptation", "initiative", "structure"), "여러 방향", "기질은 체계마다 의견이 갈렸어요"),
    (("adaptation", "adaptation", "adaptation", "initiative"), "유연함", "4개 체계 중 3개가 유연함"),
    (("adaptation", "adaptation", "initiative", "structure", "connection"), "여러 방향", "기질은 체계마다 의견이 갈렸어요"),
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
    assert chapter["title"] == "기질"
    assert chapter["question"] == f"{chapter['title']}: {expected_headline}"
    assert block["basis_line"] == expected_basis
    assert "갈림" not in block["basis_line"]
    assert not block["reading"].endswith("편에 가까워요.")
    if expected_headline == "여러 방향":
        assert block["mode"] == "divided" and block["top_pole"] is None
        assert block["top_count"] == 0 and block["system_count"] == len(poles)
        assert all(card["role"] in ("evidence", "split") for card in chapter["paragraph_blocks"][1:])


def assert_tie(block, theme, poles):
    assert block["mode"] == "tie" and block["headline"] == "갈림"
    assert block["top_pole"] is None and not block["contrast_note"]
    names = [story.POLE_LABELS[p] for p in poles]
    if len(poles) == 2:
        assert QUOTED.findall(block["reading"]) == names
        assert block["reading"].endswith("사이를 상황에 따라 오가는 편이에요.")
    else:
        assert not any(name in block["reading"] for name in story.POLE_LABELS.values())
        assert "·".join(names) in block["basis_line"]
        for name in story.POLE_LABELS.values():
            assert block["basis_line"].count(name) == names.count(name)
    assert "해석이 갈려요" not in block["reading"]
    assert block["text"].startswith(block["reading"] + " 근거: ")
    if theme == "relationships":
        assert "해석이 갈려요" in block["basis_line"]
        assert all(label in block["basis_line"] for label in names)
    assert [opt["pole"] for opt in block["tie_options"]] == list(poles)
    for key in ("reading", "practice"):
        text = block[key]
        assert text.count(".") == 1 and "?" not in text and story.TIE_GUIDE not in text
        check_copy(text)
        check_narrative(text)
    assert block["practice"].endswith("세요.")


@pytest.mark.parametrize("theme,pair_reading,multi_reading", [
    ("temperament",
     "새 선택지를 먼저 시도하는 ‘새 시도’와 처음 정한 기준을 지키는 ‘꾸준함’ 사이를 상황에 따라 오가는 편이에요.",
     "선택할 때는 상황에 따라 중요하게 보는 기준이 달라지는 편이에요."),
    ("relationships",
     "먼저 연락해 만남을 제안하는 ‘새 시도’와 정한 약속을 지키는 ‘꾸준함’ 사이를 상황에 따라 오가는 편이에요.",
     "약속을 잡을 때는 상대와 상황에 따라 맡는 역할이 달라지는 편이에요."),
    ("work",
     "새 방법부터 시도하는 ‘새 시도’와 정한 순서대로 끝까지 가는 ‘꾸준함’ 사이를 상황에 따라 오가는 편이에요.",
     "일이나 공부를 시작할 때는 과제에 따라 첫 단계를 다르게 잡는 편이에요."),
    ("resources",
     "새 경험에 먼저 쓰는 ‘새 시도’와 정해 둔 예산을 지키는 ‘꾸준함’ 사이를 상황에 따라 오가는 편이에요.",
     "그때 필요한 일에 따라 돈과 시간을 어디에 먼저 쓸지 정하는 편이에요."),
], ids=list(story.CHAPTERS))
def test_tie_reading_changes_at_three_directions_by_chapter(theme, pair_reading, multi_reading):
    pair = summary("initiative", "structure", theme=theme)
    assert pair["reading"] == pair_reading
    actions = story.TIE_PLANS[theme][1]
    for size in range(3, 6):
        for poles in combinations(story.POLE_LABELS, size):
            tied = summary(*reversed(poles), theme=theme)
            assert_tie(tied, theme, poles)
            assert tied["reading"] == multi_reading
            assert tied["basis_line"].startswith(f"{size}개 체계에서 {story.count_word(size)} 방향에 1표씩")
            assert [p for p, action in actions.items() if action in tied["practice"]] == list(poles)


@pytest.mark.parametrize("total", [3, 4, 5])
def test_lead_recovers_legacy_counts_before_deciding_majority(total):
    # Older payloads called a plurality "solo" and marked its cards "majority".
    block = dict(mode="solo", top_pole="structure", systems=list(story.SYSTEM_IDS.values())[:total],
                 basis_line=f"{total}개 체계 중 2개가 꾸준함", system_count=total)
    cards = [dict(role="majority" if i < 2 else "minority") for i in range(total)]
    chapter = dict(id="work", paragraph_blocks=[block, *cards])
    lead = story.build_lead([chapter])
    assert ("일과 공부에서는" in lead["conclusion"]) == (total == 3)
    assert ("꾸준함" in lead["analogy"]) == (total == 3)
    assert (f"{total}개 중 2개가" in lead["analogy"]) == (total == 3)
    del block["system_count"]
    chapter["paragraph_blocks"] = [block]
    assert story.build_lead([chapter]) == lead  # Only the basis line remains.


def test_all_divided_lead_never_quotes_a_plurality():
    chapters = [
        dict(id=theme, paragraph_blocks=[summary(*poles, theme=theme)])
        for theme, poles in zip(story.CHAPTERS, [
            ("connection", "reflection", "structure"),
            *(("structure", "structure", "initiative", "connection", "reflection"),) * 3,
        ], strict=True)
    ]
    lead = story.build_lead(chapters)
    assert lead["pole"] is None and lead["poles"] == []
    assert lead["conclusion"] == "장면마다 체계들의 의견이 갈렸어요."
    assert lead["analogy"] == "기질, 관계, 일과 공부, 돈과 시간은 체계마다 의견이 갈렸어요."


def test_tie_practice_inventory():
    assert set(story.TIE_PRACTICE) == set(story.TIE_PLANS) == set(story.CHAPTERS)
    entries = []
    for theme, prompts in story.TIE_PRACTICE.items():
        assert set(story.TIE_PLANS[theme][1]) == set(story.POLE_LABELS)
        assert list(prompts) == list(combinations(story.POLE_LABELS, 2))
        for prompt in prompts.values():
            check_copy(prompt)
            check_narrative(prompt)
            assert not BAD_PROSE.search(prompt) and "—" not in prompt and "–" not in prompt
            assert prompt.count(".") == 1 and prompt.endswith("세요.")
            assert not any(word in prompt for word in (*FORBIDDEN[theme], *story.POLE_LABELS.values()))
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


def test_plurality_and_tie_do_not_create_a_cross_chapter_outlier():
    methods = [dict(method=method, label=label, used_in_reading=True, status="ready",
                    reason="계산된 출생 자료를 해석에 사용했어요.", calculation_basis="출생 자료를 사용했어요.")
               for method, label in story.METHOD_LABELS.items()]
    chapters = story.build_chapters(pop_themes(), methods, [], [], story.METHOD_LABELS, reader_name="Pop")
    lead = story.build_lead(chapters, "Pop")
    assert lead["kicker"] == "Pop님의 한 줄 요약"
    assert lead["conclusion"] == "맡은 일 앞에서는 정한 순서대로 가고, 돈과 시간 앞에서는 상황에 맞춰 바꾸는 사람."
    assert lead["analogy"] == ("Pop님의 일과 공부는 5개 중 3개가 꾸준함, 돈과 시간은 5개 중 3개가 유연함을 짚었어요. "
                               "기질과 관계는 체계마다 의견이 갈렸어요.")
    assert lead["pole"] is None and lead["poles"] == []
    intro, temperament, relationships, work, resources = chapters[:5]
    assert intro["title"] == intro["question"] == "이 리포트 읽는 법"
    assert intro["paragraphs"] == ["네 장면에서 Pop님이 어떻게 움직이는지 다섯 체계로 봤어요."]
    assert intro["closing"] == "전통 해석은 참고용이에요. 맞는 장만 가져가도 돼요."
    summaries = [chapter["paragraph_blocks"][0] for chapter in chapters[1:5]]
    assert [chapter["question"] for chapter in (temperament, relationships, work, resources)] == [
        "기질: 여러 방향", "관계: 갈림", "일과 공부: 꾸준함", "돈과 시간: 유연함",
    ]
    assert [block["basis_line"] for block in summaries] == [
        "기질은 체계마다 의견이 갈렸어요",
        "5개 체계에서 두 방향에 2표씩 · 꾸준함·유연함으로 해석이 갈려요 · 자미두수는 두 방향(집계 제외)",
        "5개 체계 중 3개가 꾸준함", "5개 체계 중 3개가 유연함",
    ]
    assert not any(b["contrast_note"] for b in summaries)
    assert_tie(summaries[1], "relationships", ("structure", "adaptation"))
    assert relationships["practice"] == summaries[1]["practice"]


@pytest.mark.parametrize("fourth, expected", [
    (("structure",), True),
    (("structure", "adaptation"), False),
    (("structure", "structure", "adaptation", "connection"), False),
    ((), False),
])
def test_only_three_matching_verdicts_and_a_real_exception_earn_a_contrast(fourth, expected):
    polls = [("structure",), ("structure",), ("reflection",), fourth]
    themes = [dict(id=theme, title=theme, claims=[
        dict(id=method, method=method, pole=pole) for method, pole in zip(story.SYSTEM_IDS, votes)
    ]) for theme, votes in zip(story.CHAPTERS, polls, strict=True)]
    chapters = story.build_theme_chapters(themes, [], story.METHOD_LABELS)
    lead = story.build_lead(chapters)
    note = "다른 장면에선 꾸준한데, 여기서만 달라져요."
    expected_notes = ["", "", note if expected else ""] + ([""] if fourth else [])
    assert [c["paragraph_blocks"][0]["contrast_note"] for c in chapters] == expected_notes
    assert chapters[2]["paragraphs"][0].startswith(note) is expected
    assert ("평소엔" in lead["conclusion"]) is expected
    assert lead["pole"] == ("structure" if expected else None)


def test_two_two_one_tie_shows_the_fifth_vote_and_one_row_per_voting_system():
    rows = [
        ("bazi", "initiative", "화"), ("ziwei", "connection", "太陽"), ("ziwei", "connection", "天梁"),
        ("western", "adaptation", "금성"), ("vedic", "adaptation", "금성"), ("qimen", "connection", "六合"),
    ]
    claims = [dict(id=str(i), method=m, pole=p, rule_id=str(i), evidence_ids=[str(i)])
              for i, (m, p, _) in enumerate(rows)]
    facts = [dict(id=str(i), method=m, label="위치", value=value) for i, (m, _, value) in enumerate(rows)]
    chapter, = story.build_theme_chapters([dict(id="relationships", title="관계", claims=claims)],
                                          facts, story.METHOD_LABELS)
    core = chapter["paragraph_blocks"][0]
    assert core["headline"] == "갈림" and core["mode"] == "tie" and not chapter["why_split_count"]
    assert_tie(core, "relationships", ("connection", "adaptation"))
    assert core["basis_line"] == "5개 체계 중 소통·유연함 각 2표, 새 시도 1표로 해석이 갈려요"
    why = chapter["why"]
    assert len(why["rules"]) == 6 and len(why["positions"]) == 5
    ziwei, = [line for line in why["positions"] if line.startswith("자미두수")]
    assert "太陽" in ziwei and "天梁" in ziwei and "‘소통’ 한 표" in ziwei
    assert sum("‘소통’" in line for line in why["positions"]) == 2
    assert sum("금성" in line for line in why["positions"]) == 2  # Different systems.


def test_split_systems_stay_visible_without_voting_or_duplicating_evidence():
    votes = {
        "temperament": (("adaptation",), ("structure", "adaptation"), ("structure",),
                        ("structure",), ("connection",)),
        "relationships": (("reflection",), ("structure", "adaptation"), ("connection",),
                          ("structure",), ("initiative",)),
        "work": (("structure",), ("connection", "adaptation"), ("connection",),
                 ("structure",), ("structure",)),
        "resources": (("adaptation", "structure", "structure"), ("reflection",),
                      ("adaptation",), ("reflection",), ("structure",)),
    }
    themes, facts = [], []
    for theme, groups in votes.items():
        claims = []
        for method, poles in zip(story.SYSTEM_IDS, groups, strict=True):
            for i, pole in enumerate(poles):
                key = f"{theme}-{method}-{i}"
                value = "목·토·금 각 2개" if (theme, method) == ("resources", "bazi") else key
                facts.append(dict(id=key, method=method, label="근거", value=value))
                claims.append(dict(id=key, method=method, pole=pole, evidence_ids=[key], rule_id=key))
        themes.append(dict(id=theme, title=theme, claims=claims))
    chapters = story.build_theme_chapters(themes, facts, story.METHOD_LABELS)
    cores = [chapter["paragraph_blocks"][0] for chapter in chapters]
    assert [b["headline"] for b in cores] == ["여러 방향", "갈림", "꾸준함", "여러 방향"]
    assert [b["top_pole"] for b in cores] == [None, None, "structure", None]
    assert [b["top_count"] for b in cores] == [0, 0, 3, 0]
    assert [b["mode"] for b in cores] == ["divided", "tie", "solo", "divided"]
    assert cores[0]["basis_line"] == "기질은 체계마다 의견이 갈렸어요 · 자미두수는 두 방향(집계 제외)"
    assert cores[-1]["basis_line"] == "돈과 시간은 체계마다 의견이 갈렸어요 · 사주는 두 방향(집계 제외)"
    assert cores[0]["reading"] == story.CHAPTERS["temperament"]["multiway_reading"]
    assert cores[1]["reading"] == "약속을 잡을 때는 상대와 상황에 따라 맡는 역할이 달라지는 편이에요."
    assert cores[1]["practice"] == "다음 약속을 잡을 때 새로 가 볼 곳, 늘 만나던 요일, 상대가 편한 시간과 지난번에 나온 제안을 한 메시지에 담아 보세요."
    assert cores[2]["reading"] == "새 방법이 떠올라도 하던 문제는 끝까지 풀고 나서 바꿔요."
    assert cores[3]["reading"] == story.CHAPTERS["resources"]["multiway_reading"]
    assert len(cores[1]["tie_options"]) == 4
    assert_tie(cores[1], "relationships", ("initiative", "structure", "connection", "reflection"))
    assert cores[1]["basis_line"] == ("5개 체계에서 네 방향에 1표씩 · 새 시도·꾸준함·소통·탐구로 해석이 갈려요"
                                      " · 자미두수는 두 방향(집계 제외)")
    assert chapters[1]["practice"] == cores[1]["practice"]
    for chapter, split in zip(chapters, ["ziwei", "ziwei", "ziwei", "saju"], strict=True):
        core, *cards = chapter["paragraph_blocks"]
        assert not core["contrast_note"] and core["system_count"] == 5
        assert Counter(c["system"] for c in cards) == Counter(story.SYSTEM_IDS.values())
        assert [c["system"] for c in cards if c["role"] == "split"] == [split]
        assert chapter["why_split_count"] == (1 if split == "saju" else 2)
    why = chapters[-1]["why"]
    row, = [line for line in why["positions"] if "목·토·금 각 2개" in line]
    assert why["positions"][-1] == row and row.count("유연함") == row.count("꾸준함") == 1
    assert len(why["positions"]) == 5 and len(why["rules"]) == len(chapters[-1]["claim_ids"]) == 7
    lead = story.build_lead(chapters)
    assert lead["conclusion"] == "일과 공부에서는 정한 순서대로 끝까지 가는 사람."
    assert lead["analogy"] == ("일과 공부는 5개 중 3개가 꾸준함을 짚었어요. "
                               "기질, 관계, 돈과 시간은 체계마다 의견이 갈렸어요.")
