"""Anti-slop guard for the integrated report copy and the free/paid note.

A reader on a phone flagged the old wording as floating and AI-shaped: past-tense
meta narration ("~주제였습니다", "~읽힌다는 뜻입니다"), chapter self-description
("이 장은 ~근거를 담았습니다"), a jargon boundary line with an em dash, fortune-cookie
analogies, and a free/paid note that only said what does *not* apply. These checks
keep those phrases out of the shipped sources and out of a generated report, and
keep the note contrasting what is free here with what the paid reading adds.

Fixtures are synthetic charts only; no real birth information.
"""
from itertools import combinations
import json
from pathlib import Path
import re

import pytest

from hermes_ext.harujido import integrated_report, reading_narrative as story
from _harujido_copy import check_narrative
from integrated_invariants import (
    narrative_strings,
    CERTAINTY, CERTAINTY_EXTRA, SLOP, STIFF_ENDINGS,
    assert_no_consecutive_gyeolira, assert_unique_practice_sentences,
)
from test_harujido_integrated_boundary import build, complete_cards

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ROOT / "plugins/hermes_ext/harujido/reading_narrative.py",
    ROOT / "plugins/hermes_ext/harujido/integrated_report.py",
    ROOT / "plugins/hermes_ext/harujido/ziwei_report.py",
    ROOT / "web/harujido_web/static/index.html",
    ROOT / "web/harujido_web/static/reading-flow.js",
    ROOT / "web/harujido_web/static/samples.html",
)


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_shipped_sources_carry_no_flagged_phrase(path):
    text = path.read_text(encoding="utf-8")
    assert [phrase for phrase in SLOP if phrase in text] == []


def test_evasive_practice_closing_is_flagged():
    assert "맞는 설명이 없으면 그렇게 남겨도 돼요" in SLOP


def _reader_prose(result):
    """Every sentence the reading page shows as prose (labels and evidence values excluded)."""
    lead = result["lead"]
    yield result["cross_summary"]
    yield lead["kicker"]
    yield lead["conclusion"]
    yield lead["analogy"]
    for item in lead["boundary"]:
        yield item["text"]
    for chapter in result["chapters"]:
        yield from chapter["paragraphs"]
        for key in ("scene", "practice", "closing"):
            yield chapter[key]


@pytest.mark.parametrize("profile_override", [None, {"birth_time": ""}], ids=["time-known", "time-unknown"])
def test_generated_report_prose_has_no_slop_dash_or_certainty(monkeypatch, profile_override):
    from test_harujido_integrated_boundary import PROFILE
    profile = {**PROFILE, **(profile_override or {})}
    result = build(monkeypatch, complete_cards(), profile)
    prose = [text for text in _reader_prose(result) if text]
    assert prose
    for text in prose:
        assert [phrase for phrase in SLOP if phrase in text] == [], text
        assert [word for word in CERTAINTY if word in text] == [], text
        assert "—" not in text, text


@pytest.mark.parametrize("day,clock,gender", [
    ("1996-04-18", "09:30", "female"),
    ("2002-09-14", "04:30", "female"),  # borrowed stars and tied element counts
    ("1990-05-17", "12:30", "male"),
    ("2026-02-04", "23:30", "male"),
    ("1996-04-18", "", "unknown"),
])
def test_all_rendered_narratives(monkeypatch, day, clock, gender):
    """Include every nested string, even the folded panels and individual tie actions."""
    from datetime import datetime, timezone
    monkeypatch.syspath_prepend(str(ROOT / "web"))
    from harujido_web import service

    profile = dict(birth_date=day, birth_time=clock, gender=gender, timezone="Asia/Seoul")
    report = service.integrated(profile)
    chart = service.chart(profile, now=datetime(2026, 10, 28, tzinfo=timezone.utc))
    summary = chart["natal_summary"]
    markers = chart["natal_marker_reading"]
    assert [line["id"] for line in summary["lines"]] == ["strength", "tension", "balance"]
    assert markers["summary"]["text"] and markers["groups"]
    assert report["cross_summary"] and len(report["chapters"]) == (7 if clock else 6)
    assert "안정감" not in str(report["lead"])
    for value in (report, summary, markers):
        for text in set(narrative_strings(value)):
            check_narrative(text)


@pytest.mark.parametrize("phrase", [
    "앞으로 나아가는 기운", "소식을 전해 주고 싶어요.", "마음이 놓이는 사람", "불안해져요.",
    "부담이 쌓여요.", "안정감", "거리가 가까워질수록", "하다 보면", "한마디로 말하기 어려운 날",
    "그 어긋남이 직접 확인해 볼 단서가 돼요.", "한 박자 늦을 수 있어요.", "15분씩 연습하세요.",
])
def test_narrative_linter_rejects_reported_copy(phrase):
    with pytest.raises(AssertionError):
        check_narrative(phrase)


@pytest.mark.parametrize("sentence", [
    "달의 라시로 첫 선택을 짚으면, 새 메뉴를 바로 주문해요.",
    "출생국 팔신으로 첫 만남을 풀면, 먼저 이름을 밝혀요.",
    "토성 별자리를 지출 관리에 적용하면, 외식을 멈춰요.",
    "수성 별자리를 업무 정리와 연결하면, 같은 양식에 할 일을 옮겨요.",
    "금성의 라시로 만남의 주기를 짚을 때, 기념일을 챙겨요.",
    "일지의 오행으로 연락 습관을 풀 때, 친구에게 전화를 걸어요.",
    "토성 별자리로 공동 비용을 볼 때, 관리비를 어떻게 나눌지 정해요.",
    "출생국 팔문으로 장소 선택을 예로 들면, 바로 다른 곳을 골라요.",
    "출생국 직부성으로 일정 관리의 예를 들면, 매일 진행 상황을 기록해요.",
    "수성의 라시에 따르면, 배운 내용을 다시 적어요.",
])
def test_narrative_linter_rejects_split_subject_in_a_later_sentence(sentence):
    with pytest.raises(AssertionError):
        check_narrative("계산 근거를 확인해요. " + sentence)


@pytest.mark.parametrize(("word", "particles"), [
    ("(새 시도)", ("와", "가", "는")),
    ("(탐구)", ("와", "가", "는")),
    ("(꾸준함)", ("과", "이", "은")),
    ("(유연함)", ("과", "이", "은")),
    ("(소통)", ("과", "이", "은")),
])
def test_particles_follow_the_last_syllable_inside_parentheses(word, particles):
    and_, subject, topic = particles
    assert story._and_particle(word) == and_
    assert story._subject_particle(word) == subject
    assert story._topic_particle(word) == topic


@pytest.mark.parametrize("word,particles", [
    ("쪽(탐구)", ("과", "이", "은", "을", "으로")),
    ("‘시도(꾸준함)’", ("와", "가", "는", "를", "로")),
    ("‘점성술’(탐구)", ("과", "이", "은", "을", "로")),
    ("사주(四柱)", ("와", "가", "는", "를", "로")),
    ("기문둔갑(奇門遁甲)", ("과", "이", "은", "을", "으로")),
    ("쪽", ("과", "이", "은", "을", "으로")),
    ("(점성술)", ("과", "이", "은", "을", "로")),
])
def test_particles_follow_the_main_word(word, particles):
    assert (
        story._and_particle(word), story._subject_particle(word), story._topic_particle(word),
        story._particle(word, "을", "를"), story._instrument_particle(word),
    ) == particles


def test_scenes_use_their_own_domain():
    for theme, scenes in story.SCENES.items():
        assert set(scenes) == set(story.POLE_LABELS)
        assert len(set(scenes.values())) == 5
        assert "이 장은" not in story.CHAPTERS[theme]["scene"]


def test_boundary_lines_are_plain_and_mark_interpretation_as_reference():
    assert [(item["label"], item["text"]) for item in story.BOUNDARY] == [
        ("입력", "생년월일·출생시각 등 직접 입력한 정보"),
        ("계산", "입력값으로 산출한 사주 팔자·명반·별자리·기문국"),
        ("해석", "계산 결과를 일상 언어로 풀어낸 성향 안내 (참고용)"),
    ]


def test_cross_summary_follows_the_lead_and_keeps_its_structured_block(monkeypatch):
    result = build(monkeypatch, complete_cards())
    summary = result["cross_summary"]
    assert summary.startswith("기질 장에서 세 체계가 본 결과예요.")
    assert all(name in summary for name in ("사주", "자미두수", "서양 점성술"))
    supporting = result["supporting_summary_block"]
    assert supporting["section_title"] == "출생 차트 기준 보조 시선"
    assert supporting["systems"] == ["vedic", "qimen"]
    assert supporting["text"].startswith("기질 장에서 두 체계가 본 결과예요.")
    for name in ("베딕 점성술", "기문둔갑"):
        assert name not in summary and name in supporting["text"]
    assert supporting["text"].endswith("‘새 시도’를 짚었어요.")
    assert result["text"].split("\n\n")[3] == "출생 차트 기준 보조 시선\n" + supporting["text"]
    assert "읽습니다" not in summary and "습니다" not in summary
    block = result["cross_summary_block"]
    assert set(block) == {"text", "system", "systems", "highlights"}
    assert block["text"] == summary and block["system"] == "cross"
    assert block["systems"] == ["saju", "ziwei", "western"]
    quoted_poles = {f"‘{label}’" for label in story.POLE_LABELS.values()}
    assert block["highlights"]
    assert all(summary[item["start"]:item["end"]] in quoted_poles for item in block["highlights"])
    assert result["text"].split("\n\n")[2] == summary


def test_cross_summary_still_names_the_honest_exclusion_reason(monkeypatch):
    from test_harujido_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": ""})
    assert "자미두수·서양 점성술·베딕 점성술·기문둔갑은 출생시각을 몰라서 시간에 따라 달라지는 계산은 제외했어요." in result["cross_summary"]
    assert "습니다" not in result["cross_summary"]
    assert result["cross_summary_block"]["systems"] == ["saju"]
    assert "supporting_summary_block" not in result and "출생 차트 기준 보조 시선" not in result["text"]


def test_qimen_particles_follow_its_final_consonant():
    label = story.METHOD_LABELS["qimen"]
    assert label + story._topic_particle(label) == "기문둔갑은"
    assert label + story._subject_particle(label) == "기문둔갑이"
    assert story._join_with_and([label, "사주"]) == "기문둔갑과 사주"


def test_free_report_and_single_paid_card_explain_their_scope_separately():
    html = (ROOT / "web/harujido_web/static/index.html").read_text(encoding="utf-8")
    match = re.search(r'<p id="reading-toc-note"[^>]*>(.*?)</p>', html, flags=re.S)
    assert match
    note = re.sub(r"<[^>]+>", " ", match.group(1))
    assert "전 장 무료" in note and "출생 정보로 풀이한 성향" in note
    assert all(title in note for title in integrated_report.THEMES.values())
    assert "정밀 풀이" not in note and "유료" not in note
    card, = re.findall(r'<section id="premium-interest"[^>]*>(.*?)</section>', html, flags=re.S)
    notice = re.sub(r"<[^>]+>", " ", card)
    assert 'href="/2027"' in card
    assert "2027 신년 리포트" in notice and "무료 키워드와 미리보기" in notice
    for retired in ("종합 정밀 풀이", "한 주제 정밀 풀이", "여기까지 무료", "9,900", "3,900", "유료"):
        assert retired not in notice and retired not in note
    assert [word for word in CERTAINTY if word in note + notice] == []
    assert "—" not in note


# --- Warm 해요체 voice and the optional display name ------------------------------

NAME = "다온"  # fictional
ALL_POLES = tuple(story.POLE_LABELS)


def _lead_with_votes(poles, name):
    themes = [{"id": key, "title": title, "claims": [
        {"id": method, "method": method, "pole": pole} for method, pole in zip(METHODS, poles)
    ]} for key, title in integrated_report.THEMES.items()]
    return story.build_lead(story.build_theme_chapters(themes, [], story.METHOD_LABELS), name)


def _lead_variants(reader_name):
    for pole in ALL_POLES:
        yield pole, _lead_with_votes([pole], reader_name)
    yield "tie", _lead_with_votes(["structure", "connection"], reader_name)
    yield "neutral", _lead_with_votes([], reader_name)


@pytest.mark.parametrize("reader_name", [None, "합성"])
def test_lead_and_explanation_are_distinct(reader_name):
    for pole, lead in _lead_variants(reader_name):
        assert lead["conclusion"] != lead["analogy"], pole


def test_report_and_web_copy_omit_template_fillers(monkeypatch):
    report = build(monkeypatch, complete_cards())
    static = ROOT / "web/harujido_web/static"
    for text in (json.dumps(report, ensure_ascii=False), (static / "index.html").read_text(),
                 (static / "app.js").read_text()):
        for phrase in ("이번 기질 풀이", "이번 관계 풀이", "이번 일과 공부 풀이", "이번 돈과 시간 풀이",
                       "이번 계산에서", "이번 풀이에", "이번 풀이의"):
            assert phrase not in text, phrase


@pytest.mark.parametrize("pole", ALL_POLES)
def test_named_lead_addresses_the_reader_warmly(pole):
    lead = _lead_with_votes([pole], NAME)
    assert lead["kicker"] == f"{NAME}님의 한 줄 요약"
    assert lead["conclusion"] == f"사주로만 읽으면 네 장면 모두에서 {story.LEAD_UNITY_CLAUSE[pole]}"
    assert lead["analogy"] == (f"{NAME}님의 기질, 관계, 일과 공부, 돈과 시간은 "
                               f"{story.POLE_LABELS[pole]}{story._particle(story.POLE_LABELS[pole], '을', '를')} 사주 1개 체계가 짚었어요.")


def test_named_adaptation_lead_matches_the_requested_voice(monkeypatch):
    from test_harujido_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, "display_name": NAME})
    lead = result["lead"]
    assert lead["pole"] == "adaptation"
    assert lead["kicker"] == f"{NAME}님의 한 줄 요약"
    assert lead["conclusion"] == "대부분의 장면에서 상황에 맞춰 움직이는 사람."
    assert lead["analogy"] == (f"{NAME}님의 기질은 5개 중 4개가 유연함, 관계, 일과 공부는 3개 중 2개가 유연함을 짚었어요. "
                               "돈과 시간은 체계마다 의견이 갈렸어요.")
    intro, *_, limits = result["chapters"]
    assert intro["paragraphs"] == [f"네 장면에서 {NAME}님이 어떻게 움직이는지 다섯 체계로 봤어요."]
    assert f"{NAME}님의 실제 행동" in limits["closing"]
    # Sparingly: the theme chapters do not repeat the name in every sentence.
    for chapter in result["chapters"]:
        if chapter["id"] not in {"intro", "limits"}:
            assert NAME not in json.dumps(chapter, ensure_ascii=False), chapter["id"]
    # The share-image source and the recap stay anonymous.
    assert NAME not in result["text"] and all(NAME not in t for t in result["summary"])


@pytest.mark.parametrize("display_name", [None, "", "   ", "\u200b", "\x00\x07", "님", 42])
def test_missing_name_falls_back_to_warm_copy_without_empty_honorific(monkeypatch, display_name):
    from test_harujido_integrated_boundary import PROFILE
    profile = {**PROFILE}
    if display_name is not None:
        profile["display_name"] = display_name
    result = build(monkeypatch, complete_cards(), profile)
    lead = result["lead"]
    assert lead["kicker"] == "한 줄 요약"
    assert lead["conclusion"] == "대부분의 장면에서 상황에 맞춰 움직이는 사람."
    assert lead["analogy"].startswith("기질은 5개 중 4개가 유연함, 관계, 일과 공부는 3개 중 2개가 유연함을 짚었어요.")
    for text in _reader_prose(result):
        assert "님" not in text, text
        assert not re.search(r"(^|\s)(의|은|는|께) ", text), text


@pytest.mark.parametrize("raw,expected", [
    ("  다온  ", "다온"), ("다온님", "다온"), ("누\u200b리", "누리"), ("다\n온", "다온"),
    ("가" * 40, "가" * 30), ("다  온", "다 온"), (None, None), ("", None), ("\t", None),
])
def test_display_name_is_cleaned_before_it_reaches_the_copy(raw, expected):
    from hermes_ext.harujido import integrated_report as report
    assert report._reader_name({"display_name": raw}) == expected
    assert report._reader_name(None) is None and report._reader_name({}) is None


def test_display_name_never_changes_the_calculation(monkeypatch):
    from test_harujido_integrated_boundary import PROFILE
    plain = build(monkeypatch, complete_cards(), PROFILE)
    named = build(monkeypatch, complete_cards(), {**PROFILE, "display_name": NAME})
    for key in ("methods", "themes", "evidence", "limitations", "cross_summary", "cross_summary_block",
                "summary", "text", "glossary"):
        assert plain[key] == named[key], key


@pytest.mark.parametrize("reader_name", [None, NAME], ids=["anonymous", "named"])
def test_all_leads_have_no_stiff_or_certain_words(reader_name):
    for key, lead in _lead_variants(reader_name):
        for text in (lead["conclusion"], lead["analogy"]):
            assert text.endswith(("요.", "사람.")), (key, text)
            assert [p for p in SLOP if p in text] == [], (key, text)
            assert [e for e in STIFF_ENDINGS if e in text] == [], (key, text)
            assert [w for w in CERTAINTY + CERTAINTY_EXTRA if w in text] == [], (key, text)
            assert "—" not in text and "–" not in text, (key, text)
        assert ("님" in lead["kicker"]) == bool(reader_name), key
        assert "님" not in lead["conclusion"], key
        assert ("님" in lead["analogy"]) == bool(reader_name and key != "neutral"), key


@pytest.mark.parametrize("profile_override", [None, {"birth_time": ""}, {"display_name": NAME}],
                         ids=["time-known", "time-unknown", "named"])
def test_reading_story_prose_is_haeyo_throughout(monkeypatch, profile_override):
    from test_harujido_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, **(profile_override or {})})
    prose = [text for text in _reader_prose(result) if text]
    prose += [result["chapters"][0]["why"]["scope"], *(c["basis"] for c in result["chapters"] if c["basis"])]
    for text in prose:
        assert [e for e in STIFF_ENDINGS if e in text] == [], text
        assert [w for w in CERTAINTY + CERTAINTY_EXTRA if w in text] == [], text
        assert "—" not in text, text


def test_new_copy_spells_geumse_correctly():
    for path in SOURCES[:2]:
        assert "금새" not in path.read_text(encoding="utf-8")


# --- Distinct perspective cards: one card per system, each in its own voice --------

METHODS = ("bazi", "ziwei", "western", "vedic", "qimen")
THEMES = ("temperament", "relationships", "work", "resources")
EXPECTED_POLE_LABELS = {
    "initiative": "새 시도", "structure": "꾸준함", "connection": "소통",
    "reflection": "탐구", "adaptation": "유연함",
}
POLES = tuple(EXPECTED_POLE_LABELS)
# Any warm 해요체 ending; "~편이에요." is one choice among many, not the default.
HAEYO_ENDING = re.compile(r"[가-힣]요\.$")
# The card's own landing ("‘A’ 쪽으로 봐요.") and each system's multi-pole head verb.
LANDING_ENDINGS = ("봐요.", *(verb.split()[-1] for verb in story.MULTI_HEAD_VERB.values()))
EXTRA_GUARDS = ("읽습니다", "읽어요", "—", "성공", "실패", "보장", "단정")
# The 100 readings avoid the "~예요" ending; count words such as "하나예요" elsewhere are fine.
READING_ONLY_GUARDS = ("예요",)
LABELS = {method: story.METHOD_LABELS[method] for method in METHODS}
SENTENCE_SPLIT = re.compile(r"(?<=[.?!])\s+")


def _all_method_readings():
    return [(m, t, p, story.METHOD_POLE_READING[m][t][p]) for m in METHODS for t in THEMES for p in POLES]


def _guard_hits(text):
    return ([p for p in SLOP if p in text] + [w for w in CERTAINTY + CERTAINTY_EXTRA if w in text]
            + [e for e in STIFF_ENDINGS if e in text] + [g for g in EXTRA_GUARDS if g in text])


def test_report_and_narrative_use_the_five_approved_pole_labels():
    assert integrated_report.POLES == EXPECTED_POLE_LABELS
    assert story.POLE_LABELS == EXPECTED_POLE_LABELS
    assert story.POLE_WORDS == EXPECTED_POLE_LABELS


def test_method_pole_reading_covers_five_systems_four_themes_five_poles():
    table = story.METHOD_POLE_READING
    assert tuple(table) == METHODS
    for method in METHODS:
        assert tuple(table[method]) == THEMES, method
        for theme in THEMES:
            assert tuple(table[method][theme]) == POLES, (method, theme)
            for pole in POLES:
                assert isinstance(table[method][theme][pole], str) and table[method][theme][pole].strip()
    # The shared consensus table stays for multi-system openings.
    assert set(story.POLE_READING) == set(THEMES)


def test_all_hundred_method_readings_are_globally_unique():
    texts = [text for *_, text in _all_method_readings()]
    assert len(texts) == len(set(texts)) == 100
    shared = set(texts) & {text for theme in story.POLE_READING.values() for text in theme.values()}
    assert shared == set()


def test_examples_describe_their_pole_behavior():
    # Require concrete cues in the example itself, before the card adds a label.
    for method, theme, pole, text in _all_method_readings():
        context = method, theme, pole, text
        if pole == "initiative":
            assert re.search(r"새|처음|첫", text), context
            assert re.search(r"바로|먼저|기다리지 않고|부터|자청|나자마자", text), context
            assert not re.search(r"\b안부|정기 연락", text), context
        elif pole == "structure":
            assert re.search(r"매[일주달]|마다|같은|늘 |정한 .*지키|정해 둔 순서", text), context
            assert not re.search(r"돌아가며|번갈아|바꿔|바꾸|옮기", text), context
        elif pole == "connection":
            assert re.search(r"의견|묻|물어|의논|공통점|추천|서로|상의|조율|일정을 맞춰|공유|함께 짜", text), context
        elif pole == "reflection":
            assert re.search(r"전에|한 뒤", text), context
            assert re.search(r"대조|다시 읽|확인|비교|검토|세어|찾아|따져|펼쳐", text), context
        elif pole == "adaptation":
            condition = r"(?:면 | 날| 달에|힘들 때|어려운)"
            adjustment = r"(?:대신|옮|나눠|다시 나누|줄이|고치|바꾸|바꿔|돌리|문자로)"
            assert re.search(condition + ".*" + adjustment, text), context


def test_gyeolira_is_rare_and_cannot_land_on_neighboring_systems():
    readings = _all_method_readings()
    assert sum(text.count("결이라") for _, _, _, text in readings) <= 2
    # When other systems are unavailable, any two can become neighbors in this theme.
    for theme in THEMES:
        systems = {m for m, t, _, text in readings if t == theme and "결이라" in text}
        assert len(systems) <= 1, (theme, systems)


def _trigrams(text):
    compact = re.sub(r"\s+", "", text)
    return {compact[i:i + 3] for i in range(len(compact) - 2)}


def _word_bigrams(text):
    words = re.findall(r"[가-힣A-Za-z0-9]+", text)
    return {(a, b) for a, b in zip(words, words[1:])}


def test_trigram_overlap_stays_at_most_one_quarter_across_all_readings():
    trigrams = {(m, t, p): _trigrams(text) for m, t, p, text in _all_method_readings()}
    for (left, a), (right, b) in combinations(trigrams.items(), 2):
        assert len(a & b) / len(a | b) <= 0.25, (left, right)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("pole", POLES)
def test_same_theme_and_pole_reads_differently_in_every_system(theme, pole):
    rows = {m: story.METHOD_POLE_READING[m][theme][pole] for m in METHODS}
    for i, a in enumerate(METHODS):
        clauses_a = {c.strip() for c in rows[a].split(",")}
        for b in METHODS[i + 1:]:
            ta, tb = _trigrams(rows[a]), _trigrams(rows[b])
            assert len(ta & tb) / len(ta | tb) < 0.25, (a, b, rows[a], rows[b])
            wa, wb = _word_bigrams(rows[a]), _word_bigrams(rows[b])
            assert len(wa & wb) <= 2, (a, b, wa & wb)
            assert clauses_a.isdisjoint({c.strip() for c in rows[b].split(",")}), (a, b)


@pytest.mark.parametrize("method,theme,pole,text", _all_method_readings(),
                         ids=lambda v: v if isinstance(v, str) and len(v) < 15 else "")
def test_every_method_reading_is_warm_haeyo_and_free_of_flagged_words(method, theme, pole, text):
    check_narrative(text)
    assert HAEYO_ENDING.search(text), text
    assert text.split()[-1] not in LANDING_ENDINGS, text
    assert _guard_hits(text) == [], text
    assert [g for g in READING_ONLY_GUARDS if g in text] == [], text
    assert "–" not in text and "\n" not in text


def _combined_outputs():
    """Every multi-pole paragraph shape the chapter can print for every system and theme."""
    labels = story.METHOD_LABELS
    for method in METHODS:
        for theme in THEMES:
            yield story.method_multi_pole_reading(method, theme, POLES)
            yield story._system_card(theme, method, list(POLES), labels)
            for i, a in enumerate(POLES):
                yield story._system_card(theme, method, [a], labels)
                for b in POLES[i + 1:]:
                    yield story._system_card(theme, method, [a, b], labels)
                    yield story._system_card(theme, method, [b], labels, also=a)
            claims = [{"id": f"{method}{i}", "method": method, "pole": pole} for i, pole in enumerate(POLES)]
            for block in story._theme_blocks({"id": theme}, claims + claims[:1], labels):
                if block["role"] != "summary":
                    yield block["text"]


WRONG_PARTICLES = ("사주은", "두수은", "점성술는", "둔갑는", "시도’과", "꾸준함’와", "소통’와", "탐구’과", "유연함’와",
                   "시도’을", "꾸준함’를", "소통’를", "탐구’을", "유연함’를")


@pytest.mark.parametrize("poles,joined", [
    (("initiative", "structure"), "‘새 시도’와 ‘꾸준함’"),
    (("structure", "connection"), "‘꾸준함’과 ‘소통’"),
    (("connection", "reflection"), "‘소통’과 ‘탐구’"),
    (("reflection", "adaptation"), "‘탐구’와 ‘유연함’"),
    (("adaptation", "initiative"), "‘유연함’과 ‘새 시도’"),
])
def test_quoted_pole_labels_take_their_spoken_and_particle(poles, joined):
    assert story._list_poles(poles) == story._join_poles(poles) == joined


def test_combined_multi_pole_paragraphs_pass_every_guard():
    outputs = list(_combined_outputs())
    assert len(outputs) > 500
    for text in outputs:
        check_narrative(text)
        assert _guard_hits(text) == [], text
        assert [w for w in WRONG_PARTICLES if w in text] == [], text


def _claims(pairs):
    return [{"id": f"c{i}", "method": method, "pole": pole} for i, (method, pole) in enumerate(pairs)]


def _practice_for(theme_id, pairs):
    claims = _claims(pairs)
    _, differences = integrated_report._compare(claims)
    theme = {"id": theme_id, "title": theme_id, "claims": claims, "differences": differences}
    chapter, = story.build_theme_chapters([theme], [], story.METHOD_LABELS)
    assert_unique_practice_sentences(chapter)
    return chapter["practice"]


@pytest.mark.parametrize("theme_id", THEMES)
def test_tie_and_split_practices_follow_the_chapter_verdict(theme_id):
    same_system = _practice_for(theme_id, [("ziwei", "initiative"), ("ziwei", "structure")])
    different_systems = _practice_for(theme_id, [
        ("bazi", "initiative"), ("ziwei", "structure"), ("western", "structure"),
        ("vedic", "initiative"), ("qimen", "reflection"),
    ])
    assert same_system == story.CHAPTERS[theme_id]["tie"].format(poles="‘새 시도’와 ‘꾸준함’")
    assert different_systems == story.TIE_PRACTICE[theme_id]["initiative", "structure"]


@pytest.mark.parametrize("theme_id", THEMES)
@pytest.mark.parametrize("leader", POLES)
def test_solo_practice_stays_one_reviewed_action(theme_id, leader):
    agreed = [("western", leader), ("vedic", leader)]
    other = next(pole for pole in POLES if pole != leader)
    practice = _practice_for(theme_id, agreed)
    assert practice
    with_differences = _practice_for(theme_id, [*agreed, ("qimen", other)])
    assert with_differences == practice


SYNTHETIC_CHAPTERS = {
    "one-system-consensus": ("work", _claims([("western", "adaptation")])),
    "bazi-tie-fire-earth": ("resources", _claims([("bazi", "initiative"), ("bazi", "structure")])),
    "bazi-tie-plus-others": ("resources", _claims([("bazi", "initiative"), ("bazi", "structure"),
                                                   ("ziwei", "structure"), ("western", "adaptation"),
                                                   ("vedic", "initiative"), ("qimen", "reflection")])),
    "ziwei-two-ming-stars": ("temperament", _claims([("bazi", "structure"), ("ziwei", "connection"),
                                                     ("ziwei", "adaptation"), ("western", "adaptation")])),
    "ziwei-quan-ke-split": ("work", _claims([("bazi", "structure"), ("ziwei", "structure"),
                                             ("ziwei", "initiative"), ("qimen", "initiative")])),
    "two-two-tie": ("temperament", _claims([("bazi", "adaptation"), ("western", "adaptation"),
                                            ("vedic", "structure"), ("qimen", "structure")])),
    "five-way-tie": ("relationships", _claims([("bazi", "initiative"), ("ziwei", "structure"),
                                               ("western", "connection"), ("vedic", "reflection"),
                                               ("qimen", "adaptation")])),
    "same-pole-everywhere-tie": ("work", _claims([(m, p) for m in METHODS for p in ("connection", "reflection")])),
}


def _single_blocks(blocks):
    return [block for block in blocks if block["system"] != "cross"]


def _body_sentences(block):
    return [s for s in SENTENCE_SPLIT.split(block["text"]) if s]


@pytest.mark.parametrize("case", list(SYNTHETIC_CHAPTERS))
def test_synthetic_chapters_have_one_card_per_system_and_no_copied_sentence(case):
    theme_id, claims = SYNTHETIC_CHAPTERS[case]
    chapter = story.build_theme_chapters([{"id": theme_id, "title": theme_id, "claims": claims}],
                                         [], story.METHOD_LABELS)[0]
    singles = _single_blocks(chapter["paragraph_blocks"])
    systems = [block["system"] for block in singles]
    assert len(systems) == len(set(systems)), (case, chapter["paragraphs"])
    summary = chapter["paragraph_blocks"][0]
    computed = {c["method"] for c in claims}
    poles = {m: {c["pole"] for c in claims if c["method"] == m} for m in computed}
    split = {m for m in computed if len(poles[m]) > 1}
    support = {p: {m for m in computed if poles[m] == {p}} for p in POLES}
    peak = max(map(len, support.values()))
    leaders = [p for p in POLES if peak and len(support[p]) == peak]
    assert summary["role"] == "summary" and summary["system"] == "cross"
    supporting = {m for p in leaders for m in support[p]}
    if not leaders:
        assert summary["mode"] == "split" and not summary["top_pole"] and not summary["tie_options"]
        assert "동률" not in summary["text"] and "우세" not in summary["headline"]
        assert summary["headline"] == "여러 방향"
        assert "표씩" not in summary["basis_line"] and "체계 중" not in summary["basis_line"]
        assert all(story.POLE_LABELS[p] in summary["reading"] for p in set.union(*poles.values()))
    elif len(leaders) == 1 and peak * 2 <= len(computed):
        assert summary["mode"] == "divided" and summary["top_pole"] is None
        assert summary["headline"] == "여러 방향" and not summary["tie_options"]
        assert summary["reading"] == story.CHAPTERS[theme_id]["multiway_reading"]
        assert summary["practice"] == story.REFLECTIONS[theme_id]
    elif len(leaders) == 1:
        assert summary["label"] == ("큰 줄기" if summary["mode"] == "solo" else "두 방향 비교")
        pole_label = story.POLE_LABELS[leaders[0]]
        assert summary["headline"] == pole_label
        if len(computed) == 1:
            assert summary["basis_line"] == f"{story.METHOD_LABELS[next(iter(computed))]} 1개 체계가 {pole_label}"
        else:
            assert summary["basis_line"].split(" · ")[0] == f"{len(computed)}개 체계 중 {peak}개가 {pole_label}"
    else:
        assert summary["label"] == "동률 비교"
        assert summary["headline"] == "갈림"
        assert summary["basis_line"].split(" · ")[0] == (
            f"{len(computed)}개 체계에서 {story.count_word(len(leaders))} 방향에 {peak}표씩"
        )
        if theme_id == "relationships":
            assert all(story.POLE_LABELS[p] in summary["basis_line"] for p in leaders)
            assert "해석이 갈려요" in summary["basis_line"]
        named = summary["reading"] if len(leaders) == 2 else summary["basis_line"]
        assert {p for p, name in story.POLE_LABELS.items() if name in named} == set(leaders)
    for method in computed:
        name = story.METHOD_LABELS[method]
        if method in split:
            assert f"{story._with_topic_particle(name)} {story.count_word(len(poles[method]))} 방향" in summary["basis_line"]
        elif len(computed) > 1:
            assert name not in summary["basis_line"]
    groups = (("majority", supporting), ("minority", computed - supporting - split), ("split", split))
    if summary["mode"] == "divided":
        groups = (("evidence", computed - split), ("split", split))
    expected = [(system, role) for role, methods in groups
                for method, system in story.SYSTEM_IDS.items() if method in methods]
    expected.sort(key=lambda row: row[0] in ("vedic", "qimen"))
    assert [(b["system"], b["role"]) for b in singles] == expected
    for block in singles:
        assert (block.get("section_title") == "출생 차트 기준 보조 시선") == (block["system"] in ("vedic", "qimen"))
    sentences = [s for block in singles for s in _body_sentences(block)]
    assert len(sentences) == len(set(sentences)), (case, sentences)
    for text in chapter["paragraphs"]:
        assert _guard_hits(text) == [], text


def test_two_two_tie_keeps_the_tie_frame_and_four_distinct_cards():
    theme_id, claims = SYNTHETIC_CHAPTERS["two-two-tie"]
    blocks = story.build_theme_chapters([{"id": theme_id, "title": "기질", "claims": claims}],
                                        [], story.METHOD_LABELS)[0]["paragraph_blocks"]
    assert blocks[0]["system"] == "cross"
    assert blocks[0]["basis_detail"].startswith("베딕 점성술·기문둔갑(2개)의 ‘꾸준함’, 사주·서양 점성술(2개)의 ‘유연함’")
    assert [b["system"] for b in blocks[1:]] == ["saju", "western", "vedic", "qimen"]
    texts = [b["text"] for b in blocks[1:]]
    assert len(set(texts)) == 4
    adaptation, structure = "‘유연함’", "‘꾸준함’"
    # Insight first, the pole last; the second card on a pole says so with 도.
    assert texts == [
        f"사주에서는 {story.METHOD_POLE_READING['bazi']['temperament']['adaptation']} 그래서 {adaptation} 쪽으로 봐요.",
        f"서양 점성술에서는 {story.METHOD_POLE_READING['western']['temperament']['adaptation']} "
        f"서양 점성술도 그래서 {adaptation} 쪽으로 봐요.",
        f"베딕 점성술에서는 {story.METHOD_POLE_READING['vedic']['temperament']['structure']} 그런 만큼 {structure} 쪽으로 봐요.",
        f"기문둔갑에서는 {story.METHOD_POLE_READING['qimen']['temperament']['structure']} "
        f"기문둔갑도 그래서 {structure} 쪽으로 봐요.",
    ]


@pytest.mark.parametrize("profile_override", [None, {"birth_time": ""}], ids=["time-known", "time-unknown"])
def test_real_five_system_report_has_one_card_per_system_per_chapter(monkeypatch, profile_override):
    from test_harujido_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, **(profile_override or {})})
    for chapter in result["chapters"]:
        if chapter["group"] != "themes":
            continue
        singles = _single_blocks(chapter["paragraph_blocks"])
        systems = [block["system"] for block in singles]
        assert len(systems) == len(set(systems)), (chapter["id"], chapter["paragraphs"])
        sentences = [s for block in singles for s in _body_sentences(block)]
        assert len(sentences) == len(set(sentences)), chapter["id"]
    methods = {row["method"]: row for row in result["methods"] if row["used_in_reading"]}
    takeaways = [row["takeaway"] for row in methods.values()]
    assert len(takeaways) == len(set(takeaways))


@pytest.mark.parametrize("stars,poles,reason", [
    (["太陽", "巨門"], ("connection", "reflection"),
     "명궁에 주성이 없어 맞은편 천이궁의 별 여럿을 빌려(대궁 차성)"),
    (["紫微"], ("initiative",), "명궁에 주성이 없어 맞은편 천이궁의 별을 빌려"),
], ids=["two-poles", "one-pole"])
def test_borrowed_ming_has_one_clear_ziwei_card_in_each_chapter(monkeypatch, stars, poles, reason):
    cards = {card.method: card for card in complete_cards()}
    cards["ziwei"].facts["stars"] = {"0": [], "6": stars}
    # With one borrowed pole, Ziwei shares the leading pole in both chapters.
    cards["western"].facts["planet_positions"] = [{"name": name, "longitude": 5.0} for name in ("Sun", "Venus")]
    cards["vedic"].facts["graha_positions"] = [
        {"name": name, "rashi": "Mesha", "degree": 5.0} for name in ("Moon", "Venus")
    ]
    result = build(monkeypatch, list(cards.values()))
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    openings = []
    for number, theme in enumerate(("temperament", "relationships"), start=2):
        chapter = chapters[theme]
        assert chapter["number"] == number
        blocks = chapter["paragraph_blocks"]
        assert {system for block in blocks for system in block["systems"]} == set(story.SYSTEM_IDS.values())
        if len(poles) == 1:
            assert blocks[0]["system"] == "cross" and "ziwei" in blocks[0]["systems"]
        singles = _single_blocks(blocks)
        systems = [block["system"] for block in singles]
        assert len(systems) == len(set(systems))
        [ziwei] = [block["text"] for block in singles if block["system"] == "ziwei"]
        opening = SENTENCE_SPLIT.split(ziwei, maxsplit=1)[0]
        assert opening.startswith("자미두수는 ") and reason in opening and "대궁 차성" in opening, opening
        openings.append(opening)
        assert "명궁에 놓인 별" not in ziwei and "명궁의 별" not in ziwei
        # The borrowing note comes first; the poles wait for the closing sentence.
        landing = [s for s in _body_sentences({"text": ziwei}) if "‘" in s][-1]
        for pole in poles:
            assert f"‘{story.POLE_LABELS[pole]}’" not in opening
            assert f"‘{story.POLE_LABELS[pole]}’" in landing
            reading = story.METHOD_POLE_READING["ziwei"][theme][pole]
            assert reading.removeprefix("명궁의 별") in ziwei
        positions = [position for position in chapter["why"]["positions"] if position.startswith("자미두수 ·")]
        assert len(positions) == len(stars)
        assert all("명궁 공궁 · 천이궁 차성" in position and "(대궁 차성)" in position for position in positions)
        sentences = [sentence for block in singles for sentence in _body_sentences(block)]
        assert len(sentences) == len(set(sentences)), (theme, sentences)
        for paragraph in chapter["paragraphs"]:
            assert _guard_hits(paragraph) == [], paragraph
    assert len(openings) == len(set(openings))

    note = ("자미두수 명궁에 주성이 없는 공궁이라, 기질·관계 풀이에서는 "
            "맞은편 대궁(천이궁)의 주성을 빌려(대궁 차성) 참고했어요.")
    ziwei_block, = [block for block in chapters["limits"]["paragraph_blocks"] if block["system"] == "ziwei"]
    combined = ziwei_block["text"]
    assert ziwei_block["systems"] == ["ziwei"] and "iztro의 양력→음력 변환" in combined
    assert _guard_hits(combined) == []
    assert combined.count(note) == result["text"].count(note) == 1
    assert result["limitations"].count(combined) == 1


def test_nonempty_ming_keeps_its_existing_card_copy(monkeypatch):
    ziwei = next(card for card in complete_cards() if card.method == "ziwei")
    ziwei.facts["stars"] = {"0": ["太陽", "巨門"], "6": ["紫微"]}
    result = build(monkeypatch, [ziwei])
    for chapter in result["chapters"][1:3]:
        [text] = [block["text"] for block in chapter["paragraph_blocks"] if block["system"] == "ziwei"]
        assert text == ("자미두수에서는 명궁에 놓인 별이 여럿이라 두 방향이 함께 보여요. "
                        + story.METHOD_POLE_READING['ziwei'][chapter['id']]['connection']
                        .replace("명궁의 별", "한쪽 별", 1) + " "
                        + story.METHOD_POLE_READING['ziwei'][chapter['id']]['reflection']
                        .replace("명궁의 별", "다른 별", 1) + " "
                        + "그래서 ‘소통’과 ‘탐구’ 쪽을 함께 봐요. "
                        + story.METHOD_MULTI_SYNTHESIS[("ziwei", chapter["id"])])
    assert "대궁 차성" not in result["text"]


def test_multi_pole_synthesis_has_twenty_distinct_clean_closing_lines():
    table = story.METHOD_MULTI_SYNTHESIS
    assert set(table) == {(m, t) for m in METHODS for t in THEMES}
    lines = list(table.values())
    assert len(lines) == len(set(lines)) == 20
    assert story.CAVEAT not in lines
    for (method, theme), line in table.items():
        assert _guard_hits(line) == [], (method, theme, line)
        assert line.endswith("요.") and "\n" not in line, line
        assert story.multi_pole_synthesis(method, theme) == line
    # A theme outside the four chapters still gets that system's own closing line.
    for method in METHODS:
        fallback = story.multi_pole_synthesis(method, "unknown")
        assert fallback == story.METHOD_MULTI_SYNTHESIS_FALLBACK[method] and _guard_hits(fallback) == []


def test_multi_pole_cards_never_open_two_sentences_alike():
    from integrated_invariants import assert_card_openers_vary
    for text in _combined_outputs():
        assert_card_openers_vary(text)
    for method in METHODS:
        for theme in THEMES:
            for count in range(2, len(POLES) + 1):
                body = story.method_multi_pole_reading(method, theme, POLES[:count])
                assert_card_openers_vary(body)
                # Every reading after the head opens with an ordinal, not the anchor.
                starts = [s.split()[0] for s in SENTENCE_SPLIT.split(body)[:count]]
                assert starts[:2] == ["한쪽", "다른"], (method, theme, body)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("theme", THEMES)
def test_single_pole_readings_keep_their_own_anchor(method, theme):
    for pole in POLES:
        reading = story.METHOD_POLE_READING[method][theme][pole]
        assert story.method_reading(method, theme, pole) == reading
        assert story.method_multi_pole_reading(method, theme, [pole]) == (
            f"{reading} {story.METHOD_MULTI_SYNTHESIS[(method, theme)]}")


@pytest.mark.parametrize("text", [
    "자미두수는 대궁 차성으로 기질을 함께 봐요. 빌려 본 별이 자리를 지키는 태도를 보여 줘서, 기억돼요. "
    "빌려 본 별이 앞에 서는 태도를 보여 줘서, 맡는 편이에요.",
    "자미두수는 이 주제를 함께 봐요. 명궁의 별이 앞장서는 태도라, 많아요. 다음 문장이에요. 명궁의 별이 말을 아끼는 태도라, 남아요.",
], ids=["borrowed-reported", "ming-non-consecutive"])
def test_opener_guard_rejects_the_reported_repetition(text):
    from integrated_invariants import assert_card_openers_vary
    with pytest.raises(AssertionError):
        assert_card_openers_vary(text)


# --- Insight first, conclusion last ------------------------------------------------

def test_all_hundred_readings_read_naturally_after_the_system_prefix():
    """"{system}에서는 " + reading never says 에서 twice in the opening clause."""
    from integrated_invariants import assert_no_double_locative
    for method, theme, pole, text in _all_method_readings():
        assert_no_double_locative(f"{LABELS[method]}에서는 {text}")
        takeaway = story.method_takeaway({theme: [{"pole": pole}]}, method)
        assert takeaway == f"{story.CHAPTERS[theme]['title']}에서는 {text}"
        assert_no_double_locative(takeaway)
        # Even themes that seldom supply a method's first takeaway can appear in 06.
        basis = story.build_basis_chapter([dict(used_in_reading=True, label=LABELS[method],
                                                takeaway=takeaway, calculation_basis="")], 6)
        check_narrative(basis["paragraphs"][0])
        assert story._system_card(theme, method, [pole], story.METHOD_LABELS).startswith(
            f"{LABELS[method]}에서는 {text} ")
    reasons = [((m, t), story.multi_pole_reason(m, t)) for m in METHODS for t in THEMES]
    for (method, theme), reason in reasons:
        assert_no_double_locative(story._multi_head(method, theme, 2, story.METHOD_LABELS))
    # Systems without their own reason table still open differently from each other.
    assert len(set(story.MULTI_POLE_REASON_FALLBACK.values())) == len(METHODS)


def test_single_system_cards_open_with_what_the_system_saw():
    from integrated_invariants import assert_insight_first, assert_no_double_locative
    singles = [text for text in _combined_outputs()
               if text.startswith(tuple(LABELS.values())) and "·" not in text.split(" ", 1)[0]]
    assert len(singles) > 400
    for text in singles:
        assert_insight_first(text)
        assert_no_double_locative(text)
        # The pole is named only after the system's own observation.
        assert "‘" not in SENTENCE_SPLIT.split(text, maxsplit=1)[0], text


@pytest.mark.parametrize("case", list(SYNTHETIC_CHAPTERS))
def test_synthetic_chapter_cards_differ_and_mark_a_repeated_pole(case):
    from integrated_invariants import assert_chapter_cards_distinct
    theme_id, claims = SYNTHETIC_CHAPTERS[case]
    chapter = story.build_theme_chapters([{"id": theme_id, "title": theme_id, "claims": claims}],
                                         [], story.METHOD_LABELS)[0]
    assert_chapter_cards_distinct(chapter["paragraph_blocks"])
    assert_no_consecutive_gyeolira(chapter["paragraph_blocks"])


def test_third_card_on_one_pole_says_yeoksi():
    claims = _claims([("bazi", "connection"), ("western", "connection"), ("vedic", "connection"),
                      ("qimen", "reflection")])
    blocks = story.build_theme_chapters([{"id": "work", "title": "일과 공부", "claims": claims}],
                                        [], story.METHOD_LABELS)[0]["paragraph_blocks"]
    cards = {block["system"]: block["text"] for block in blocks if block["system"] != "cross"}
    assert cards["saju"].endswith("그래서 ‘소통’ 쪽으로 봐요.")
    assert cards["western"].endswith("서양 점성술도 그래서 ‘소통’ 쪽으로 봐요.")
    assert cards["vedic"].endswith("베딕 점성술 역시 ‘소통’ 쪽으로 이어져요.")
    assert "같은 이유" not in " ".join(cards.values())


@pytest.mark.parametrize("blocks", [
    [{"system": "ziwei", "text": "자미두수는 이 주제를 ‘유연함’ 쪽으로 봐요. 화록이 붙은 별이 흐름을 바꾸는 성격이라, 쓰이는 편이에요."}],
    [{"system": "saju", "text": "사주에서는 팔자에서 뜨겁게 움직이는 기운이 많아, 쓰는 편이에요. 그래서 ‘새 시도’ 쪽으로 봐요."}],
    [{"system": "ziwei", "text": "자미두수에서는 화록이 붙은 별이 흐름을 바꾸는 성격이라, 쓰이는 편이에요. 그래서 ‘유연함’ 쪽으로 봐요."},
     {"system": "western", "text": "서양 점성술에서는 토성 별자리가 틀을 고쳐 쓰는 결이라, 바꿔 보는 편이에요. 그래서 ‘유연함’ 쪽으로 봐요."}],
    [{"system": "western", "text": "서양 점성술에서는 근거가 여럿이라 두 방향이 함께 보여요. 그래서 ‘소통’과 ‘탐구’ 쪽을 함께 봐요."},
     {"system": "vedic", "text": "베딕 점성술에서는 근거가 여럿이라 두 방향이 함께 보여요. 그래서 ‘꾸준함’ 쪽으로 봐요."}],
], ids=["conclusion-first", "double-locative", "repeated-pole-without-do", "shared-opening-clause"])
def test_chapter_card_guard_rejects_the_reported_patterns(blocks):
    from integrated_invariants import assert_chapter_cards_distinct
    with pytest.raises(AssertionError):
        assert_chapter_cards_distinct(blocks)


# --- Prose rhythm ------------------------------------------------------------------

def _ending(text):
    return text.split()[-1]


def test_pyeonieyo_stays_a_minority_ending():
    """63 of 100 readings once ended on "~편이에요.", so a chapter of single-system
    cards chimed the same ending three or four times in a row."""
    method = [_ending(text) for *_, text in _all_method_readings()]
    assert method.count("편이에요.") < 0.35 * len(method)
    shared = [_ending(text) for theme in story.POLE_READING.values() for text in theme.values()]
    assert shared.count("편이에요.") < 0.35 * len(shared)


@pytest.mark.parametrize("theme", THEMES)
def test_no_three_systems_share_an_ending_within_a_theme(theme):
    """Any three systems can sit next to each other in a chapter, and a multi-pole
    card prints one system's readings back to back. So within a theme an ending
    belongs to at most two systems, and to at most two poles of one system; then
    no chart can line up three cards (or three readings) on the same ending."""
    owners = {}
    for method in METHODS:
        endings = [_ending(story.METHOD_POLE_READING[method][theme][pole]) for pole in POLES]
        for ending in set(endings):
            assert endings.count(ending) <= 2, (method, theme, ending)
            owners.setdefault(ending, set()).add(method)
    crowded = {ending: sorted(methods) for ending, methods in owners.items() if len(methods) > 2}
    assert crowded == {}, (theme, crowded)


@pytest.mark.parametrize("case", list(SYNTHETIC_CHAPTERS))
def test_synthetic_chapters_keep_prose_rhythm(case):
    from integrated_invariants import assert_card_rhythm
    theme_id, claims = SYNTHETIC_CHAPTERS[case]
    chapter = story.build_theme_chapters([{"id": theme_id, "title": theme_id, "claims": claims}],
                                         [], story.METHOD_LABELS)[0]
    for block in chapter["paragraph_blocks"]:
        assert_card_rhythm(block["text"])


def test_every_combined_card_keeps_prose_rhythm():
    from integrated_invariants import assert_card_rhythm
    for text in _combined_outputs():
        assert_card_rhythm(text)


@pytest.mark.parametrize("blocks", [
    [{"system": "saju", "text": "사주에서는 일간에 앞으로 나아가는 기운이 있어서, 손을 대 보는 편이에요. 그래서 ‘새 시도’ 쪽으로 봐요."},
     {"system": "ziwei", "text": "자미두수에서는 명궁의 별이 앞에 서는 태도를 보여 줘서, 자주 맡는 편이에요. 자미두수도 그래서 ‘새 시도’ 쪽으로 봐요."},
     {"system": "western", "text": "서양 점성술에서는 태양 별자리가 적극적인 표현 결이라, 먼저 보여 주는 편이에요. 서양 점성술 역시 ‘새 시도’ 쪽으로 이어져요."}],
], ids=["three-pyeonieyo-cards"])
def test_rhythm_guard_rejects_three_cards_on_one_ending(blocks):
    from integrated_invariants import assert_chapter_cards_distinct
    with pytest.raises(AssertionError):
        assert_chapter_cards_distinct(blocks)


def test_rhythm_guard_rejects_three_sentences_on_one_ending_in_a_card():
    from integrated_invariants import assert_card_rhythm
    with pytest.raises(AssertionError):
        assert_card_rhythm("한쪽 별은 맡는 편이에요. 다른 별은 남는 편이에요. 또 다른 별은 쓰는 편이에요.")


# --- Free 나의 팔자 and reading voice ---------------------------------------------------

@pytest.mark.parametrize("birth_date,birth_time,empty_ming", [
    ("1990-05-17", "12:30", False),
    ("1990-05-07", "09:30", True),
], ids=["ming-with-stars", "empty-ming"])
def test_free_chart_and_readings_never_say_ilgseumnida(monkeypatch, tmp_path, birth_date, birth_time, empty_ming):
    """The free 대운·세운·명궁 cards once closed on "~경향으로 읽습니다."; the whole
    free chart, the integrated report and today's reading stay in 해요체."""
    import secrets
    from datetime import datetime, timezone
    from harujido_web import create_app
    monkeypatch.setattr(integrated_report, "adapt_all", lambda *_args, **_kwargs: complete_cards())
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"), "COOKIE_SECURE": False,
                      "NOW": datetime(2026, 10, 28, 1, tzinfo=timezone.utc), "INTEGRATED_ENABLED": True})
    client = app.test_client()
    headers = {"X-CSRF-Token": client.get("/api/session").json["csrf"]}
    profile = {"birth_date": birth_date, "birth_time": birth_time, "timezone": "Asia/Seoul", "gender": "male"}
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200

    chart = client.get("/api/chart", headers=headers).get_json()
    ming, = chart["ziwei"]["palaces"]
    assert ming["is_empty"] is empty_ming and ming["reading"]
    assert "니다." not in ming["reading"]
    if not empty_ming:
        assert ming["reading"].endswith("경향을 봐요.") and "이 체계에서는" in ming["reading"]
    for key in ("dayun", "seun", "ziwei", "natal_summary"):
        encoded = json.dumps(chart[key], ensure_ascii=False)
        assert "읽습니다" not in encoded, key
    for path in ("/api/readings/integrated", "/api/readings/today"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, path
        assert "읽습니다" not in json.dumps(response.get_json(), ensure_ascii=False), path


def test_paid_period_and_palace_readings_never_say_ilgseumnida():
    """The dayun/seun interpretations and every palace reading feed the paid reading and
    /samples; they speak in 해요체 too."""
    from hermes_ext.harujido import dayun_report, seun_report, ziwei_report
    lines = [*dayun_report.TEN_GOD_REFLECTION.values(), *seun_report.YEAR_READING.values()]
    stars = [{"hanja": hanja, "korean": korean} for hanja, korean in ziwei_report.STAR_KOREAN.items()
             if hanja in ziwei_report.STAR_THEME]
    for star in stars:
        lines.append(ziwei_report.ming_only_reading([star]))
        lines.append(ziwei_report._palace_reading("영역이에요.", [], [star], "천이궁"))
    lines.append(ziwei_report._palace_reading("영역이에요.", [], [], "천이궁"))
    for line in lines:
        assert "읽습니다" not in line and "참고합니다" not in line, line
    # Star names without a final consonant take 를 (자미를 빌려), the rest 을 (칠살을 빌려).
    assert "자미를 빌려(대궁 차성)" in ziwei_report._palace_reading("", [], [{"hanja": "紫微", "korean": "자미"}], "천이궁")
    assert "칠살을 빌려(대궁 차성)" in ziwei_report._palace_reading("", [], [{"hanja": "七殺", "korean": "칠살"}], "천이궁")


def test_multi_pole_heads_end_differently_per_system():
    verbs = [story.MULTI_HEAD_VERB[method].split()[-1] for method in METHODS]
    assert len(set(verbs)) == len(METHODS)
    readings = {_ending(text) for *_, text in _all_method_readings()}
    assert readings.isdisjoint(verbs)
