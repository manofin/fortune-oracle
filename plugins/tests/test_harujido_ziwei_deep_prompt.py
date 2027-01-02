"""Regression tests for ziwei_deep_prompt dictionary, sambang 4-palace, and prompt hygiene."""

from __future__ import annotations

import pytest

from hermes_ext.harujido import ziwei_deep_prompt as zp
from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart

ALL_MAIN_CN = (
    "紫微", "天機", "太陽", "武曲", "天同", "廉貞", "天府",
    "太陰", "貪狼", "巨門", "天相", "天梁", "七殺", "破軍",
)
ALL_AUX_KR = (
    "좌보", "우필", "문창", "문곡", "천괴", "천월", "녹존",
    "천마", "경양", "타라", "화성", "영성", "지공", "지겁",
)


def _make_chart_facts(ming_idx: int, *, empty_ming: bool = False, empty_other: bool = False) -> dict:
    wealth_idx = (ming_idx + 8) % 12
    career_idx = (ming_idx + 4) % 12
    travel_idx = (ming_idx + 6) % 12
    other_idx = (ming_idx + 1) % 12

    m_star = ALL_MAIN_CN[ming_idx % len(ALL_MAIN_CN)]
    w_star = ALL_MAIN_CN[(ming_idx + 1) % len(ALL_MAIN_CN)]
    c_star = ALL_MAIN_CN[(ming_idx + 2) % len(ALL_MAIN_CN)]
    t_star = ALL_MAIN_CN[(ming_idx + 3) % len(ALL_MAIN_CN)]
    s_star = ALL_MAIN_CN[(ming_idx + 5) % len(ALL_MAIN_CN)]

    stars = {
        str(ming_idx): [] if empty_ming else [m_star],
        str(wealth_idx): [] if empty_other else [w_star],
        str(career_idx): [] if empty_other else [c_star],
        str(travel_idx): [t_star],
        str(other_idx): [s_star],
    }
    aux_branch = zp.EARTHLY_BRANCHES[career_idx]
    aux_out_branch = zp.EARTHLY_BRANCHES[(ming_idx + 2) % 12]
    aux_stars = {
        "천마": aux_branch,
        "녹존": zp.EARTHLY_BRANCHES[wealth_idx],
        "지공": aux_out_branch,
    }
    ming_gong = {
        "index": ming_idx,
        "branch": zp.EARTHLY_BRANCHES[ming_idx],
        "is_empty": empty_ming,
        "main_stars": [] if empty_ming else [{"star": m_star, "branch": zp.EARTHLY_BRANCHES[ming_idx]}],
        "borrowed_stars": [{"star": t_star, "branch": zp.EARTHLY_BRANCHES[travel_idx]}] if empty_ming else [],
    }
    return {
        "ming_gong": ming_gong,
        "stars": stars,
        "brightness": {
            f"{ming_idx}_{m_star}": "廟",
            f"{travel_idx}_{t_star}": "旺",
            f"{wealth_idx}_{w_star}": "得",
        },
        "aux_stars": aux_stars,
        "sihua": {
            "lu": {"star": s_star, "palace_index": other_idx},
            "quan": {"star": t_star, "palace_index": travel_idx},
            "ke": {"star": "左輔", "palace_index": (ming_idx + 3) % 12},
            "ji": {"star": w_star, "palace_index": wealth_idx},
        },
        "daxian_sihua": {
            "lu": {"star": zp.to_kr_star(c_star)},
            "quan": {"star": "천마"},
            "ke": {"star": "문곡"},
            "ji": {"star": zp.to_kr_star(s_star)},
        },
        "current_daxian": {"ages": "34-43", "ganzhi": "丁未", "range": "34-43", "stem_branch": "丁未"},
    }


def test_star_dict_and_sambang_present_for_48_charts():
    cases = [
        _make_chart_facts(idx, empty_ming=em, empty_other=eo)
        for idx in range(12)
        for em in (False, True)
        for eo in (False, True)
    ]
    assert len(cases) == 48
    unique_sigs = {
        (
            c["ming_gong"]["index"],
            c["ming_gong"]["is_empty"],
            tuple(c["stars"][str((c["ming_gong"]["index"] + 8) % 12)]),
        )
        for c in cases
    }
    assert len(unique_sigs) == 48
    for facts in cases:
        _, user_prompt = zp.build_ziwei_deep_prompt(facts)
        assert "[A] 14정성 사전 (등장 별만 발췌):" in user_prompt
        assert "삼방사정 (4궁" in user_prompt
        assert "[B] 보조성 키워드" in user_prompt
        assert "천마 [삼방 보조]" in user_prompt
        assert "녹존 [삼방 보조]" in user_prompt
        assert "좌보 [사화 언급용]" in user_prompt
        assert "문곡 [사화 언급용]" in user_prompt
        # 4궁 밖의 보조성(지공)은 발췌되지 않아야 함
        assert "지공 [" not in user_prompt


def test_empty_non_ming_palaces_say_no_main_star_without_borrowing():
    facts = _make_chart_facts(3, empty_ming=False, empty_other=True)
    _, user_prompt = zp.build_ziwei_deep_prompt(facts)
    assert "재백궁(해): 주성 없음 · 보조성: 녹존" in user_prompt
    assert "관록궁(미): 주성 없음 · 보조성: 천마" in user_prompt
    assert "대조궁 차용:" not in user_prompt


def test_empty_ming_keeps_borrowed_stars_and_role_labels():
    facts = _make_chart_facts(8, empty_ming=True, empty_other=False)
    _, user_prompt = zp.build_ziwei_deep_prompt(facts)
    assert "명궁(신): 주성 없음 (대조궁 차용:" in user_prompt
    sihua_only_star = zp.to_kr_star(facts["sihua"]["lu"]["star"])
    assert f"  {sihua_only_star} [사화 언급용]:" in user_prompt
    borrowed_kr = zp.to_kr_star(facts["ming_gong"]["borrowed_stars"][0]["star"])
    assert f"  {borrowed_kr} [성격 뼈대]:" in user_prompt


def test_aux_keyword_dictionary_covers_all_14_and_has_no_sentences():
    assert set(zp.AUX_STAR_KEYWORDS_KR) == set(ALL_AUX_KR)
    assert "天馬" in zp.STAR_CN_TO_KR and zp.STAR_CN_TO_KR["天馬"] == "천마"
    assert "天馬" in zp.AUX_CN_TO_KR and zp.AUX_CN_TO_KR["天馬"] == "천마"
    for star, kw in zp.AUX_STAR_KEYWORDS_KR.items():
        assert kw and "요." not in kw and "다." not in kw, f"{star}: {kw}"


def test_prompt_hygiene_removes_typos_dev_comments_contradictions_and_bad_examples():
    facts = _make_chart_facts(0)
    system_prompt, user_prompt = zp.build_ziwei_deep_prompt(facts)
    combined = system_prompt + "\n" + user_prompt
    for forbidden in (
        "Everyone",
        "放手",
        "# 유년 사화",
        "사실 토큰(별 이름, 밝기 값, 사화 배정, 새로운 헤더)을 절대 쓰지 마세요",
        "파군이 생년에는 화권",
        "현실 감각 위에 기획 감각",
        "천기가 화록이고 천량이 화권이고",
        "무곡의 냉철함 vs 탐랑의 욕망",
        "2계층→3계층 사이에 두 계층을 연결하는 문장",
        "33-42세 경진",
    ):
        assert forbidden not in combined, f"Forbidden text remained: {forbidden}"
    assert "모두를 위한 해법" in zp.STAR_DICTIONARY_KR["천동"]["캐릭터"]
    assert "내려놓는 지혜" in zp.STAR_DICTIONARY_KR["천부"]["약점_다루기"]


def test_reduced_facts_without_stars_or_aux_keeps_legacy_behavior():
    facts = {
        "ming_gong": {"branch": "寅", "main_stars": [{"star": "紫微"}], "borrowed_stars": []},
        "sihua": {"lu": {"star": "貪狼"}},
        "sam_bang_lucky": ["좌보"],
        "sam_bang_kill": ["타라"],
    }
    assert zp.extract_sambang_palaces(facts) is None
    _, user_prompt = zp.build_ziwei_deep_prompt(facts)
    assert "삼방: 길성:좌보 살성:타라" in user_prompt
    assert "자미 [성격 뼈대]:" in user_prompt
    assert "탐랑 [사화 언급용]:" in user_prompt
    assert "좌보 [삼방 보조]:" in user_prompt
    assert "타라 [삼방 보조]:" in user_prompt


def test_hanja_and_hangul_facts_produce_identical_prompt():
    facts = _make_chart_facts(10, empty_ming=False, empty_other=True)
    facts["brightness"]["10_天馬"] = "旺"
    facts["brightness"]["1_文曲"] = "廟"
    facts["daxian_sihua"]["ke"] = "文曲"
    facts["aux_stars"]["文曲"] = "丑"
    raw_prompt = zp.build_ziwei_deep_prompt(facts)
    kr_prompt = zp.build_ziwei_deep_prompt(zp.convert_facts_to_kr_prompt(facts))
    assert raw_prompt == kr_prompt
    assert "화과=문곡(묘)" in raw_prompt[1]


@pytest.mark.parametrize(
    "birth_date,birth_time,gender,expected_lines",
    [
        ("1995-07-09", "21:30", "male", ["화과=문곡(왕)", "화기=문창(리)"]),
        ("2001-03-17", "07:20", "female", ["화과=문곡(득)", "화기=문창(함)"]),
    ],
)
def test_daxian_aux_sihua_preserves_brightness(birth_date, birth_time, gender, expected_lines):
    facts = calculate_ziwei_chart(birth_date, birth_time, gender=gender, target_date="2027-01-02")
    assert facts.get("ok") is True
    raw_skel = zp.build_ziwei_skeleton(facts)
    kr_skel = zp.build_ziwei_skeleton(zp.convert_facts_to_kr_prompt(facts))
    for expected in expected_lines:
        assert expected in raw_skel
        assert expected in kr_skel


def test_type_hints_resolve_without_name_error():
    import typing

    assert typing.get_type_hints(zp._branch_to_index)
    assert typing.get_type_hints(zp._iter_star_entries)


def test_full_four_palace_facts_ignore_conflicting_legacy_sambang_keys():
    facts = _make_chart_facts(10, empty_ming=False, empty_other=False)
    facts["sam_bang_lucky"] = ["좌보", "紫微"]
    facts["sam_bang_kill"] = ["화성"]
    allowed_main, allowed_aux = zp.collect_sambang_allowed_stars(facts)
    assert "자미" not in allowed_main
    assert "좌보" not in allowed_aux
    assert "화성" not in allowed_aux
    assert zp._classify_star_role(facts, "천마") == "삼방 보조"
    assert zp._filter_aux_keywords(facts)["천마"]["role"] == "삼방 보조"
    assert zp._classify_star_role(facts, "좌보") == "사화 언급용"
    assert zp._filter_aux_keywords(facts)["좌보"]["role"] == "사화 언급용"
    _, user_prompt = zp.build_ziwei_deep_prompt(facts)
    assert "좌보 [사화 언급용]" in user_prompt
    assert "화성 [" not in user_prompt


def test_malformed_facts_do_not_raise_in_prompt_builder():
    facts = _make_chart_facts(3, empty_ming=True)
    facts["ming_gong"]["borrowed_stars"] = 1
    assert "삼방사정 (4궁" in zp.build_ziwei_deep_prompt(facts)[1]

    facts_dict_star = _make_chart_facts(3, empty_ming=False)
    facts_dict_star["stars"]["3"] = [{"star": "太陽"}]
    assert "태양" in zp.build_ziwei_deep_prompt(facts_dict_star)[1]

    facts_bool_idx = _make_chart_facts(8, empty_ming=True)
    facts_bool_idx["ming_gong"]["index"] = True
    facts_bool_idx["ming_gong"]["borrowed_stars"] = [{"star": "天同"}]
    facts_bool_idx["brightness"] = {"2_天同": "利"}
    skel_bool = zp.build_ziwei_skeleton(facts_bool_idx)
    assert "천동(리)" in skel_bool

    facts_oob_idx = _make_chart_facts(8, empty_ming=True)
    facts_oob_idx["ming_gong"]["index"] = 99
    facts_oob_idx["ming_gong"]["borrowed_stars"] = [{"star": "天同"}]
    facts_oob_idx["brightness"] = {"2_天同": "利"}
    skel_oob = zp.build_ziwei_skeleton(facts_oob_idx)
    assert "천동(리)" in skel_oob


@pytest.mark.parametrize(
    "birth_date,birth_time,gender,expected_lines",
    [
        ("1992-03-08", "09:15", "female", ["명궁(술): 칠살(묘) · 보조성: 타라", "관록궁(인): 파군(득) · 보조성: 천마", "재백궁(오): 탐랑(왕) · 보조성: 지공"]),
        ("1995-07-09", "21:30", "male", ["명궁(신): 주성 없음 (대조궁 차용: 천동(리) · 천량(묘))", "관록궁(자): 거문", "재백궁(진): 태양"]),
        ("1980-06-11", "04:50", "male", ["명궁(묘): 태양(묘) · 천량(묘)", "재백궁(해): 태음(묘)", "관록궁(미): 주성 없음 · 보조성: 좌보, 우필, 천월, 타라", "천이궁(유): 주성 없음 · 보조성: 지공, 경양"]),
    ],
)
def test_live_chart_integration_matches_expected_sambang(birth_date, birth_time, gender, expected_lines):
    facts = calculate_ziwei_chart(birth_date, birth_time, gender=gender)
    assert facts.get("ok") is True
    _, user_prompt = zp.build_ziwei_deep_prompt(facts)
    assert "[A] 14정성 사전 (등장 별만 발췌):" in user_prompt
    for snippet in expected_lines:
        assert snippet in user_prompt


def test_followup_style_disclaimer_and_borrowing_scope_instructions():
    facts = _make_chart_facts(8, empty_ming=True, empty_other=True)
    system_prompt, user_prompt = zp.build_ziwei_deep_prompt(facts)
    combined = system_prompt + "\n" + user_prompt

    for removed in (
        '"~합니다", "~해요" 혼용 금지',
        '"~와" 대신 "~과" 사용',
        "안전 고지는 산문 마지막에 1회만",
        "명반입니다.",
        "너는 계산하지 않습니다. 서술만 합니다.",
    ):
        assert removed not in combined, f"Contradictory/old prompt text remained: {removed}"

    for required in (
        "~이에요/해요",
        "~합니다/~입니다",
        "자동으로 붙이므로",
        "명궁에만 적용",
        "천이궁",
        "차용되어",
        "차용되었다",
    ):
        assert required in combined, f"Required followup prompt text missing: {required}"
