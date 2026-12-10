"""Anti-slop guard for the integrated report copy and the free/paid note.

A reader on a phone flagged the old wording as floating and AI-shaped: past-tense
meta narration ("~주제였습니다", "~읽힌다는 뜻입니다"), chapter self-description
("이 장은 ~근거를 담았습니다"), a jargon boundary line with an em dash, fortune-cookie
analogies, and a free/paid note that only said what does *not* apply. These checks
keep those phrases out of the shipped sources and out of a generated report, and
keep the note contrasting what is free here with what the paid reading adds.

Fixtures are synthetic charts only; no real birth information.
"""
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
)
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
    for pole, copy in story.POLE_LEAD.items():
        assert copy["conclusion"].startswith(f"이번 계산에서는 ‘{story.POLE_LABELS[pole]}’ 흐름이 가장 많이 나옵니다.")
        assert copy["conclusion"].endswith("편으로 봅니다.")
        assert copy["analogy"].endswith("모습이 여기에 가깝습니다.")
    for theme, scenes in story.SCENES.items():
        for pole, scene in scenes.items():
            assert scene.startswith("혹시 요즘"), (theme, pole)
            assert "이 장은" not in scene, (theme, pole)


def test_boundary_lines_are_plain_and_mark_interpretation_as_reference():
    assert [(item["label"], item["text"]) for item in story.BOUNDARY] == [
        ("입력", "생년월일·출생시각 등 직접 입력한 정보"),
        ("계산", "입력값으로 산출한 사주 팔자·명반·별자리"),
        ("해석", "계산 결과를 일상 언어로 풀어낸 성향 안내 (참고용)"),
    ]


def test_cross_summary_stays_first_and_keeps_its_structured_block(monkeypatch):
    result = build(monkeypatch, complete_cards())
    summary = result["cross_summary"]
    assert summary.startswith("같은 기질을 두고 체계마다 보는 자리가 다릅니다.")
    for name in ("사주", "자미두수", "서양 점성술"):
        assert name in summary
    assert "흐름을 봅니다." in summary
    assert "읽습니다" not in summary
    block = result["cross_summary_block"]
    assert set(block) == {"text", "system", "systems"}
    assert block["text"] == summary and block["system"] == "cross"
    assert block["systems"] == ["saju", "ziwei", "western"]
    assert result["text"].split("\n")[3] == summary


def test_cross_summary_still_names_the_honest_exclusion_reason(monkeypatch):
    from test_fortune_oracle_integrated_boundary import PROFILE
    result = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": ""})
    assert "자미두수·서양 점성술은 출생시각 미상으로 시간에 의존하는 계산을 제외했습니다." in result["cross_summary"]
    assert result["cross_summary_block"]["systems"] == ["saju"]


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
