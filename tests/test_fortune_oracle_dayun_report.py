"""Tests — 대운 타임라인 웹 표시 payload (가상 프로필 전용).

`dayun_report.build_dayun_report`가 절기 기반 정밀 계산값만 화면용으로 옮기고,
정밀 결과가 없을 때 Python 근사 자리표시자(7세)를 사실처럼 표시하지 않는지
확인한다. 실제 사용자 출생정보는 쓰지 않으며, 손으로 만든 payload와 가상
프로필만 사용한다.
"""
from _fo_paths import repo_path

import json
import re
import sys

sys.path.insert(0, repo_path("plugins"))

import pytest

from hermes_ext.fortune_oracle.bazi_bridge import BaziInput, calculate_bazi, bridge_available
from hermes_ext.fortune_oracle.dayun_report import (
    LIMITS,
    SCHEMA_VERSION,
    RULE_VERSION,
    build_dayun_report,
)


# 가상 명식: 1995-02-15 출생, 일간 丁. 손으로 적은 절기 기반 대운 구간.
_EIGHT_CHAR = {"year": "乙亥", "month": "戊寅", "day": "丁未", "time": "乙巳"}
_BIRTH_DATE = "1995-02-15"
_PRECISE = {
    "backend": "lunar-javascript",
    "sect": 2,
    "interval_mode": "calendar_year",
    "direction": "forward",
    "start_date": "2004-03-15",
    "cycles": [
        {"pillar": "甲子", "start_year": 2004, "end_year": 2013},
        {"pillar": "乙丑", "start_year": 2014, "end_year": 2023},
        {"pillar": "丙寅", "start_year": 2024, "end_year": 2033},
        {"pillar": "丁卯", "start_year": 2034, "end_year": 2043},
    ],
}


def _report(**changes):
    arguments = {"eight_char": _EIGHT_CHAR, "precise_dayun": _PRECISE,
                 "birth_date": _BIRTH_DATE, "gender": "female", "current_year": 2026}
    arguments.update(changes)
    return build_dayun_report(**arguments)


def test_precise_timeline_is_ready_and_marks_the_current_cycle():
    report = _report()
    assert report["schema_version"] == SCHEMA_VERSION
    assert report["rule_version"] == RULE_VERSION == "dayun-display-v1"
    assert report["status"] == "ready" and report["reason"] == ""
    assert report["direction"] == "forward" and report["direction_label"] == "순행"
    assert report["start_date"] == "2004-03-15" and report["start_age"] == 9
    assert report["current_year"] == 2026 and report["current_index"] == 2
    assert len(report["cycles"]) == 4
    current = report["cycles"][2]
    assert current == {
        "index": 2, "order": 3, "pillar": "丙寅", "pillar_korean": "병인",
        "stem": "丙", "branch": "寅", "stem_element": "화", "branch_element": "목",
        "ten_god": "겁재", "start_year": 2024, "end_year": 2033,
        "age_from": 29, "age_to": 38, "is_current": True,
    }
    assert [cycle["is_current"] for cycle in report["cycles"]] == [False, False, True, False]
    assert report["summary"][-2] == ("지금은 丙寅(병인) 대운 · 2024~2033년 · "
                                    "연 나이 29~38세입니다.")
    assert report["summary"][-1].startswith("다음 대운은 丁卯(정묘)")
    assert "일간 丁(정) 기준 겁재" in report["interpretation"]
    assert report["reflection"].startswith("확인해 볼 일:")
    assert report["limits"] == list(LIMITS)


def test_ten_god_labels_follow_the_existing_reference_table():
    report = _report()
    assert [cycle["ten_god"] for cycle in report["cycles"]] == [
        "정인", "편인", "겁재", "비견"]


def test_payload_is_json_safe_and_carries_no_birth_input():
    report = _report()
    encoded = json.dumps(report, ensure_ascii=False)
    assert json.loads(encoded) == report
    for forbidden in (_BIRTH_DATE, "1995", "09:30", "birth_date", "birth_time"):
        assert forbidden not in encoded


def test_missing_birth_time_is_reported_instead_of_approximating():
    report = _report(eight_char={key: value for key, value in _EIGHT_CHAR.items() if key != "time"})
    assert report["status"] == "insufficient_input"
    assert "출생시각" in report["reason"]
    assert report["cycles"] == [] and report["current_index"] is None
    assert report["summary"] == []


@pytest.mark.parametrize("gender", ["unknown", "", None, "선택하지 않음"])
def test_missing_gender_is_reported_before_timeline(gender):
    report = _report(gender=gender)
    assert report["status"] == "insufficient_input"
    assert "성별" in report["reason"]
    assert report["cycles"] == []


@pytest.mark.parametrize("precise", [
    None, {}, [], "bad", {"direction": "forward", "cycles": []},
    {"direction": "sideways", "start_date": "2004-03-15",
     "cycles": [{"pillar": "甲子", "start_year": 2004, "end_year": 2013}]},
    {"direction": "forward", "start_date": "2004-03-15",
     "cycles": [{"pillar": "甲子", "start_year": "2004", "end_year": 2013}]},
    {"direction": "forward", "start_date": "2004-03-15",
     "cycles": [{"pillar": "甲子", "start_year": 2013, "end_year": 2004}]},
])
def test_malformed_or_missing_precise_result_never_shows_the_placeholder_age(precise):
    report = _report(precise_dayun=precise)
    assert report["status"] == "unavailable"
    assert report["reason"]
    assert report["cycles"] == []
    assert "7세" not in json.dumps(report, ensure_ascii=False)


def test_birth_date_is_required_for_the_age_axis():
    report = _report(birth_date=None)
    assert report["status"] == "unavailable"
    assert report["cycles"] == []


def test_years_outside_the_table_leave_the_current_cycle_unmarked():
    before = _report(current_year=2003)
    assert before["status"] == "ready" and before["current_index"] is None
    assert before["summary"][-1] == "2003년은 첫 대운 시작 전입니다."
    after = _report(current_year=2044)
    assert after["status"] == "ready" and after["current_index"] is None
    assert after["summary"][-1] == "현재 연도는 이 표의 대운 구간에 들어 있지 않습니다."


def test_payload_does_not_mutate_its_inputs():
    eight_char = dict(_EIGHT_CHAR)
    precise = json.loads(json.dumps(_PRECISE))
    first = build_dayun_report(eight_char, precise, _BIRTH_DATE, "female", 2026)
    assert eight_char == _EIGHT_CHAR and precise == _PRECISE
    assert build_dayun_report(eight_char, precise, _BIRTH_DATE, "female", 2026) == first


@pytest.mark.skipif(not bridge_available(), reason="Node + bridge not available")
def test_real_bridge_timeline_uses_the_bridge_start_year_and_ages():
    virtual = {"birth_date": "1990-05-17", "birth_time": "09:30",
               "timezone": "Asia/Seoul", "gender": "male"}
    bazi = calculate_bazi(BaziInput(**virtual))
    assert bazi.ok and bazi.dayun, bazi.message
    report = build_dayun_report(bazi.eight_char, bazi.dayun,
                                virtual["birth_date"], virtual["gender"], 2026)
    assert report["status"] == "ready"
    assert report["start_age"] == bazi.dayun["cycles"][0]["start_year"] - 1990
    assert [(cycle["pillar"], cycle["start_year"], cycle["end_year"])
            for cycle in report["cycles"]] == [
        (cycle["pillar"], cycle["start_year"], cycle["end_year"])
        for cycle in bazi.dayun["cycles"]]
    current = report["cycles"][report["current_index"]]
    assert current["start_year"] <= 2026 <= current["end_year"]


def test_start_before_birthday_is_labelled_as_year_age_not_man_age():
    # 가상: 12월생인데 첫 대운이 그해 3월에 시작한다. 시작일의 실제 만 나이는
    # 8세지만 연도 단위 구간과 맞춰 연 나이(2004 - 1995 = 9)로 표시한다.
    base = _report()
    report = _report(birth_date="1995-12-20")
    assert report["start_date"] == "2004-03-15" and report["start_age"] == 9
    assert report["current_index"] == base["current_index"] == 2
    assert [(c["age_from"], c["age_to"]) for c in report["cycles"]] == \
        [(c["age_from"], c["age_to"]) for c in base["cycles"]]
    text = "\n".join(report["summary"] + list(report["limits"]))
    assert "연 나이 9세" in text and "연 나이 29~38세입니다." in text
    assert not re.search(r"만 \d", text)
    assert any("연 나이(해당 연도 − 출생 연도)" in line for line in report["limits"])
