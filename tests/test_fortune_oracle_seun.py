"""Tests — 세운(歲運)과 12개월 월운 표시 payload (가상 프로필 전용).

``seun_report.build_seun_report``가 절기 기반 정밀 계산값만 화면용으로 옮기고,
형식이 맞지 않거나 기준 날짜와 어긋나면 추측을 채우지 않고 사유를 표시하는지
확인한다. 실제 사용자 출생정보는 쓰지 않으며, 손으로 만든 payload와 가상
프로필만 사용한다.
"""
from _fo_paths import repo_path

import json
import sys

sys.path.insert(0, repo_path("plugins"))

import pytest

from hermes_ext.fortune_oracle.bazi_bridge import (
    BaziInput, bridge_available, calculate_bazi,
)
from hermes_ext.fortune_oracle.bazi_reference import get_ten_god
from hermes_ext.fortune_oracle.seun_report import (
    LIMITS, MONTH_LABELS, RULE_VERSION, SCHEMA_VERSION, build_seun_report,
)


# 가상 명식: 1995-02-15 출생, 일간 丁. 손으로 적은 2026 세운과 절기월.
_EIGHT_CHAR = {"year": "乙亥", "month": "戊寅", "day": "丁未", "time": "乙巳"}
_REFERENCE = "2026-12-20"
_MONTHS = [
    ("寅", "庚寅", "2026-02-04", "2026-03-04"),
    ("卯", "辛卯", "2026-03-05", "2026-04-04"),
    ("辰", "壬辰", "2026-04-05", "2026-05-04"),
    ("巳", "癸巳", "2026-05-05", "2026-06-04"),
    ("午", "甲午", "2026-06-05", "2026-07-06"),
    ("未", "乙未", "2026-07-07", "2026-08-06"),
    ("申", "丙申", "2026-08-07", "2026-09-06"),
    ("酉", "丁酉", "2026-09-07", "2026-10-07"),
    ("戌", "戊戌", "2026-10-08", "2026-11-06"),
    ("亥", "己亥", "2026-11-07", "2026-12-06"),
    ("子", "庚子", "2026-12-07", "2027-01-04"),
    ("丑", "辛丑", "2027-01-05", "2027-02-03"),
]


def _precise(**changes):
    payload = {
        "basis": "lichun_and_jieqi_utc_plus_8",
        "year": 2026,
        "pillar": "丙午",
        "start_date": "2026-02-04",
        "end_date": "2027-02-03",
        "next_year": 2027,
        "next_pillar": "丁未",
        "months": [{"index": i, "branch": branch, "pillar": pillar,
                    "start_date": start, "end_date": end}
                   for i, (branch, pillar, start, end) in enumerate(_MONTHS)],
        "current_month_index": 10,
    }
    payload.update(changes)
    return payload


def _report(**changes):
    arguments = {"eight_char": _EIGHT_CHAR, "precise_seun": _precise(),
                 "reference_date": _REFERENCE}
    arguments.update(changes)
    return build_seun_report(**arguments)


def test_ready_payload_marks_the_current_month_of_the_current_year():
    report = _report()
    assert report["schema_version"] == SCHEMA_VERSION
    assert report["rule_version"] == RULE_VERSION == "seun-display-v1"
    assert report["status"] == "ready" and report["reason"] == ""
    assert report["as_of"] == _REFERENCE
    assert report["seun"] == {
        "year": 2026, "pillar": "丙午", "pillar_korean": "병오",
        "stem": "丙", "branch": "午", "stem_element": "화", "branch_element": "화",
        "ten_god": "겁재", "start_date": "2026-02-04", "end_date": "2027-02-03",
    }
    assert report["next_seun"] == {"year": 2027, "pillar": "丁未", "pillar_korean": "정미"}
    assert report["current_month_index"] == 10
    assert len(report["months"]) == 12
    current = report["months"][10]
    assert current == {
        "index": 10, "order": 11, "label": "자월", "pillar": "庚子", "pillar_korean": "경자",
        "stem": "庚", "branch": "子", "stem_element": "금", "branch_element": "수",
        "ten_god": "정재", "start_date": "2026-12-07", "end_date": "2027-01-04",
        "is_current": True,
    }
    assert [month["is_current"] for month in report["months"]] == [i == 10 for i in range(12)]
    assert report["summary"][0].startswith("2026년 세운은 입춘(2월 4일)")
    assert "다음 입춘 전날(2월 3일)" in report["summary"][0] and "丙午(병오)" in report["summary"][0]
    assert report["summary"][1] == "지금은 자월(12월 7일~1월 4일) 庚子(경자)입니다."
    assert report["summary"][2] == "다음 세운은 2027년 丁未(정미)입니다."
    assert "일간 丁(정) 기준 겁재" in report["interpretation"]
    assert report["reflection"].startswith("올해 해볼 일:") and report["caution"].startswith("올해 살펴볼 점:")
    assert report["month_practice"]
    assert report["limits"] == list(LIMITS)


def test_month_labels_follow_the_twelve_term_months():
    report = _report()
    assert [month["label"] for month in report["months"]] == list(MONTH_LABELS)
    assert MONTH_LABELS[0] == "인월" and MONTH_LABELS[-1] == "축월"


def test_ten_god_labels_follow_the_existing_reference_table():
    report = _report()
    for month, (_, pillar, _, _) in zip(report["months"], _MONTHS):
        expected = get_ten_god("丁", pillar[0])["name"]
        assert month["ten_god"] == expected
    assert [month["ten_god"] for month in report["months"]] == [
        "정재", "편재", "정관", "편관", "정인", "편인", "겁재", "비견", "상관", "식신", "정재", "편재"]


def test_payload_is_json_safe_and_carries_no_birth_input():
    report = _report()
    encoded = json.dumps(report, ensure_ascii=False)
    assert json.loads(encoded) == report
    for forbidden in ("1995", "1995-02-15", "birth_date", "birth_time"):
        assert forbidden not in encoded


def test_month_ten_gods_are_read_from_the_day_stem():
    report = _report()
    # 일간 乙(을) 기준으로 읽어도 표는 그대로 계산표를 따른다.
    other = _report(eight_char={**_EIGHT_CHAR, "day": "乙酉"})
    assert other["status"] == "ready"
    assert other["seun"]["ten_god"] == get_ten_god("乙", "丙")["name"]
    assert other["months"][0]["ten_god"] == get_ten_god("乙", "庚")["name"]
    assert other["seun"]["ten_god"] != report["seun"]["ten_god"]


@pytest.mark.parametrize("eight_char", [None, {}, "bad", {"year": "乙亥", "month": "戊寅"}])
def test_missing_chart_is_reported_before_the_period(eight_char):
    report = _report(eight_char=eight_char)
    assert report["status"] == "unavailable"
    assert report["reason"] and report["seun"] is None and report["months"] == []


@pytest.mark.parametrize("reference", [None, "", "2026-12", "2026-13-01", 20261220])
def test_invalid_reference_date_is_reported(reference):
    report = _report(reference_date=reference)
    assert report["status"] == "unavailable"
    assert report["reason"]


@pytest.mark.parametrize("precise", [
    None, {}, [], "bad",
    _precise(basis="local_guess"),
    _precise(year="2026"),
    _precise(pillar="丙"),
    _precise(start_date="2026-2-4"),
    _precise(end_date="2026-01-03"),
    _precise(year=2027),
    _precise(next_year=2029),
    _precise(next_pillar="丁"),
    _precise(months=[]),
    _precise(months=[*_precise()["months"][:11]]),
    _precise(current_month_index=None),
    _precise(current_month_index=3),
    _precise(current_month_index=12),
])
def test_malformed_or_inconsistent_result_is_never_shown(precise):
    report = _report(precise_seun=precise)
    assert report["status"] == "unavailable"
    assert report["reason"] and report["months"] == []
    assert report["seun"] is None


def test_a_gap_between_months_is_rejected():
    months = [dict(month) for month in _precise()["months"]]
    months[4]["end_date"] = "2026-06-01"
    report = _report(precise_seun=_precise(months=months))
    assert report["status"] == "unavailable"


def test_a_reference_outside_the_period_is_rejected():
    report = _report(reference_date="2027-02-05")
    assert report["status"] == "unavailable"


@pytest.mark.skipif(not bridge_available(), reason="node와 lunar-javascript가 필요합니다")
def test_bridge_returns_the_lichun_year_and_twelve_term_months():
    synthetic = BaziInput(birth_date="1990-05-17", birth_time="12:30",
                          timezone="Asia/Seoul", gender="male")
    result = calculate_bazi(synthetic, reference_date="2026-12-06")
    assert result.ok and result.seun, result.message
    seun = result.seun
    assert seun["basis"] == "lichun_and_jieqi_utc_plus_8"
    assert seun["year"] == 2026 and seun["pillar"] == "丙午"
    assert seun["start_date"] == "2026-02-04" and seun["end_date"] == "2027-02-03"
    assert seun["next_year"] == 2027 and seun["next_pillar"] == "丁未"
    assert [month["branch"] for month in seun["months"]] == list("寅卯辰巳午未申酉戌亥子丑")
    assert seun["months"][0]["pillar"] == "庚寅"
    assert seun["current_month_index"] == 9

    report = build_seun_report(result.eight_char, seun, "2026-12-06")
    assert report["status"] == "ready"
    assert report["months"][report["current_month_index"]]["label"] == "해월"
    assert report["seun"]["ten_god"] == get_ten_god(result.eight_char["day"][0], "丙")["name"]

    # 1월에는 아직 세운이 바뀌지 않고 축월이 현재 달이다.
    january = calculate_bazi(synthetic, reference_date="2027-01-10").seun
    assert january["year"] == 2026 and january["current_month_index"] == 11
    # 입춘 전 날짜는 이전 세운 연도로 읽는다.
    before = calculate_bazi(synthetic, reference_date="2026-02-03").seun
    assert before["year"] == 2025 and before["pillar"] != "丙午"
    after = calculate_bazi(synthetic, reference_date="2026-02-04").seun
    assert after["year"] == 2026 and after["current_month_index"] == 0

    # 다음 세운(丁未)은 정월이 壬寅이다(丁壬之年壬寅起).
    following = calculate_bazi(synthetic, reference_date="2027-06-01").seun
    assert following["year"] == 2027 and following["pillar"] == "丁未"
    assert [month["pillar"] for month in following["months"][:3]] == ["壬寅", "癸卯", "甲辰"]


@pytest.mark.skipif(not bridge_available(), reason="node와 lunar-javascript가 필요합니다")
def test_bridge_omits_the_period_without_a_reference_date():
    synthetic = BaziInput(birth_date="1990-05-17", birth_time="12:30",
                          timezone="Asia/Seoul", gender="male")
    assert calculate_bazi(synthetic).seun is None


@pytest.mark.skipif(not bridge_available(), reason="node와 lunar-javascript가 필요합니다")
def test_two_virtual_charts_get_different_period_readings():
    first = calculate_bazi(BaziInput(birth_date="1990-05-17", birth_time="12:30",
                                     timezone="Asia/Seoul", gender="male"),
                           reference_date="2026-12-06")
    second = calculate_bazi(BaziInput(birth_date="1995-02-15", birth_time="09:30",
                                      timezone="Asia/Seoul", gender="female"),
                            reference_date="2026-12-06")
    one = build_seun_report(first.eight_char, first.seun, "2026-12-06")
    two = build_seun_report(second.eight_char, second.seun, "2026-12-06")
    for key in ("year", "pillar", "start_date", "end_date"):
        assert one["seun"][key] == two["seun"][key]  # 세운 간지·기간은 두 사람 모두 같다
    assert one["interpretation"] != two["interpretation"]  # 일간이 달라 십성·문장이 다르다
