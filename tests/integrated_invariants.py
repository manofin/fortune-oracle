"""Contracts shared by the offline boundary charts and the live DE440s matrix."""
from collections import Counter
import re

from _harujido_copy import check_narrative
from hermes_ext.harujido import integrated_report
from hermes_ext.harujido import reading_narrative as story

SLOP = (
    "주제였습니다",
    "읽힌다는 뜻입니다",
    "내가 가져갈지 정하는 문장",
    "근거를 담았습니다",
    "판매 준비 중인 유료 리포트에만 적용됩니다",
    # Harujido cookie images that described nobody in particular.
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
    "맞는 설명이 없으면 그렇게 남겨도 돼요",
)
# 합쇼체 report endings that must not come back into the reading story.
STIFF_ENDINGS = ("봅니다", "나옵니다", "가깝습니다", "쪽입니다", "됩니다", "않습니다", "있습니다", "습니다.")
CERTAINTY_EXTRA = ("확실", "절대", "100%")
CERTAINTY = ("반드시", "100%", "예언", "운명", "틀림없", "무조건")

# Keep the expected grid independent of the implementation's registries.
SYSTEM = {"bazi": "saju", "ziwei": "ziwei", "western": "western", "vedic": "vedic", "qimen": "qimen"}
THEMES = ("temperament", "relationships", "work", "resources")
ALL_CELLS = {(method, theme) for method in SYSTEM for theme in THEMES}
UNKNOWN_TIME_CELLS = {("bazi", theme) for theme in ("temperament", "relationships", "work")}
BAD_PROSE = re.compile("|".join(map(re.escape, SLOP + CERTAINTY + CERTAINTY_EXTRA + STIFF_ENDINGS))
                       + r"|니다[.!?]")
SENTENCE = re.compile(r"(?<=[.!?])\s+")
# Anchor openers a reader on a phone saw repeated inside one card
# ("빌려 본 별이 … 빌려 본 별이 …"). Each may appear at most once per card.
CARD_ANCHORS = ("빌려 본 별", "명궁의 별", "화권이나 화과가 붙은 별", "화록이 붙은 별",
                "팔자에 가장 많이 나온 오행", "일간이 ", "일간의 오행", "일지의 오행", "월지의 오행")


def opener(sentence, words=2):
    return " ".join(sentence.split()[:words])


def assert_card_openers_vary(text):
    """No two consecutive sentences of one card open with the same two words or anchor."""
    sentences = [s for s in SENTENCE.split(text.strip()) if s]
    for a, b in zip(sentences, sentences[1:]):
        assert opener(a) != opener(b), (opener(a), text)
    for anchor in CARD_ANCHORS:
        assert text.count(anchor) <= 1, (anchor, text)


# Conclusion-first heads a reader saw on every card ("자미두수는 이 주제를 ‘…’ 쪽으로
# 봐요. …"). A single-system card now opens with what that system saw instead.
CONCLUSION_FIRST = ("이 주제를 ‘", "의 중심을 ‘")
CONCLUSION_FIRST_ENDINGS = ("쪽으로 봐요.", "쪽으로 함께 봐요.", "쪽에서도 봐요.", "쪽을 함께 봐요.")
QUOTED = re.compile(r"‘([^’]+)’")
SYSTEM_PREFIX = re.compile(r"^(?:%s)(?:에서는|은|는) " % "|".join(map(re.escape, story.METHOD_LABELS.values())))


def sentences_of(text):
    return [s for s in SENTENCE.split(text.strip()) if s]


def assert_unique_practice_sentences(chapter):
    sentences = sentences_of(chapter["practice"])
    assert len(sentences) == len(set(sentences)), (chapter["id"], sentences)


def assert_no_consecutive_gyeolira(blocks):
    for first, second in zip(blocks, blocks[1:]):
        assert not ("결이라" in first["text"] and "결이라" in second["text"]), (first, second)


def opening_clause(text):
    """First sentence up to its first comma, the part a reader hears first."""
    return sentences_of(text)[0].split(",", 1)[0]


def sentence_ending(sentence):
    """The last word of a sentence ("편이에요.", "가요."), the part the ear repeats."""
    return sentence.split()[-1] if sentence.split() else ""


def assert_no_three_endings_in_a_row(endings, context=None):
    """Prose rhythm: never three consecutive sentences ending on the same word."""
    for a, b, c in zip(endings, endings[1:], endings[2:]):
        assert not (a == b == c), (a, endings, context)


def assert_card_rhythm(text):
    """Inside one card, no three consecutive sentences share an ending."""
    assert_no_three_endings_in_a_row([sentence_ending(s) for s in sentences_of(text)], text)


def assert_insight_first(text):
    """A single-system card never opens with the old conclusion-first boilerplate."""
    first = sentences_of(text)[0]
    assert not any(phrase in first for phrase in CONCLUSION_FIRST), first
    assert not first.endswith(CONCLUSION_FIRST_ENDINGS), first


def assert_no_double_locative(text):
    """"사주에서는 팔자에서 …": the opening clause says 에서 once at most."""
    clause = opening_clause(text)
    if "에서는 " in clause:
        assert "에서" not in clause.split("에서는 ", 1)[1], clause
    assert "보면" not in clause, clause


def assert_chapter_cards_distinct(blocks):
    """Inside one chapter, single-system cards never share a first sentence or an
    opening clause (system name aside), a card landing on a pole an earlier
    card already landed on says so with 도 or 역시, and no three cards in a row
    end their first sentence on the same word."""
    firsts, clauses, seen, endings = set(), set(), Counter(), []
    for block in blocks:
        if block["system"] == "cross":
            continue
        text = block["text"]
        endings.append(sentence_ending(sentences_of(text)[0]))
        assert_insight_first(text)
        assert_no_double_locative(text)
        first = SYSTEM_PREFIX.sub("", sentences_of(text)[0], count=1)
        clause = first.split(",", 1)[0]
        assert first not in firsts and clause not in clauses, (first, blocks)
        firsts.add(first)
        clauses.add(clause)
        landing = [s for s in sentences_of(text) if QUOTED.search(s)]
        assert landing, text
        poles = QUOTED.findall(landing[-1])
        if all(seen[pole] for pole in poles):
            label = next(name for name in story.METHOD_LABELS.values() if text.startswith(name))
            assert landing[-1].startswith((f"{label}도 그래서 ", f"{label} 역시 ")), landing[-1]
        seen.update(poles)
    # Prose rhythm: three single-system cards in a row never open on a sentence
    # with the same ending (편이에요. / 편이에요. / 편이에요.).
    assert_no_three_endings_in_a_row(endings, [block["text"] for block in blocks])


def assert_no_cross_chapter_boilerplate(chapters):
    """CAVEAT at most once per report and never beside a multi-pole closing line;
    each multi-pole closing line at most once per report."""
    syntheses = set(story.METHOD_MULTI_SYNTHESIS.values()) | set(story.METHOD_MULTI_SYNTHESIS_FALLBACK.values())
    texts = [block["text"] for chapter in chapters if chapter["group"] == "themes"
             for block in chapter["paragraph_blocks"]]
    assert sum(text.count(story.CAVEAT) for text in texts) <= 1
    for text in texts:
        if story.CAVEAT in text:
            assert not any(line in text for line in syntheses), text
    for line in syntheses:
        assert sum(text.count(line) for text in texts) <= 1, line


def record_adapter_facts(monkeypatch):
    """Observe the normal report call without recalculating a second chart."""
    facts = {}
    adapt_all = integrated_report.adapt_all

    def record(*args, **kwargs):
        cards = adapt_all(*args, **kwargs)
        facts.update({row.method: row.facts for row in cards})
        return cards

    monkeypatch.setattr(integrated_report, "adapt_all", record)
    return facts


def narrative_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from narrative_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from narrative_strings(child)


def assert_report_grid(report, *, unknown_time=False):
    cells = UNKNOWN_TIME_CELLS if unknown_time else ALL_CELLS
    assert report["ok"] and report["computed"]
    assert report["used_count"] == (1 if unknown_time else 5)
    assert Counter(row["method"] for row in report["methods"]) == Counter(SYSTEM.keys())
    for row in report["methods"]:
        expected = "ready"
        if unknown_time:
            expected = "partial" if row["method"] == "bazi" else "unavailable"
        assert row["status"] == expected, (row["method"], row["reason"])
        assert row["used_in_reading"] == (expected != "unavailable")
        if expected == "unavailable":
            assert "출생시각" in row["reason"] and "제외" in row["reason"]

    expected_themes = {t for _, t in cells}
    chapters = [chapter for chapter in report["chapters"] if chapter["group"] == "themes"]
    assert Counter(c["id"] for c in chapters) == Counter(expected_themes)
    assert Counter(t["id"] for t in report["themes"]) == Counter(THEMES)
    evidence = {e["id"]: e for e in report["evidence"]}
    assert len(evidence) == len(report["evidence"])
    linked = set()
    for theme in report["themes"]:
        theme_id = theme["id"]
        methods = {m for m, t in cells if t == theme_id}
        claims = theme["claims"]
        assert {c["method"] for c in claims} == methods, theme_id
        claim_ids = [c["id"] for c in claims]
        assert len(claim_ids) == len(set(claim_ids)), theme_id
        for claim in claims:
            assert claim["evidence_ids"], claim["id"]
            for anchor in claim["evidence_ids"]:
                fact = evidence[anchor]
                assert fact["method"] == claim["method"] and fact["value"] and fact["label"], claim["id"]
                linked.add(anchor)

        if not claims:
            assert all(c["id"] != theme_id for c in chapters), theme_id
            continue
        chapter = next(c for c in chapters if c["id"] == theme_id)
        assert set(chapter["claim_ids"]) == set(claim_ids)
        systems = [b["system"] for b in chapter["paragraph_blocks"] if b["system"] != "cross"]
        assert Counter(systems) == Counter(SYSTEM[m] for m in methods), theme_id
    assert linked == set(evidence)

    for chapter in chapters:
        assert_chapter_cards_distinct(chapter["paragraph_blocks"])

    for chapter in report["chapters"]:
        blocks = chapter["paragraph_blocks"]
        assert_unique_practice_sentences(chapter)
        assert_no_consecutive_gyeolira(blocks)
        assert [b["text"] for b in blocks] == chapter["paragraphs"]
        systems, sentences = set(), set()
        for block in blocks:
            system = block["system"]
            if system == "cross":
                continue
            assert system not in systems, (chapter["id"], system)
            systems.add(system)
            assert block["systems"] == [system] and block["text"].strip()
            assert_card_openers_vary(block["text"])
            assert_card_rhythm(block["text"])
            for sentence in SENTENCE.split(block["text"].strip()):
                assert sentence not in sentences, (chapter["id"], system, sentence)
                sentences.add(sentence)

    assert_no_cross_chapter_boilerplate(report["chapters"])

    # Includes the text export, glossary, method reasons, claim appendix,
    # folded evidence and chapter blocks, as well as the visible lead.
    for text in set(narrative_strings(report)):
        check_narrative(text)
        hit = BAD_PROSE.search(text)
        assert hit is None, (hit.group(), text)
