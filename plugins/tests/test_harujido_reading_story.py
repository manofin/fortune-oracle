"""Issue #11: the long-form reading must read like a story, not a calculation table.

These tests pin the acceptance criteria of the writing restructure: conclusion
first, question headings, conditional everyday scenes, explicit counting scope,
a folded "why" block, one non-repeating closing per chapter and no certainty
words. Fixtures are a synthetic chart only — no real birth information.
"""
from copy import deepcopy
from itertools import product
import json

import pytest

from hermes_ext.harujido import integrated_report as report
from hermes_ext.harujido import reading_narrative as story

PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "timezone": "Asia/Seoul", "gender": "male"}
CERTAINTY_WORDS = ("반드시", "100%", "절대", "틀림없", "확실히", "무조건")


def card(method, facts, mode="computed", status="runnable"):
    backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
                "western": "skyfield-jpl-de440s", "vedic": "skyfield-jpl-de440s-lahiri"}
    return report.OracleMethodCard(method=method, status=status, backend=backends[method],
                                   calculation_mode=mode, facts=facts)


def four_cards():
    return [
        card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "甲寅", "time": "己巳"},
                      "elements": {"목(木)": 5, "화(火)": 1, "토(土)": 1, "수(水)": 1}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["天機", "破軍"]},
                       "sihua": {"權": {"star": "天機"}, "科": {"star": "文昌"}, "祿": {"star": "天機"}}}),
        card("western", {"planet_positions": [{"name": n, "longitude": 65.0}
                                              for n in ("Sun", "Venus", "Mercury", "Saturn")]}),
        card("vedic", {"graha_positions": [{"name": n, "rashi": "Mithuna", "degree": 5.0}
                                           for n in ("Moon", "Venus", "Mercury", "Saturn")]}),
    ]


def mixed_cards():
    """Bazi reads structure; ziwei and western read adaptation in the same theme."""
    return [
        card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "庚辰", "time": "己巳"},
                      "elements": {"목(木)": 3, "화(火)": 1, "토(土)": 2, "금(金)": 2}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["天機", "破軍"]},
                       "sihua": {"權": {"star": "天機"}}}),
        card("western", {"planet_positions": [{"name": "Sun", "longitude": 65.0}]}),
    ]


def tie_cards():
    """One claim per side: 사주 says structure, 자미두수 says connection."""
    return [
        card("bazi", {"eight_char": {"year": "庚午", "month": "辛巳", "day": "庚辰", "time": "庚辰"},
                      "elements": {"금(金)": 4, "화(火)": 2, "토(土)": 2}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["太陽"]},
                       "sihua": {"權": {"star": "天機"}}}),
    ]


def two_pole_cards():
    """Ziwei alone reads two poles in one theme; the other systems agree with one."""
    return [
        card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "庚辰", "time": "己巳"},
                      "elements": {"목(木)": 3, "화(火)": 1, "토(土)": 2, "금(金)": 2}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["太陽", "天機"]},
                       "sihua": {"權": {"star": "天機"}}}),
        card("western", {"planet_positions": [{"name": "Sun", "longitude": 65.0}]}),
    ]


def build(monkeypatch, cards, profile=PROFILE):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    return report.build_integrated_report(dict(profile))


@pytest.fixture
def full_report(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: four_cards())
    return report.build_integrated_report(PROFILE)


def test_conclusion_and_analogy_precede_the_cross_summary_and_detailed_terms(full_report):
    lead = full_report["lead"]
    text = full_report["text"]
    assert lead["conclusion"] and lead["analogy"]
    assert full_report["summary"][0] == lead["conclusion"]
    opening = f"한 줄 요약: {lead['conclusion']}\n{lead['analogy']}\n"
    assert text.index(opening) < text.index(full_report["cross_summary"]) < text.index("일간")
    for term in ("오행", "십성"):
        assert term not in lead["conclusion"] + lead["analogy"]


def test_chapter_names_match_in_toc_headings_evidence_and_text(full_report):
    names = {"temperament": "기질", "relationships": "관계", "work": "일과 공부", "resources": "돈과 시간"}
    assert {theme["id"]: theme["title"] for theme in full_report["themes"]} == names
    for chapter in full_report["chapters"][1:5]:
        title = names[chapter["id"]]
        assert chapter["title"] == title
        assert chapter["question"].startswith(f"{title}: ")
        assert f"{chapter['number']}. {title}: " in full_report["text"]
        assert f"생활 장면 예시 — {chapter['scene']}" in full_report["text"]
        assert chapter["closing"] in full_report["text"]
    serialized = json.dumps(full_report, ensure_ascii=False)
    for old_name in ("일·학습", "자원 관리", "일·공부", "돈·시간"):
        assert old_name not in serialized


def test_chapter_headings_scope_scene_and_closing(full_report):
    chapters = full_report["chapters"]
    assert len(chapters) == 7
    ids = [chapter["id"] for chapter in chapters]
    assert ids[:2] == ["intro", "temperament"] and ids[-2:] == ["basis", "limits"]
    assert [chapter["number"] for chapter in chapters] == list(range(1, 8))
    assert chapters[0]["question"] == chapters[0]["title"] == "이 리포트 읽는 법"
    for chapter in chapters[1:5]:
        theme = chapter["id"]
        headline = chapter["paragraph_blocks"][0]["headline"]
        assert chapter["question"] == f"{story.CHAPTER_HEADING_LABEL[theme]}: {headline}"
        assert chapter["scene"].endswith("요.")
        assert chapter["practice"]
        assert chapter["closing"].endswith("요.") and "?" not in chapter["closing"]
        assert chapter["closing"] not in chapter["scene"]
        assert chapter["basis"]
        assert "지장간" in chapter["basis"]           # counting scope stated in the sentence
        assert chapter["why"]["positions"] and chapter["why"]["rules"]
        assert chapter["why"]["period"] == story.PERIOD_NOTE


def test_closing_limits_chapter_is_named_as_the_limits_of_the_reading(full_report):
    # Chapter 07 sits at the end of the table of contents, after the reading:
    # "읽기 전에 알아둘 점" read as out of place there.
    limits = full_report["chapters"][-1]
    assert limits["id"] == "limits" and limits["number"] == 7
    assert limits["title"] == "성향 분석의 한계"
    assert limits["question"] == "어디까지 참고하고, 어디부터 내 판단일까요"
    assert "읽기 전에 알아둘 점" not in full_report["text"]
    fallback = dict(full_report, chapters=full_report["chapters"][:-1])
    assert "\n성향 분석의 한계\n" in story.render_story(fallback)
    assert "읽기 전에 알아둘 점" not in story.render_story(fallback)


def test_story_text_puts_natal_basis_after_the_reading_like_the_screen(full_report):
    text = full_report["text"]
    for chapter in full_report["chapters"]:
        if not chapter["basis"]:
            continue
        basis_at = text.index(f"원국 근거 — {chapter['basis']}")
        for later in (*chapter["paragraphs"], chapter["scene"] and f"생활 장면 예시 — {chapter['scene']}",
                      chapter["practice"] and f"해 볼 것 — {chapter['practice']}", chapter["closing"]):
            if later:
                assert text.index(later, text.index(f"{chapter['number']}. {chapter['question']}")) < basis_at


def test_input_and_computed_boundaries_are_labelled(full_report):
    boundary = full_report["lead"]["boundary"]
    assert [item["label"] for item in boundary] == ["입력", "계산", "해석"]
    for item in boundary:
        assert item["text"] and item["text"] in full_report["text"]
    for private in (PROFILE["birth_date"], PROFILE["birth_time"]):
        assert private not in full_report["text"]


def test_no_exaggerated_certainty_words_in_copy_or_rendered_text(full_report):
    for word in CERTAINTY_WORDS:
        assert word not in full_report["text"]
        for chapter in full_report["chapters"]:
            for field in ("question", "basis", "scene", "practice", "closing"):
                assert word not in chapter[field]
            for paragraph in chapter["paragraphs"]:
                assert word not in paragraph


def test_no_paragraph_is_printed_twice(full_report):
    import collections
    lines = [line.strip() for line in full_report["text"].split("\n") if len(line.strip()) >= 30]
    repeated = {line for line, count in collections.Counter(lines).items() if count > 1}
    assert not repeated


def test_closings_do_not_repeat_the_chapter_or_each_other(full_report):
    closings = [chapter["closing"] for chapter in full_report["chapters"] if chapter["closing"]]
    assert len(closings) == len(set(closings))
    for chapter in full_report["chapters"]:
        for paragraph in chapter["paragraphs"]:
            assert chapter["closing"] not in paragraph


def test_each_chapter_explains_why_in_a_folded_block(full_report):
    for chapter in full_report["chapters"]:
        why = chapter["why"]
        assert set(why) == {"positions", "rules", "period", "scope"}
        assert isinstance(why["positions"], list) and isinstance(why["rules"], list)
        assert why["scope"]
    temperament = next(chapter for chapter in full_report["chapters"] if chapter["id"] == "temperament")
    assert all(rule.startswith(report.RULE_VERSION) for rule in temperament["why"]["rules"])
    assert any("일간 오행" in position for position in temperament["why"]["positions"])


def test_why_links_each_computed_value_only_to_its_own_reading(monkeypatch):
    result = build(monkeypatch, mixed_cards())
    chapter = next(c for c in result["chapters"] if c["id"] == "temperament")
    positions = chapter["why"]["positions"]
    bazi = next(p for p in positions if p.startswith("사주 ·"))
    western = next(p for p in positions if p.startswith("서양 점성술 ·"))
    assert "庚 · 금 →" in bazi and "꾸준함" in bazi
    assert "유연함" not in bazi
    assert "쌍둥이자리 5.00° →" in western and "유연함" in western
    assert "꾸준함" not in western
    assert all("베딕" not in p for p in positions)


def test_agreement_and_difference_are_connected_to_reflection_and_practice(monkeypatch):
    result = build(monkeypatch, mixed_cards())
    chapter = next(c for c in result["chapters"] if c["id"] == "temperament")
    paragraphs = " ".join(chapter["paragraphs"])
    assert "자미두수·서양 점성술" in chapter["paragraph_blocks"][0]["basis_detail"]
    assert chapter["paragraph_blocks"][0]["headline"] == "유연함"
    assert "사주에서는 " + story.METHOD_POLE_READING["bazi"]["temperament"]["structure"] in paragraphs
    assert "그런 만큼 ‘꾸준함’ 쪽으로 봐요." in paragraphs
    assert story.CAVEAT in paragraphs
    assert chapter["practice"] == story.SOLO_COPY["temperament"]["adaptation", "structure"][1]
    assert chapter["practice"] in result["text"]
    common = build(monkeypatch, four_cards())
    common_chapter = next(c for c in common["chapters"] if c["id"] == "temperament")
    assert [b["system"] for b in common_chapter["paragraph_blocks"]] == [
        "cross", "saju", "ziwei", "western", "vedic"]
    assert "해 본 뒤에는 그날의 내가" not in common_chapter["practice"]


def test_tied_element_evidence_keeps_both_readings_in_why(monkeypatch):
    # 甲午 甲寅 丙午 己酉 = 목 3, 화 3, 토 1, 금 1.
    cards = [card("bazi", {"eight_char": {"year": "甲午", "month": "甲寅", "day": "丙午", "time": "己酉"},
                           "elements": {"목": 3, "화": 3, "토": 1, "금": 1, "수": 0}})]
    result = build(monkeypatch, cards)
    theme = next(t for t in result["themes"] if t["id"] == "resources")
    assert {c["pole"] for c in theme["claims"]} == {"adaptation", "initiative"}
    chapter = next(c for c in result["chapters"] if c["id"] == "resources")
    positions = chapter["why"]["positions"]
    assert len(positions) == 1
    assert "→" in positions[0] and "유연함" in positions[0] and "새 시도" in positions[0]
    assert len(chapter["why"]["rules"]) == 2 and chapter["why_split_count"] == 1
    assert result["text"].count("사주 · 팔자 오행 개수의 최다 항목:") == 1
    for claim in theme["claims"]:
        assert f"[{claim['evidence_ids'][0]}]" in result["text"]
    assert chapter["basis"].count("팔자 오행 개수의 최다 항목") == 1


def test_takeaways_are_in_the_plain_text_and_handle_vowel_particles(monkeypatch):
    result = build(monkeypatch, [card("ziwei", {"ming_gong": {"index": 0},
                                               "stars": {"0": ["天機", "紫微"]}})])
    method = next(m for m in result["methods"] if m["method"] == "ziwei")
    assert "‘새 시도’를 함께" in method["takeaway"]
    basis = next(c for c in result["chapters"] if c["id"] == "basis")
    assert any(method["takeaway"] in p for p in basis["paragraphs"])
    assert method["takeaway"] in result["text"]


def test_glossary_has_fourteen_findable_terms(full_report):
    glossary = full_report["glossary"]
    assert len(glossary) == 14
    terms = [entry["term"] for entry in glossary]
    assert len(set(terms)) == 14
    assert {"원국", "천간", "지지", "일간", "일지", "오행", "지장간", "십성", "명궁", "대운", "기문국", "직부·직사"} <= set(terms)
    for entry in glossary:
        assert entry["one_line"] and entry["detail"]
        assert len(entry["one_line"]) <= 80


def test_unknown_birth_time_keeps_the_story_without_inventing_a_hour_pillar(monkeypatch):
    # A synthetic card that really has no hour pillar: three pillars, six characters.
    cards = [card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "甲寅"}})]
    assert "time" not in cards[0].facts["eight_char"]
    result = build(monkeypatch, cards, {**PROFILE, "birth_time": ""})
    assert result["computed"]
    assert len(result["chapters"]) == 6
    assert all(c["id"] != "resources" for c in result["chapters"])
    assert "돈과 시간은 계산 근거가 없어 뺐어요." in result["lead"]["analogy"]
    assert result["lead"]["conclusion"]
    text = result["text"]
    # The stated scope follows the six characters that were actually calculated.
    assert "6글자(시주 제외)" in text
    assert "8글자" not in text and "여덟 글자" not in text
    for chapter in result["chapters"]:
        assert "8글자" not in chapter["basis"] and "8글자" not in chapter["why"]["scope"]
    temperament = next(chapter for chapter in result["chapters"] if chapter["id"] == "temperament")
    assert "6글자(시주 제외)" in temperament["basis"]
    assert "6글자(시주 제외)" in temperament["why"]["scope"]
    assert "여섯 글자" in json.dumps(result["glossary"], ensure_ascii=False)
    for entry in result["glossary"]:
        assert "8글자" not in entry["one_line"] + entry["detail"]
        assert "여덟 글자" not in entry["one_line"] + entry["detail"]


def test_uncomputed_report_has_neutral_lead_and_no_invented_scene(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [])
    result = report.build_integrated_report(PROFILE)
    assert not result["computed"]
    assert result["lead"]["conclusion"] == "성향을 비교할 수 있는 장이 없어요."
    assert result["lead"]["pole"] is None and not result["lead"]["poles"]
    assert "님" not in result["lead"]["conclusion"]
    for chapter in result["chapters"]:
        if chapter["id"] in {"temperament", "relationships", "work", "resources"}:
            assert chapter["scene"] == "" and chapter["practice"] == ""
            assert "계산된 근거가 없어" in chapter["paragraphs"][0]


def test_story_is_deterministic_and_does_not_mutate_its_inputs(monkeypatch):
    cards = four_cards()
    facts_before = deepcopy([entry.facts for entry in cards])
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    first = report.build_integrated_report(deepcopy(PROFILE))
    claims_before = deepcopy(first["themes"])
    # The arrangement step alone must leave the claims, evidence and methods it was handed untouched.
    themes, evidence = deepcopy(first["themes"]), deepcopy(first["evidence"])
    methods = deepcopy(first["methods"])
    story.build_chapters(themes, methods, evidence, deepcopy(first["limitations"]), report.METHODS)
    assert themes == claims_before and evidence == first["evidence"] and methods == first["methods"]
    second = report.build_integrated_report(deepcopy(PROFILE))
    assert first == second
    assert first["themes"] == claims_before
    assert [entry.facts for entry in cards] == facts_before


def test_particles_follow_the_final_syllable(monkeypatch):
    # 사주/자미두수 end without a batchim, both 점성술 names end with one.
    assert story._topic_particle("사주") == "는"
    assert story._topic_particle("서양 점성술") == "은"
    assert story._topic_particle("‘꾸준함’") == "은"
    assert story._and_particle("‘소통’") == "과"
    assert story._and_particle("‘새 시도’") == "와"
    assert story._subject_particle("‘꾸준함’과 ‘소통’") == "이"
    result = build(monkeypatch, mixed_cards())
    text = result["text"]
    for wrong in ("점성술는", "점성술와", "꾸준함’와", "소통’와", "시도’과"):
        assert wrong not in text
    # The comparison line names each system once with a correct particle.
    differences = next(theme for theme in result["themes"] if theme["id"] == "temperament")["differences"]
    assert differences and "서양 점성술은 ‘유연함’" in differences[0]["text"]
    # Two poles from one system are joined with 과/와 by the final syllable.
    two = build(monkeypatch, two_pole_cards())
    joined = next(theme for theme in two["themes"] if theme["id"] == "temperament")["differences"]
    assert any("자미두수는 ‘소통’과 ‘유연함’" in item["text"] for item in joined)


def test_theme_opening_separates_the_leading_systems_from_the_minority(monkeypatch):
    result = build(monkeypatch, mixed_cards())
    chapter = next(chapter for chapter in result["chapters"] if chapter["id"] == "temperament")
    opening = chapter["paragraph_blocks"][0]["basis_detail"]
    assert opening.startswith("기질 장은 사주 일간·자미두수 명궁·서양 태양을 기준으로 봤어요. "
                              "자미두수·서양 점성술(2개)에서 ‘유연함’을 1순위로 꼽았어요.")
    assert chapter["paragraph_blocks"][0]["headline"] == "유연함"
    assert "그 밖에 사주(1개)는 ‘꾸준함’을 짚었어요." in opening
    later = chapter["paragraphs"][1:]
    # Each card opens with what its system saw and lands on its pole last; the
    # second card on the leading pole says so with 도.
    assert later[2].startswith("사주에서는 일간이 ") and "그런 만큼 ‘꾸준함’ 쪽으로 봐요." in later[2]
    assert later[0].startswith("자미두수에서는 명궁의 별이 ")
    assert later[0].endswith("‘유연함’ 쪽으로 봐요.")
    assert later[1].startswith("서양 점성술에서는 태양 별자리가 ")
    assert later[1].endswith("서양 점성술도 그래서 ‘유연함’ 쪽으로 봐요.")
    # Every system that took part in the theme appears somewhere in the body.
    for label in ("사주", "자미두수", "서양 점성술"):
        assert label in " ".join(chapter["paragraphs"])


def test_each_differing_pole_is_kept_including_two_poles_from_one_system(monkeypatch):
    result = build(monkeypatch, two_pole_cards())
    chapter = next(chapter for chapter in result["chapters"] if chapter["id"] == "temperament")
    body = " ".join(chapter["paragraphs"])
    opening = chapter["paragraph_blocks"][0]["basis_detail"]
    assert "사주(1개)의 ‘꾸준함’, 서양 점성술(1개)의 ‘유연함’이 동률이에요." in opening
    assert "자미두수는 ‘소통’과 ‘유연함’ 두 방향에 걸쳐 어느 쪽에도 표를 더하지 않았어요." in opening
    assert "그래서 ‘꾸준함’ 쪽으로 봐요." in body
    # The second pole 자미두수 read for the same theme is not dropped either, and the
    # paragraph says why one system read two directions (two stars in the 명궁).
    [ziwei] = [b["text"] for b in chapter["paragraph_blocks"] if b["system"] == "ziwei"]
    assert ziwei.startswith("자미두수에서는 명궁에 놓인 별이 여럿이라 두 방향이 함께 보여요. 한쪽 별이 ")
    assert "‘소통’과 ‘유연함’ 쪽을 함께 봐요." in ziwei
    singles = [b["system"] for b in chapter["paragraph_blocks"] if b["system"] != "cross"]
    assert singles == ["saju", "western", "ziwei"]


def test_a_tie_is_reported_as_a_tie_not_as_the_first_item():
    claims = [{"id": "a", "method": "bazi", "pole": "structure"},
              {"id": "b", "method": "ziwei", "pole": "connection"}]
    chapters = story.build_theme_chapters([{"id": "temperament", "title": "기질", "claims": claims}],
                                          [], report.METHODS)
    chapter = chapters[0]
    assert "사주(1개)의 ‘꾸준함’, 자미두수(1개)의 ‘소통’" in chapter["paragraph_blocks"][0]["basis_detail"]
    assert chapter["paragraphs"][1].startswith("사주에서는 ")
    assert chapter["paragraphs"][1].endswith(" 그래서 ‘꾸준함’ 쪽으로 봐요.")
    assert chapter["paragraphs"][2].startswith("자미두수에서는 ")
    assert chapter["paragraphs"][2].endswith(" 그런 만큼 ‘소통’ 쪽으로 봐요.")
    # The two directions can coexist without either winning the chapter.
    lead = story.build_lead(chapters)
    assert lead["pole"] is None and lead["poles"] == []
    assert lead["conclusion"] == "장면마다 체계들의 의견이 갈렸어요."
    assert lead["analogy"] == "기질은 체계마다 의견이 갈렸어요."
    assert chapter["paragraph_blocks"][0]["reading"] == (
        "처음 정한 기준을 지키는 ‘꾸준함’과 주변 의견을 먼저 묻는 ‘소통’ 사이를 상황에 따라 오가는 편이에요."
    )
    assert chapter["practice"] == "평소 지키는 기준을 하나 말하고 함께 고르는 사람의 기준도 물어보세요."
    # A tied theme still gets its own scene and one action, not an empty page.
    assert chapter["scene"].endswith("요.") and chapter["practice"]


def _tie_chapter(theme_id, claims):
    chapters = story.build_theme_chapters([{"id": theme_id, "title": theme_id, "claims": claims}],
                                          [], report.METHODS)
    return chapters[0] if chapters else None


def test_lead_requires_three_outright_chapter_wins_for_every_split():
    # Each slot can be a single pole, a tie, or a missing chapter. Neither gaps
    # nor ties lower the threshold, even when every available winner agrees.
    choices = [*story.POLE_LABELS, "tie", None]
    examples = {}
    for theme in report.THEMES:
        for choice in choices:
            poles = ["structure", "initiative"] if choice == "tie" else [choice] if choice else []
            claims = [{"id": str(i), "method": method, "pole": pole}
                      for i, (method, pole) in enumerate(zip(report.METHODS, poles))]
            examples[theme, choice] = _tie_chapter(theme, claims)
    checked = 0
    for votes in product(choices, repeat=4):
        chapters = [examples[theme, vote] for theme, vote in zip(report.THEMES, votes)]
        missing = [theme for theme, vote in zip(report.THEMES, votes) if vote is None]
        lead = story.build_lead([chapter for chapter in chapters if chapter is not None], missing_themes=missing)
        distinct = set(votes) & story.POLE_LABELS.keys()
        winners = [p for p in distinct if votes.count(p) >= 3]
        assert lead["poles"] == winners, votes
        assert lead["pole"] == (winners[0] if winners else None), votes
        conclusion = lead["conclusion"]
        contrasts = any(f"{story.LEAD_BASE_CLAUSE[p]}, " in conclusion for p in distinct)
        assert contrasts == (len(distinct) >= 2), votes
        if len(distinct) == 1:
            pole, = distinct
            assert conclusion.endswith(story.LEAD_UNITY_CLAUSE[pole]), votes
            if votes.count(pole) >= 3:
                prefix = "" if "tie" in votes else "사주로만 읽으면 "
                assert conclusion.startswith(prefix + ("네 장면 모두에서" if votes.count(pole) == 4 else "대부분의 장면에서"))
        elif len(distinct) >= 3:
            assert conclusion != "장면마다 꺼내는 방식이 달라지는 사람." and conclusion.endswith("사람."), votes
        if distinct:
            one_system = story.build_lead([chapter for chapter, vote in zip(chapters, votes) if vote in distinct])
            first = one_system["analogy"].split(". ")[0]
            assert first.endswith("1개 체계가 짚었어요.") and "본 체계가 많았어요" not in first
            assert "본 체계가 많았어요." not in lead["analogy"]
            assert ("체계마다 의견이 갈렸어요." in lead["analogy"]) == ("tie" in votes)
        checked += 1
    assert checked == 7 ** 4


def test_split_lead_names_chapters_and_does_not_count_repeated_claims():
    # A system with several stars at one pole has just one say in that chapter.
    claims = [("initiative", "initiative", "adaptation"), ("structure",), ("structure",), ("adaptation",)]
    themes = []
    for (theme, title), poles in zip(report.THEMES.items(), claims):
        rows = [{"id": str(i), "method": "ziwei" if i < 2 else "western", "pole": p}
                for i, p in enumerate(poles)]
        themes.append({"id": theme, "title": title, "claims": rows})
    chapters = story.build_theme_chapters(themes, [], report.METHODS)
    lead = story.build_lead(chapters)
    assert lead["pole"] is None and not lead["poles"]
    assert lead["conclusion"] == "관계, 일과 공부에서는 정한 순서대로 가고, 돈과 시간 앞에서는 상황에 맞춰 바꾸는 사람."
    assert lead["analogy"] == "관계, 일과 공부는 1개 체계가 꾸준함, 돈과 시간은 1개 체계가 유연함을 짚었어요. 기질은 체계마다 의견이 갈렸어요."


@pytest.mark.parametrize("count", range(2, 6))
def test_tie_scene_uses_only_the_tied_actions_in_each_domain(count):
    poles = list(story.POLE_LABELS)[:count]
    claims = [{"id": str(i), "method": method, "pole": pole}
              for i, (method, pole) in enumerate(zip(report.METHODS, poles))]
    for theme in report.THEMES:
        chapter = _tie_chapter(theme, claims)
        actions = story.SCENES[theme]
        assert [p for p, action in actions.items() if action in chapter["scene"]] == poles
        core = chapter["paragraph_blocks"][0]
        assert "해석이 갈려요" not in core["reading"] and story.TIE_GUIDE not in chapter["practice"]
        if theme == "relationships":
            assert all(story.POLE_LABELS[p] in core["basis_line"] for p in poles)
            assert "해석이 갈려요" in core["basis_line"]
        if count == 2:
            assert [p for p, name in story.POLE_LABELS.items() if f"‘{name}’" in core["reading"]] == poles
            assert chapter["practice"] == story.TIE_PRACTICE[theme][tuple(poles)]
        else:
            assert core["reading"] == story.CHAPTERS[theme]["multiway_reading"]
            assert [p for p, name in story.POLE_LABELS.items() if name in core["basis_line"]] == poles
            actions = story.TIE_PLANS[theme][1]
            assert [p for p, action in actions.items() if action in chapter["practice"]] == poles


def test_tie_paragraph_distinguishes_a_tie_inside_one_system_from_a_tie_across_systems():
    # Clarity resources example: 사주 reads three tied poles (화·금·수 counts tie), 자미두수 one.
    mixed = [{"id": "a", "method": "bazi", "pole": "initiative"}, {"id": "b", "method": "bazi", "pole": "structure"},
             {"id": "c", "method": "bazi", "pole": "reflection"}, {"id": "d", "method": "ziwei", "pole": "connection"}]
    summary = _tie_chapter("resources", mixed)["paragraph_blocks"][0]
    split = "사주는 ‘새 시도’ · ‘꾸준함’ · ‘탐구’ 세 방향에 걸쳐 어느 쪽에도 표를 더하지 않았어요."
    assert summary["mode"] == "divided" and summary["top_pole"] is None
    assert summary["basis_line"] == "돈과 시간은 체계마다 의견이 갈렸어요 · 사주는 세 방향(집계 제외)"
    assert summary["basis_detail"] == "자미두수(1개)는 ‘소통’을 짚었어요. " + split
    inside = _tie_chapter("resources", mixed[:3])
    summary = inside["paragraph_blocks"][0]
    assert summary["mode"] == "split" and summary["basis_line"] == "사주는 세 방향(집계 제외)"
    assert summary["basis_detail"] == split
    assert summary["top_pole"] is None and not summary["tie_options"]
    assert inside["scene"] and inside["practice"]
    lead = story.build_lead([inside])
    assert lead["pole"] is None and "여러 방향이 함께 나왔어요." in lead["analogy"]
    assert "계산이 빠진" not in lead["analogy"]
    across = [{"id": "a", "method": "bazi", "pole": "adaptation"}, {"id": "b", "method": "ziwei", "pole": "connection"}]
    opening = _tie_chapter("temperament", across)["paragraph_blocks"][0]["basis_detail"]
    assert "자미두수(1개)의 ‘소통’, 사주(1개)의 ‘유연함’" in opening
    assert "모두 사주 안에서" not in opening


def test_split_chapters_still_have_evidence_when_only_ziwei_ran():
    split = [{"id": p, "method": "ziwei", "pole": p} for p in ("structure", "adaptation")]
    chapters = [_tie_chapter(theme, split if theme != "resources" else split[:1]) for theme in report.THEMES]
    for chapter in chapters[:3]:
        summary, card = chapter["paragraph_blocks"]
        assert summary["mode"] == card["role"] == "split"
        assert summary["systems"] == card["systems"] == ["ziwei"]
        assert "자미두수는 ‘꾸준함’과 ‘유연함’" in summary["basis_detail"]
        assert not summary["tie_options"] and not summary["top_pole"]
    lead = story.build_lead(chapters)
    assert lead["pole"] is None
    assert lead["conclusion"] == "자미두수로만 읽으면 돈과 시간에서는 정한 순서대로 끝까지 가는 사람."
    assert lead["analogy"] == "돈과 시간은 꾸준함을 자미두수 1개 체계가 짚었어요. 기질, 관계, 일과 공부는 한 체계 안에서도 여러 방향이 함께 나왔어요."
    assert "부족" not in lead["conclusion"] and "제외" not in lead["conclusion"]


def test_single_dominant_pole_uses_that_poles_lead(monkeypatch):
    result = build(monkeypatch, four_cards())
    assert result["lead"]["pole"] == "adaptation"
    assert result["lead"]["poles"] == ["adaptation"]
    assert result["lead"]["conclusion"] == "네 장면 모두에서 상황에 맞춰 움직이는 사람."
    assert not result["lead"]["conclusion"].startswith("당신은")


def test_scene_and_practice_change_with_the_computed_pole(monkeypatch):
    adaptation = build(monkeypatch, four_cards())
    tied = build(monkeypatch, tie_cards())
    def page(report_data, theme_id="work"):
        chapter = next(chapter for chapter in report_data["chapters"] if chapter["id"] == theme_id)
        return chapter["scene"], chapter["practice"]
    # A tie in work is not a single pole, so it must not borrow the pole's page either.
    assert page(adaptation) != page(tied)
    for report_data in (adaptation, tied):
        scene, practice = page(report_data)
        assert scene.endswith("요.") and practice
    # The four themes no longer share one fixed pair of sentences.
    scenes = {chapter["scene"] for chapter in adaptation["chapters"] if chapter["scene"]}
    practices = {chapter["practice"] for chapter in adaptation["chapters"] if chapter["practice"]}
    assert len(scenes) == len(practices) == 4


def test_no_unfounded_verdict_or_new_causal_claim_in_the_copy(monkeypatch):
    result = build(monkeypatch, four_cards())
    text = result["text"]
    for phrase in ("강점이 있는 쪽", "중심에는 흔들리지 않으려는 기준",
                   "회복하는 시간을 확보해야 다음 지출이 줄어드는"):
        assert phrase not in text
    for chapter in result["chapters"]:
        for paragraph in chapter["paragraphs"]:
            assert not paragraph.startswith("당신은 ")


def test_intro_names_systems_without_a_particle_chain():
    intro = story.build_intro_chapter(["사주", "자미두수", "서양 점성술"], ["베딕 점성술"])["paragraphs"][0]
    assert intro.startswith("네 장면에서 어떻게 움직이는지 세 체계로 봤어요.")
    assert "베딕 점성술은 계산에서 빠져" in intro
    two = story.build_intro_chapter(["사주", "자미두수"], ["서양 점성술", "베딕 점성술"])["paragraphs"][0]
    assert two.startswith("네 장면에서 어떻게 움직이는지 두 체계로 봤어요.")
    three_scenes = story.build_intro_chapter(["사주"], ["자미두수"], theme_count=3)["paragraphs"][0]
    assert three_scenes.startswith("세 장면에서 어떻게 움직이는지 한 체계로 봤어요.")
    zero_scenes = story.build_intro_chapter(["사주"], ["자미두수"], theme_count=0)["paragraphs"][0]
    assert zero_scenes.startswith("성향을 비교할 수 있는 장면의 계산 근거가 없어요.")
    assert "서양 점성술과 베딕 점성술은 계산에서 빠져" in two


# --- One card per system per chapter (real-device QA: two red [사주] cards in a row) ----

def _single_systems(chapter):
    return [block["system"] for block in chapter["paragraph_blocks"] if block["system"] != "cross"]


def tied_fire_earth_cards():
    """丙午 戊午 己丑 甲子 = 화 3, 토 3, 목 1, 수 1: 사주 keeps both tied elements in resources."""
    bazi = card("bazi", {"eight_char": {"year": "丙午", "month": "戊午", "day": "己丑", "time": "甲子"},
                         "elements": {"목": 1, "화": 3, "토": 3, "금": 0, "수": 1}})
    ziwei = card("ziwei", {"ming_gong": {"index": 0}, "stars": {"0": ["太陽", "天機"]},
                           "sihua": {"權": {"star": "天機"}, "科": {"star": "紫微"}, "祿": {"star": "武曲"}}})
    western = card("western", {"planet_positions": [{"name": n, "longitude": 65.0}
                                                    for n in ("Sun", "Venus", "Mercury", "Saturn")]})
    vedic = card("vedic", {"graha_positions": [{"name": n, "rashi": "Makara", "degree": 5.0}
                                               for n in ("Moon", "Venus", "Mercury", "Saturn")]})
    return [bazi, ziwei, western, vedic]


@pytest.mark.parametrize("cards", [tied_fire_earth_cards, lambda: tied_fire_earth_cards()[:1],
                                   four_cards, mixed_cards, tie_cards, two_pole_cards],
                         ids=["tied-elements-4-systems", "tied-elements-bazi-only", "four", "mixed", "tie",
                              "two-pole"])
def test_no_system_gets_two_single_system_cards_in_one_chapter(monkeypatch, cards):
    result = build(monkeypatch, cards())
    for chapter in result["chapters"]:
        singles = _single_systems(chapter)
        assert len(singles) == len(set(singles)), (chapter["id"], chapter["paragraphs"])
        assert [block["text"] for block in chapter["paragraph_blocks"]] == chapter["paragraphs"]


@pytest.mark.parametrize("with_others", [True, False], ids=["with-other-systems", "bazi-only"])
def test_tied_bazi_elements_share_one_card_that_names_both_and_says_why(monkeypatch, with_others):
    cards = tied_fire_earth_cards() if with_others else tied_fire_earth_cards()[:1]
    result = build(monkeypatch, cards)
    theme = next(t for t in result["themes"] if t["id"] == "resources")
    # The calculation itself is unchanged: both tied elements stay as claims.
    assert sorted(c["pole"] for c in theme["claims"] if c["method"] == "bazi") == ["initiative", "structure"]
    chapter = next(c for c in result["chapters"] if c["id"] == "resources")
    saju = [block for block in chapter["paragraph_blocks"] if block["system"] == "saju"]
    assert len(saju) == 1
    text = saju[0]["text"]
    assert text.startswith("사주에서는 팔자에 가장 많이 나온 오행이 여럿이라 두 방향이 함께 잡혀요. ")
    assert "‘새 시도’" in text and "‘꾸준함’" in text
    # The reading's own clause stays; only its anchor opener may vary in a 2-pole card.
    initiative = story.METHOD_POLE_READING["bazi"]["resources"]["initiative"]
    assert initiative.removeprefix("팔자에 가장 많이 나온 ") in text
    assert text.endswith(story.METHOD_MULTI_SYNTHESIS[("bazi", "resources")])
    assert text.count("팔자에 가장 많이 나온 오행") == 1
    assert chapter["basis"].count("화·토 각 3개") == 1
    if with_others:
        # Two out of four is not a majority. A split card still shows both elements.
        core = chapter["paragraph_blocks"][0]
        assert core["top_pole"] is None and core["headline"] == "여러 방향"
        assert core["basis_line"] == "돈과 시간은 체계마다 의견이 갈렸어요 · 사주는 두 방향(집계 제외)"
        assert "자미두수·베딕 점성술(2개)은 ‘꾸준함’" in core["basis_detail"]
        assert "사주는 ‘새 시도’와 ‘꾸준함’ 두 방향" in core["basis_detail"]
        assert "‘새 시도’와 ‘꾸준함’ 쪽을 함께 봐요." in text
    else:
        assert "그래서 ‘새 시도’와 ‘꾸준함’ 쪽을 함께 봐요." in text
        assert "한쪽 오행이 처음 배우는 악기" in text
        assert "다른 오행을 기준으로 월급날마다" in text
        # The split opening stays neutral with just one 사주 card.
        assert chapter["paragraph_blocks"][0]["system"] == "cross"
        assert chapter["paragraph_blocks"][0]["systems"] == ["saju"]


def test_ziwei_two_ming_stars_and_split_sihua_stay_in_one_card(monkeypatch):
    result = build(monkeypatch, tied_fire_earth_cards())
    chapters = {c["id"]: c for c in result["chapters"]}
    for theme_id, reason, first, other in (
        ("temperament", "명궁에 놓인 별이 여럿이라", "한쪽 별이", "다른 별이 뜻하는"),
        ("relationships", "명궁에 놓인 별이 여럿이라", "한쪽 별이", "다른 별을 풀이할 때는"),
        ("work", "화권과 화과가 서로 다른 별에 붙어", "한쪽 별이 가리키는", "다른 별이"),
    ):
        ziwei = [b["text"] for b in chapters[theme_id]["paragraph_blocks"] if b["system"] == "ziwei"]
        assert len(ziwei) == 1, (theme_id, chapters[theme_id]["paragraphs"])
        assert ziwei[0].startswith(f"자미두수에서는 {reason} 두 방향이 함께 보여요. {first} "), ziwei[0]
        assert "쪽을 함께 봐요." in ziwei[0] or "쪽에서도 봐요." in ziwei[0]
        assert ziwei[0].endswith(story.METHOD_MULTI_SYNTHESIS[("ziwei", theme_id)])
        assert f" {other} " in ziwei[0]
        assert "명궁의 별" not in ziwei[0] and "화권이나 화과가 붙은 별" not in ziwei[0]
    syntheses = [story.METHOD_MULTI_SYNTHESIS[("ziwei", t)] for t in ("temperament", "relationships", "work")]
    assert len(set(syntheses)) == 3
    assert sum(story.CAVEAT in p for c in result["chapters"] for p in c["paragraphs"]) <= 1


@pytest.mark.parametrize("reference", ["claim", "evidence"])
def test_borrowed_ming_multi_pole_reason_accepts_either_reference(reference):
    claims = []
    for star, pole in [("太陽", "connection"), ("巨門", "reflection")]:
        evidence_id = f"ziwei.borrowed_ming_{star}"
        claim = {"id": f"synthetic.{star}", "method": "ziwei", "pole": pole}
        if reference == "claim":
            claim["id"] = f"{evidence_id}.temperament"
        else:
            claim["evidence_ids"] = [evidence_id]
        claims.append(claim)

    chapter = story.build_theme_chapters([{"id": "temperament", "title": "기질", "claims": claims}],
                                         [], report.METHODS)[0]
    assert _single_systems(chapter) == ["ziwei"]
    [text] = [block["text"] for block in chapter["paragraph_blocks"] if block["system"] == "ziwei"]
    assert text.startswith("자미두수는 명궁에 주성이 없어 맞은편 천이궁의 별 여럿을 빌려(대궁 차성) 기질을 봐요. "
                           "한쪽 별이 여러 사람과 의견을 나눈 뒤에")
    assert "그래서 ‘소통’과 ‘탐구’ 쪽이 함께 보여요." in text
    assert "다른 별이 뜻하는 판단 방식은 표결 전에 제안서의 근거 자료부터 검토" in text
    assert "빌려 본 별" not in text and "명궁의 별" not in text


def test_repeated_claims_in_a_split_system_give_it_one_card_and_no_vote():
    # 자미두수 alone: 天機 twice (명궁 + nothing else) is impossible, so use claims directly.
    claims = [{"id": "a", "method": "ziwei", "pole": "adaptation"}, {"id": "b", "method": "ziwei", "pole": "adaptation"},
              {"id": "c", "method": "ziwei", "pole": "connection"}, {"id": "d", "method": "bazi", "pole": "structure"}]
    chapter = story.build_theme_chapters([{"id": "temperament", "title": "기질", "claims": claims}],
                                         [], report.METHODS)[0]
    summary = chapter["paragraph_blocks"][0]
    assert summary["mode"] == "divided" and summary["top_pole"] is None
    assert "중심을" not in chapter["paragraphs"][1]
    assert "사주(1개)" in summary["basis_detail"] and "자미두수(1개)" not in summary["basis_detail"]
    assert _single_systems(chapter) == ["saju", "ziwei"]
    assert chapter["paragraphs"][1].startswith("사주에서는 일간이 ")
    ziwei = chapter["paragraphs"][2]
    assert "명궁에 놓인 별이 여럿이라" in ziwei and "‘유연함’" in ziwei and "‘소통’" in ziwei


def test_divided_systems_keep_their_own_voice_without_minority_caveats():
    claims = [{"id": "a", "method": "bazi", "pole": "structure"}, {"id": "b", "method": "ziwei", "pole": "structure"},
              {"id": "c", "method": "western", "pole": "connection"}, {"id": "d", "method": "vedic", "pole": "connection"},
              {"id": "e", "method": "qimen", "pole": "connection"}, {"id": "f", "method": "qimen", "pole": "structure"},
              {"id": "g", "method": "western", "pole": "structure"}]
    chapter = story.build_theme_chapters([{"id": "relationships", "title": "관계", "claims": claims}],
                                         [], report.METHODS)[0]
    blocks = chapter["paragraph_blocks"]
    assert blocks[0]["system"] == "cross" and blocks[0]["systems"] == ["saju", "ziwei", "western", "vedic", "qimen"]
    # The two split systems keep this 2:1 lead below a majority of all five.
    assert blocks[0]["mode"] == "divided" and blocks[0]["headline"] == "여러 방향"
    assert blocks[0]["reading"] == story.CHAPTERS["relationships"]["multiway_reading"]
    assert _single_systems(chapter) == ["saju", "ziwei", "western", "vedic", "qimen"]
    assert [b["role"] for b in blocks[1:]] == ["evidence", "evidence", "split", "evidence", "split"]
    cards = {block["system"]: block["text"] for block in blocks[1:]}
    assert all(story.CAVEAT not in text for text in cards.values())
    for method, system in story.SYSTEM_IDS.items():
        pole = "structure" if method in {"bazi", "ziwei"} else "connection"
        reading = story.METHOD_POLE_READING[method]["relationships"][pole]
        if method == "western":
            reading = reading.replace("금성 별자리", "한쪽 별자리", 1)
        elif method == "qimen":
            reading = reading.replace("출생국 팔신", "한쪽 팔신", 1)
        assert reading in cards[system]
    assert "자미두수도 그래서 ‘꾸준함’ 쪽으로 봐요." in cards["ziwei"]
    assert "그런 만큼 ‘소통’과 ‘꾸준함’ 쪽을 함께 봐요." in cards["western"]
    assert "베딕 점성술도 그래서 ‘소통’ 쪽으로 봐요." in cards["vedic"]
    assert "기문둔갑 역시 ‘소통’과 ‘꾸준함’ 쪽을 함께 봐요." in cards["qimen"]
    assert "에서도" not in cards["vedic"]


def empty_ming_multi_pole_cards():
    """Empty 명궁 borrowing 太陽·巨門, 화권/화과 on different stars, and tied 화·토 in 사주."""
    cards = tied_fire_earth_cards()
    ziwei = next(row for row in cards if row.method == "ziwei")
    ziwei.facts["stars"] = {"0": [], "6": ["太陽", "巨門"]}
    return cards


@pytest.mark.parametrize("cards", [empty_ming_multi_pole_cards, tied_fire_earth_cards, four_cards, mixed_cards,
                                   tie_cards, two_pole_cards],
                         ids=["empty-ming-multi", "tied-elements", "four", "mixed", "tie", "two-pole"])
def test_report_has_no_repeated_openers_or_cross_chapter_boilerplate(monkeypatch, cards):
    from integrated_invariants import (assert_card_openers_vary, assert_chapter_cards_distinct,
                                       assert_no_cross_chapter_boilerplate)
    result = build(monkeypatch, cards())
    themes = [chapter for chapter in result["chapters"] if chapter["group"] == "themes"]
    for chapter in themes:
        for block in chapter["paragraph_blocks"]:
            assert_card_openers_vary(block["text"])
        assert_chapter_cards_distinct(chapter["paragraph_blocks"])
    assert_no_cross_chapter_boilerplate(result["chapters"])
    assert result["text"].count(story.CAVEAT) <= 1


def test_empty_ming_report_reads_each_borrowed_star_once_and_varies_closings(monkeypatch):
    result = build(monkeypatch, empty_ming_multi_pole_cards())
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    closings = []
    for theme_id in ("temperament", "relationships", "work"):
        [text] = [b["text"] for b in chapters[theme_id]["paragraph_blocks"] if b["system"] == "ziwei"]
        assert "한쪽 별" in text and "다른 별" in text, text
        for anchor in ("빌려 본 별", "명궁의 별", "화권이나 화과가 붙은 별"):
            assert anchor not in text, (anchor, text)
        closing = story.METHOD_MULTI_SYNTHESIS[("ziwei", theme_id)]
        assert text.endswith(closing) and story.CAVEAT not in text
        closings.append(closing)
    [ziwei] = [b["text"] for b in chapters["temperament"]["paragraph_blocks"] if b["system"] == "ziwei"]
    assert ziwei.startswith("자미두수는 명궁에 주성이 없어 맞은편 천이궁의 별 여럿을 빌려(대궁 차성) 기질을 ")
    assert len(set(closings)) == 3
    [saju] = [b["text"] for b in chapters["resources"]["paragraph_blocks"] if b["system"] == "saju"]
    assert saju.endswith(story.METHOD_MULTI_SYNTHESIS[("bazi", "resources")])


def test_caveat_is_said_once_per_report_on_a_single_pole_card():
    claims = [{"id": "a", "method": "bazi", "pole": "structure"}, {"id": "b", "method": "ziwei", "pole": "structure"},
              {"id": "c", "method": "western", "pole": "connection"}]
    themes = [{"id": theme_id, "title": theme_id, "claims": [dict(c, id=f"{theme_id}.{c['id']}") for c in claims]}
              for theme_id in ("temperament", "relationships", "work", "resources")]
    chapters = story.build_theme_chapters(themes, [], report.METHODS)
    hits = [(c["id"], p) for c in chapters for p in c["paragraphs"] if story.CAVEAT in p]
    assert len(hits) == 1 and hits[0][0] == "temperament"
    assert hits[0][1].startswith("서양 점성술에서는 " + story.METHOD_POLE_READING["western"]["temperament"]["connection"])
    assert hits[0][1].endswith(f"‘소통’ 쪽으로 봐요. {story.CAVEAT}")
    # Direct calls keep the per-call default, and an already-shown caveat is not repeated.
    blocks = story._theme_blocks(themes[1], themes[1]["claims"], report.METHODS)
    assert sum(story.CAVEAT in b["text"] for b in blocks) == 1
    blocks = story._theme_blocks(themes[1], themes[1]["claims"], report.METHODS, caveat_shown=True)
    assert all(story.CAVEAT not in b["text"] for b in blocks)


def test_agreeing_cards_lead_with_their_own_observation_and_say_do():
    """Reported on a phone: every card opened with the same conclusion. Each card now
    opens with what its system saw, and the later card on the same pole says 도."""
    claims = [{"id": "a", "method": "ziwei", "pole": "adaptation"},
              {"id": "b", "method": "western", "pole": "adaptation"}]
    chapter = story.build_theme_chapters([{"id": "resources", "title": "돈과 시간", "claims": claims}],
                                         [], report.METHODS)[0]
    blocks = chapter["paragraph_blocks"]
    assert blocks[0]["system"] == "cross"
    assert [block["text"] for block in blocks[1:]] == [
        f"자미두수에서는 {story.METHOD_POLE_READING['ziwei']['resources']['adaptation']} 그래서 ‘유연함’ 쪽으로 봐요.",
        f"서양 점성술에서는 {story.METHOD_POLE_READING['western']['resources']['adaptation']} "
        "서양 점성술도 그래서 ‘유연함’ 쪽으로 봐요.",
    ]
    for block in blocks[1:]:
        assert "이 주제를" not in block["text"] and "같은 이유" not in block["text"]
