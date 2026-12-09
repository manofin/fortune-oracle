"""Deterministic marker checks on already calculated natal pillars.

This module does not calculate birth charts, resolve calendar boundaries, rank
people, or infer personality. Callers must preserve blank/withheld pillars from
the chart provider: a nonempty pillar cannot reveal uncertainty recorded outside
``eight_char``. Provider positions are ``year``, ``month``, ``day``, and ``time``.

Rule scope, frozen as natal-markers-v4:
* wonjin_all_pairs: any unordered pair of available positions, adjacent or not.
* dohwa_year_triad / dohwa_day_triad: separate year/day reference checks.
* dohwa_broad_branches: the separate presence-only 子/午/卯/酉 convention.
* spirit_<name>: the twelve spirits assigned from the year branch (the "띠"
  reference). The day-branch variant that some schools use is not implemented
  and must not be reconstructed from these rules.

* The first four nobles check day and year stems independently. 正祿 and the
  v4 文昌·學堂·暗祿·金輿 tables use the day stem. 月德 and 天德 use the month
  branch. 三奇 uses three consecutive stems in year-to-time order.
* special_hyeonchim: the matching stem or branch is its own reference.
* 魁罡 and 白虎 use the day pillar, 羊刃 and 紅艶 use the day stem, and
  鬼門關 checks all branch pairs while recording adjacency.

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
RULE_VERSION = "natal-markers-v4"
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


# Frozen day-stem schools, targets in 甲 through 癸 order.
_DAY_STEM_NOBLES = (
    # 文昌: 식신의 건록(임관)지, 일간 기준.
    ("noble_munchang", "문창귀인", "文昌貴人", "巳午申酉申酉亥子寅卯"),
    # 學堂: 자평 일간 장생지, 음간 역행. 문창과 겹칠 수 있다.
    ("noble_hakdang", "학당귀인", "學堂貴人", "亥午寅酉寅酉巳子申卯"),
    # 暗祿: 일간의 건록과 육합하는 지지.
    ("noble_amrok", "암록", "暗祿", "亥戌申未申未巳辰寅丑"),
    # 金輿: 《삼명통회》 건록에서 순행 두 칸, 화토동법.
    ("noble_geumyeo", "금여", "金輿", "辰巳未申未申戌亥丑寅"),
)
_DAY_STEM_SPECIALS = (
    # 羊刃: 《연해자평》 양간 제왕지. 음간은 이 유파에서 성립하지 않는다.
    ("special_yangin", "양인살", "羊刃殺", ("卯", None, "午", None, "午", None, "酉", None, "子", None)),
    # 紅艶: 일간에서 네 지지를 보는 단일 통용표. 乙·壬에 申을 쓰는 변형은 제외.
    ("special_hongyeom", "홍염살", "紅艶殺", "午午寅未辰辰戌酉子申"),
)

# 月德: 월지 삼합의 旺支에서 원국 양간을 찾는다.
_WOLDEOK_STEM = {"午": "丙", "子": "壬", "卯": "甲", "酉": "庚"}
# 天德: 월지별 혼합 통용표. 네 괘 자리는 申·亥·寅·巳 지지로 고정.
_CHEONDEOK_TARGET = {
    "寅": ("stem", "丁"), "卯": ("branch", "申"), "辰": ("stem", "壬"),
    "巳": ("stem", "辛"), "午": ("branch", "亥"), "未": ("stem", "甲"),
    "申": ("stem", "癸"), "酉": ("branch", "寅"), "戌": ("stem", "丙"),
    "亥": ("stem", "乙"), "子": ("branch", "巳"), "丑": ("stem", "庚"),
}
# 三奇: 인중삼기는 辛壬癸, 세 천간의 연속 정순만 인정.
_SAMGI = {("甲", "戊", "庚"): "천상삼기", ("乙", "丙", "丁"): "지하삼기",
          ("辛", "壬", "癸"): "인중삼기"}
_DAY_PILLAR_SPECIALS = (
    # 魁罡: 정통 4일주. 확장표의 戊辰·壬戌은 제외.
    ("special_goegang", "괴강살", "魁罡殺", ("庚辰", "庚戌", "壬辰", "戊戌")),
    # 白虎: 표준 7일주, 연·월·시로 확대하지 않는다.
    ("special_baekho", "백호대살", "白虎大殺", ("甲辰", "乙未", "丙戌", "丁丑", "戊辰", "壬戌", "癸丑")),
)
# 鬼門關: 여섯 쌍을 원국 전체에서 찾고 인접 여부는 각 쌍에 기록한다.
_GWIMUN_PAIRS = frozenset(frozenset(pair) for pair in ("子酉", "丑午", "寅未", "卯申", "辰亥", "巳戌"))
_ADJACENT_POSITIONS = frozenset(zip(POSITIONS, POSITIONS[1:]))


def _glyph_rule(rule_id, label, hanja, reference, target_kind, target, glyphs, complete):
    evidence = [{"position": position, target_kind: glyph}
                for position, glyph in glyphs.items() if glyph == target]
    rule = {"id": rule_id, "label": label, "hanja": hanja, **reference,
            "target_kind": target_kind, "status": _status(evidence, complete), "evidence": evidence}
    if target_kind is not None:
        rule["target_" + target_kind] = target
    return rule


def _day_stem_rules(tables, day_stem, branches, complete):
    reference = {"reference_position": "day", "reference_stem": day_stem}
    for rule_id, label, hanja, targets in tables:
        target = targets[STEMS.index(day_stem)] if day_stem else None
        # A known yin stem has no 羊刃 target regardless of the missing branches.
        excluded_stem = day_stem is not None and target is None
        yield _glyph_rule(rule_id, label, hanja, reference, "branch", target, branches,
                          complete or excluded_stem)


def _month_branch_rules(stems, branches, complete):
    month = branches.get("month")
    reference = {"reference_position": "month", "reference_branch": month}
    stem = _WOLDEOK_STEM.get(_TRIAD_GROUP.get(month))
    yield _glyph_rule("noble_woldeok", "월덕귀인", "月德貴人", reference, "stem", stem, stems, complete)
    kind, target = _CHEONDEOK_TARGET.get(month, (None, None))
    yield _glyph_rule("noble_cheondeok", "천덕귀인", "天德貴人", reference, kind, target,
                      stems if kind == "stem" else branches, complete)


def _samgi_rule(stems, complete):
    evidence = []
    for window in (POSITIONS[:3], POSITIONS[1:]):
        sequence = tuple(stems.get(position) for position in window)
        kind = _SAMGI.get(sequence)
        if kind:
            evidence.append({"kind": kind, "positions": list(window), "stems": list(sequence)})
    return {"id": "noble_samgi", "label": "삼기귀인", "hanja": "三奇貴人",
            "reference_positions": list(POSITIONS), "target_kind": "stem_sequence",
            "status": _status(evidence, complete), "evidence": evidence}


def _day_pillar_rules(day):
    for rule_id, label, hanja, targets in _DAY_PILLAR_SPECIALS:
        evidence = [{"position": "day", "pillar": day}] if day in targets else []
        yield {"id": rule_id, "label": label, "hanja": hanja, "reference_position": "day",
               "reference_pillar": day, "target_kind": "pillar",
               "status": _status(evidence, day is not None), "evidence": evidence}


def _pair_evidence(branches, pairs):
    return [
        {"positions": [left, right], "branches": [branches[left], branches[right]]}
        for left, right in combinations(branches, 2)
        if frozenset((branches[left], branches[right])) in pairs
    ]


def evaluate_natal_markers(eight_char: dict) -> dict:
    """Return JSON-safe facts for the named rules without mutating the input.

    Missing, blank, or None pillars are unavailable; other values must exactly
    match one of the 60 valid pillars. Lists of alternatives, boundary markers,
    partial text, whitespace, and invalid pairs are not salvaged into a branch.
    Invalid containers behave as wholly unavailable input. Unknown keys are
    ignored; ``hour`` is not an alias for the provider's ``time`` key.

    Any observed match is detected even with incomplete coverage. Without an
    observed match, rules that search all four pillars require complete input
    for not_detected. The day-only rules can be settled from the day pillar
    alone, as can 羊刃 when the confirmed day stem is yin.

    Rules, coverage positions, and evidence follow POSITIONS order. Repeated
    branches are distinct position evidence, never deduplicated by glyph.
    """
    pillars, missing, invalid = confirmed_pillars(eight_char)
    branches = {position: pillar[1] for position, pillar in pillars.items()}
    stems = {position: pillar[0] for position, pillar in pillars.items()}

    complete = len(branches) == len(POSITIONS)
    coverage = {
        "expected_positions": list(POSITIONS),
        "available_positions": list(branches),
        "missing_positions": missing,
        "invalid_positions": invalid,
        "complete": complete,
    }

    wonjin = _pair_evidence(branches, _WONJIN_PAIRS)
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
    rules.extend(_day_stem_rules(_DAY_STEM_NOBLES, stems.get("day"), branches, complete))
    rules.extend(_month_branch_rules(stems, branches, complete))
    rules.append(_samgi_rule(stems, complete))
    rules.extend(_day_pillar_rules(pillars.get("day")))
    rules.extend(_day_stem_rules(_DAY_STEM_SPECIALS, stems.get("day"), branches, complete))
    gwimun = _pair_evidence(branches, _GWIMUN_PAIRS)
    for match in gwimun:
        match["adjacent"] = tuple(match["positions"]) in _ADJACENT_POSITIONS
    rules.append({"id": "special_gwimun", "label": "귀문관살", "hanja": "鬼門關殺",
                  "reference_positions": list(POSITIONS), "target_kind": "branch_pair",
                  "status": _status(gwimun, complete), "evidence": gwimun})
    return {"schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
            "coverage": coverage, "rules": rules}
