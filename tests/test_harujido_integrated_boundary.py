"""Computed adapter facts still need validated anchors and actual input eligibility."""
from copy import deepcopy
import json

import pytest

from hermes_ext.harujido import integrated_report as report
from hermes_ext.harujido.oracle_input import from_profile
from hermes_ext.harujido.oracle_method_adapters import adapt_bazi
from hermes_ext.harujido.oracle_method_card import OracleMethodCard
from hermes_ext.harujido.qimen_chaibu import calculate_qimen_board


PROFILE = {"birth_date": "1996-04-18", "birth_time": "09:30", "timezone": "Asia/Seoul", "gender": "female"}
PRIVATE_MARKER = "SYNTHETIC_ADAPTER_PRIVATE_METADATA"
BACKENDS = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
            "western": "skyfield-jpl-de440s", "vedic": "skyfield-jpl-de440s-lahiri",
            "qimen": "qimen-chaibu-v1"}
COUNTS = {"목": 5, "화": 1, "토": 1, "금": 0, "수": 1}


def card(method, facts):
    return OracleMethodCard(method=method, status="runnable", calculation_mode="computed",
                            backend=BACKENDS[method], facts=facts, interpretation=PRIVATE_MARKER)


def bazi_facts():
    return {"eight_char": {"year": "甲子", "month": "甲寅", "day": "甲寅", "time": "己巳"},
            "elements": COUNTS.copy(), "arbitrary_metadata": PRIVATE_MARKER}


def qimen_card():
    board = calculate_qimen_board(jie_qi="立春", year_pillar="甲子", month_pillar="甲寅",
                                  day_pillar="甲寅", hour_pillar="己巳")
    return card("qimen", {**board, "day_stem": "甲", "day_stem_effective": "癸",
                          "day_palace_num": 3, "day_trigram": "震", "day_door": "開門",
                          "day_star": "天蓬", "day_deity": "六合"})


def complete_cards():
    return [card("bazi", bazi_facts()),
            card("ziwei", {"ming_gong": {"index": 0}, "stars": {"0": ["天機"]},
                           "sihua": {"權": {"star": "文昌"}}}),
            card("western", {"planet_positions": [{"name": "Sun", "longitude": 65.0}]}),
            card("vedic", {"graha_positions": [{"name": "Moon", "rashi": "Mithuna", "degree": 5.0}]}),
            qimen_card()]


def build(monkeypatch, cards, profile=None):
    monkeypatch.setattr(report, "adapt_all", lambda *_args, **_kwargs: cards)
    return report.build_integrated_report(PROFILE if profile is None else profile)


def claims(result, method=None, theme=None):
    return [claim for section in result["themes"] if theme is None or section["id"] == theme
            for claim in section["claims"] if method is None or claim["method"] == method]


def method(result, name):
    return next(row for row in result["methods"] if row["method"] == name)


def assert_links_and_usage(result):
    evidence = {row["id"]: row for row in result["evidence"]}
    all_claims = claims(result)
    assert result["computed"] == result["ok"] == bool(all_claims)
    assert set(evidence) == {key for claim in all_claims for key in claim["evidence_ids"]}
    for name in BACKENDS:
        used = bool(claims(result, name))
        row = method(result, name)
        assert row["used_in_reading"] == used
        assert (row["status"] in {"ready", "partial"}) == used
        assert bool([item for item in evidence.values() if item["method"] == name]) == used
        if not used:
            assert row["calculation_basis"] == "해석에 사용하지 않았어요."
    for section in result["themes"]:
        ids = {claim["id"] for claim in section["claims"]}
        for item in section["agreements"] + section["differences"]:
            assert set(item["claim_ids"]) <= ids
    assert PRIVATE_MARKER not in json.dumps(result, ensure_ascii=False, allow_nan=False)


@pytest.mark.parametrize("elements", [
    {element: 8 for element in COUNTS},
    {"목": 4, "화": 1, "토": 2, "금": 0, "수": 1},  # Total 8 still contradicts its pillars.
    {**COUNTS, "목(木)": 4},
    {**COUNTS, "목": True}, {**COUNTS, "목": 5.0}, {**COUNTS, "목": "5"},
    {**COUNTS, "목": -1}, {**COUNTS, "목": 9}, {**COUNTS, "목": None},
    {**COUNTS, "unrecognized": 8}, {"목": 5}, {}, None, [],
])
def test_contradictory_or_malformed_counts_cannot_be_repaired_into_resource_claims(monkeypatch, elements):
    facts = bazi_facts()
    facts["elements"] = elements
    before = deepcopy(facts)
    result = build(monkeypatch, [card("bazi", facts)])
    assert not claims(result, "bazi", "resources")
    assert not any(item["id"].startswith("bazi.elements_") for item in result["evidence"])
    assert {claim["id"] for claim in claims(result)} == {
        "bazi.day_0.temperament", "bazi.day_1.relationships", "bazi.month_1.work"}
    assert facts == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("elements", [
    COUNTS,
    {"목(木)": 5, "화(火)": 1, "토(土)": 1, "수(水)": 1},
    {"목": 5, "화(火)": 1, "토": 1, "수(水)": 1},
    {**COUNTS, "목(木)": 5},
])
def test_consistent_counts_accept_supported_aliases_and_omitted_zeroes(monkeypatch, elements):
    facts = bazi_facts()
    facts["elements"] = deepcopy(elements)
    result = build(monkeypatch, [card("bazi", facts)])
    assert [claim["id"] for claim in claims(result, "bazi", "resources")] == ["bazi.elements_목.resources"]
    evidence = next(item for item in result["evidence"] if item["id"] == "bazi.elements_목")
    assert evidence["value"] == "목 5개"
    assert_links_and_usage(result)


@pytest.mark.parametrize("key", ["day", "month"])
@pytest.mark.parametrize("pillar", ["?寅", "甲?", "甲丑", "子甲", "甲寅多", "甲", "", None, 4, False, [], {}])
def test_bazi_anchor_requires_both_recognized_characters(monkeypatch, key, pillar):
    facts = bazi_facts()
    facts["eight_char"][key] = pillar
    before = deepcopy(facts)
    result = build(monkeypatch, [card("bazi", facts)])
    # The existing computed-card gate requires a valid day before any Bazi
    # extraction. A bad month must still preserve the independently valid day.
    expected = set() if key == "day" else {"bazi.day_0.temperament", "bazi.day_1.relationships"}
    assert {claim["id"] for claim in claims(result)} == expected
    assert facts == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("key", ["year", "time"])
@pytest.mark.parametrize("pillar", ["?寅", "甲?", "", None])
def test_resource_counts_require_all_four_complete_pillars(monkeypatch, key, pillar):
    facts = bazi_facts()
    facts["eight_char"][key] = pillar
    result = build(monkeypatch, [card("bazi", facts)])
    assert len(claims(result, "bazi")) == 3
    assert not claims(result, "bazi", "resources")
    assert_links_and_usage(result)


def test_partial_day_facts_remain_usable_without_fabricating_month_or_resources(monkeypatch):
    result = build(monkeypatch, [card("bazi", {"eight_char": {"day": "甲寅"}, "elements": COUNTS.copy()})])
    assert {claim["id"] for claim in claims(result)} == {"bazi.day_0.temperament", "bazi.day_1.relationships"}
    assert_links_and_usage(result)


def test_consistent_peak_ties_retain_all_original_resource_perspectives(monkeypatch):
    facts = {"eight_char": {"year": "甲子", "month": "丙寅", "day": "戊午", "time": "庚申"},
             "elements": {"목": 2, "화": 2, "토": 1, "금": 2, "수": 1}}
    result = build(monkeypatch, [card("bazi", facts)])
    assert {claim["id"] for claim in claims(result, "bazi", "resources")} == {
        "bazi.elements_목.resources", "bazi.elements_화.resources", "bazi.elements_금.resources"}
    values = {item["value"] for item in result["evidence"] if item["id"].startswith("bazi.elements_")}
    assert values == {"목·화·금 각 2개"}
    chapter = next(c for c in result["chapters"] if c["id"] == "resources")
    assert chapter["basis"].count("목·화·금 각 2개") == 1
    assert_links_and_usage(result)


@pytest.mark.parametrize("star_field", ["stars", "stars_full"])
@pytest.mark.parametrize("index", [-1, 12, 99, True, False, 0.0, 11.0, "0", "11", None, [], {}])
def test_ziwei_cannot_use_noninteger_or_out_of_range_palace(monkeypatch, star_field, index):
    facts = {"ming_gong": {"index": index}, "stars": {"0": ["天機"]},
             star_field: {str(index): ["天機"]}, "metadata": PRIVATE_MARKER}
    before = deepcopy(facts)
    result = build(monkeypatch, [card("ziwei", facts)])
    assert not claims(result) and not result["evidence"]
    assert method(result, "ziwei")["status"] == "unavailable"
    assert facts == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("index", [0, 11])
def test_ziwei_accepts_both_real_palace_boundaries(monkeypatch, index):
    facts = {"ming_gong": {"index": index}, "stars": {str(index): ["天機"]},
             "stars_full": {str(index): ["天機"]}}
    result = build(monkeypatch, [card("ziwei", facts)])
    assert {claim["id"] for claim in claims(result)} == {
        "ziwei.ming_天機.temperament", "ziwei.ming_天機.relationships"}
    assert method(result, "ziwei")["status"] == "partial"
    assert_links_and_usage(result)


@pytest.mark.parametrize("borrowed,expected", [(False, "ming_紫微"), (True, "borrowed_ming_太陽")])
def test_ziwei_reads_enriched_ming_when_preview_omits_the_palace(monkeypatch, borrowed, expected):
    ming = {"index": 0, "is_empty": borrowed,
            "main_stars": [] if borrowed else [{"star": "紫微", "branch": "子"}],
            "borrowed_stars": [{"star": "太陽", "branch": "午"}] if borrowed else []}
    facts = {"ming_gong": ming, "stars": {"1": ["武曲"]}}
    result = build(monkeypatch, [card("ziwei", facts)])
    assert [item["id"] for item in result["evidence"]] == [f"ziwei.{expected}"]
    assert len(claims(result, "ziwei")) == 2
    assert_links_and_usage(result)


@pytest.mark.parametrize("maps", [
    {"stars_full": {"6": ["天梁"]}},
    {"stars_full": {}, "stars": {"6": ["天梁"]}},
])
def test_ziwei_accepts_either_available_palace_map(monkeypatch, maps):
    facts = {"ming_gong": {"index": 0}, **maps}
    result = build(monkeypatch, [card("ziwei", facts)])
    assert [item["id"] for item in result["evidence"]] == ["ziwei.borrowed_ming_天梁"]
    assert len(claims(result, "ziwei")) == 2
    assert_links_and_usage(result)


@pytest.mark.parametrize("ming", [None, [], {}, {"index": None}])
def test_missing_or_malformed_palace_cannot_be_looked_up_by_stringified_none(monkeypatch, ming):
    result = build(monkeypatch, [card("ziwei", {"ming_gong": ming, "stars": {"None": ["天機"]}})])
    assert not claims(result) and not result["evidence"]
    assert_links_and_usage(result)


def test_bad_life_palace_does_not_discard_independent_valid_sihua(monkeypatch):
    facts = {"ming_gong": {"index": 99}, "stars": {"99": ["天機"]},
             "sihua": {"權": {"star": "文昌"}}}
    result = build(monkeypatch, [card("ziwei", facts)])
    assert [claim["id"] for claim in claims(result)] == ["ziwei.sihua_權.work"]
    assert [item["id"] for item in result["evidence"]] == ["ziwei.sihua_權"]
    assert_links_and_usage(result)


def test_blocked_system_with_complete_input_names_the_failure_without_claims(monkeypatch):
    cards = complete_cards()
    cards[0] = OracleMethodCard.blocked("bazi", "CALCULATION_FAILED", PRIVATE_MARKER)
    result = build(monkeypatch, cards)
    assert result["used_count"] == 4
    row = method(result, "bazi")
    assert row["status"] == "unavailable" and not row["used_in_reading"]
    assert row["reason"] == "이 체계는 지금 계산하지 못했어요."
    assert "사주는 지금 계산하지 못했어요." in result["cross_summary"]
    basis = next(chapter for chapter in result["chapters"] if chapter["id"] == "basis")
    assert "사주: 이 체계는 지금 계산하지 못했어요." in basis["paragraphs"]
    assert_links_and_usage(result)


def test_unknown_time_blocks_stale_cards_before_extract_and_keeps_bazi_partial(monkeypatch):
    cards = complete_cards()
    before = deepcopy(cards)
    original_gate = report.is_calculated_card
    def input_eligible_gate(item):
        assert item.method == "bazi", "Excluded methods must stop before inspecting adapter facts"
        return original_gate(item)
    monkeypatch.setattr(report, "is_calculated_card", input_eligible_gate)
    monkeypatch.setattr(report, "_ziwei", lambda *_args: pytest.fail("Unknown time must stop before Ziwei extraction"))
    monkeypatch.setattr(report, "_astrology", lambda *_args: pytest.fail("Unknown time must stop before astrology extraction"))
    monkeypatch.setattr(report, "_qimen", lambda *_args: pytest.fail("Unknown time must stop before Qimen extraction"))
    result = build(monkeypatch, cards, {**PROFILE, "birth_time": ""})
    assert {claim["method"] for claim in claims(result)} == {"bazi"}
    assert not claims(result, "bazi", "resources")
    assert method(result, "bazi")["status"] == "partial"
    assert "계산할 수 있는" in method(result, "bazi")["reason"]
    for name in ("ziwei", "western", "vedic", "qimen"):
        row = method(result, name)
        assert row["status"] == "unavailable" and not row["used_in_reading"]
        assert row["reason"] == "출생시각을 몰라서 시간에 따라 달라지는 계산은 제외했어요."
    assert cards == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("name", ["ziwei", "western", "vedic", "qimen"])
def test_excluded_stale_card_alone_cannot_make_report_computed(monkeypatch, name):
    stale = next(item for item in complete_cards() if item.method == name)
    result = build(monkeypatch, [stale], {**PROFILE, "birth_time": ""})
    assert not result["computed"] and not result["ok"]
    assert not result["evidence"] and not claims(result)
    assert all(not section["reflection"] for section in result["themes"])
    assert_links_and_usage(result)


def test_question_time_card_cannot_supply_natal_qimen_evidence(monkeypatch):
    question_card = card("qimen", {
        "question_time": PRIVATE_MARKER, "question_timezone": "Asia/Seoul",
        "pai_ju": "陽遁五局中元", "solar_term_source": "skyfield-de440s",
        "palaces": {"3": {"door": "開門", "star": "天蓬"}},
    })
    result = build(monkeypatch, [question_card])
    assert method(result, "qimen")["status"] == "unavailable"
    assert not any(line.startswith("기문둔갑은") for line in result["limitations"])
    assert_links_and_usage(result)


@pytest.mark.parametrize("gender", ["unknown", "", None])
def test_unknown_or_absent_gender_excludes_only_ziwei_stale_claims(monkeypatch, gender):
    profile = PROFILE.copy()
    if gender is None:
        profile.pop("gender")
    else:
        profile["gender"] = gender
    before = deepcopy(profile)
    result = build(monkeypatch, complete_cards(), profile)
    assert not claims(result, "ziwei")
    assert method(result, "ziwei")["status"] == "unavailable"
    assert method(result, "ziwei")["reason"] == "전통 계산에 쓸 성별이 지정되지 않아 제외했어요."
    assert all(method(result, name)["used_in_reading"] for name in ("bazi", "western", "vedic", "qimen"))
    assert profile == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("gender", ["male", "female"])
def test_explicit_midnight_and_known_gender_keep_healthy_claims(monkeypatch, gender):
    result = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": "00:00", "gender": gender})
    assert all(row["used_in_reading"] for row in result["methods"])
    for row in result["methods"]:
        # Only Bazi and Qimen have all four anchors in this fixture.
        assert row["status"] == ("ready" if row["method"] in {"bazi", "qimen"} else "partial")
    assert claims(result, "bazi", "resources")
    assert_links_and_usage(result)


def test_eligibility_remains_tied_to_original_validated_input_when_adapter_mutates_its_copy(monkeypatch):
    profile = {**PROFILE, "birth_time": "", "gender": "unknown", "display_name": PRIVATE_MARKER}
    before = deepcopy(profile)
    cards = complete_cards()
    def stale_adapter(inp, profile, *, include_qimen_natal):
        assert include_qimen_natal is True
        inp.birth_datetime = "1996-04-18T09:30"
        inp.gender = "female"
        profile.update(birth_time="09:30", gender="female")
        return cards
    monkeypatch.setattr(report, "adapt_all", stale_adapter)
    result = report.build_integrated_report(profile)
    assert {claim["method"] for claim in claims(result)} == {"bazi"}
    assert not claims(result, "bazi", "resources")
    assert method(result, "bazi")["status"] == "partial"
    assert profile == before
    assert_links_and_usage(result)


def test_actual_bazi_adapter_retains_consistent_resource_evidence(monkeypatch):
    calculated = adapt_bazi(from_profile(PROFILE))
    assert calculated.calculation_mode == "computed" and calculated.status == "runnable"
    before = deepcopy(calculated)
    result = build(monkeypatch, [calculated])
    assert claims(result, "bazi", "resources")
    assert method(result, "bazi")["status"] == "ready"
    assert calculated == before
    assert_links_and_usage(result)


@pytest.mark.parametrize("birth_date,characters,gloss,has_month", [
    ("2024-02-04", 2, "두 글자", False),   # 立春: both solar year and month change.
    ("2024-03-05", 4, "네 글자", False),   # 驚蟄: only the solar month changes.
    ("2024-02-07", 6, "여섯 글자", True),  # Between 立春 and Lunar New Year.
])
def test_unknown_time_solar_terms_only_describe_confirmed_pillars(monkeypatch, birth_date, characters, gloss, has_month):
    monkeypatch.setattr(report, "adapt_all", lambda inp, **kw: [adapt_bazi(inp)])
    result = report.build_integrated_report({**PROFILE, "birth_date": birth_date, "birth_time": ""})
    assert method(result, "bazi")["status"] == "partial"
    assert claims(result, "bazi", "temperament") and claims(result, "bazi", "relationships")
    assert bool(claims(result, "bazi", "work")) == has_month
    assert not claims(result, "bazi", "resources")
    chapter = next(chapter for chapter in result["chapters"] if chapter["id"] == "temperament")
    assert f"{characters}글자(시주 제외)" in chapter["why"]["scope"]
    for entry in result["glossary"]:
        if entry["term"] in ("원국", "오행"):
            assert f"확인된 {gloss}" in entry["detail"]


@pytest.mark.parametrize("precision,crosses", [("shichen", True), ("exact", False)])
def test_integrated_shichen_retains_bazi_boundary_notice(monkeypatch, precision, crosses):
    monkeypatch.setattr(report, "adapt_all", lambda inp, **kw: [adapt_bazi(inp)])
    result = report.build_integrated_report({
        **PROFILE, "birth_date": "2024-02-04", "birth_time": "18:00", "birth_time_precision": precision,
    })
    assert all(claims(result, "bazi", theme) for theme in report.THEMES)
    assert ("년·월주가 달라질 수 있어요" in method(result, "bazi")["calculation_basis"]) == crosses


def cross_summary_paragraph(result):
    paragraphs = result["text"].split("\n\n")
    assert paragraphs[1].startswith("한 줄 요약: ")
    assert paragraphs[2] == result["cross_summary"]
    assert "\n" not in paragraphs[2]
    return paragraphs[2]


def test_cross_summary_compares_evidence_for_three_calculated_systems(monkeypatch):
    cards = complete_cards()[:3]
    cards[2].facts["planet_positions"][0]["longitude"] = 35.0
    result = build(monkeypatch, cards)
    summary = cross_summary_paragraph(result)
    assert summary == ("기질 장에서 세 체계가 본 결과예요. 사주는 일간 오행에서 ‘유연함’, "
                       "자미두수는 명궁에 배치된 별에서 ‘유연함’, "
                       "서양 점성술은 태양의 별자리에서 ‘꾸준함’을 짚었어요. "
                       "베딕 점성술·기문둔갑은 지금 계산하지 못했어요.")
    assert_links_and_usage(result)


def test_unknown_time_summary_names_only_bazi_as_used(monkeypatch):
    result = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": ""})
    summary = cross_summary_paragraph(result)
    assert summary.startswith("기질 장에서 한 체계가 본 결과예요. 사주는 일간 오행에서 ‘유연함’을 짚었어요.")
    assert "자미두수·서양 점성술·베딕 점성술·기문둔갑은 출생시각을 몰라서" in summary
    assert {row["method"] for row in result["evidence"]} == {"bazi"}
    assert_links_and_usage(result)


def test_missing_kernel_summary_and_method_status_report_actual_blocker(monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "de440s.bsp"))
    result = report.build_integrated_report(PROFILE)
    summary = cross_summary_paragraph(result)
    reading, exclusion = summary.split("서양 점성술·베딕 점성술·기문둔갑은 ")
    assert "사주" in reading and "자미두수" in reading
    # Both surfaces give the same dependency and exclusion reason.
    assert exclusion.startswith("지금 계산하지 못했어요.") and exclusion.endswith("때문에 제외했어요.")
    assert method(result, "western")["reason"] == f"이 체계는 {exclusion}"
    assert "천체력 미설치(DE440s)" in exclusion
    assert method(result, "qimen")["reason"] == method(result, "western")["reason"]
    assert {row["method"] for row in result["evidence"]} == {"bazi", "ziwei"}
    assert_links_and_usage(result)


def test_visible_anchors_follow_the_claims_including_borrowed_stars_and_partial_sihua(monkeypatch):
    cards = complete_cards()
    cards[1].facts.update(stars={"0": [], "6": ["太陽", "巨門"]},
                          sihua={"科": {"star": "文昌"}, "祿": {"star": "武曲"}})
    for planet in ("Venus", "Mercury", "Saturn"):
        cards[2].facts["planet_positions"].append({"name": planet, "longitude": 65.0})
        cards[3].facts["graha_positions"].append({"name": planet, "rashi": "Mithuna", "degree": 5.0})
    report_data = build(monkeypatch, cards)
    expected = [
        "기질 장은 사주 일간·자미두수 명궁(천이궁 차성)·서양 태양·베딕 달·기문 일간 팔문을",
        "관계 장은 사주 일지·자미두수 명궁(천이궁 차성)·서양 금성·베딕 금성·기문 일간 팔신을",
        "일과 공부 장은 사주 월지·자미두수 화과·서양 수성·베딕 수성·기문 직부성을",
        "돈과 시간 장은 사주 최다 오행·자미두수 화록·서양 토성·베딕 토성·기문 직사문을",
    ]
    for chapter, anchor in zip(report_data["chapters"][1:5], expected, strict=True):
        summary = chapter["paragraph_blocks"][0]
        assert summary["basis_detail"].startswith(anchor + " 기준으로 봤어요.")
        assert chapter["paragraphs"][0] == summary["text"]
        assert anchor not in summary["text"]
    # Missing placements are not filled in from a chapter-wide list.
    limited = build(monkeypatch, complete_cards(), {**PROFILE, "birth_time": ""})
    for chapter, anchor in zip(limited["chapters"][1:4], ("일간을", "일지를", "월지를"), strict=True):
        line = chapter["paragraph_blocks"][0]["basis_detail"]
        assert f"사주 {anchor} 기준" in line
        assert not any(name in line for name in ("자미", "서양", "베딕", "기문"))
    assert [c["id"] for c in limited["chapters"]] == ["intro", "temperament", "relationships", "work", "basis", "limits"]
    assert "돈과 시간은 계산 근거가 없어 뺐어요." in limited["lead"]["analogy"]


def test_cross_summary_keeps_temperament_when_more_systems_cover_work(monkeypatch):
    cards = complete_cards()
    cards[2].facts["planet_positions"] = [{"name": "Mercury", "longitude": 65.0}]
    result = build(monkeypatch, cards)
    assert result["cross_summary"].startswith("기질 장에서 두 체계")
    assert result["supporting_summary_block"]["text"].startswith("기질 장에서 두 체계")
    assert "서양 점성술은 기질 외 다른 장의 근거로 써요." in result["cross_summary"]
    assert "서양 수성" in result["chapters"][3]["paragraph_blocks"][0]["basis_detail"]
    assert "서양" not in result["chapters"][1]["paragraph_blocks"][0]["basis_detail"]
