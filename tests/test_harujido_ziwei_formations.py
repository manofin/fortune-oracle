"""Ziwei formation rules tested with synthetic palaces and fictional iztro inputs."""

from copy import deepcopy
import json
import re
import sys

import pytest

from _harujido_paths import repo_path

sys.path.insert(0, repo_path("plugins"))

from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
from hermes_ext.harujido.ziwei_formations import evaluate_ziwei_formations
from hermes_ext.harujido.ziwei_report import PALACE_SPECS, STAR_KOREAN, build_ziwei_report


# Each listed star is necessary for its example. Alternatives use separate examples.
PAID_CASES = (
    ("form_zuogui_xianggui", (("ming", "천괴"), ("travel", "천월")), None),
    ("form_zuogui_xianggui", (("travel", "천괴"), ("ming", "천월")), None),
    ("form_luma_jiaochi", (("wealth", "천마"), ("career", "녹존")), None),
    ("form_luma_jiaochi", (("wealth", "천마"), ("career", "태양")), "태양"),
    ("form_quanlu_xunfeng", (("ming", "천기"), ("travel", "태양")), "태양"),
    ("form_zifu", (("ming", "자미"), ("ming", "천부")), None),
    ("form_zifu", (("career", "자미"), ("travel", "천부")), None),
    ("form_jiyuetongliang", (("wealth", "천기"), ("travel", "태음"),
                             ("career", "천동"), ("ming", "천량")), None),
    ("form_shapalang", (("wealth", "칠살"), ("travel", "파군"), ("ming", "탐랑")), None),
    ("form_riyue_bingming", (("career", "태양"), ("ming", "태음")), None),
    ("form_juri", (("travel", "거문"), ("travel", "태양")), None),
    ("form_yangliang_changlu", (("career", "태양"), ("ming", "천량"),
                                ("wealth", "문창"), ("travel", "녹존")), None),
    ("form_yangliang_changlu", (("career", "태양"), ("ming", "천량"),
                                ("wealth", "문창"), ("travel", "천동")), "천동"),
    ("form_yangliang_changlu", (("ming", "태양"), ("career", "천량"), ("travel", "문창")), "태양"),
    ("form_fuxiang_chaoyuan", (("travel", "천부"), ("wealth", "천상")), None),
    ("form_junchen_qinghui", (("ming", "자미"), ("wealth", "좌보"), ("career", "우필")), None),
    ("form_junchen_qinghui", (("travel", "자미"), ("ming", "천괴"), ("wealth", "천월")), None),
    ("form_huatan_lingtan", (("travel", "탐랑"), ("travel", "화성")), None),
    ("form_huatan_lingtan", (("ming", "탐랑"), ("career", "영성")), None),
    ("form_shuanglu", (("ming", "녹존"), ("wealth", "태양")), "태양"),
)
MING_LABELS = {"ming_body_same": "신명동궁", "ming_empty": "명무정요"}
PAID_IDS = {rule_id for rule_id, _, _ in PAID_CASES}


def palaces_with(placements=(), natal_lu=None):
    by_id = {palace_id: {"id": palace_id, "main_stars": [], "aux_stars": [], "natal_lu_star": ""}
             for palace_id, *_ in PALACE_SPECS}
    hanja = {ko: han for han, ko in STAR_KOREAN.items()}
    for palace_id, star in placements:
        palace = by_id[palace_id]
        if star == natal_lu:
            palace["natal_lu_star"] = star
        if star in hanja:
            brightness = {"태음": "廟", "태양": "旺"}.get(star, "平")
            palace["main_stars"].append({
                "hanja": hanja[star], "korean": star, "brightness": brightness,
                "sihua": "화록" if star == natal_lu else "화권" if star == "천기" else "",
            })
        else:
            palace["aux_stars"].append(star)
    return list(by_id.values())


def rules(palaces, **kwargs):
    result = evaluate_ziwei_formations(palaces, **kwargs)
    return {row["id"]: row for row in result["rules"]}


@pytest.mark.parametrize("rule_id, placements, natal_lu", PAID_CASES)
def test_triad_rules_identify_the_actual_stars_and_exclude_outside_palaces(rule_id, placements, natal_lu):
    palaces = palaces_with(placements, natal_lu)
    row = rules(palaces)[rule_id]
    assert row["status"] == "detected"
    assert {(item["palace_id"], item["star"]) for item in row["evidence"]} == set(placements)
    assert len(row["evidence"]) == len(placements)
    if natal_lu:
        assert any(item.get("sihua") == "화록" and item["star"] == natal_lu for item in row["evidence"])
    if rule_id == "form_riyue_bingming":
        assert {(item["star"], item["brightness"]) for item in row["evidence"]} == {("태음", "廟"), ("태양", "旺")}

    for index, (_, star) in enumerate(placements):
        moved = list(placements)
        moved[index] = ("parents", star)
        miss = rules(palaces_with(moved, natal_lu))[rule_id]
        assert miss["status"] == "not_detected", (rule_id, star)
        assert miss["evidence"] == []


def test_juri_requires_real_colocation_and_ignores_borrowed_stars():
    palaces = palaces_with((("travel", "거문"), ("ming", "태양")))
    ming = next(p for p in palaces if p["id"] == "ming")
    ming["borrowed_stars"] = [{"korean": "거문", "hanja": "巨門"}]
    assert rules(palaces)["form_juri"]["status"] == "not_detected"


@pytest.mark.parametrize("luminary", ["태음", "태양"])
@pytest.mark.parametrize("brightness, expected", [("得", "not_detected"), ("", "insufficient_input")])
def test_bingming_requires_both_luminaries_to_have_known_bright_grades(luminary, brightness, expected):
    palaces = palaces_with((("ming", "태양"), ("career", "태음")))
    star = next(s for p in palaces for s in p["main_stars"] if s["korean"] == luminary)
    star["brightness"] = brightness
    assert rules(palaces)["form_riyue_bingming"]["status"] == expected


def test_shuanglu_uses_only_natal_hualu():
    palaces = palaces_with((("ming", "녹존"), ("wealth", "태양")))
    wealth = next(p for p in palaces if p["id"] == "wealth")
    wealth["main_stars"][0]["sihua"] = "화권"
    wealth["daxian_sihua"] = {"lu": {"star": "태양"}}
    assert rules(palaces)["form_shuanglu"]["status"] == "not_detected"


def test_lu_carrier_must_be_present_in_the_recorded_palace():
    palaces = palaces_with((("ming", "녹존"), ("parents", "태양")))
    wealth = next(p for p in palaces if p["id"] == "wealth")
    wealth["natal_lu_star"] = "태양"
    row = rules(palaces)["form_shuanglu"]
    assert row["status"] == "insufficient_input" and row["evidence"] == []


def test_only_the_four_required_palaces_affect_multi_palace_rules():
    palaces = palaces_with((("ming", "칠살"), ("wealth", "파군"), ("career", "탐랑")))
    triad = [p for p in palaces if p["id"] in ("ming", "wealth", "career", "travel")]
    assert rules(triad) == rules(palaces)
    assert rules(triad)["form_shapalang"]["status"] == "detected"


@pytest.mark.parametrize("missing", ["ming", "wealth", "career", "travel"])
def test_missing_required_palace_is_not_a_negative_result(missing):
    palaces = [p for p in palaces_with() if p["id"] != missing]
    rows = rules(palaces, body_palace_id="ming")
    assert all(rows[rule_id]["status"] == "insufficient_input" for rule_id in PAID_IDS)
    expected = "insufficient_input" if missing == "ming" else "detected"
    assert rows["ming_body_same"]["status"] == rows["ming_empty"]["status"] == expected


def test_coverage_identifies_missing_and_unusable_palaces_in_canonical_order():
    palaces = palaces_with()
    expected = ["ming", "wealth", "career", "travel"]
    assert evaluate_ziwei_formations(palaces)["coverage"] == {
        "expected_palace_ids": expected, "available_palace_ids": expected,
        "missing_palace_ids": [], "complete": True,
    }
    # The career palace is present but has no usable main-star list.
    partial = [p for p in reversed(palaces) if p["id"] != "wealth"]
    next(p for p in partial if p["id"] == "career")["main_stars"] = [{}]
    assert evaluate_ziwei_formations(partial)["coverage"] == {
        "expected_palace_ids": expected, "available_palace_ids": ["ming", "travel"],
        "missing_palace_ids": ["wealth", "career"], "complete": False,
    }


def test_ming_markers_have_only_ming_evidence_even_when_borrowing():
    ming = {"id": "ming", "main_stars": [], "opposite_palace_id": "travel",
            "opposite_palace_name": "천이궁", "borrowed_stars": [{"korean": "파군", "hanja": "破軍"}]}
    for body_id, same in (("ming", "detected"), ("spouse", "not_detected"), (None, "insufficient_input")):
        rows = rules([ming], body_palace_id=body_id)
        assert rows["ming_empty"]["status"] == "detected"
        assert rows["ming_body_same"]["status"] == same
        for rule_id in MING_LABELS:
            row = rows[rule_id]
            assert row["evidence"] == ([{"palace_id": "ming"}] if row["status"] == "detected" else [])
            encoded = json.dumps(row, ensure_ascii=False)
            assert all(word not in encoded for word in ("천이궁", "travel", "spouse", "파군", "破軍"))
    assert rules(palaces_with((("ming", "파군"),)))["ming_empty"]["status"] == "not_detected"
    assert rules([{"id": "ming"}])["ming_empty"]["status"] == "insufficient_input"


def test_versioned_contract_has_all_twelve_rules_and_safe_korean_copy():
    # None of these sample inputs is tied to a person.
    palaces = palaces_with((("ming", "태음"), ("career", "태양")))
    original = deepcopy(palaces)
    result = evaluate_ziwei_formations(palaces)
    assert palaces == original
    assert json.loads(json.dumps(result)) == result
    assert evaluate_ziwei_formations(list(reversed(palaces))) == result
    assert result["schema_version"] == 1 and result["rule_version"] == "ziwei-formations-v2"
    assert len(result["rules"]) == 15
    assert {r["id"] for r in result["rules"]} == MING_LABELS.keys() | PAID_IDS
    forbidden = (
        "단수격", "변사", "횡액", "파국", "송사", "재앙", "요절", "단명", "사망", "질병", "병명",
        "이별수", "집안 우환", "파산", "흉하다", "큰 사고", "기도하시라", "반드시", "무조건", "확정",
    )
    for row in result["rules"]:
        if row["id"] in MING_LABELS:
            assert row["scope"] == "ming_only" and row["label"] == MING_LABELS[row["id"]]
        else:
            assert row["scope"] == "multi_palace"
        assert re.search("[가-힣]", row["label"]) and re.search("[一-鿿]", row["hanja"])
        for key in ("description", "reflection"):
            assert re.search("[가-힣]", row[key])
            assert all(term not in row[key] for term in forbidden)
    empty = rules([])
    assert all(r["status"] == "insufficient_input" and r["evidence"] == [] for r in empty.values())


# Four fictional solar inputs chosen from a fixed grid. Expected matches were
# read from iztro 2.5.8 palace placements, brightness and birth-year mutagens.
@pytest.mark.parametrize("day, clock, soul, expected", [
    ("2000-06-03", "08:00", "녹존", {"ming_empty", "form_jiyuetongliang", "form_juri",
                                    "form_yangliang_changlu", "form_shuanglu", "form_luma_jiaochi"}),
    ("2000-06-02", "10:00", "거문", {"form_zifu", "form_shapalang", "form_junchen_qinghui",
                                    "form_huatan_lingtan", "form_zuogui_xianggui"}),
    ("2000-06-01", "12:00", "거문", {"ming_body_same", "form_riyue_bingming"}),
    ("2000-06-01", "06:00", "녹존", {"form_zifu", "form_fuxiang_chaoyuan", "form_luma_jiaochi"}),
])
def test_full_report_from_real_iztro_matches_known_synthetic_placements(day, clock, soul, expected):
    raw = calculate_ziwei_chart(day, clock, gender="male")
    assert raw["ok"], raw.get("error_code")
    assert (raw["soul_star"], raw["body_star"]) == (soul, "문창")
    report = build_ziwei_report(raw, birth_date=day, birth_time=clock, gender="male")
    assert report["status"] == "ready"
    result = report["formations"]
    assert (result["soul_star"], result["body_star"]) == (soul, "문창")
    assert {r["id"] for r in result["rules"] if r["status"] == "detected"} == expected
    assert {r["status"] for r in result["rules"]} == {"detected", "not_detected"}


def test_conditions_and_scope():
    from test_harujido_ziwei_report import FORBIDDEN_TERMS

    cards = palaces_with((("ming", "자미"), ("career", "천부")))
    before = rules(cards, body_palace_id="ming")
    assert before["form_zifu"]["grade_hint"] == "clear"
    career = next(p for p in cards if p["id"] == "career")
    career["aux_stars"].append("문창")
    assert rules(cards)["form_zifu"]["grade_hint"] == "reinforced"
    career["aux_stars"].append("경양")
    after = rules(cards, body_palace_id="ming")
    assert after["ming_body_same"] == before["ming_body_same"]
    assert after["form_zifu"]["grade_hint"] == "tempered"
    for row in after.values():
        assert row["source"] and set(row["conditions"]) == {"required", "bonus", "tensions"}
        assert bool(row["conditions"]["required"]) == (row["status"] == "detected")
        assert (row["grade_hint"] is None) == (row["status"] != "detected")
        assert not any(term in json.dumps(row, ensure_ascii=False) for term in FORBIDDEN_TERMS)


def test_tension_distinguishes_one_palace_from_several():
    placements = (("ming", "자미"), ("career", "천부"), ("career", "경양"), ("career", "화성"))
    one = rules(palaces_with(placements))["form_zifu"]["conditions"]
    assert one["tensions"] == ["경양·화성 동궁"]
    two = rules(palaces_with(placements + (("travel", "지겁"),)))["form_zifu"]["conditions"]
    assert "경양·화성·지겁 회조" in two["tensions"]
