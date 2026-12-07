"""Synthetic pillar fixtures only; no birth records or external services."""

from copy import deepcopy
from itertools import combinations
import json

import pytest

from hermes_ext.fortune_oracle.natal_markers import SPIRIT_ORDER, evaluate_natal_markers


POSITIONS = ("year", "month", "day", "time")
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"


def chart(*branches):
    """Valid individual sexagenary pillars; not asserted to be a birth chart."""
    return {position: ("甲" if BRANCHES.index(branch) % 2 == 0 else "乙") + branch
            for position, branch in zip(POSITIONS, branches)}


def rules(result):
    return {rule["id"]: rule for rule in result["rules"]}


def negative_chart():
    return chart("寅", "辰", "戌", "寅")


def test_complete_negative_has_versioned_json_contract_without_invented_rules():
    result = evaluate_natal_markers(negative_chart())
    assert set(result) == {"schema_version", "rule_version", "coverage", "rules"}
    assert result["schema_version"] == 1
    assert result["rule_version"] == "natal-markers-v3"
    assert result["coverage"] == {
        "expected_positions": list(POSITIONS), "available_positions": list(POSITIONS),
        "missing_positions": [], "invalid_positions": [], "complete": True,
    }
    spirit_ids = [f"spirit_{rule_id}" for rule_id, _, _ in SPIRIT_ORDER]
    assert [rule["id"] for rule in result["rules"]] == [
        "wonjin_all_pairs", "dohwa_year_triad", "dohwa_day_triad", "dohwa_broad_branches",
        *spirit_ids, "noble_cheoneul", "noble_taegeuk", "noble_mungok",
        "noble_cheonju", "noble_jeongrok", "special_hyeonchim",
    ]
    # The chart was chosen for a complete negative on the four older rules only.
    assert all(rule["status"] == "not_detected" and rule["evidence"] == []
               for rule in result["rules"][:4])
    assert json.loads(json.dumps(result)) == result
    assert set(result["rules"][0]) == {"id", "status", "evidence"}
    assert set(result["rules"][1]) == {
        "id", "status", "evidence", "reference_position", "reference_branch", "target_branch",
    }
    # Every chart places several of the twelve names; a hit is not a defect.
    assert len(spirit_ids) == 12
    assert {rule["status"] for rule in result["rules"][4:]} <= {"detected", "not_detected"}


@pytest.mark.parametrize("pair", ["子未", "丑午", "寅酉", "卯申", "辰亥", "巳戌"])
@pytest.mark.parametrize("reverse", [False, True])
def test_all_six_wonjin_pairs_match_in_both_orders_and_keep_every_position(pair, reverse):
    left, right = pair[::-1] if reverse else pair
    result = rules(evaluate_natal_markers(chart(left, left, left, right)))["wonjin_all_pairs"]
    assert result == {
        "id": "wonjin_all_pairs", "status": "detected",
        "evidence": [{"positions": [position, "time"], "branches": [left, right]}
                     for position in ("year", "month", "day")],
    }


def test_wonjin_preserves_four_distinct_pairs_for_repeated_branches():
    result = rules(evaluate_natal_markers(chart("子", "未", "子", "未")))["wonjin_all_pairs"]
    assert result["evidence"] == [
        {"positions": ["year", "month"], "branches": ["子", "未"]},
        {"positions": ["year", "time"], "branches": ["子", "未"]},
        {"positions": ["month", "day"], "branches": ["未", "子"]},
        {"positions": ["day", "time"], "branches": ["子", "未"]},
    ]


@pytest.mark.parametrize("pair_positions", list(combinations(POSITIONS, 2)))
def test_wonjin_checks_every_unordered_position_pair_including_nonadjacent(pair_positions):
    source = chart("子", "子", "子", "子")
    source[pair_positions[1]] = "乙未"
    evidence = rules(evaluate_natal_markers(source))["wonjin_all_pairs"]["evidence"]
    assert {"positions": list(pair_positions), "branches": ["子", "未"]} in evidence
    assert len(evidence) == 3
    assert all(len(set(item["positions"])) == 2 for item in evidence)


def test_repeated_identical_branch_is_not_a_wonjin_pair():
    result = rules(evaluate_natal_markers(chart("子", "子", "子", "子")))
    assert result["wonjin_all_pairs"]["status"] == "not_detected"
    assert result["dohwa_broad_branches"]["evidence"] == [
        {"position": position, "branch": "子"} for position in POSITIONS]


@pytest.mark.parametrize("group,target", [("寅午戌", "卯"), ("巳酉丑", "午"),
                                         ("申子辰", "酉"), ("亥卯未", "子")])
@pytest.mark.parametrize("reference", ["year", "day"])
def test_triad_reference_tables_and_all_repeated_matching_positions(group, target, reference):
    for branch in group:
        result = rules(evaluate_natal_markers(chart(branch, target, branch, target)))
        assert result[f"dohwa_{reference}_triad"] == {
            "id": f"dohwa_{reference}_triad", "status": "detected",
            "reference_position": reference, "reference_branch": branch,
            "target_branch": target,
            "evidence": [{"position": "month", "branch": target},
                         {"position": "time", "branch": target}],
        }


def test_year_and_day_reference_checks_stay_separate():
    result = rules(evaluate_natal_markers(chart("寅", "卯", "亥", "子")))
    assert result["dohwa_year_triad"]["reference_branch"] == "寅"
    assert result["dohwa_year_triad"]["evidence"] == [{"position": "month", "branch": "卯"}]
    assert result["dohwa_day_triad"]["reference_branch"] == "亥"
    assert result["dohwa_day_triad"]["evidence"] == [{"position": "time", "branch": "子"}]


def test_triad_can_match_the_other_reference_position():
    result = rules(evaluate_natal_markers(chart("寅", "辰", "卯", "子")))
    assert result["dohwa_year_triad"]["evidence"] == [{"position": "day", "branch": "卯"}]
    result = rules(evaluate_natal_markers(chart("卯", "辰", "寅", "子")))
    assert result["dohwa_day_triad"]["evidence"] == [{"position": "year", "branch": "卯"}]


def test_broad_convention_is_not_presented_as_a_triad_match():
    result = rules(evaluate_natal_markers(chart("寅", "午", "戌", "申")))
    assert result["dohwa_year_triad"]["status"] == "not_detected"
    assert result["dohwa_day_triad"]["status"] == "not_detected"
    assert result["dohwa_broad_branches"] == {
        "id": "dohwa_broad_branches", "status": "detected",
        "evidence": [{"position": "month", "branch": "午"}],
    }


def test_broad_rule_preserves_all_four_eligible_branches_in_position_order():
    result = rules(evaluate_natal_markers(chart("子", "午", "卯", "酉")))
    assert result["dohwa_broad_branches"]["evidence"] == [
        {"position": position, "branch": branch}
        for position, branch in zip(POSITIONS, "子午卯酉")]


@pytest.mark.parametrize("position", POSITIONS)
@pytest.mark.parametrize("missing", [None, "", "absent"])
def test_any_missing_pillar_prevents_a_definitive_negative(position, missing):
    source = negative_chart()
    if missing == "absent":
        del source[position]
    else:
        source[position] = missing
    result = evaluate_natal_markers(source)
    assert result["coverage"]["missing_positions"] == [position]
    assert result["coverage"]["invalid_positions"] == []
    assert not result["coverage"]["complete"]
    assert all(rule["status"] == "insufficient_input" for rule in result["rules"][:4])
    # A missing pillar prevents a definitive negative, but an observed twelve-spirit
    # placement on an available pillar is still reported.
    assert all(rule["status"] != "not_detected" for rule in result["rules"][4:])


@pytest.mark.parametrize("malformed", [True, 0, 1.5, [], {}, ["甲寅", "乙卯"],
                                       "甲", "寅", "甲丑", "甲寅/乙卯", " 甲寅", "甲寅 ",
                                       "boundary", "<script>卯</script>"])
def test_malformed_values_are_not_salvaged_into_valid_branch_evidence(malformed):
    source = negative_chart()
    source["month"] = malformed
    result = evaluate_natal_markers(source)
    assert result["coverage"]["invalid_positions"] == ["month"]
    assert result["coverage"]["missing_positions"] == []
    assert result["coverage"]["available_positions"] == ["year", "day", "time"]
    assert all(rule["status"] == "insufficient_input" for rule in result["rules"][:4])
    assert all(rule["status"] != "not_detected" for rule in result["rules"][4:])


@pytest.mark.parametrize("container", [None, [], "甲寅甲辰甲戌甲寅", 1, True])
def test_invalid_containers_return_no_claims_or_exceptions(container):
    result = evaluate_natal_markers(container)
    assert result["coverage"]["missing_positions"] == list(POSITIONS)
    assert result["coverage"]["available_positions"] == []
    assert all(rule["status"] == "insufficient_input" and not rule["evidence"]
               for rule in result["rules"])


def test_withheld_solar_term_boundary_pillars_remain_unavailable():
    result = evaluate_natal_markers({"year": "", "month": "", "day": "甲寅", "time": ""})
    assert result["coverage"]["missing_positions"] == ["year", "month", "time"]
    year = rules(result)["dohwa_year_triad"]
    assert year["status"] == "insufficient_input"
    assert year["reference_branch"] is None and year["target_branch"] is None
    assert rules(result)["dohwa_day_triad"]["target_branch"] == "卯"
    assert all(rule["status"] == "insufficient_input" and rule["reference_branch"] is None
               and rule["target_branch"] is None for rule in result["rules"] if rule["id"].startswith("spirit_"))


def test_observed_matches_survive_unknown_hour_with_explicit_incomplete_coverage():
    source = chart("子", "未", "子", "寅")
    source["time"] = ""
    result = evaluate_natal_markers(source)
    assert result["coverage"]["missing_positions"] == ["time"]
    assert not result["coverage"]["complete"]
    observed = rules(result)
    assert observed["wonjin_all_pairs"]["status"] == "detected"
    assert len(observed["wonjin_all_pairs"]["evidence"]) == 2
    assert observed["dohwa_broad_branches"]["status"] == "detected"
    assert observed["dohwa_year_triad"]["status"] == "insufficient_input"
    assert observed["dohwa_day_triad"]["status"] == "insufficient_input"


def test_missing_reference_does_not_borrow_the_other_reference_or_broad_rule():
    result = rules(evaluate_natal_markers({"year": "", "month": "乙卯", "day": "甲寅", "time": ""}))
    assert result["dohwa_year_triad"]["status"] == "insufficient_input"
    assert result["dohwa_year_triad"]["evidence"] == []
    assert result["dohwa_day_triad"]["status"] == "detected"
    assert result["dohwa_broad_branches"]["status"] == "detected"


def test_invalid_unrelated_pillar_does_not_erase_a_valid_pair():
    result = evaluate_natal_markers({"year": "甲子", "month": "乙未", "day": "invalid", "time": ""})
    assert result["coverage"]["invalid_positions"] == ["day"]
    assert rules(result)["wonjin_all_pairs"]["evidence"] == [
        {"positions": ["year", "month"], "branches": ["子", "未"]}]
    assert rules(result)["wonjin_all_pairs"]["status"] == "detected"


def test_hour_alias_and_unknown_metadata_cannot_fill_missing_provider_positions():
    source = negative_chart()
    source["hour"] = source.pop("time")
    source["strength"] = 100
    result = evaluate_natal_markers(source)
    assert result["coverage"]["missing_positions"] == ["time"]
    assert all(rule["status"] == "insufficient_input" for rule in result["rules"][:4])
    assert all(rule["status"] != "not_detected" for rule in result["rules"][4:])
    assert "strength" not in json.dumps(result)


def test_output_is_stable_across_mapping_order_and_does_not_mutate_or_share_input():
    source = chart("子", "未", "子", "未")
    source["extra"] = {"values": [1, 2, 3]}
    original = deepcopy(source)
    first = evaluate_natal_markers(source)
    reverse = evaluate_natal_markers(dict(reversed(list(source.items()))))
    assert json.dumps(first, ensure_ascii=False) == json.dumps(reverse, ensure_ascii=False)
    assert source == original
    first["coverage"]["available_positions"].clear()
    first["rules"][0]["evidence"][0]["positions"].clear()
    assert evaluate_natal_markers(source) == reverse


# ---------------------------------------------------------------------------
# Twelve spirits from the year branch (natal-markers-v2)
# ---------------------------------------------------------------------------

# The standard year-branch table, written out independently of the module so a
# wrong table cannot pass by comparing it with itself.
SPIRIT_TARGETS = {
    "寅": "亥子丑寅卯辰巳午未申酉戌", "午": "亥子丑寅卯辰巳午未申酉戌",
    "戌": "亥子丑寅卯辰巳午未申酉戌",
    "申": "巳午未申酉戌亥子丑寅卯辰", "子": "巳午未申酉戌亥子丑寅卯辰",
    "辰": "巳午未申酉戌亥子丑寅卯辰",
    "巳": "寅卯辰巳午未申酉戌亥子丑", "酉": "寅卯辰巳午未申酉戌亥子丑",
    "丑": "寅卯辰巳午未申酉戌亥子丑",
    "亥": "申酉戌亥子丑寅卯辰巳午未", "卯": "申酉戌亥子丑寅卯辰巳午未",
    "未": "申酉戌亥子丑寅卯辰巳午未",
}
SPIRIT_NAMES = ("겁살", "재살", "천살", "지살", "연살", "월살",
                "망신살", "장성살", "반안살", "역마살", "육해살", "화개살")


@pytest.mark.parametrize("reference", list(SPIRIT_TARGETS))
def test_year_branch_places_all_twelve_spirits_in_table_order(reference):
    result = rules(evaluate_natal_markers(chart(reference, "丑", "丑", "丑")))
    spirits = [result[f"spirit_{rule_id}"] for rule_id, _, _ in SPIRIT_ORDER]
    assert [rule["label"] for rule in spirits] == list(SPIRIT_NAMES)
    assert "".join(rule["target_branch"] for rule in spirits) == SPIRIT_TARGETS[reference]
    assert all(rule["reference_position"] == "year" and rule["reference_branch"] == reference
               for rule in spirits)
    assert all(rule["status"] in {"detected", "not_detected"} for rule in spirits)


@pytest.mark.parametrize("reference", list(SPIRIT_TARGETS))
def test_spirit_yunsal_uses_the_same_target_as_the_dohwa_year_rule(reference):
    result = rules(evaluate_natal_markers(chart(reference, "丑", "丑", "丑")))
    assert result["spirit_yeonsal"]["target_branch"] == result["dohwa_year_triad"]["target_branch"]


def test_spirit_evidence_keeps_every_matching_position_in_pillar_order():
    # Year 寅 (寅午戌): 지살 寅, 월살 辰, 화개 戌.
    result = rules(evaluate_natal_markers(chart("寅", "辰", "戌", "寅")))
    assert result["spirit_jisal"]["evidence"] == [
        {"position": "year", "branch": "寅"}, {"position": "time", "branch": "寅"}]
    assert result["spirit_wolsal"]["evidence"] == [{"position": "month", "branch": "辰"}]
    assert result["spirit_hwagae"]["evidence"] == [{"position": "day", "branch": "戌"}]
    assert result["spirit_geopsal"]["status"] == "not_detected"


def test_spirit_without_year_branch_is_insufficient_not_a_negative():
    result = rules(evaluate_natal_markers({"year": "", "month": "丙辰",
                                           "day": "甲戌", "time": ""}))
    spirits = [rule for rule in result.values() if rule["id"].startswith("spirit_")]
    assert len(spirits) == 12
    assert all(rule["status"] == "insufficient_input" and not rule["evidence"]
               and rule["reference_branch"] is None and rule["target_branch"] is None
               for rule in spirits)


def test_spirit_rules_expose_a_fixed_label_and_hanja_vocabulary():
    result = rules(evaluate_natal_markers(chart("寅", "辰", "戌", "寅")))
    assert {rule["hanja"] for rule in result.values() if rule["id"].startswith("spirit_")} == {
        "劫殺", "災殺", "天殺", "地殺", "年殺", "月殺",
        "亡身殺", "將星殺", "攀鞍殺", "驛馬殺", "六害殺", "華蓋殺"}


def test_synthetic_day_and_year_stem_evidence():
    result = rules(evaluate_natal_markers(dict(year="乙丑", month="己丑", day="丁卯", time="丙午")))
    expected = {
        "noble_cheoneul": [], "noble_taegeuk": [("day", "day"), ("year", "time")],
        "noble_mungok": [("day", "day")], "noble_cheonju": [("day", "time"), ("year", "time")],
        "noble_jeongrok": [("day", "time")],
    }
    for rule_id, matches in expected.items():
        rule = result[rule_id]
        assert rule["status"] == ("detected" if matches else "not_detected")
        assert [(e["reference_position"], e["position"]) for e in rule["evidence"]] == matches
    assert result["special_hyeonchim"]["evidence"] == [
        {"position": "day", "reference_position": "day", "branch": "卯"},
        {"position": "time", "reference_position": "time", "branch": "午"},
    ]


def test_hyeonchim_and_cheoneul_preserve_each_matching_glyph():
    result = rules(evaluate_natal_markers(dict(year="辛卯", month="丙午", day="甲申", time="乙丑")))
    assert result["special_hyeonchim"]["evidence"] == [
        {"position": pos, "reference_position": pos, part: glyph}
        for pos, part, glyph in (("year", "stem", "辛"), ("year", "branch", "卯"),
                                 ("month", "branch", "午"), ("day", "stem", "甲"), ("day", "branch", "申"))
    ]
    assert result["noble_cheoneul"]["evidence"] == [
        dict(position="time", branch="丑", reference_position="day", reference_stem="甲"),
        dict(position="month", branch="午", reference_position="year", reference_stem="辛"),
    ]


@pytest.mark.parametrize("stem,cheoneul,taegeuk,mungok,cheonju,rok", [
    ("甲", "丑未", "子午", "亥", "巳", "寅"), ("乙", "子申", "子午", "子", "午", "卯"),
    ("丙", "酉亥", "卯酉", "寅", "巳", "巳"), ("丁", "酉亥", "卯酉", "卯", "午", "午"),
    ("戊", "丑未", "丑辰未戌", "寅", "申", "巳"), ("己", "子申", "丑辰未戌", "卯", "酉", "午"),
    ("庚", "丑未", "寅亥", "巳", "亥", "申"), ("辛", "寅午", "寅亥", "午", "子", "酉"),
    ("壬", "卯巳", "巳申", "申", "寅", "亥"), ("癸", "卯巳", "巳申", "酉", "卯", "子"),
])
def test_noble_tables_for_day_and_year_reference(stem, cheoneul, taegeuk, mungok, cheonju, rok):
    reference = stem + ("子" if stem in "甲丙戊庚壬" else "丑")
    for index, branch in enumerate(BRANCHES):
        month = "甲乙"[index % 2] + branch
        result = rules(evaluate_natal_markers(dict(year=reference, day=reference, month=month)))
        for name, targets in (("cheoneul", cheoneul), ("taegeuk", taegeuk), ("mungok", mungok),
                              ("cheonju", cheonju), ("jeongrok", rok)):
            month_matches = [e["reference_position"] for e in result["noble_" + name]["evidence"]
                             if e["position"] == "month"]
            references = ["day"] if name == "jeongrok" else ["day", "year"]
            assert month_matches == (references if branch in targets else [])
