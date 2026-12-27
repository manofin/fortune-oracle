"""Deterministic natal stem/branch relation detection keyed by pillar position.

Pure Python over already calculated pillars. Never infers missing/invalid pillars,
never evaluates 합화 transformation conditions, and never makes fatalistic claims.
"""
from __future__ import annotations

from itertools import combinations

from .bazi_reference import (
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    STEM_CLASHES,
    STEM_COMBINATIONS,
)
from .bazi_relations import (
    FANG_HE,
    HAI,
    LIU_CHONG,
    LIU_HE,
    PO,
    SAN_HE,
    XING_PAIR,
    XING_TRIO,
    _SELF_XING,
)
from .natal_pillars import POSITIONS, confirmed_pillars

SCHEMA_VERSION = 1
RULE_VERSION = "natal-relations-v1"

_STEM_HE = frozenset(frozenset(pair) for pair in STEM_COMBINATIONS)
_STEM_CHONG = frozenset(frozenset(pair) for pair in STEM_CLASHES)

_TIANGAN_HE_SUMMARY = "두 천간이 짝을 이루어 기운을 한쪽으로 모으는 관계로 읽어요."
_TIANGAN_CHONG_SUMMARY = "두 천간이 마주 보며 긴장과 변화의 힘을 만드는 관계로 읽어요."
_LIU_CHONG_SUMMARY = "두 지지가 정면으로 맞서며 흐름을 점검하거나 바꾸는 계기로 읽어요."
_XING_PAIR_SUMMARY = "두 지지가 서로를 자극해 기준을 세우거나 속도를 맞추는 관계로 읽어요."
_XING_TRIO_SUMMARIES = {
    "인사신형": "세 지지가 맞물려 추진력과 긴장이 함께 높아지는 관계로 읽어요.",
    "축술미형": "세 지지가 맞물려 고집과 원칙을 다시 살피는 관계로 읽어요.",
}
_XING_TRIO_LABELS = {
    "인사신형": "지지 형(인사신)",
    "축술미형": "지지 형(축술미)",
}
_SELF_XING_SUMMARY = "같은 지지가 겹쳐 스스로 기준을 높이고 점검하는 관계로 읽어요."
_PO_SUMMARY = "익숙한 틀을 바꾸어 방식이나 순서를 새로 맞추는 관계로 읽어요."
_HAI_SUMMARY = "드러나지 않게 어긋남이 생겨 살피며 맞추는 관계로 읽어요."


def _item(row: str, group: str, kind: str, label: str, short_label: str,
          positions: tuple[str, ...], chars: tuple[str, ...], summary: str) -> dict:
    table = HEAVENLY_STEMS if row == "stem" else EARTHLY_BRANCHES
    return {
        "id": f"{row}:{kind}:{'-'.join(positions)}",
        "row": row,
        "group": group,
        "kind": kind,
        "label": label,
        "short_label": short_label,
        "positions": list(positions),
        "chars": list(chars),
        "chars_korean": [table[ch]["kor"] for ch in chars],
        "summary": summary,
    }


def _element_label(element: str) -> str:
    return "화·토" if element == "화토" else element


def evaluate_natal_relations(eight_char: dict) -> dict:
    """Return JSON-safe positional stem and branch relations for confirmed pillars."""
    pillars, missing, invalid = confirmed_pillars(eight_char)
    coverage = {
        "expected_positions": list(POSITIONS),
        "available_positions": list(pillars),
        "missing_positions": missing,
        "invalid_positions": invalid,
        "complete": len(pillars) == len(POSITIONS),
    }
    stems = {pos: pillar[0] for pos, pillar in pillars.items()}
    branches = {pos: pillar[1] for pos, pillar in pillars.items()}
    stem_pairs = list(combinations(stems, 2))
    branch_pairs = list(combinations(branches, 2))
    branch_trios = list(combinations(branches, 3))

    items: list[dict] = []

    # ── Stem row ──────────────────────────────────────────────
    for left, right in stem_pairs:
        chars = (stems[left], stems[right])
        if frozenset(chars) in _STEM_HE:
            items.append(_item("stem", "harmony", "tiangan_he", "천간합", "합",
                               (left, right), chars, _TIANGAN_HE_SUMMARY))
    for left, right in stem_pairs:
        chars = (stems[left], stems[right])
        if frozenset(chars) in _STEM_CHONG:
            items.append(_item("stem", "clash", "tiangan_chong", "천간충", "충",
                               (left, right), chars, _TIANGAN_CHONG_SUMMARY))

    # ── Branch row ────────────────────────────────────────────
    for trio in branch_trios:
        chars = tuple(branches[pos] for pos in trio)
        entry = SAN_HE.get(frozenset(chars))
        if entry:
            elem = _element_label(entry["combined_element"])
            items.append(_item("branch", "harmony", "san_he", "지지 삼합", "삼합",
                               trio, chars, f"세 지지가 모여 {elem} 오행의 큰 흐름을 이루는 관계로 읽어요."))

    for trio in branch_trios:
        chars = tuple(branches[pos] for pos in trio)
        entry = FANG_HE.get(frozenset(chars))
        if entry:
            elem = _element_label(entry["combined_element"])
            items.append(_item("branch", "harmony", "fang_he", "지지 방합", "방합",
                               trio, chars, f"같은 계절의 세 지지가 모여 {elem} 기운을 한데 모으는 관계로 읽어요."))

    for left, right in branch_pairs:
        chars = (branches[left], branches[right])
        entry = LIU_HE.get(frozenset(chars))
        if entry:
            elem = _element_label(entry["combined_element"])
            items.append(_item("branch", "harmony", "liu_he", "지지 육합", "육합",
                               (left, right), chars, f"두 지지가 서로 당겨 {elem} 기운으로 모이는 관계로 읽어요."))

    for left, right in branch_pairs:
        chars = (branches[left], branches[right])
        if frozenset(chars) in LIU_CHONG:
            items.append(_item("branch", "clash", "liu_chong", "지지 육충", "육충",
                               (left, right), chars, _LIU_CHONG_SUMMARY))

    for trio in branch_trios:
        chars = tuple(branches[pos] for pos in trio)
        entry = XING_TRIO.get(frozenset(chars))
        if entry:
            xing_type = entry["xing_type"]
            items.append(_item("branch", "friction", "xing", _XING_TRIO_LABELS[xing_type], "형",
                               trio, chars, _XING_TRIO_SUMMARIES[xing_type]))

    for left, right in branch_pairs:
        chars = (branches[left], branches[right])
        entry = XING_PAIR.get(frozenset(chars))
        if entry:
            items.append(_item("branch", "friction", "xing", f"지지 형({entry['xing_type']})", "형",
                               (left, right), chars, _XING_PAIR_SUMMARY))
        elif chars[0] == chars[1] and chars[0] in _SELF_XING:
            items.append(_item("branch", "friction", "xing", "지지 자형", "자형",
                               (left, right), chars, _SELF_XING_SUMMARY))

    for left, right in branch_pairs:
        chars = (branches[left], branches[right])
        if frozenset(chars) in PO:
            items.append(_item("branch", "friction", "po", "지지 파", "파",
                               (left, right), chars, _PO_SUMMARY))

    for left, right in branch_pairs:
        chars = (branches[left], branches[right])
        if frozenset(chars) in HAI:
            items.append(_item("branch", "friction", "hai", "지지 해", "해",
                               (left, right), chars, _HAI_SUMMARY))

    return {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "coverage": coverage,
        "items": items,
    }
