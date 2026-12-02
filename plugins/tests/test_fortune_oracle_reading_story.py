"""Issue #11: the long-form reading must read like a story, not a calculation table.

These tests pin the acceptance criteria of the writing restructure: conclusion
first, question headings, conditional everyday scenes, explicit counting scope,
a folded "why" block, one non-repeating closing per chapter and no certainty
words. Fixtures are a synthetic chart only — no real birth information.
"""
from copy import deepcopy

import pytest

from hermes_ext.fortune_oracle import integrated_report as report
from hermes_ext.fortune_oracle import reading_narrative as story

PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "timezone": "Asia/Seoul", "gender": "male"}
CERTAINTY_WORDS = ("반드시", "100%", "절대", "틀림없", "확실히", "무조건")


def card(method, facts, mode="computed", status="runnable"):
    backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
                "western": "skyfield-jpl-de440s", "vedic": "swisseph-moshier"}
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


@pytest.fixture
def full_report(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: four_cards())
    return report.build_integrated_report(PROFILE)


def test_first_paragraph_is_a_conclusion_and_analogy_not_terminology(full_report):
    lead = full_report["lead"]
    text = full_report["text"]
    assert lead["conclusion"] and lead["analogy"]
    assert full_report["summary"][0] == lead["conclusion"]
    assert f"한 줄 결론: {lead['conclusion']}" in text
    assert text.index(lead["conclusion"]) < text.index("일간")
    assert text.index(lead["analogy"]) < text.index("일간")
    # No table or jargon line is allowed before the conclusion.
    head = text.split(lead["conclusion"])[0]
    assert "오행" not in head and "십성" not in head


def test_chapters_are_question_headings_with_scope_scene_and_closing(full_report):
    chapters = full_report["chapters"]
    assert len(chapters) == 7
    ids = [chapter["id"] for chapter in chapters]
    assert ids[:2] == ["intro", "temperament"] and ids[-2:] == ["basis", "limits"]
    assert [chapter["number"] for chapter in chapters] == list(range(1, 8))
    questions = [chapter["question"] for chapter in chapters]
    # A reader's own question, not a noun label (까요/나요/건지 style, no full stop).
    assert all(question.endswith(("까요", "나요", "지", "?")) and not question.endswith(".")
               for question in questions)
    for chapter in chapters:
        if chapter["id"] in {"temperament", "relationships", "work", "resources"}:
            assert chapter["scene"].startswith("혹시 요즘")
            assert chapter["practice"]
            assert chapter["closing"]
            assert chapter["basis"]
            assert "지장간" in chapter["basis"]           # counting scope stated in the sentence
            assert chapter["why"]["positions"] and chapter["why"]["rules"]
            assert chapter["why"]["period"] == story.PERIOD_NOTE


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
    assert not repeated, sorted(repeated)[:3]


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


def test_glossary_has_twelve_findable_terms(full_report):
    glossary = full_report["glossary"]
    assert len(glossary) == 12
    terms = [entry["term"] for entry in glossary]
    assert len(set(terms)) == 12
    assert {"원국", "천간", "지지", "일간", "일지", "오행", "지장간", "십성", "명궁", "대운"} <= set(terms)
    for entry in glossary:
        assert entry["one_line"] and entry["detail"]
        assert len(entry["one_line"]) <= 80


def test_unknown_birth_time_keeps_the_story_without_inventing_a_hour_pillar(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: four_cards()[:1])
    result = report.build_integrated_report({**PROFILE, "birth_time": ""})
    assert result["computed"]
    assert len(result["chapters"]) == 7
    assert result["lead"]["conclusion"]
    assert "시주" not in result["text"] or "제외" in result["text"]


def test_uncomputed_report_has_neutral_lead_and_no_invented_scene(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [])
    result = report.build_integrated_report(PROFILE)
    assert not result["computed"]
    assert result["lead"]["conclusion"] == story.NEUTRAL_LEAD["conclusion"]
    for chapter in result["chapters"]:
        if chapter["id"] in {"temperament", "relationships", "work", "resources"}:
            assert chapter["scene"] == "" and chapter["practice"] == ""
            assert "계산된 근거가 없어" in chapter["paragraphs"][0]


def test_story_is_deterministic_and_does_not_mutate_claims(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: four_cards())
    first = report.build_integrated_report(deepcopy(PROFILE))
    claims_before = deepcopy(first["themes"])
    second = report.build_integrated_report(deepcopy(PROFILE))
    assert first == second
    assert first["themes"] == claims_before
