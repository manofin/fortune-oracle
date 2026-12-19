"""COLOR-02: every integrated body paragraph carries the system that wrote it.

The web page tints paragraphs from these server tags only; it never guesses a
system from the sentence. The legacy string fields stay byte-identical.
"""
from pathlib import Path
import subprocess

import pytest

from hermes_ext.harujido import reading_narrative as story
from test_harujido_integrated_boundary import PROFILE, build, complete_cards


LABEL = {"saju": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}
SYSTEMS = set(LABEL)


def assert_block(block, text):
    assert block["text"] == text
    assert block["system"] in SYSTEMS | {"cross"}
    assert set(block["systems"]) <= SYSTEMS and len(set(block["systems"])) == len(block["systems"])
    if block["system"] != "cross":
        assert block["systems"] == [block["system"]]


def test_every_body_paragraph_has_a_structured_system_tag(monkeypatch):
    result = build(monkeypatch, complete_cards())
    assert_block(result["cross_summary_block"], result["cross_summary"])
    for chapter in result["chapters"]:
        assert [block["text"] for block in chapter["paragraph_blocks"]] == chapter["paragraphs"]
        for block, text in zip(chapter["paragraph_blocks"], chapter["paragraphs"]):
            assert_block(block, text)
        assert_block(chapter["basis_block"], chapter["basis"])


def test_cross_summary_is_neutral_and_badges_only_the_systems_it_compares(monkeypatch):
    result = build(monkeypatch, complete_cards())
    block = result["cross_summary_block"]
    supporting = result["supporting_summary_block"]
    assert block["system"] == supporting["system"] == "cross"
    assert block["systems"] == ["saju", "ziwei", "western"]
    assert supporting["systems"] == ["vedic", "qimen"]
    for section in (block, supporting):
        assert all((label in section["text"]) == (method in section["systems"]) for method, label in LABEL.items())
    assert highlighted_poles(block) + highlighted_poles(supporting) == [
        ("saju", "‘유연함’"), ("ziwei", "‘유연함’"), ("western", "‘유연함’"),
        ("vedic", "‘유연함’"), ("qimen", "‘새 시도’"),
    ]


def highlighted_poles(block):
    text = block["text"]
    previous_end = 0
    pairs = []
    for item in block["highlights"]:
        start, end = item["start"], item["end"]
        assert previous_end <= start < end <= len(text)
        assert item["system"] in block["systems"]
        pairs.append((item["system"], text[start:end]))
        previous_end = end
    return pairs


@pytest.mark.parametrize(("poles", "quoted", "separator", "particle"), [
    (["structure", "initiative"], ["‘꾸준함’", "‘새 시도’"], "과 ", "를"),
    (["initiative", "structure"], ["‘새 시도’", "‘꾸준함’"], "와 ", "을"),
    (["structure", "initiative", "reflection"], ["‘꾸준함’", "‘새 시도’", "‘탐구’"], " · ", "를"),
])
def test_cross_summary_marks_each_tied_pole_without_its_separator(poles, quoted, separator, particle):
    methods = [
        {"method": "ziwei", "label": "자미두수", "used_in_reading": True},
        {"method": "bazi", "label": "사주", "used_in_reading": True},
    ]
    # The matching quotation in the anchor is ordinary text. Astral characters
    # also count as a single character in the server's offsets.
    evidence = {"ming": {"label": "🙂 명궁 ‘꾸준함’"}}
    themes = [{"id": "temperament", "claims": [
        {"method": "ziwei", "pole": pole, "evidence_ids": ["ming"]} for pole in poles
    ]}]
    text, highlights = story.build_cross_summary_parts(themes, methods, evidence)
    prefix = "기질 장에서 한 체계가 본 결과예요. 자미두수는 🙂 명궁 ‘꾸준함’에서 "
    assert text == prefix + separator.join(quoted) + particle + " 짚었어요. 사주는 기질 외 다른 장의 근거로 써요."
    assert story.build_cross_summary(themes, methods, evidence) == text
    assert "highlights" not in story.cross_summary_block(text, methods)
    assert highlighted_poles(story.cross_summary_block(text, methods, highlights)) == [
        ("ziwei", pole) for pole in quoted
    ]
    assert highlights[0]["start"] == len(prefix)
    assert [text[a["end"]:b["start"]] for a, b in zip(highlights, highlights[1:])] == [
        separator
    ] * (len(quoted) - 1)


def test_missing_or_invalid_cross_highlights_render_plain_text():
    source = (Path(__file__).resolve().parents[1] / "web/harujido_web/static/reading-flow.js").read_text()
    helpers = source[source.index("  const SYSTEM_LABELS"):source.index("  function chapterMarkup")]
    lead = source[source.index("  function leadMarkup"):source.index("  function glossaryMarkup")]
    subprocess.run(["node", "-e", helpers + lead + """
const assert = require("node:assert/strict");
const createElement = () => ({
  children: [], dataset: {}, attrs: {}, classList: {add() {}},
  setAttribute(key, value) { this.attrs[key] = value; },
  append(...nodes) { this.children.push(...nodes); },
  prepend(node) { this.children.unshift(node); },
  replaceChildren() { this.children = []; },
});
const box = createElement();
const $ = () => box;
const document = {createElement, createTextNode: text => ({textContent: text})};
const text = "사주는 ‘새 시도’를 짚었어요.";
const item = {system: "saju", start: 4, end: 10};
const block = {text, system: "cross", systems: ["saju"]};
for (const highlights of [
  undefined, [], {}, [null], [{...item, system: "unknown"}], [{...item, system: "vedic"}],
  [{...item, start: -1}], [{...item, start: 4.5}], [{...item, end: "10"}],
  [{...item, end: item.start}], [{...item, end: text.length + 1}], [item, item],
  [{...item, start: 11, end: 13}, item],
]) {
  leadMarkup({cross_summary: text, cross_summary_block: {...block, highlights},
              lead: {conclusion: "", analogy: "", boundary: []}});
  assert.deepEqual(box.children.map(node => node.className),
                   ["lead-kicker", "lead-conclusion", "lead-analogy", "cross-summary-fold"]);
  assert.equal(box.children[0].textContent, "한 줄 요약");
  const fold = box.children.at(-1);
  assert.equal(fold.children[0].textContent, "사주 요약과 제외 사유 보기");
  assert.equal(fold.children[1].children[0].textContent, "사주 요약");
  assert.equal(fold.children[2].className, "lead-boundary");
  assert.equal(box.attrs["aria-label"], "한 줄 요약과 사주 요약");
  const summary = fold.children[1].children.at(-1);
  assert.equal(summary.className, "cross-summary");
  assert.equal(summary.textContent, text);
  assert.equal(summary.children.length, 0);
}
leadMarkup({cross_summary: text, cross_summary_block: {text, system: "cross", systems: ["saju", "ziwei"], highlights: []},
            lead: {conclusion: "", analogy: "", boundary: []}});
assert.equal(box.children.at(-1).children[0].textContent, "두 체계 교차 요약 보기");
assert.equal(box.children.at(-1).children[1].children[0].textContent, "교차 요약");
assert.equal(box.attrs["aria-label"], "한 줄 요약과 교차 요약");
leadMarkup({cross_summary: text, cross_summary_block: {text, system: "cross", systems: []},
            supporting_summary_block: {text: "기문둔갑", section_title: "출생 차트 기준 보조 시선",
                                       system: "cross", systems: ["qimen"]},
            lead: {conclusion: "", analogy: "", boundary: []}});
assert.equal(box.children.at(-1).children[0].textContent, "기문 요약과 제외 사유 보기");
assert.equal(box.children.at(-1).children.at(-1).children[0].textContent, "출생 차트 기준 보조 시선");
"""], check=True)


def test_single_system_theme_paragraphs_are_written_by_that_system(monkeypatch):
    result = build(monkeypatch, complete_cards())
    singles = [block for chapter in result["chapters"] if chapter["group"] == "themes"
               for block in chapter["paragraph_blocks"] if block["system"] != "cross"]
    assert singles, "the fixture should produce at least one single-system theme paragraph"
    for block in singles:
        # The sentence names its own system first; a mis-tag would name another one.
        assert block["text"].startswith(LABEL[block["system"]]), block
    for chapter in result["chapters"]:
        for block in chapter["paragraph_blocks"]:
            if block["system"] == "cross" and block["systems"] and chapter["group"] == "themes":
                named = [s for s in block["systems"] if LABEL[s] in block["basis_detail"]]
                assert named == block["systems"], block


def test_basis_and_limit_chapters_tag_each_method_and_its_limits(monkeypatch):
    result = build(monkeypatch, complete_cards())
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    basis = chapters["basis"]["paragraph_blocks"]
    assert [block["system"] for block in basis] == list(LABEL)
    for block in basis:
        assert block["text"].startswith(LABEL[block["system"]] + ":")
    limits = chapters["limits"]["paragraph_blocks"]
    assert all(block["systems"] == [] for block in limits[:-2])
    assert limits[-2]["system"] == "ziwei" and limits[-2]["text"].startswith("자미두수는")
    assert limits[-1]["system"] == "qimen" and limits[-1]["text"].startswith("기문둔갑은")


def test_unknown_time_only_badges_bazi_in_the_reading(monkeypatch):
    profile = {key: value for key, value in PROFILE.items() if key != "birth_time"}
    result = build(monkeypatch, complete_cards(), profile)
    block = result["cross_summary_block"]
    assert block["systems"] == ["saju"]
    assert highlighted_poles(block) == [("saju", "‘유연함’")]
    exclusion = block["text"].index("자미두수·서양 점성술")
    assert all(item["end"] <= exclusion for item in block["highlights"])
    for chapter in result["chapters"]:
        if chapter["id"] == "basis":
            continue  # the basis chapter gives each excluded method its own explanation
        for block in chapter["paragraph_blocks"] + [chapter["basis_block"]]:
            assert set(block["systems"]) <= {"saju"}, (chapter["id"], block)
