"""Natal report boundaries, actual engine regressions and evidence contracts."""
from copy import deepcopy
import json
import math
from pathlib import Path
import re

import pytest

from hermes_ext.harujido import integrated_report as report, qimen_chaibu
from hermes_ext.harujido import reading_narrative as story
from hermes_ext.harujido.oracle_input import from_profile
from hermes_ext.harujido.oracle_method_card import OracleMethodCard
from hermes_ext.harujido.oracle_method_adapters import adapt_ziwei


PROFILE = {"birth_date": "1996-04-18", "birth_time": "09:30", "timezone": "Asia/Seoul", "gender": "female"}


def card(method, facts, mode="computed", status="runnable"):
    backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter", "western": "skyfield-jpl-de440s",
                "vedic": "skyfield-jpl-de440s-lahiri", "qimen": "qimen-chaibu-v1"}
    return OracleMethodCard(method=method, status=status, backend=backends[method], calculation_mode=mode, facts=facts)


def four_cards():
    return [
        card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "甲寅", "time": "己巳"},
                      "elements": {"목(木)": 5, "화(火)": 1, "토(土)": 1, "수(水)": 1}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["天機", "破軍"]},
                       "sihua": {"權": {"star": "天機"}, "科": {"star": "文昌"}, "祿": {"star": "天機"}}}),
        card("western", {"planet_positions": [{"name": n, "longitude": 65.0} for n in ("Sun", "Venus", "Mercury", "Saturn")]}),
        card("vedic", {"graha_positions": [{"name": n, "rashi": "Mithuna", "degree": 5.0} for n in ("Moon", "Venus", "Mercury", "Saturn")]}),
    ]


def natal_qimen():
    return card("qimen", {
        "day_palace_num": 8, "day_trigram": "艮", "day_door": "生門", "day_deity": "六合",
        "zhi_fu_star": "天輔", "zhi_fu_palace": 4, "zhi_shi_door": "開門", "zhi_shi_palace": 6,
        "palaces": {"8": {"trigram": "艮", "door": "生門", "deity": "六合"},
                    "4": {"trigram": "巽", "star": "天輔"}, "6": {"trigram": "乾", "door": "開門"}},
    })


def test_zodiac_cusps_keep_the_computed_sign_in_bridge_and_integrated_evidence(monkeypatch):
    from hermes_ext.harujido import vedic_bridge
    from hermes_ext.harujido.vedic_schema import SIDEREAL_SIGNS, VedicGraha
    from hermes_ext.harujido.western_schema import WesternPlanet

    western = card("western", {"planet_positions": [
        {"name": "Sun", "longitude": 359.9999}, {"name": "Venus", "longitude": 0.0},
        {"name": "Mercury", "longitude": 30.0}, {"name": "Saturn", "longitude": 240.0},
    ]})
    sidereal_longitudes = dict(Moon=359.9999, Venus=0.0, Mercury=30.0, Saturn=240.0)
    for sign_index, sign in enumerate(SIDEREAL_SIGNS):
        assert vedic_bridge._longitude_to_rashi_degree(sign_index * 30.0) == (sign, 0.0)
    assert vedic_bridge._longitude_to_rashi_degree(360.0) == ("Mesha", 0.0)
    grahas = [VedicGraha(name, *vedic_bridge._longitude_to_rashi_degree(lon))
              for name, lon in sidereal_longitudes.items()]
    vedic = card("vedic", {"graha_positions": [vars(graha) for graha in grahas]})
    monkeypatch.setattr(report, "adapt_all", lambda *_args, **_kwargs: [western, vedic])
    result = report.build_integrated_report(PROFILE)
    assert {row["id"]: row["value"] for row in result["evidence"]} == {
        "western.sun": "열대황도 물고기자리 29.99…°", "western.venus": "열대황도 양자리 0.00°",
        "western.mercury": "열대황도 황소자리 0.00°", "western.saturn": "열대황도 궁수자리 0.00°",
        "vedic.moon": "항성황도 Meena 29.99…°", "vedic.venus": "항성황도 Mesha 0.00°",
        "vedic.mercury": "항성황도 Vrishabha 0.00°", "vedic.saturn": "항성황도 Dhanu 0.00°",
    }
    assert WesternPlanet("Sun", "Pisces", 29.9999).format_kr().endswith("29.9…°")
    assert grahas[0].format_kr().endswith("29.9…°")


@pytest.mark.parametrize("method,fields", [
    ("western", {}), ("western", {"longitude": 360.0}), ("western", {"longitude": -0.1}),
    ("western", {"longitude": math.nan}), ("western", {"longitude": math.inf}),
    ("western", {"longitude": True}), ("western", {"longitude": 10**400}),
    ("vedic", {"rashi": "Mesha"}), ("vedic", {"rashi": "Mesha", "degree": 30.0}),
    ("vedic", {"rashi": "Mesha", "degree": -0.1}), ("vedic", {"rashi": "Mesha", "degree": math.nan}),
    ("vedic", {"rashi": "Mesha", "degree": math.inf}), ("vedic", {"rashi": "mesha", "degree": 0.0}),
    ("vedic", {"degree": 0.0}), ("vedic", {"rashi": "Mesha", "degree": True}),
])
def test_invalid_position_keeps_other_cells_and_marks_system_partial(monkeypatch, method, fields):
    chart = next(item for item in four_cards() if item.method == method)
    rows = chart.facts["planet_positions" if method == "western" else "graha_positions"]
    rows[-1] = {"name": "Saturn", **fields}
    monkeypatch.setattr(report, "adapt_all", lambda *_args, **_kwargs: [chart])
    result = report.build_integrated_report(PROFILE)
    assert next(row for row in result["methods"] if row["method"] == method)["status"] == "partial"
    assert {section["id"] for section in result["themes"] if section["claims"]} == {
        "temperament", "relationships", "work"}
    assert {row["id"] for row in result["evidence"]} == {
        f"{method}.{name}" for name in ("sun" if method == "western" else "moon", "venus", "mercury")}


@pytest.mark.parametrize("bad", [None, {}, {**PROFILE, "birth_date": "2026-02-30"},
    {**PROFILE, "birth_date": "1996-4-18"}, {**PROFILE, "birth_time": "24:00"},
    {**PROFILE, "birth_time": "9:30"}, {**PROFILE, "birth_time": None},
    {**PROFILE, "timezone": "Invalid/Zone"}, {**PROFILE, "timezone": ""},
    {**PROFILE, "gender": []}, {**PROFILE, "latitude": 37.0},
    {**PROFILE, "latitude": float("nan"), "longitude": 127.0},
    {**PROFILE, "latitude": True, "longitude": 127.0},
    {**PROFILE, "latitude": 90.000000001, "longitude": 127.0},
    {**PROFILE, "birth_date": "2024-11-03", "birth_time": "01:30", "timezone": "America/New_York"},
    {**PROFILE, "birth_date": "2024-03-10", "birth_time": "02:30", "timezone": "America/New_York"},
])
def test_invalid_or_ambiguous_input_never_reaches_an_engine(monkeypatch, bad):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: pytest.fail("Invalid input must stop before engine calls"))
    result = report.build_integrated_report(bad)
    assert not result["computed"] and not result["ok"]
    assert len(result["methods"]) == 5 and not result["evidence"]
    assert all(not t["claims"] and not t["reflection"] for t in result["themes"])
    assert "score" not in result


@pytest.mark.parametrize("coords", [(90.0, 180.0), (-90.0, -180.0), (0.0, 0.0)])
def test_inclusive_coordinate_boundaries_pass_without_guessing(monkeypatch, coords):
    seen = []
    monkeypatch.setattr(report, "adapt_all", lambda inp, **_kw: seen.append((inp.latitude, inp.longitude)) or [])
    report.build_integrated_report({**PROFILE, "latitude": coords[0], "longitude": coords[1]})
    assert seen == [coords]


def test_real_unknown_time_ziwei_regression_never_calls_bridge(monkeypatch):
    from hermes_ext.harujido import ziwei_bridge
    monkeypatch.setattr(ziwei_bridge, "calculate_ziwei_chart", lambda **_kw: pytest.fail("Must not calculate unknown hour as midnight"))
    inp = from_profile({**PROFILE, "birth_time": ""})
    assert not inp.sufficient_for_ziwei
    result = adapt_ziwei(inp)
    assert result.status == "blocked" and not result.facts


def test_explicit_midnight_is_valid_and_missing_location_is_not_seoul(monkeypatch):
    from hermes_ext.harujido import ziwei_bridge
    seen = []
    def calculate(**kwargs):
        seen.append(kwargs)
        return {"ok": True, "stars": {"0": ["天機"]}, "ming_gong": {"index": 0, "branch": "子"}, "sihua": {}}
    monkeypatch.setattr(ziwei_bridge, "calculate_ziwei_chart", calculate)
    monkeypatch.setattr(ziwei_bridge, "calculate_ziwei_daxian", lambda **_kw: {"ok": False})
    inp = from_profile({**PROFILE, "birth_time": "00:00"})
    assert inp.sufficient_for_ziwei
    result = adapt_ziwei(inp)
    assert seen[0]["birth_time"] == "00:00" and seen[0]["longitude"] is None
    assert result.status == "partial"
    assert result.facts["time_basis"]["true_solar_time"] is False


def test_unknown_gender_is_not_assigned_by_ziwei(monkeypatch):
    from hermes_ext.harujido import ziwei_bridge
    monkeypatch.setattr(ziwei_bridge, "calculate_ziwei_chart", lambda **_kw: pytest.fail("No guessed gender"))
    assert adapt_ziwei(from_profile({**PROFILE, "gender": "unknown"})).status == "blocked"


def test_real_iztro_minor_star_mutagen_survives_bridge():
    from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
    result = calculate_ziwei_chart("1990-01-01", "12:00", gender="male", longitude=None)
    assert result["ok"]
    assert set(result["sihua"]) == {"lu", "quan", "ke", "ji"}
    assert result["sihua"]["ji"]["star"] == "文曲"
    assert result["sihua"]["ji"]["palace_index"] == 10


@pytest.mark.parametrize("ming_stars, opposite_stars, borrowed", [
    ([], ["太陽", "巨門"], [("太陽", "connection"), ("巨門", "reflection")]),
    ([], ["紫微"], [("紫微", "initiative")]),
    (["火星"], ["紫微", "鈴星"], [("紫微", "initiative")]),
])
def test_empty_ming_claims_link_to_opposite_palace_evidence(monkeypatch, ming_stars, opposite_stars, borrowed):
    facts = {"ming_gong": {"index": 0, "borrowed_stars": [{"star": "天機"}]},
             "stars": {"0": ming_stars, "6": opposite_stars}}
    ziwei = card("ziwei", facts)
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei])
    result = report.build_integrated_report(PROFILE)

    assert result["used_count"] == 1
    assert result["evidence"] == [
        {"id": f"ziwei.borrowed_ming_{star}", "method": "ziwei", "label": "명궁 공궁 · 천이궁 차성",
         "value": f"{star} (대궁 차성)"}
        for star, _ in borrowed
    ]
    for theme in result["themes"]:
        if theme["id"] not in {"temperament", "relationships"}:
            assert not theme["claims"]
            continue
        assert [(claim["id"], claim["pole"], claim["evidence_ids"]) for claim in theme["claims"]] == [
            (f"ziwei.borrowed_ming_{star}.{theme['id']}", pole, [f"ziwei.borrowed_ming_{star}"])
            for star, pole in borrowed
        ]


@pytest.mark.parametrize("opposite_present", [False, True])
def test_ming_borrowed_star_fallback_requires_absent_opposite_key(monkeypatch, opposite_present):
    stars = {"0": [], "1": ["天機"]}
    if opposite_present:
        stars["6"] = []
    ming = {"index": 0, "borrowed_stars": [None, "天機", {}, {"star": 1}, {"star": "火星"}, {"star": "紫微"}]}
    ziwei = card("ziwei", {"ming_gong": ming, "stars": stars})
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei])
    result = report.build_integrated_report(PROFILE)

    assert [evidence["id"] for evidence in result["evidence"]] == ([] if opposite_present else ["ziwei.borrowed_ming_紫微"])
    assert any("대궁 차성" in line for line in result["limitations"]) == (not opposite_present)


def test_populated_ming_keeps_its_own_evidence(monkeypatch):
    ming = {"index": 0, "borrowed_stars": [{"star": "紫微"}]}
    ziwei = card("ziwei", {"ming_gong": ming, "stars": {"0": ["天機"], "6": ["太陽", "巨門"]}})
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei])
    result = report.build_integrated_report(PROFILE)

    assert result["evidence"] == [
        {"id": "ziwei.ming_天機", "method": "ziwei", "label": "명궁에 배치된 별", "value": "天機"}
    ]
    assert [claim["id"] for theme in result["themes"] for claim in theme["claims"]] == [
        "ziwei.ming_天機.temperament", "ziwei.ming_天機.relationships"
    ]
    assert all("대궁 차성" not in line for line in result["limitations"])


@pytest.mark.parametrize("index", [-1, 12, True, 0.0, "0", None])
def test_invalid_ming_index_cannot_borrow_from_the_opposite_palace(monkeypatch, index):
    facts = {"ming_gong": {"index": index, "borrowed_stars": [{"star": "紫微"}]},
             "stars": {"5": ["太陽"], "6": ["巨門"], "7": ["天機"]}}
    ziwei = card("ziwei", facts)
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei])
    result = report.build_integrated_report(PROFILE)

    assert not result["evidence"]
    assert all("대궁 차성" not in line for line in result["limitations"])


def test_roundtrip_evidence_contract_and_no_private_input(monkeypatch):
    seen = []
    def engine(inp, profile, *, include_qimen_natal):
        assert include_qimen_natal
        seen.append(profile)
        cards = [*four_cards(), natal_qimen()]
        # A crowded life palace can put the fifth system after the eighth evidence row.
        cards[1].facts["stars"]["0"] = ["紫微", "破軍", "左輔", "右弼", "文昌"]
        return cards
    monkeypatch.setattr(report, "adapt_all", engine)
    private = {**PROFILE, "display_name": "SYNTHETIC_PRIVATE_NAME", "birth_place": "SYNTHETIC_PRIVATE_PLACE",
               "latitude": 37.5665, "longitude": 126.978}
    before = deepcopy(private)
    result = report.build_integrated_report(private)
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert json.loads(encoded) == result
    assert private == before
    assert "display_name" not in seen[0] and "birth_place" not in seen[0]
    for raw in (private["birth_place"], private["birth_date"], private["birth_time"], "37.5665", "126.978"):
        assert raw not in encoded
    name = private["display_name"]
    intro = result["chapters"][0]
    named = [result["lead"]["kicker"], result["lead"]["analogy"], intro["paragraphs"][0],
             intro["paragraph_blocks"][0]["text"], result["chapters"][-1]["closing"]]
    assert all(f"{name}님" in text for text in named)
    assert encoded.count(name) == len(named)
    assert "님" not in result["text"] and all("님" not in line for line in result["summary"])
    assert result["computed"] and result["scope"] == "natal" and result["schema_version"] == 1
    assert [m["method"] for m in result["methods"]] == list(report.METHODS)
    assert all(m["used_in_reading"] for m in result["methods"])
    evidence = {e["id"]: e for e in result["evidence"]}
    chapters = {c["id"]: c for c in result["chapters"]}
    for theme in result["themes"]:
        ids = {c["id"] for c in theme["claims"]}
        why = chapters[theme["id"]]["why"]
        for claim in theme["claims"]:
            assert claim["text"] in result["text"]
            assert claim["time_scope"] == "natal"
            assert claim["rule_id"].startswith(report.RULE_VERSION)
            assert claim["rule_id"] in why["rules"]
            assert claim["evidence_ids"] and all(evidence[i]["method"] == claim["method"] for i in claim["evidence_ids"])
            for evidence_id in claim["evidence_ids"]:
                assert any(evidence[evidence_id]["value"] in line for line in why["positions"])
        for comparison in theme["agreements"] + theme["differences"]:
            assert set(comparison["claim_ids"]) <= ids
            assert len(set(comparison["methods"])) >= 2
    assert all(e["value"] in result["text"] for e in evidence.values())
    assert "예측 정확도가 높아진 건 아니에요" in result["text"]


def test_qimen_mappings_cover_the_rotating_board():
    for mapping, names in ((report.QIMEN_DOOR_POLES, qimen_chaibu._HOME_DOORS),
                           (report.QIMEN_DEITY_POLES, qimen_chaibu._DEITIES),
                           (report.QIMEN_STAR_POLES, qimen_chaibu._HOME_STARS)):
        assert set(mapping) == set(names) - {None}
        assert set(mapping.values()) <= set(report.POLES)
        assert all(report.QIMEN_READINGS[symbol] for symbol in mapping)


def test_qimen_anchors_keep_both_the_reading_and_its_palace(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [natal_qimen()])
    result = report.build_integrated_report(PROFILE)
    evidence = {e["id"]: e for e in result["evidence"]}
    expected = {
        "temperament": ("출생국 일간 낙궁의 팔문", "生門(생문) · 艮 8궁", "structure"),
        "relationships": ("출생국 일간 낙궁의 팔신", "六合(육합) · 艮 8궁", "connection"),
        "work": ("출생국 직부성", "天輔(천보) · 巽 4궁", "connection"),
        "resources": ("출생국 직사문", "開門(개문) · 乾 6궁", "initiative"),
    }
    for theme in result["themes"]:
        claim, = theme["claims"]
        fact = evidence[claim["evidence_ids"][0]]
        assert (fact["label"], fact["value"], claim["pole"]) == expected[theme["id"]]
        assert fact["method"] == claim["method"] == "qimen" and claim["time_scope"] == "natal"
        assert claim["text"].startswith("기문둔갑은") and claim["text"].endswith("요.")
    assert result["title"] == "기문둔갑으로 읽는 나의 성향" and result["used_count"] == 1
    assert result["cross_summary_block"]["systems"] == []
    assert result["supporting_summary_block"]["systems"] == ["qimen"]
    assert result["methods"][-1]["backend"] == "qimen-chaibu-v1"
    assert any(line.startswith("기문둔갑은") for line in result["limitations"])
    assert {"기문국", "직부·직사"} <= {entry["term"] for entry in result["glossary"]}


@pytest.mark.astronomy
def test_real_de440s_five_perspectives():
    result = report.build_integrated_report({**PROFILE, "latitude": 37.5665, "longitude": 126.978})
    assert result["used_count"] == 5
    assert [(m["method"], m["status"]) for m in result["methods"]] == [
        ("bazi", "ready"), ("ziwei", "ready"), ("western", "ready"), ("vedic", "ready"), ("qimen", "ready")]
    assert result["cross_summary_block"]["systems"] == ["saju", "ziwei", "western"]
    assert result["supporting_summary_block"]["systems"] == ["vedic", "qimen"]
    for theme in result["themes"]:
        assert sum(claim["method"] == "qimen" for claim in theme["claims"]) == 1
    # The lead, cross summary and theme readings all stay distinct when 1 vs 5 systems run.
    unknown_time = report.build_integrated_report({**PROFILE, "birth_date": "1995-10-11", "birth_time": "", "birth_time_precision": "exact"})
    busan_tst = report.build_integrated_report({
        **PROFILE, "birth_date": "1995-10-11", "birth_time": "14:30",
        "latitude": 35.1796, "longitude": 129.0756, "use_true_solar_time": True,
    })
    assert unknown_time["used_count"] == 1 and unknown_time["title"] == "사주로 읽는 나의 성향"
    assert busan_tst["used_count"] == 5 and busan_tst["title"] == "다섯 관점으로 읽는 나의 성향"
    assert unknown_time["lead"]["conclusion"] != busan_tst["lead"]["conclusion"]
    assert unknown_time["lead"]["conclusion"].startswith("사주로만 읽으면 ")
    assert busan_tst["lead"]["conclusion"] != "장면마다 꺼내는 방식이 달라지는 사람."
    # and no two systems share a body sentence.
    for chapter in result["chapters"]:
        singles = [block for block in chapter["paragraph_blocks"] if block["system"] != "cross"]
        systems = [block["system"] for block in singles]
        assert len(systems) == len(set(systems)), (chapter["id"], chapter["paragraphs"])
        if chapter["group"] == "themes":
            bodies = [sentence for block in singles
                      for sentence in re.split(r"(?<=[.?!])\s+", re.sub(r"^\S.*?봐요\. ", "", block["text"], count=1))]
            assert len(bodies) == len(set(bodies)), chapter["id"]


@pytest.mark.astronomy
def test_real_iztro_empty_ming_keeps_five_perspectives_in_both_chapters():
    # A synthetic birth date with empty Ming at index 6 and Tianyi at index 0.
    profile = {**PROFILE, "birth_date": "1991-11-01", "birth_time": "08:30", "gender": "male",
               "latitude": 37.5665, "longitude": 126.978}
    ziwei = adapt_ziwei(from_profile(profile))
    assert ziwei.backend == "ziwei-iztro-adapter"
    ming = ziwei.facts["ming_gong"]
    assert ming["is_empty"] and ming["index"] == 6 and ming["main_stars"] == []
    assert ziwei.facts["stars_full"]["0"] == ["天同", "太陰"]

    result = report.build_integrated_report(profile)
    assert result["used_count"] == 5
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    for number, theme in [(2, "temperament"), (3, "relationships")]:
        chapter = chapters[theme]
        assert chapter["number"] == number
        assert {system for block in chapter["paragraph_blocks"] for system in block["systems"]} == {
            "saju", "ziwei", "western", "vedic", "qimen"
        }
        ziwei_block, = [block for block in chapter["paragraph_blocks"] if block["system"] == "ziwei"]
        assert "천이궁" in ziwei_block["text"]
        assert {claim_id for claim_id in chapter["claim_ids"] if claim_id.startswith("ziwei.")} == {
            f"ziwei.borrowed_ming_{star}.{theme}" for star in ("天同", "太陰")
        }
    assert any("대궁 차성" in line for line in result["limitations"])


def test_mixed_version_approximate_and_missing_provenance_are_excluded(monkeypatch):
    cards = four_cards()
    cards[2].backend = ""  # old card without computation provenance
    cards[3].calculation_mode = "approximate"
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    result = report.build_integrated_report(PROFILE)
    assert [m["method"] for m in result["methods"] if m["used_in_reading"]] == ["bazi", "ziwei"]
    assert all(e["method"] not in {"western", "vedic"} for e in result["evidence"])
    assert "근사 계산이라" in result["methods"][3]["reason"]
    assert all(len(c["methods"]) <= 2 for t in result["themes"] for c in t["agreements"])


@pytest.mark.parametrize("backend", ["builtin-vedic", "skyfield-jpl-de440s", "unrecognized-engine", [], None])
def test_stale_or_mismatched_vedic_backend_cannot_claim_verified_computation(monkeypatch, backend):
    cards = four_cards()
    cards[3].backend = backend
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    result = report.build_integrated_report(PROFILE)
    vedic = result["methods"][3]
    assert not vedic["used_in_reading"] and vedic["backend"] == "unavailable"
    assert "Lahiri" not in vedic["calculation_basis"]
    assert not any(e["method"] == "vedic" for e in result["evidence"])


@pytest.mark.parametrize("attribute", ["method", "status", "calculation_mode"])
def test_malformed_metadata_isolated_from_other_methods(monkeypatch, attribute):
    cards = four_cards()
    setattr(cards[3], attribute, [])
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    result = report.build_integrated_report(PROFILE)
    assert result["ok"]
    assert not result["methods"][3]["used_in_reading"]
    json.dumps(result, allow_nan=False)


def test_same_method_multiple_claims_are_not_multiple_supporting_systems(monkeypatch):
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [four_cards()[1]])
    result = report.build_integrated_report(PROFILE)
    assert result["computed"]
    assert all(not t["agreements"] and not t["differences"] for t in result["themes"])


def test_different_perspectives_are_retained_without_forced_consensus(monkeypatch):
    cards = four_cards()
    for row in cards[2].facts["planet_positions"]:
        row["longitude"] = 35.0  # stability, other supplied cards emphasize adaptation
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    result = report.build_integrated_report(PROFILE)
    theme = result["themes"][0]
    assert theme["agreements"] and theme["differences"]
    assert "western" not in theme["agreements"][0]["methods"]
    assert "western" in theme["differences"][0]["methods"]


def test_identical_multiple_perspectives_are_agreements_not_differences():
    claims = [{"id": f"{method}.{index}", "method": method, "pole": pole}
              for method in ("bazi", "ziwei")
              for index, pole in enumerate(("structure", "adaptation"))]
    # Repeated evidence in one method does not change its set of perspectives.
    claims.append({"id": "ziwei.extra", "method": "ziwei", "pole": "structure"})
    agreements, differences = report._compare(claims)
    assert len(agreements) == 2
    assert not differences
    claims[-1]["pole"] = "connection"
    agreements, differences = report._compare(claims)
    assert len(agreements) == 2 and len(differences) == 1


def test_method_takeaway_is_scoped_to_available_claims_and_keeps_multiple_poles(monkeypatch):
    cards = [card("ziwei", {"ming_gong": {"index": 0},
                            "stars": {"0": ["天機", "破軍", "太陽"]}}),
             card("western", {"planet_positions": [{"name": "Mercury", "longitude": 65.0}]})]
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    methods = {m["method"]: m for m in report.build_integrated_report(PROFILE)["methods"]}
    assert methods["bazi"]["takeaway"] == methods["vedic"]["takeaway"] == ""
    ziwei = methods["ziwei"]["takeaway"]
    assert ziwei.startswith("기질에서는 ") and "유연함" in ziwei and "소통" in ziwei
    assert "한 가지 성향으로 좁히지 않아요" in ziwei
    western = methods["western"]["takeaway"]
    assert western.startswith("일과 공부에서는 ") and "기질" not in western
    # The folded method card speaks in that system's own voice, not the shared sentence.
    assert western == "일과 공부에서는 " + story.METHOD_POLE_READING["western"]["work"]["adaptation"]
    assert story.POLE_READING["work"]["adaptation"] not in western


def test_unavailable_method_has_no_takeaway_even_with_stale_facts(monkeypatch):
    cards = four_cards()
    cards[2].calculation_mode = "approximate"
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    methods = report.build_integrated_report(PROFILE)["methods"]
    assert not methods[2]["used_in_reading"] and methods[2]["takeaway"] == ""
    assert methods[0]["takeaway"].startswith("기질에서는 ")


@pytest.mark.parametrize("malformed", [None, [], {"stars": {"0": ["天機", []]}, "ming_gong": {"index": 0}},
    {"planet_positions": [{"name": "Sun", "longitude": math.nan}]}, {"eight_char": {"day": 4}}])
def test_malformed_method_facts_do_not_break_or_partially_pollute_report(monkeypatch, malformed):
    bad = card("ziwei", malformed)
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [four_cards()[0], bad])
    result = report.build_integrated_report(PROFILE)
    assert result["ok"]
    assert not next(m for m in result["methods"] if m["method"] == "ziwei")["used_in_reading"]
    assert all(e["method"] == "bazi" for e in result["evidence"])


def test_engine_exception_cannot_leak_inputs_or_create_a_score(monkeypatch):
    def fail(*_a, **_kw):
        raise RuntimeError("SYNTHETIC_PRIVATE_NAME 1996-04-18 secret payload")
    monkeypatch.setattr(report, "adapt_all", fail)
    result = report.build_integrated_report(PROFILE)
    assert not result["ok"] and not result["evidence"]
    assert "PRIVATE" not in result["text"] and "secret payload" not in result["text"]


def test_natal_report_is_independent_of_current_dasha_and_arbitrary_confidence(monkeypatch):
    cards = four_cards()
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    before = report.build_integrated_report(PROFILE)
    cards[1].facts["current_daxian"] = {"year": 3000, "label": "PRIVATE_PERIOD"}
    cards[3].facts["dasha"] = "PRIVATE_PERIOD"
    for c in cards:
        c.confidence = 0.9999
    assert report.build_integrated_report(PROFILE) == before


def test_bazi_unknown_time_keeps_only_calculated_natal_parts():
    result = report.build_integrated_report({**PROFILE, "birth_time": ""})
    assert result["ok"]
    used = [m for m in result["methods"] if m["used_in_reading"]]
    assert [m["method"] for m in used] == ["bazi"]
    assert used[0]["status"] == "partial"
    assert all(not t["agreements"] for t in result["themes"])


@pytest.mark.parametrize("day,element,pole,opening", [
    ("丁卯", "목", "adaptation", "의견이 다르다면,"),
    ("甲午", "화", "initiative", "먼저 연락할 때는"),
    ("甲辰", "토", "structure", "함께 약속을 정한다면,"),
    ("甲申", "금", "structure", "서로 원하는 것이 다르다면,"),
    ("甲子", "수", "reflection", "바로 답하기 어렵다면,"),
])
def test_relationship_practice_uses_the_calculated_day_branch_without_a_trait_claim(monkeypatch, day, element, pole, opening):
    bazi = four_cards()[0]
    bazi.facts["eight_char"]["day"] = day
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [bazi])
    result = report.build_integrated_report(PROFILE)
    theme = next(item for item in result["themes"] if item["id"] == "relationships")
    assert len(theme["claims"]) == 1
    claim = theme["claims"][0]
    assert claim["text"].startswith(opening)
    assert f"계산된 일지 {day[1]}({element})" in claim["text"]
    assert "실제 관계나 성격을 확인한 결과는 아니에요" in claim["text"]
    assert claim["pole"] == pole
    assert claim["rule_id"] == f"natal-reflection-2/bazi/day_1/{pole}/relationships"
    assert claim["evidence_ids"] == ["bazi.day_1"]
    evidence = next(item for item in result["evidence"] if item["id"] == "bazi.day_1")
    assert evidence["value"] == f"{day[1]} · {element}"
    if element == "목":
        assert "상대가 중요하게 보는 점을 하나 물어보세요" in claim["text"]
    assert result["text"].count(claim["text"]) == 1
    assert not theme["agreements"] and not theme["differences"]


@pytest.mark.parametrize("day", [None, "", "甲", "甲?", []])
def test_missing_day_branch_does_not_receive_a_relationship_practice(monkeypatch, day):
    bazi = four_cards()[0]
    bazi.facts["eight_char"]["day"] = day
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [bazi])
    result = report.build_integrated_report(PROFILE)
    theme = next(item for item in result["themes"] if item["id"] == "relationships")
    assert not theme["claims"] and not theme["reflection"]
    assert not any(item["id"] == "bazi.day_1" for item in result["evidence"])
    assert all(text not in result["text"] for text in report.BAZI_RELATIONSHIP_PRACTICE.values())


@pytest.mark.parametrize("day,clock,longitude,dst", [
    ("2020-07-01", "23:15", 128.5, False), ("1988-07-01", "00:05", 127, True),
])
def test_ziwei_true_solar_time_matches_web_chart_and_is_disclosed(monkeypatch, day, clock, longitude, dst):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "web"))
    from harujido_web import service

    profile = {**PROFILE, "birth_date": day, "birth_time": clock,
               "use_true_solar_time": True, "solar_longitude": longitude}
    ziwei = adapt_ziwei(from_profile(profile))
    civil = adapt_ziwei(from_profile({**PROFILE, "birth_date": day, "birth_time": clock}))
    web = service.chart({**profile, "display_name": "합성"})["ziwei"]
    assert ziwei.facts["ming_gong"]["branch"] == web["ming_branch"] != civil.facts["ming_gong"]["branch"]
    assert ziwei.facts["time_basis"] == {
        "day_hour": "true_solar_time", "true_solar_time": True, "calendar": "solar_to_lunar_iztro",
        "timezone_conversion": False, "historical_dst": dst}
    assert str(longitude) not in json.dumps(ziwei.facts, ensure_ascii=False)

    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei, natal_qimen()])
    result = report.build_integrated_report(profile)
    basis = next(m["calculation_basis"] for m in result["methods"] if m["method"] == "ziwei")
    assert "진태양시 기준" in basis and ("서머타임" in basis) is dst
    note = next(line for line in result["limitations"] if line.startswith("자미두수는"))
    assert "보정한 진태양시" in note and "익일 자시" in note and ("서머타임" in note) is dst
    qimen = next(line for line in result["limitations"] if line.startswith("기문둔갑은"))
    assert "현지 민간시" in qimen and "진태양시 보정은 적용하지 않았어요." in qimen


def test_ziwei_civil_time_disclosure_is_unchanged_without_opt_in(monkeypatch):
    ziwei = adapt_ziwei(from_profile(PROFILE))
    assert ziwei.facts["time_basis"] == {
        "day_hour": "local_civil_time", "true_solar_time": False,
        "calendar": "solar_to_lunar_iztro", "timezone_conversion": False}
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: [ziwei])
    result = report.build_integrated_report(PROFILE)
    note = next(line for line in result["limitations"] if line.startswith("자미두수는"))
    assert "현지 민간 날짜·시각" in note and "진태양시 보정은 하지 않았어요." in note


@pytest.mark.parametrize("longitude", [True, 999])
def test_ziwei_adapter_blocks_invalid_solar_longitude(monkeypatch, longitude):
    from hermes_ext.harujido import ziwei_bridge

    monkeypatch.setattr(ziwei_bridge, "calculate_ziwei_chart", lambda **_kw: pytest.fail("Invalid longitude"))
    result = adapt_ziwei(from_profile({**PROFILE, "use_true_solar_time": True, "solar_longitude": longitude}))
    assert result.status == "blocked"
