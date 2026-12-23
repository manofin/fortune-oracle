import json
from unittest.mock import patch

import pytest
from test_harujido_ziwei_report import FORBIDDEN_TERMS
from hermes_ext.harujido import ziwei_compatibility as zw

A = dict(birth_date="1990-01-01", birth_time="10:00", gender="male",
         birth_place="PRIVATE PLACE", name_hanja="PRIVATE NAME")
B = dict(birth_date="1988-03-02", birth_time="22:10", gender="female")
DAY = "2026-12-07"


def test_pairings_and_bidirectional_placements():
    r = zw.build_ziwei_compatibility(A, B, reference_date=DAY)
    swapped = zw.build_ziwei_compatibility(B, A, reference_date=DAY)
    assert r["ok"] and swapped["ok"]
    assert [(p["a"]["palace_id"], p["b"]["palace_id"]) for p in r["palace_pairings"]] == [
        ("spouse", "ming"), ("ming", "spouse"), ("ming", "ming"), ("fortune", "fortune")]
    for key, reverse in (("a_to_b", "b_to_a"), ("b_to_a", "a_to_b")):
        rows = r["cross_sihua"][key]
        assert rows == swapped["cross_sihua"][reverse]
        assert [row["sihua"] for row in rows] == ["화록", "화권", "화과", "화기"]
    assert r["cross_sihua"]["a_to_b"][3]["palace_id"] == "ming"  # 문곡, auxiliary
    assert r["daxian_alignment"]["a"]["ganzhi"] == "己巳"
    assert r["daxian_alignment"]["b"]["age_from"] == 32
    assert r["daxian_alignment"]["a"] == swapped["daxian_alignment"]["b"]
    output = json.dumps(r, ensure_ascii=False)
    for term in (*FORBIDDEN_TERMS, "이별", "확률", "점수", "PRIVATE", "birth_", "name_hanja",
                 A["birth_date"], B["birth_date"], A["birth_time"], B["birth_time"]):
        assert term not in output


def test_empty_palace_and_unknown_cycle():
    empty = dict(id="ming", name="명궁", main_stars=[], borrowed_stars=[{"korean": "천기"}])
    pair = zw._pair(empty, dict(empty, main_stars=empty["borrowed_stars"]))
    assert pair["a"]["borrowed"] and not pair["b"]["borrowed"]
    assert pair["common_stars"] == ["천기"]
    assert zw._cycle(None)["reason"]


@pytest.mark.parametrize("change", [dict(birth_date="2000-02-30"), dict(birth_time=None),
                                    dict(birth_time="24:00"), dict(gender=""), dict(gender=None)])
def test_invalid_never_calls_bridge(change):
    with patch.object(zw.ziwei_bridge, "calculate_ziwei_chart") as calc:
        for profiles in ((A, dict(B, **change)), (dict(A, **change), B), (A, {})):
            assert zw.build_ziwei_compatibility(*profiles)["status"] == "insufficient_input"
        calc.assert_not_called()


def test_opt_in_keeps_bazi_on_failure():
    from hermes_ext.harujido.compatibility import build_compatibility

    with patch.object(zw.ziwei_bridge, "calculate_ziwei_chart", side_effect=RuntimeError("PRIVATE")) as calc:
        base = build_compatibility(A, B, include_ziwei=False)
        assert base["ok"] and "ziwei" not in base
        missing = build_compatibility(A, dict(B, gender=None), include_ziwei=True)
        assert missing["ok"] and missing["ziwei"]["status"] == "insufficient_input"
        calc.assert_not_called()
        failed = build_compatibility(A, B, include_ziwei=True)
        assert failed.pop("ziwei")["status"] == "unavailable" and failed == base
    combined = build_compatibility(A, B, include_ziwei=True, reference_date=DAY)
    assert combined["ziwei"]["ok"]
    assert combined["text"].startswith(base["text"] + "\n\n자미두수 교차 참고")


@pytest.mark.parametrize("change", [dict(unknown_time=True), dict(timezone="invalid"), dict(timezone=None)])
def test_invalid_clock_blocks_both_entry_points(change):
    from hermes_ext.harujido.compatibility import build_compatibility

    with patch.object(zw.ziwei_bridge, "calculate_ziwei_chart") as calc:
        for pair in ((dict(A, **change), B), (B, dict(A, **change))):
            assert zw.build_ziwei_compatibility(*pair)["status"] == "insufficient_input"
            with patch.object(zw, "build_ziwei_compatibility") as extra:
                result = build_compatibility(*pair, include_ziwei=True)
                assert result["ok"] is False and "ziwei" not in result
                extra.assert_not_called()
        calc.assert_not_called()


def test_true_solar_time_moves_ming_without_exposing_longitude():
    civil = dict(B, birth_date="2020-07-01", birth_time="23:15")
    solar = dict(civil, use_true_solar_time=True, solar_longitude=128.5)
    assert zw._chart(civil, DAY)[1]["ming"]["branch"] != zw._chart(solar, DAY)[1]["ming"]["branch"]
    with patch.object(zw.ziwei_bridge, "calculate_ziwei_chart",
                      wraps=zw.ziwei_bridge.calculate_ziwei_chart) as calc:
        result = zw.build_ziwei_compatibility(solar, A, reference_date=DAY)
    assert result["ok"]
    assert calc.call_args_list[0].args[:2] == ("2020-07-01", "22:45")
    output = json.dumps(result, ensure_ascii=False)
    assert "128.5" not in output and "solar_longitude" not in output


@pytest.mark.parametrize("change", [
    dict(use_true_solar_time=True, solar_longitude=True),
    dict(use_true_solar_time=True, solar_longitude=999),
    dict(use_true_solar_time=True, solar_longitude=float("nan")),
    dict(use_true_solar_time="true"), dict(use_true_solar_time=1),
])
def test_invalid_solar_options_never_call_bridge(change):
    with patch.object(zw.ziwei_bridge, "calculate_ziwei_chart") as calc:
        for pair in ((A, dict(B, **change)), (dict(A, **change), B)):
            assert zw.build_ziwei_compatibility(*pair)["status"] == "insufficient_input"
        calc.assert_not_called()
