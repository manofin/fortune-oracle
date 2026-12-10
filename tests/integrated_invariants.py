"""Contracts shared by the offline boundary charts and the live DE440s matrix."""
from collections import Counter
import re

from hermes_ext.fortune_oracle import integrated_report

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

# Keep the expected grid independent of the implementation's registries.
SYSTEM = {"bazi": "saju", "ziwei": "ziwei", "western": "western", "vedic": "vedic", "qimen": "qimen"}
THEMES = ("temperament", "relationships", "work", "resources")
ALL_CELLS = {(method, theme) for method in SYSTEM for theme in THEMES}
UNKNOWN_TIME_CELLS = {("bazi", theme) for theme in ("temperament", "relationships", "work")}
BAD_PROSE = re.compile("|".join(map(re.escape, SLOP + CERTAINTY + CERTAINTY_EXTRA + STIFF_ENDINGS))
                       + r"|니다[.!?]")
SENTENCE = re.compile(r"(?<=[.!?])\s+")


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


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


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

    chapters = [chapter for chapter in report["chapters"] if chapter["group"] == "themes"]
    assert Counter(c["id"] for c in chapters) == Counter(THEMES)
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

        chapter = next(c for c in chapters if c["id"] == theme_id)
        assert set(chapter["claim_ids"]) == set(claim_ids)
        systems = [b["system"] for b in chapter["paragraph_blocks"] if b["system"] != "cross"]
        assert Counter(systems) == Counter(SYSTEM[m] for m in methods), theme_id
    assert linked == set(evidence)

    for chapter in report["chapters"]:
        blocks = chapter["paragraph_blocks"]
        assert [b["text"] for b in blocks] == chapter["paragraphs"]
        systems, sentences = set(), set()
        for block in blocks:
            system = block["system"]
            if system == "cross":
                continue
            assert system not in systems, (chapter["id"], system)
            systems.add(system)
            assert block["systems"] == [system] and block["text"].strip()
            for sentence in SENTENCE.split(block["text"].strip()):
                assert sentence not in sentences, (chapter["id"], system, sentence)
                sentences.add(sentence)

    # Includes the text export, glossary, method reasons, claim appendix,
    # folded evidence and chapter blocks, as well as the visible lead.
    for text in set(_strings(report)):
        hit = BAD_PROSE.search(text)
        assert hit is None, (hit.group(), text)
