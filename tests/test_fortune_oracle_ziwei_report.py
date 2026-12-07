"""Tests — 자미두수 12궁 생활 영역 표시 payload (가상 프로필 전용).

``ziwei_report.build_ziwei_report``가 iztro 계산값만 화면용으로 옮기고,
출생시각·성별 누락 시 ``insufficient_input``을 반환하며, 공궁에는 대궁 차성
규칙을 명시하고, 외모·질병·공포형 단정 표현을 쓰지 않는지 확인한다.
실제 사용자 출생정보는 쓰지 않으며 합성 payload와 가상 성인 프로필만 사용한다.
"""
from _fo_paths import repo_path

import json
import sys

sys.path.insert(0, repo_path("plugins"))

import pytest

from hermes_ext.fortune_oracle.ziwei_bridge import BRIDGE_SCRIPT, calculate_ziwei_chart
from hermes_ext.fortune_oracle.ziwei_report import (
    LIMITS,
    PALACE_SPECS,
    RULE_VERSION,
    SCHEMA_VERSION,
    build_ziwei_report,
)


# 가상 성인 명반 (1990-05-17 09:30 male 구조 기반 합성 payload).
# 명궁=子(0), 공궁=未(7, 질액궁)·酉(9, 자녀궁).
_SYNTHETIC_CHART = {
    "ok": True,
    "engine": "ziwei-iztro-adapter",
    "ming_gong": {"branch": "子", "index": 0},
    "wuxing_ju": {"ju_number": 6, "wuxing": "火", "ju_name": "火六局"},
    "body_palace": "戌",
    "stars": {
        "0": ["武曲", "天府"],
        "1": ["太陽", "太陰"],
        "2": ["貪狼"],
        "3": ["天機", "巨門"],
        "4": ["紫微", "天相"],
        "5": ["天梁"],
        "6": ["七殺"],
        "8": ["廉貞"],
        "10": ["破軍"],
        "11": ["天同"],
    },
    "brightness": {
        "0_武曲": "旺", "0_天府": "庙",
        "1_太陽": "不", "1_太陰": "庙",
        "2_貪狼": "平",
        "3_天機": "旺", "3_巨門": "庙",
        "4_紫微": "得", "4_天相": "得",
        "5_天梁": "陷",
        "6_七殺": "旺",
        "8_廉貞": "庙",
        "10_破軍": "旺",
        "11_天同": "庙",
    },
    "sihua": {
        "lu": {"star": "太陽", "palace_index": 1},
        "quan": {"star": "武曲", "palace_index": 0},
        "ke": {"star": "太陰", "palace_index": 1},
        "ji": {"star": "天同", "palace_index": 11},
    },
    "palace_stems": {
        "0": "戊", "1": "己", "2": "戊", "3": "己", "4": "庚", "5": "辛",
        "6": "壬", "7": "癸", "8": "甲", "9": "乙", "10": "丙", "11": "丁",
    },
    "daxian": [
        {"index": 0, "branch": "子", "ganzhi": "戊子", "range": [6, 15], "palace_name": "命宫"},
        {"index": 1, "branch": "丑", "ganzhi": "己丑", "range": [16, 25], "palace_name": "父母"},
        {"index": 2, "branch": "寅", "ganzhi": "戊寅", "range": [26, 35], "palace_name": "福德"},
        {"index": 3, "branch": "卯", "ganzhi": "己卯", "range": [36, 45], "palace_name": "田宅"},
        {"index": 4, "branch": "辰", "ganzhi": "庚辰", "range": [46, 55], "palace_name": "官禄"},
        {"index": 5, "branch": "巳", "ganzhi": "辛巳", "range": [56, 65], "palace_name": "仆役"},
        {"index": 6, "branch": "午", "ganzhi": "壬午", "range": [66, 75], "palace_name": "迁移"},
        {"index": 7, "branch": "未", "ganzhi": "癸未", "range": [76, 85], "palace_name": "疾厄"},
        {"index": 8, "branch": "申", "ganzhi": "甲申", "range": [86, 95], "palace_name": "财帛"},
        {"index": 9, "branch": "酉", "ganzhi": "乙酉", "range": [96, 105], "palace_name": "子女"},
        {"index": 10, "branch": "戌", "ganzhi": "丙戌", "range": [106, 115], "palace_name": "夫妻"},
        {"index": 11, "branch": "亥", "ganzhi": "丁亥", "range": [116, 125], "palace_name": "兄弟"},
    ],
}

FORBIDDEN_TERMS = (
    "단수격", "변사", "횡액", "이별수", "파국", "송사", "집안 우환",
    "반드시", "무조건", "확정", "흉하다", "기도하시라",
    "질병", "병명", "처방", "한약", "약재", "외모", "체형",
)


def _chart(**changes):
    payload = json.loads(json.dumps(_SYNTHETIC_CHART))
    payload.update(changes)
    return payload


def _report(**changes):
    kwargs = {
        "ziwei_chart": _chart(),
        "birth_date": "1990-05-17",
        "birth_time": "09:30",
        "gender": "male",
        "current_year": 2026,
    }
    kwargs.update(changes)
    return build_ziwei_report(**kwargs)


def test_ready_payload_covers_twelve_palaces_and_current_daxian():
    report = _report()
    assert report["schema_version"] == SCHEMA_VERSION == 1
    assert report["rule_version"] == RULE_VERSION == "ziwei-display-v1"
    assert report["status"] == "ready" and report["reason"] == ""
    assert report["wuxing_ju"] == "火六局" and report["wuxing_ju_korean"] == "화육국"
    assert report["ming_branch"] == "子" and report["ming_branch_korean"] == "자"
    assert report["body_palace_id"] == "spouse" and report["body_palace_name"] == "부처궁"
    assert report["empty_palace_count"] == 2
    assert len(report["palaces"]) == 12
    assert [p["id"] for p in report["palaces"]] == [spec[0] for spec in PALACE_SPECS]

    ming = report["palaces"][0]
    assert ming["name"] == "명궁" and ming["ganzhi"] == "戊子" and ming["ganzhi_korean"] == "무자"
    assert ming["main_stars"] == [
        {"hanja": "武曲", "korean": "무곡", "brightness": "旺", "brightness_label": "왕", "sihua": "화권"},
        {"hanja": "天府", "korean": "천부", "brightness": "廟", "brightness_label": "묘", "sihua": ""},
    ]
    assert ming["is_empty"] is False and ming["borrowed_stars"] == [] and ming["borrowing_note"] == ""

    # 2026 - 1990 = 36세 → 전택궁(卯, 36~45세)
    current = report["current_daxian"]
    assert current is not None
    assert current["palace_id"] == "property" and current["palace_name"] == "전택궁"
    assert current["age_from"] == 36 and current["age_to"] == 45 and current["current_age"] == 36
    assert sum(p["is_current_daxian"] for p in report["palaces"]) == 1
    assert report["palaces"][9]["is_current_daxian"] is True
    assert report["limits"] == list(LIMITS)


def test_current_daxian_ganzhi_stays_separate_from_palace_ganzhi():
    # 합성 입력: 卯(3) 궁의 궁 천간은 己, 대한 간지는 辛卯로 서로 다르게 둔다.
    chart = _chart()
    chart["daxian"][3]["ganzhi"] = "辛卯"
    report = _report(ziwei_chart=chart)
    current = report["current_daxian"]
    palace = next(p for p in report["palaces"] if p["is_current_daxian"])
    assert palace["branch_index"] == 3 and current["palace_id"] == palace["id"]
    assert palace["ganzhi"] == "己卯" and palace["ganzhi_korean"] == "기묘"
    assert current["ganzhi"] == "辛卯" and current["ganzhi_korean"] == "신묘"
    assert palace["daxian_ganzhi"] == current["ganzhi"]
    assert palace["daxian_ganzhi_korean"] == current["ganzhi_korean"]
    daxian_line = next(line for line in report["summary"] if line.startswith("현재 대한은"))
    assert "辛卯(신묘)" in daxian_line and "己卯" not in daxian_line


def test_missing_palace_stem_is_not_filled_from_daxian_stem():
    # 합성 입력: 卯(3) 궁 천간을 빼고 대한 간지(己卯)만 남긴다. 대한 천간으로
    # 궁 간지를 채우지 않고 명반 전체를 계산 불가로 돌려야 한다.
    chart = _chart()
    del chart["palace_stems"]["3"]
    report = _report(ziwei_chart=chart)
    assert report["status"] == "unavailable"
    assert report["palaces"] == [] and report["current_daxian"] is None
    assert "己卯" not in json.dumps(report, ensure_ascii=False)

    no_stems = _chart()
    del no_stems["palace_stems"]
    assert _report(ziwei_chart=no_stems)["status"] == "unavailable"


def test_empty_palaces_explicitly_apply_opposite_palace_borrowing():
    report = _report()
    by_id = {p["id"]: p for p in report["palaces"]}

    # 질액궁(未=7)은 공궁 → 대궁 부모궁(丑=1)의 태양·태음을 차성
    health = by_id["health"]
    assert health["is_empty"] is True
    assert health["main_stars"] == []
    assert health["opposite_palace_id"] == "parents"
    assert health["opposite_palace_name"] == "부모궁"
    assert [s["korean"] for s in health["borrowed_stars"]] == ["태양", "태음"]
    assert "대궁 차성" in health["borrowing_note"] and "부모궁" in health["borrowing_note"]
    assert "대궁 차성" in health["reading"] and "부모궁" in health["reading"]

    # 자녀궁(酉=9)은 공궁 → 대궁 전택궁(卯=3)의 천기·거문을 차성
    children = by_id["children"]
    assert children["is_empty"] is True
    assert children["opposite_palace_id"] == "property"
    assert [s["korean"] for s in children["borrowed_stars"]] == ["천기", "거문"]
    assert "대궁 차성" in children["borrowing_note"]

    assert any("대궁 차성" in line for line in report["summary"])


def test_payload_is_json_safe_non_fatalistic_and_leaks_no_birth_input():
    report = _report()
    encoded = json.dumps(report, ensure_ascii=False)
    assert json.loads(encoded) == report
    for raw in ("1990-05-17", "09:30", "birth_date", "birth_time"):
        assert raw not in encoded
    body_without_limits = json.dumps({k: v for k, v in report.items() if k != "limits"}, ensure_ascii=False)
    for forbidden in FORBIDDEN_TERMS:
        assert forbidden not in body_without_limits, f"금지 표현 발견: {forbidden}"


@pytest.mark.parametrize("birth_time", [None, "", "   ", "25:00", "09:60", "invalid"])
def test_missing_or_invalid_birth_time_returns_insufficient_input(birth_time):
    report = _report(birth_time=birth_time)
    assert report["status"] == "insufficient_input"
    assert "출생시각" in report["reason"]
    assert report["palaces"] == [] and report["current_daxian"] is None


@pytest.mark.parametrize("gender", [None, "", "unknown", "other", 123])
def test_missing_gender_returns_insufficient_input(gender):
    report = _report(gender=gender)
    assert report["status"] == "insufficient_input"
    assert "성별" in report["reason"]
    assert report["palaces"] == [] and report["current_daxian"] is None


@pytest.mark.parametrize("birth_date", [None, "", "1990-13-01", "1990-02-30", 19900517])
def test_invalid_birth_date_returns_unavailable(birth_date):
    report = _report(birth_date=birth_date)
    assert report["status"] == "unavailable"
    assert report["reason"] and report["palaces"] == []


@pytest.mark.parametrize("bad_chart", [
    None, {}, [], "bad",
    _chart(ok=False),
    _chart(ming_gong={"branch": "丑", "index": 0}),
    _chart(ming_gong={"branch": "子", "index": 12}),
    _chart(stars={}),
    _chart(stars={"0": ["없는별"]}),
    _chart(stars={"12": ["紫微"]}),
    _chart(brightness="bad"),
    _chart(body_palace="X"),
    _chart(daxian=[]),
    _chart(daxian=_SYNTHETIC_CHART["daxian"][:11]),
    _chart(daxian=[{**_SYNTHETIC_CHART["daxian"][0], "palace_name": "夫妻"}, *_SYNTHETIC_CHART["daxian"][1:]]),
    _chart(daxian=[{**_SYNTHETIC_CHART["daxian"][0], "range": [20, 10]}, *_SYNTHETIC_CHART["daxian"][1:]]),
    _chart(daxian=[{**_SYNTHETIC_CHART["daxian"][0], "ganzhi": "戊丑"}, *_SYNTHETIC_CHART["daxian"][1:]]),
    _chart(palace_stems=None),
    _chart(palace_stems={}),
    _chart(palace_stems={k: v for k, v in _SYNTHETIC_CHART["palace_stems"].items() if k != "3"}),
    _chart(palace_stems={**_SYNTHETIC_CHART["palace_stems"], "3": ""}),
    _chart(palace_stems={**_SYNTHETIC_CHART["palace_stems"], "3": "X"}),
])
def test_malformed_chart_is_rejected_without_guessing(bad_chart):
    report = _report(ziwei_chart=bad_chart)
    assert report["status"] == "unavailable"
    assert report["reason"] and report["palaces"] == [] and report["current_daxian"] is None


def test_missing_or_out_of_range_year_leaves_current_daxian_none():
    no_year = _report(current_year=None)
    assert no_year["status"] == "ready"
    assert no_year["current_daxian"] is None
    assert not any(p["is_current_daxian"] for p in no_year["palaces"])

    too_young = _report(current_year=1992)  # 연 나이 2세 < 6세
    assert too_young["status"] == "ready"
    assert too_young["current_daxian"] is None


@pytest.mark.skipif(not BRIDGE_SCRIPT.exists(), reason="iztro 어댑터 스크립트가 필요합니다")
def test_real_iztro_bridge_produces_valid_twelve_palaces_for_synthetic_profiles():
    male_raw = calculate_ziwei_chart("1990-05-17", "09:30", gender="male")
    female_raw = calculate_ziwei_chart("1990-05-17", "09:30", gender="female")
    if not male_raw.get("ok") or not female_raw.get("ok"):
        pytest.skip("node 또는 iztro 패키지가 설치되지 않았습니다")

    male = build_ziwei_report(male_raw, birth_date="1990-05-17", birth_time="09:30",
                              gender="male", current_year=2026)
    female = build_ziwei_report(female_raw, birth_date="1990-05-17", birth_time="09:30",
                                gender="female", current_year=2026)
    assert male["status"] == "ready" and female["status"] == "ready"
    assert len(male["palaces"]) == 12 and len(female["palaces"]) == 12
    assert male["empty_palace_count"] >= 1
    assert male["current_daxian"]["palace_id"] != female["current_daxian"]["palace_id"]
    male_body = json.dumps({k: v for k, v in male.items() if k != "limits"}, ensure_ascii=False)
    female_body = json.dumps({k: v for k, v in female.items() if k != "limits"}, ensure_ascii=False)
    for forbidden in FORBIDDEN_TERMS:
        assert forbidden not in male_body
        assert forbidden not in female_body
