"""Anti-slop guard for the integrated report copy and the free/paid note.

A reader on a phone flagged the old wording as floating and AI-shaped: past-tense
meta narration ("~주제였습니다", "~읽힌다는 뜻입니다"), chapter self-description
("이 장은 ~근거를 담았습니다"), a jargon boundary line with an em dash, fortune-cookie
analogies, and a free/paid note that only said what does *not* apply. These checks
keep those phrases out of the shipped sources and out of a generated report, and
keep the note contrasting what is free here with what the paid reading adds.

Fixtures are synthetic charts only; no real birth information.
"""
import json
from pathlib import Path
import re

import pytest

from hermes_ext.fortune_oracle import reading_narrative as story
from test_fortune_oracle_integrated_boundary import build, complete_cards

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ROOT / "plugins/hermes_ext/fortune_oracle/reading_narrative.py",
    ROOT / "plugins/hermes_ext/fortune_oracle/integrated_report.py",
    ROOT / "web/fortune_web/static/index.html",
    ROOT / "web/fortune_web/static/reading-flow.js",
)
SLOP = (
    "주제였습니다",
    "읽힌다는 뜻입니다",
    "내가 가져갈지 정하는 문장",
    "근거를 담았습니다",
    "판매 준비 중인 유료 리포트에만 적용됩니다",
    # Fortune-cookie images that described nobody in particular.
    "물길을 바꾸는 강",
    "새순이 흙을",
    "겨울의 작은 등불",
    "여러 등불이",
    "갈래 길이",
    # Past-tense narration of what the rules did, and "this means" meta talk.
    "쪽으로 읽었습니다",
    "쪽에서도 읽었습니다",
    "고르라는 뜻이 아니라",
    "살펴보라는 신호입니다",
    "정답이라는 뜻은",
    # Third-person report endings the reader called "완전 AI 말투".
    "흐름이 가장 많이 나옵니다",
    "여기에 가깝습니다",
    "모습이 여기에",
    "이번 계산에서는",
)
# 합쇼체 report endings that must not come back into the reading story.
STIFF_ENDINGS = ("봅니다", "나옵니다", "가깝습니다", "쪽입니다", "됩니다", "않습니다", "있습니다", "습니다.")
CERTAINTY_EXTRA = ("확실", "절대", "100%")
CERTAINTY = ("반드시", "100%", "예언", "운명", "틀림없", "무조건")


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_shipped_sources_carry_no_flagged_phrase(path):
    text = path.read_text(encoding="utf-8")
    assert [phrase for phrase in SLOP if phrase in text] == []


def _reader_prose(result):
    """Every sentence the reading page shows as prose (labels and evidence values excluded)."""
    lead = result["lead"]
    yield result["cross_summary"]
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
    from test_fortune_oracle_integrated_boundary import PROFILE
    profile = {**PROFILE, **(profile_override or {})}
    result = build(monkeypatch, complete_cards(), profile)
    prose = [text for text in _reader_prose(result) if text]
    assert prose
    for text in prose:
        assert [phrase for phrase in SLOP if phrase in text] == [], text
        assert [word for word in CERTAINTY if word in text] == [], text
        assert "—" not in text, text


def test_every_lead_and_scene_is_present_tense_and_concrete():
    assert set(story.POLE_LEAD) == set(story.POLE_LABELS)
    for pole in story.POLE_LEAD:
        copy = story.lead_copy(pole)
        assert copy["conclusion"].startswith("생년월일로 풀어 보니 ‘"), pole
        assert "가장 먼저 보여요." in copy["conclusion"], pole
        assert copy["conclusion"].endswith("분으로 보여요."), pole
        assert copy["analogy"].endswith("편에 가까워요."), pole
    for theme, scenes in story.SCENES.items():
        for pole, scene in scenes.items():
            assert scene.startswith("혹시 요즘"), (theme, pole)
            assert "이 장은" not in scene, (theme, pole)


def test_boundary_lines_are_plain_and_mark_interpretation_as_reference():
    assert [(item["label"], item["text"]) for item in story.BOUNDARY] == [
        ("입력", "생년월일·출생시각 등 직접 입력한 정보"),
        ("계산", "입력값으로 산출한 사주 팔자·명반·별자리·기문국"),
        ("해석", "계산 결과를 일상 언어로 풀어낸 성향 안내 (참고용)"),
    ]


def test_cross_summary_stays_first_and_keeps_its_structured_block(monkeypatch):
    result = build(monkeypatch, complete_cards())
    summary = result["cross_summary"]
    assert summary.startswith("같은 기질을 두고도 체계마다 보는 자리가 달라요.")
    for name in ("사주", "자미두수", "서양 점성술", "베딕 점성술", "기문둔갑은"):
        assert name in summary
    assert summary.endswith("흐름을 봐요.")
    assert "읽습니다" not in summary and "습니다" not in summary
    block = result["cross_summary_block"]
    assert set(block) == {"text", "system", "systems"}
    assert block["text"] == summary and block["system"] == "cross"
    assert block["systems"] == ["saju", "ziwei", "western", "vedic", "qimen"]
    assert result["text"].split("\n")[3] == summary


def test_cross_summary_still_names_the_honest_exclusion_reason(monkeypatch):
    from test_fortune_oracle_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": ""})
    assert "자미두수·서양 점성술·베딕 점성술·기문둔갑은 출생시각을 몰라서 시간에 따라 달라지는 계산은 제외했어요." in result["cross_summary"]
    assert "습니다" not in result["cross_summary"]
    assert result["cross_summary_block"]["systems"] == ["saju"]


def test_qimen_particles_follow_its_final_consonant():
    label = story.METHOD_LABELS["qimen"]
    assert label + story._topic_particle(label) == "기문둔갑은"
    assert label + story._subject_particle(label) == "기문둔갑이"
    assert story._join_with_and([label, "사주"]) == "기문둔갑과 사주"


def test_free_paid_note_contrasts_what_is_free_with_what_paid_adds():
    html = (ROOT / "web/fortune_web/static/index.html").read_text(encoding="utf-8")
    match = re.search(r'<p id="reading-toc-note"[^>]*>(.*?)</p>', html, flags=re.S)
    assert match
    note = re.sub(r"<[^>]+>", " ", match.group(1))
    free, _, paid = note.partition("정밀 풀이")
    assert "전 장 무료" in free and "타고난 성향" in free
    for added in ("대운", "월운", "12궁"):
        assert added in paid and added not in free
    assert "유료" in paid and "준비 중" in paid
    assert [word for word in CERTAINTY if word in note] == []
    assert "—" not in note


# --- Warm 해요체 voice and the optional display name ------------------------------

NAME = "다온"  # fictional
ALL_POLES = tuple(story.POLE_LABELS)


def _lead_variants(reader_name):
    """Every lead the page can show: five poles, a tie and the neutral fallback."""
    for pole in ALL_POLES:
        yield pole, story.build_lead([{"id": pole, "method": "bazi", "pole": pole}], reader_name)
    tie = [{"id": "a", "method": "bazi", "pole": "structure"}, {"id": "b", "method": "ziwei", "pole": "connection"}]
    yield "tie", story.build_lead(tie, reader_name)
    yield "neutral", story.build_lead([], reader_name)


@pytest.mark.parametrize("pole", ALL_POLES)
def test_named_lead_addresses_the_reader_warmly(pole):
    lead = story.build_lead([{"id": "x", "method": "bazi", "pole": pole}], NAME)
    assert lead["conclusion"].startswith(f"{NAME}님의 생년월일로 풀어 보니 ‘")
    assert lead["analogy"].endswith(f"사람이 바로 {NAME}님 같은 분이에요.")
    assert lead["conclusion"].count(NAME) == 1 and lead["analogy"].count(NAME) == 1


def test_named_adaptation_lead_matches_the_requested_voice(monkeypatch):
    from test_fortune_oracle_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, "display_name": NAME})
    lead = result["lead"]
    assert lead["pole"] == "adaptation"
    assert lead["conclusion"] == (f"{NAME}님의 생년월일로 풀어 보니 ‘학습’과 ‘유연함’이 가장 먼저 보여요. "
                                  "상황에 따라 새로 배우고 적용하는 데 큰 어려움이 없는 분으로 보여요.")
    assert lead["analogy"] == (f"회사에서 쓰던 업무 도구가 바뀌어도 며칠 만에 금세 익숙해지는 사람이 바로 {NAME}님 같은 분이에요.")
    closings = {c["id"]: c["closing"] for c in result["chapters"]}
    assert f"{NAME}님의 경험" in closings["intro"] and f"{NAME}님 마음" in closings["limits"]
    # Sparingly: the theme chapters do not repeat the name in every sentence.
    for chapter in result["chapters"]:
        if chapter["id"] not in {"intro", "limits"}:
            assert NAME not in json.dumps(chapter, ensure_ascii=False), chapter["id"]
    # The share-image source and the recap stay anonymous.
    assert NAME not in result["text"] and all(NAME not in t for t in result["summary"])


@pytest.mark.parametrize("display_name", [None, "", "   ", "\u200b", "\x00\x07", "님", 42])
def test_missing_name_falls_back_to_warm_copy_without_empty_honorific(monkeypatch, display_name):
    from test_fortune_oracle_integrated_boundary import PROFILE
    profile = {**PROFILE}
    if display_name is not None:
        profile["display_name"] = display_name
    result = build(monkeypatch, complete_cards(), profile)
    lead = result["lead"]
    assert lead["conclusion"].startswith("생년월일로 풀어 보니 ‘학습’과 ‘유연함’이 가장 먼저 보여요.")
    assert lead["analogy"] == "회사에서 쓰던 업무 도구가 바뀌어도 며칠 만에 금세 익숙해지는 편에 가까워요."
    for text in _reader_prose(result):
        assert "님" not in text, text
        assert not re.search(r"(^|\s)(의|은|는|께) ", text), text


@pytest.mark.parametrize("raw,expected", [
    ("  다온  ", "다온"), ("다온님", "다온"), ("누\u200b리", "누리"), ("다\n온", "다온"),
    ("가" * 40, "가" * 30), ("다  온", "다 온"), (None, None), ("", None), ("\t", None),
])
def test_display_name_is_cleaned_before_it_reaches_the_copy(raw, expected):
    from hermes_ext.fortune_oracle import integrated_report as report
    assert report._reader_name({"display_name": raw}) == expected
    assert report._reader_name(None) is None and report._reader_name({}) is None


def test_display_name_never_changes_the_calculation(monkeypatch):
    from test_fortune_oracle_integrated_boundary import PROFILE
    plain = build(monkeypatch, complete_cards(), PROFILE)
    named = build(monkeypatch, complete_cards(), {**PROFILE, "display_name": NAME})
    for key in ("methods", "themes", "evidence", "limitations", "cross_summary", "cross_summary_block",
                "summary", "text", "glossary"):
        assert plain[key] == named[key], key


@pytest.mark.parametrize("reader_name", [None, NAME], ids=["anonymous", "named"])
def test_all_leads_are_warm_haeyo_without_stiff_or_certain_words(reader_name):
    for key, lead in _lead_variants(reader_name):
        for text in (lead["conclusion"], lead["analogy"]):
            assert text.endswith(("요.", "에요.")), (key, text)
            assert [p for p in SLOP if p in text] == [], (key, text)
            assert [e for e in STIFF_ENDINGS if e in text] == [], (key, text)
            assert [w for w in CERTAINTY + CERTAINTY_EXTRA if w in text] == [], (key, text)
            assert "—" not in text and "–" not in text, (key, text)
        # A name appears in every named conclusion and in every named analogy except the
        # neutral one (no reading to compare with); an anonymous lead never prints 님.
        assert ("님" in lead["conclusion"]) == bool(reader_name), key
        assert ("님" in lead["analogy"]) == bool(reader_name and key != "neutral"), key


@pytest.mark.parametrize("profile_override", [None, {"birth_time": ""}, {"display_name": NAME}],
                         ids=["time-known", "time-unknown", "named"])
def test_reading_story_prose_is_haeyo_throughout(monkeypatch, profile_override):
    from test_fortune_oracle_integrated_boundary import PROFILE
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
