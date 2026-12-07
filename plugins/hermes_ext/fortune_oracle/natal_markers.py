"""Deterministic branch-pattern checks on already calculated natal pillars.

This module does not calculate birth charts, resolve calendar boundaries, rank
people, or infer personality. Callers must preserve blank/withheld pillars from
the chart provider: a nonempty pillar cannot reveal uncertainty recorded outside
``eight_char``. Provider positions are ``year``, ``month``, ``day``, and ``time``.

Rule scope, frozen as natal-markers-v3:
* wonjin_all_pairs: any unordered pair of available positions, adjacent or not.
* dohwa_year_triad / dohwa_day_triad: separate year/day reference checks.
* dohwa_broad_branches: the separate presence-only 子/午/卯/酉 convention.
* spirit_<name>: the twelve spirits assigned from the year branch (the "띠"
  reference). The day-branch variant that some schools use is not implemented
  and must not be reconstructed from these rules.

* noble_*: day and year stems are checked independently; 正祿 uses only day.
  Each match records its reference position and stem, including coincident hits.
* special_hyeonchim: the matching stem or branch is its own reference.

References for the chosen conventions, not empirical predictive validity:
https://saju.signalplanner.co.kr/dictionary/wonjinsal
https://encykorea.aks.ac.kr/Article/E0015926
https://saju.signalplanner.co.kr/dictionary/dohwasal
https://sajuclass.com/dict/sibi-sinsal/
https://gyeop.kr/sinsal/cheoneul
https://nangmancalendar.com/classics/read/wxjj/14
https://mitgeul.app/sajeon/mungok-gwiin
https://tools.devcomma.com/calculators/cheonju-gwiin

The twelve-spirit rules mark where a traditional table places a name. A hit is
not a deficiency, a prediction, or a rare event: every chart places several of
the twelve names on its four branches. Only implemented rules are returned. An
unimplemented rule must be reported as unsupported by its caller, never inferred
to be not_detected from this result.
"""

from itertools import combinations
from .natal_pillars import POSITIONS, STEMS, confirmed_pillars


SCHEMA_VERSION = 1
RULE_VERSION = "natal-markers-v3"
_WONJIN_PAIRS = frozenset(
    frozenset(pair) for pair in ("子未", "丑午", "寅酉", "卯申", "辰亥", "巳戌")
)
_DOHWA_TARGET = {
    branch: target
    for group, target in (("寅午戌", "卯"), ("巳酉丑", "午"),
                          ("申子辰", "酉"), ("亥卯未", "子"))
    for branch in group
}
_DOHWA_BROAD = frozenset("子午卯酉")

# Traditional twelve-spirit order: 겁살, 재살, 천살, 지살, 연살(도화), 월살,
# 망신살, 장성살, 반안살, 역마살, 육해살, 화개살. Names and hanja are the
# evidence labels; they are not readings of the person.
SPIRIT_ORDER = (
    ("geopsal", "겁살", "劫殺"),
    ("jaesal", "재살", "災殺"),
    ("cheonsal", "천살", "天殺"),
    ("jisal", "지살", "地殺"),
    ("yeonsal", "연살", "年殺"),
    ("wolsal", "월살", "月殺"),
    ("mangsinsal", "망신살", "亡身殺"),
    ("jangseong", "장성살", "將星殺"),
    ("banan", "반안살", "攀鞍殺"),
    ("yeokma", "역마살", "驛馬殺"),
    ("yukhae", "육해살", "六害殺"),
    ("hwagae", "화개살", "華蓋殺"),
)

# Each triad is listed in the twelve-spirit order above. This is the standard
# year-branch table; the group key is the triad's 旺支 (子·午·卯·酉).
_SPIRIT_TABLE = {
    "午": ("亥", "子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌"),
    "子": ("巳", "午", "未", "申", "酉", "戌", "亥", "子", "丑", "寅", "卯", "辰"),
    "酉": ("寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥", "子", "丑"),
    "卯": ("申", "酉", "戌", "亥", "子", "丑", "寅", "卯", "辰", "巳", "午", "未"),
}
_TRIAD_GROUP = {
    branch: group
    for group, members in (("午", "寅午戌"), ("子", "申子辰"),
                           ("酉", "巳酉丑"), ("卯", "亥卯未"))
    for branch in members
}


def _status(evidence: list, complete: bool) -> str:
    if evidence:
        return "detected"
    return "not_detected" if complete else "insufficient_input"


def _spirit_rules(branches: dict, complete: bool) -> list:
    """Place the twelve names from the year branch, in table order."""
    group = _TRIAD_GROUP.get(branches.get("year"))
    rules = []
    for order, (rule_id, label, hanja) in enumerate(SPIRIT_ORDER):
        target = _SPIRIT_TABLE[group][order] if group else None
        evidence = [
            {"position": position, "branch": branch}
            for position, branch in branches.items()
            if target is not None and branch == target
        ]
        rules.append({
            "id": f"spirit_{rule_id}",
            "status": _status(evidence, complete) if target is not None else "insufficient_input",
            "reference_position": "year",
            "reference_branch": branches.get("year"),
            "target_branch": target,
            "label": label,
            "hanja": hanja,
            "evidence": evidence,
        })
    return rules


# Target branches in 甲 through 癸 order. Use 갑무경→축미 for 천을,
# 경신→인해 and 임계→사신 for 태극, and 식신의 건록지 for 천주.
_NOBLES = (
    ("noble_cheoneul", "천을귀인", "天乙貴人",
     ("丑未", "子申", "亥酉", "亥酉", "丑未", "子申", "丑未", "寅午", "卯巳", "卯巳")),
    ("noble_taegeuk", "태극귀인", "太極貴人",
     ("子午", "子午", "卯酉", "卯酉", "辰戌丑未", "辰戌丑未", "寅亥", "寅亥", "巳申", "巳申")),
    ("noble_mungok", "문곡귀인", "文曲貴人", "亥子寅卯寅卯巳午申酉"),
    ("noble_cheonju", "천주귀인", "天廚貴人", "巳午巳午申酉亥子寅卯"),
    ("noble_jeongrok", "정록", "正祿", "寅卯巳午巳午申酉亥子"),
)


def _placement_rules(pillars, complete):
    for rule_id, label, hanja, targets in _NOBLES:
        references = ("day",) if rule_id == "noble_jeongrok" else ("day", "year")
        evidence = []
        for reference in references:
            if reference not in pillars:
                continue
            stem = pillars[reference][0]
            branches = targets[STEMS.index(stem)]
            evidence.extend(
                {"position": position, "branch": branch,
                 "reference_position": reference, "reference_stem": stem}
                for position, (_, branch) in pillars.items() if branch in branches
            )
        yield {"id": rule_id, "label": label, "hanja": hanja, "status": _status(evidence, complete),
               "reference_positions": list(references), "evidence": evidence}

    evidence = [
        {"position": position, "reference_position": position, part: glyph}
        for position, pillar in pillars.items()
        for part, glyph in zip(("stem", "branch"), pillar) if glyph in "甲辛卯午申"
    ]
    yield {"id": "special_hyeonchim", "label": "현침살", "hanja": "懸針殺",
           "status": _status(evidence, complete), "reference_positions": list(POSITIONS),
           "evidence": evidence}


def evaluate_natal_markers(eight_char: dict) -> dict:
    """Return JSON-safe facts for the named rules without mutating the input.

    Missing, blank, or None pillars are unavailable; other values must exactly
    match one of the 60 valid pillars. Lists of alternatives, boundary markers,
    partial text, whitespace, and invalid pairs are not salvaged into a branch.
    Invalid containers behave as wholly unavailable input. Unknown keys are
    ignored; ``hour`` is not an alias for the provider's ``time`` key.

    Any observed match is detected even with incomplete coverage. Without an
    observed match, all four valid pillars are required for not_detected. Thus
    missing hours or withheld boundary pillars cannot produce a definitive
    negative. A missing year/day also leaves its reference and target null; the
    twelve-spirit rules need the year branch and stay insufficient without it.

    Rules, coverage positions, and evidence follow POSITIONS order. Repeated
    branches are distinct position evidence, never deduplicated by glyph.
    """
    pillars, missing, invalid = confirmed_pillars(eight_char)
    branches = {position: pillar[1] for position, pillar in pillars.items()}

    complete = len(branches) == len(POSITIONS)
    coverage = {
        "expected_positions": list(POSITIONS),
        "available_positions": list(branches),
        "missing_positions": missing,
        "invalid_positions": invalid,
        "complete": complete,
    }

    wonjin = [
        {"positions": [left, right], "branches": [branches[left], branches[right]]}
        for left, right in combinations(branches, 2)
        if frozenset((branches[left], branches[right])) in _WONJIN_PAIRS
    ]
    rules = [{"id": "wonjin_all_pairs", "status": _status(wonjin, complete),
              "evidence": wonjin}]

    for reference in ("year", "day"):
        reference_branch = branches.get(reference)
        target = _DOHWA_TARGET.get(reference_branch)
        evidence = [
            {"position": position, "branch": branch}
            for position, branch in branches.items()
            if branch == target
        ]
        rules.append({
            "id": f"dohwa_{reference}_triad",
            "status": _status(evidence, complete),
            "reference_position": reference,
            "reference_branch": reference_branch,
            "target_branch": target,
            "evidence": evidence,
        })

    broad = [{"position": position, "branch": branch}
             for position, branch in branches.items() if branch in _DOHWA_BROAD]
    rules.append({"id": "dohwa_broad_branches", "status": _status(broad, complete),
                  "evidence": broad})
    rules.extend(_spirit_rules(branches, complete))
    rules.extend(_placement_rules(pillars, complete))
    return {"schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
            "coverage": coverage, "rules": rules}
