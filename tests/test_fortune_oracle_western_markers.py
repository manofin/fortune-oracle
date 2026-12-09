"""Synthetic tropical longitudes and a fixed test epoch. No birth records or kernel."""

from copy import deepcopy
import json
import math
from types import SimpleNamespace

import pytest

from hermes_ext.fortune_oracle import ephemeris, western_bridge
from hermes_ext.fortune_oracle.astro_input import AstroBirthInput
from hermes_ext.fortune_oracle.oracle_input import UnifiedOracleInput
from hermes_ext.fortune_oracle.oracle_method_adapters import adapt_western
from hermes_ext.fortune_oracle.western_interpreter import (
    format_western_marker_notes, interpret_western_chart,
)
from hermes_ext.fortune_oracle.western_markers import evaluate_western_markers
from hermes_ext.fortune_oracle.western_schema import (
    PLANET_NAMES, TROPICAL_SIGNS, WesternChart, WesternPlanet,
)


RULE_IDS = {
    "pattern_grand_trine", "pattern_t_square", "pattern_grand_cross", "pattern_kite",
    "pattern_yod", "pattern_stellium", "condition_retrograde", "condition_cazimi",
    "condition_combust", "condition_under_beams", "dignity_domicile", "dignity_exaltation",
    "dignity_detriment", "dignity_fall", "dignity_mutual_reception",
    "degree_critical_zero", "degree_anaretic_29", "point_lunar_nodes",
}


def positions(**longitudes):
    return [{"name": name, "longitude": lon, "retrograde": False}
            for name, lon in longitudes.items()]


def rules(result):
    return {rule["id"]: rule for rule in result["rules"]}


def detected(result, rule_id):
    rule = rules(result)[rule_id]
    assert rule["status"] == "detected"
    return rule["evidence"]


def test_contract_coverage_and_conventions_are_versioned_and_json_safe():
    source = positions(**dict(zip(PLANET_NAMES, range(4, 304, 30))))
    result = evaluate_western_markers(source, mean_node_longitude=45)
    assert (result["schema_version"], result["rule_version"]) == (1, "western-markers-v1")
    assert len(result["rules"]) == len(RULE_IDS)
    assert rules(result).keys() == RULE_IDS
    coverage = result["coverage"]
    assert coverage["complete"] and coverage["available_planets"] == PLANET_NAMES
    assert coverage["missing_planets"] == []
    conventions = coverage["rule_conventions"]
    assert conventions["stellium_threshold"] == 3
    assert conventions["major_aspect_orbs"] == {
        "conjunction": 8, "opposition": 8, "trine": 8, "square": 7, "sextile": 6,
    }
    assert conventions["quincunx_orb"] == 3
    assert conventions["domicile_rulers"]["Aquarius"] == "Saturn"
    assert set(conventions["excluded"]) == {"chiron", "interception", "void_of_course_moon", "fixed_stars"}
    for rule in result["rules"]:
        assert rule["status"] == ("detected" if rule["evidence"] else "not_detected")
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert evaluate_western_markers(source[::-1], mean_node_longitude=45) == result


@pytest.mark.parametrize("offset,element", [(0, "fire"), (30, "earth"), (60, "air"), (90, "water")])
def test_grand_trine_requires_all_three_trines_and_records_element(offset, element):
    source = positions(Sun=offset, Venus=offset + 120, Pluto=offset + 240)
    match, = detected(evaluate_western_markers(source), "pattern_grand_trine")
    assert match["planets"] == ["Sun", "Venus", "Pluto"] and match["element"] == element
    # Move a vertex just beyond the default 8-degree orb.
    source[-1]["longitude"] += 8.001
    assert rules(evaluate_western_markers(source))["pattern_grand_trine"]["evidence"] == []


def test_out_of_sign_trine_has_mixed_elements():
    result = evaluate_western_markers(positions(Sun=29, Venus=151, Mars=269))
    match, = detected(result, "pattern_grand_trine")
    assert match["element"] == "mixed"


def test_t_square_and_grand_cross_distinguish_axes_and_apices():
    three = positions(Jupiter=350, Saturn=170, Neptune=80)
    result = evaluate_western_markers(three)
    tsquare, = detected(result, "pattern_t_square")
    assert tsquare["apex"] == "Neptune"
    assert tsquare["planets"] == ["Jupiter", "Saturn", "Neptune"]
    assert rules(result)["pattern_grand_cross"]["evidence"] == []
    result = evaluate_western_markers(three + positions(Pluto=260))
    cross, = detected(result, "pattern_grand_cross")
    assert cross["planets"] == ["Jupiter", "Saturn", "Neptune", "Pluto"]
    assert {frozenset(pair) for pair in cross["oppositions"]} == {
        frozenset(("Jupiter", "Saturn")), frozenset(("Neptune", "Pluto")),
    }
    assert {m["apex"] for m in detected(result, "pattern_t_square")} == set(cross["planets"])


def test_kite_uses_the_trine_vertex_opposite_its_fourth_planet():
    result = evaluate_western_markers(positions(Sun=0, Mars=120, Jupiter=240, Venus=180))
    kite, = detected(result, "pattern_kite")
    assert kite["planets"] == ["Sun", "Venus", "Mars", "Jupiter"]
    assert (kite["opposed_vertex"], kite["opposing_planet"]) == ("Sun", "Venus")
    assert len(detected(result, "pattern_grand_trine")) == 1


@pytest.mark.parametrize("rule_id,source,edges", [
    ("pattern_kite", positions(Sun=0, Mars=120, Jupiter=240, Venus=180), [
        ("Sun", "Mars", "trine"), ("Sun", "Jupiter", "trine"), ("Mars", "Jupiter", "trine"),
        ("Sun", "Venus", "opposition"), ("Mars", "Venus", "sextile"), ("Jupiter", "Venus", "sextile"),
    ]),
    ("pattern_grand_cross", positions(Sun=0, Mars=90, Jupiter=180, Venus=270), [
        ("Sun", "Jupiter", "opposition"), ("Mars", "Venus", "opposition"), ("Sun", "Mars", "square"),
        ("Mars", "Jupiter", "square"), ("Jupiter", "Venus", "square"), ("Venus", "Sun", "square"),
    ]),
])
def test_four_planet_patterns_require_each_of_the_six_supplied_edges(rule_id, source, edges):
    aspects = [{"planet1": a, "planet2": b, "type": kind, "orb": 0} for a, b, kind in edges]
    assert len(detected(evaluate_western_markers(source, aspects), rule_id)) == 1
    for i in range(len(aspects)):
        incomplete = aspects[:i] + aspects[i + 1:]
        assert rules(evaluate_western_markers(source, incomplete))[rule_id]["evidence"] == []


@pytest.mark.parametrize("apex,within_orb", [(200, True), (197, True), (203, True), (203.001, False)])
def test_yod_uses_a_supplied_sextile_and_both_quincunxes_without_adding_aspects(apex, within_orb):
    source = positions(Mercury=350, Venus=50, Mars=apex)
    sextile = [{"planet1": "Venus", "planet2": "Mercury", "type": "sextile", "orb": 0}]
    original = deepcopy((source, sextile))
    result = evaluate_western_markers(source, aspects=sextile)
    rule = rules(result)["pattern_yod"]
    if within_orb:
        match, = detected(result, "pattern_yod")
        assert match["apex"] == "Mars" and match["planets"] == ["Mercury", "Venus", "Mars"]
    else:
        assert rule["status"] == "insufficient_input" and rule["evidence"] == []
    assert rules(evaluate_western_markers(source, aspects=[]))["pattern_yod"]["evidence"] == []
    assert (source, sextile) == original


def test_yod_with_only_one_quincunx_is_incomplete():
    # Base is 61°. Apex is 153° from Mercury and only 146° from Venus.
    result = evaluate_western_markers(positions(Mercury=0, Venus=61, Mars=207))
    assert rules(result)["pattern_yod"]["evidence"] == []


def test_reported_trines_inconsistent_with_planet_longitudes_cannot_form_a_triangle():
    source = positions(**dict(zip(PLANET_NAMES, range(0, 50, 5))))
    aspects = [{"planet1": left, "planet2": right, "type": "trine", "orb": 0}
               for left, right in (("Sun", "Mercury"), ("Sun", "Venus"), ("Mercury", "Venus"))]
    result = evaluate_western_markers(source, aspects)
    assert result["coverage"]["complete"] and not result["coverage"]["aspect_records_valid"]
    assert rules(result)["pattern_grand_trine"]["status"] == "insufficient_input"
    assert rules(result)["pattern_grand_trine"]["evidence"] == []


def test_stellium_marks_each_sign_once_at_three_and_ignores_extra_points():
    source = positions(Sun=0, Mercury=14, Venus=29.999, Mars=30, Jupiter=35, Uranus=37,
                       Neptune=59.9, Moon=60, Saturn=64, Chiron=66, Ascendant=70)
    matches = detected(evaluate_western_markers(source), "pattern_stellium")
    assert {m["sign"]: m["planets"] for m in matches} == {
        "Aries": ["Sun", "Mercury", "Venus"], "Taurus": ["Mars", "Jupiter", "Uranus", "Neptune"],
    }


def test_solar_states_are_disjoint_at_exact_boundaries_and_across_zero():
    source = positions(Sun=0, Moon=0, Mercury=17 / 60, Venus=17 / 60 + 0.00001, Mars=8.5,
                       Jupiter=8.50001, Saturn=345, Uranus=344.99999, Neptune=359.8, Pluto=0)
    for row in source:
        row["retrograde"] = row["name"] in {"Sun", "Moon", "Mercury", "Uranus"}
    result = evaluate_western_markers(source)
    expected = {
        "condition_cazimi": {"Mercury": 17 / 60, "Neptune": 0.2, "Pluto": 0},
        "condition_combust": {"Venus": 17 / 60 + 0.00001, "Mars": 8.5},
        "condition_under_beams": {"Jupiter": 8.50001, "Saturn": 15},
    }
    for key, separations in expected.items():
        actual = {m["planet"]: m["separation"] for m in detected(result, key)}
        assert actual == pytest.approx(separations)
    assert [m["planet"] for m in detected(result, "condition_retrograde")] == ["Mercury", "Uranus"]


@pytest.mark.parametrize("upper,at_limit,above_limit", [
    (17 / 60, "condition_cazimi", "condition_combust"),
    (8.5, "condition_combust", "condition_under_beams"),
    (15.0, "condition_under_beams", None),
])
def test_solar_bands_respect_first_representable_value_above_cutoff(upper, at_limit, above_limit):
    source = positions(Sun=0, Mercury=upper, Venus=math.nextafter(upper, math.inf))
    markers = rules(evaluate_western_markers(source))
    bands = ["condition_cazimi", "condition_combust", "condition_under_beams"]
    assert [(rule_id, m["planet"]) for rule_id in bands for m in markers[rule_id]["evidence"]] == (
        [(at_limit, "Mercury")] + ([(above_limit, "Venus")] if above_limit else []))


# Each row gives sign indices for traditional domicile and exaltation. Detriment
# and fall are the signs opposite those placements. Mercury has both in Virgo.
TRADITIONAL = {
    "Sun": ((4,), 0), "Moon": ((3,), 1), "Mercury": ((2, 5), 5),
    "Venus": ((1, 6), 11), "Mars": ((0, 7), 9), "Jupiter": ((8, 11), 3),
    "Saturn": ((9, 10), 6),
}


@pytest.mark.parametrize("sign", range(12), ids=TROPICAL_SIGNS)
def test_dignities_in_each_sign_use_the_traditional_seven_planets(sign):
    source = positions(**dict.fromkeys(PLANET_NAMES, 30 * sign + 5))
    markers = rules(evaluate_western_markers(source))
    for key, ref, shift in (("domicile", 0, 0), ("exaltation", 1, 0),
                            ("detriment", 0, 6), ("fall", 1, 6)):
        target = (sign + shift) % 12
        expected = {name for name, (domiciles, exaltation) in TRADITIONAL.items()
                    if target in (domiciles if ref == 0 else (exaltation,))}
        rule = markers["dignity_" + key]
        assert rule["status"] == ("detected" if expected else "not_detected")
        assert {(m["planet"], m["sign"]) for m in rule["evidence"]} == {
            (name, TROPICAL_SIGNS[sign]) for name in expected
        }


def test_mutual_reception_needs_two_distinct_traditional_domicile_rulers():
    source = positions(Sun=95, Moon=125, Venus=5, Mars=35, Saturn=304, Uranus=305)
    result = evaluate_western_markers(source)
    assert {tuple(m["planets"]): m["signs"] for m in detected(result, "dignity_mutual_reception")} == {
        ("Sun", "Moon"): ["Cancer", "Leo"], ("Venus", "Mars"): ["Aries", "Taurus"],
    }


def test_special_degrees_use_unrounded_half_open_sign_intervals():
    source = positions(Sun=0, Moon=30.99999, Mercury=61, Venus=118.99999,
                       Mars=149, Jupiter=179.99999, Saturn=180, Pluto=359.99999)
    result = evaluate_western_markers(source)
    for key, expected in {
        "degree_critical_zero": {"Sun": "Aries", "Moon": "Taurus", "Saturn": "Libra"},
        "degree_anaretic_29": {"Mars": "Leo", "Jupiter": "Virgo", "Pluto": "Pisces"},
    }.items():
        evidence = detected(result, key)
        assert {m["planet"]: m["sign"] for m in evidence} == expected
        for m in evidence:
            lon = next(row["longitude"] for row in source if row["name"] == m["planet"])
            assert m["degree"] == pytest.approx(lon % 30)


@pytest.mark.parametrize("longitude,north_sign,south_sign", [(350, "Pisces", "Virgo"), (0, "Aries", "Libra")])
def test_tropical_mean_node_and_antipode_need_no_planets(longitude, north_sign, south_sign):
    result = evaluate_western_markers([], mean_node_longitude=longitude)
    north, south = detected(result, "point_lunar_nodes")
    assert (north["node"], north["longitude"], north["sign"], north["degree"]) == (
        "north", longitude, north_sign, longitude % 30)
    assert (south["node"], south["longitude"], south["sign"], south["degree"]) == (
        "south", (longitude + 180) % 360, south_sign, longitude % 30)


def test_mean_south_node_just_before_aries_stays_in_pisces():
    source = math.nextafter(180.0, 0.0)
    _, south = detected(evaluate_western_markers([], mean_node_longitude=source), "point_lunar_nodes")
    assert south["sign"] == "Pisces"
    assert 359 <= south["longitude"] < 360 and 29 <= south["degree"] < 30


@pytest.mark.parametrize("source", [
    None, "수성 양자리 0.0° (R)",
    positions(Sun=float("nan"), Moon=float("inf"), Venus=True, Mars="0", Jupiter=-1, Saturn=360),
    positions(Mercury=15) + positions(Mercury=35),
])
def test_unavailable_or_ambiguous_positions_cannot_produce_claims(source):
    result = evaluate_western_markers(source)
    assert not result["coverage"]["complete"]
    assert result["coverage"]["available_planets"] == []
    assert all(r["status"] == "insufficient_input" and r["evidence"] == [] for r in result["rules"])


def test_partial_coverage_preserves_matches_and_settles_only_applicable_negatives():
    source = positions(**dict.fromkeys(TRADITIONAL, 45))
    source[2].pop("retrograde")
    result = evaluate_western_markers(source)
    coverage = result["coverage"]
    assert not coverage["complete"] and coverage["missing_planets"] == ["Uranus", "Neptune", "Pluto"]
    markers = rules(result)
    assert markers["pattern_stellium"]["status"] == "detected"
    assert markers["dignity_mutual_reception"]["status"] == "not_detected"
    for rule_id in ("condition_retrograde", "pattern_kite", "point_lunar_nodes"):
        assert markers[rule_id]["status"] == "insufficient_input" and markers[rule_id]["evidence"] == []


def test_absent_retrograde_and_node_are_independently_unknown_for_all_ten_positions():
    source = positions(**dict.fromkeys(PLANET_NAMES, 12))
    source[-1].pop("retrograde")
    result = evaluate_western_markers(source)
    assert result["coverage"]["complete"]
    assert rules(result)["condition_retrograde"]["status"] == "insufficient_input"
    assert rules(result)["point_lunar_nodes"]["status"] == "insufficient_input"
    assert rules(result)["pattern_grand_trine"]["status"] == "not_detected"


def test_bridge_uses_structured_chart_facts_and_tropical_mean_node_at_tt(monkeypatch):
    # Deliberate Yod at the orb boundary. Formatted planet text cannot distinguish
    # 203.00001° from 203°, but the former is outside the quincunx limit.
    synthetic = positions(Mercury=350, Venus=50, Mars=203.00001)
    for row in synthetic:
        row.update(speed=1, target=row["name"].lower())
    monkeypatch.setattr(ephemeris, "positions", lambda utc: (synthetic, SimpleNamespace(tt=2451545.0)))
    test_epoch = dict(birth_datetime="2000-01-01T12:00", timezone="UTC")
    card = western_bridge.calculate_western_method_card(AstroBirthInput(**test_epoch))
    assert card.status == "partial"
    facts = card.facts
    assert [a["type"] for a in facts["aspect_details"]] == ["sextile"]
    markers = facts["western_markers"]
    assert rules(markers)["pattern_yod"]["evidence"] == []
    north, south = detected(markers, "point_lunar_nodes")
    assert north["longitude"] == pytest.approx(125.044555, abs=0.000001)
    assert south["longitude"] == pytest.approx(305.044555, abs=0.000001)
    synthetic[-1]["longitude"] = 203
    chart = western_bridge.calculate_western_chart(AstroBirthInput(**test_epoch))
    adapted = adapt_western(UnifiedOracleInput(**test_epoch))
    assert chart.western_markers == adapted.facts["western_markers"]
    rule = rules(chart.western_markers)["pattern_yod"]
    assert rule["status"] == "detected"
    assert rule["label"] in interpret_western_chart(chart)
    assert rule["label"] in adapted.interpretation
    assert {a["type"] for a in adapted.facts["aspect_details"]} == {"sextile"}


def test_chart_specific_sextile_orb_applies_to_both_aspects_and_marker_conventions(monkeypatch):
    synthetic = positions(Mercury=348, Venus=50, Mars=200)
    for row in synthetic:
        row.update(speed=1, target=row["name"].lower())
    monkeypatch.setattr(ephemeris, "positions", lambda utc: (synthetic, SimpleNamespace(tt=2451545.0)))
    epoch = AstroBirthInput(birth_datetime="2000-01-01T12:00", timezone="UTC")
    for orb, within_orb in ((1.99, False), (2, True)):
        card = western_bridge.calculate_western_method_card(epoch, orb_table={"sextile": orb})
        markers = card.facts["western_markers"]
        assert markers["coverage"]["rule_conventions"]["major_aspect_orbs"]["sextile"] == orb
        assert bool(card.facts["aspect_details"]) == within_orb
        assert bool(rules(markers)["pattern_yod"]["evidence"]) == within_orb


def test_major_aspect_boundary_is_identical_in_both_planet_orders():
    sun = WesternPlanet(name="Sun", sign="Aries", degree=0)
    for longitude, expected in ((66.0, ["sextile"]), (math.nextafter(66.0, math.inf), [])):
        mercury = WesternPlanet(name="Mercury", sign="Gemini", degree=longitude - 60)
        for pair in ([sun, mercury], [mercury, sun]):
            aspects = western_bridge._detect_aspects(pair)
            assert [aspect.aspect_type for aspect in aspects] == expected


def test_interpreter_keeps_legacy_charts_readable_and_marker_copy_non_fearful():
    legacy = WesternChart(ok=True)
    assert "서양 점성술" in interpret_western_chart(legacy)
    assert "특수 배치" not in interpret_western_chart(legacy)
    assert "특수 배치" not in interpret_western_chart(WesternChart(ok=False))
    for rule_id, source in (
        ("pattern_grand_cross", positions(Sun=0, Moon=90, Mercury=180, Venus=270)),
        ("dignity_detriment", positions(Sun=305)),
        ("dignity_fall", positions(Sun=185)),
        ("condition_combust", positions(Sun=0, Mercury=5)),
    ):
        marker = rules(evaluate_western_markers(source))[rule_id]
        assert marker["status"] == "detected"
        note, = format_western_marker_notes({"rules": [marker]})
        assert marker["label"] in note
        assert not any(word in note for word in ("반드시", "불길", "불운", "재앙", "파멸", "운명", "흉조", "저주"))
        assert "{" not in note and "}" not in note
    assert format_western_marker_notes(evaluate_western_markers([])) == []
