"""Tests — 자미두수 12궁 생활 영역 표시 payload (가상 프로필 전용).

``ziwei_report.build_ziwei_report``가 iztro 계산값만 화면용으로 옮기고,
출생시각·성별 누락 시 ``insufficient_input``을 반환하며, 공궁에는 대궁 차성
규칙을 명시하고, 외모·질병·공포형 단정 표현을 쓰지 않는지 확인한다.
실제 사용자 출생정보는 쓰지 않으며 합성 payload와 가상 성인 프로필만 사용한다.
"""
from _harujido_paths import repo_path

import json
import subprocess
import sys

sys.path.insert(0, repo_path("plugins"))

import pytest

from hermes_ext.harujido.ziwei_bridge import BRIDGE_SCRIPT, calculate_ziwei_chart
from hermes_ext.harujido.ziwei_report import (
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
    # iztro horoscope("2026-12-07") 형식: 허세 37세 → 卯(3) 36~45세 대한.
    "horoscope": {"target_date": "2026-12-07", "age_divide": "normal", "nominal_age": 37,
                  "decadal_index": 3, "decadal_ganzhi": "己卯"},
}


def _horoscope(target_date, nominal_age, decadal_index, decadal_ganzhi):
    return {"target_date": target_date, "age_divide": "normal", "nominal_age": nominal_age,
            "decadal_index": decadal_index, "decadal_ganzhi": decadal_ganzhi}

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
        "reference_date": "2026-12-07",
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

    # iztro 허세 37세(2026-12-07) → 전택궁(卯, 36~45세)
    current = report["current_daxian"]
    assert current is not None
    assert current["palace_id"] == "property" and current["palace_name"] == "전택궁"
    assert current["age_from"] == 36 and current["age_to"] == 45 and current["nominal_age"] == 37
    assert report["reference_date"] == "2026-12-07" and report["nominal_age"] == 37
    assert sum(p["is_current_daxian"] for p in report["palaces"]) == 1
    assert report["palaces"][9]["is_current_daxian"] is True
    assert report["limits"] == list(LIMITS)


@pytest.mark.parametrize("aux", [None, {"문창": "子"}])
def test_missing_auxiliary_placements_leave_dependent_formation_unresolved(aux):
    report = _report(ziwei_chart=_chart(aux_stars=aux))
    rules = {rule["id"]: rule for rule in report["formations"]["rules"]}
    assert report["status"] == "ready"
    assert rules["form_zifu"]["status"] == "detected"
    assert rules["form_junchen_qinghui"]["status"] == "insufficient_input"


def test_partial_auxiliary_map_preserves_confirmed_pair():
    report = _report(ziwei_chart=_chart(aux_stars={"좌보": "辰", "우필": "申"}))
    rule = next(row for row in report["formations"]["rules"] if row["id"] == "form_junchen_qinghui")
    assert rule["status"] == "detected"
    assert {hit["star"] for hit in rule["evidence"]} == {"자미", "좌보", "우필"}


def test_current_daxian_ganzhi_stays_separate_from_palace_ganzhi():
    # 합성 입력: 卯(3) 궁의 궁 천간은 己, 대한 간지는 辛卯로 서로 다르게 둔다.
    chart = _chart()
    chart["daxian"][3]["ganzhi"] = "辛卯"
    chart["horoscope"]["decadal_ganzhi"] = "辛卯"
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


def test_palace_indices_require_canonical_decimal_keys():
    for index in range(12):
        for replacement in (f"0{index}", f"+{index}", chr(0xFF10 + index % 10), "²", ""):
            chart = _chart()
            chart["stars"][replacement] = chart["stars"].pop(str(index), [])
            assert _report(ziwei_chart=chart)["status"] == "unavailable", replacement
        chart = _chart()
        del chart["palace_stems"][str(index)]
        assert _report(ziwei_chart=chart)["status"] == "unavailable", index


def test_decadal_pillars_follow_the_sixty_day_cycle_in_every_palace():
    # Both wheels advance by one step, so their indices must have equal parity.
    for branch_index, branch in enumerate("子丑寅卯辰巳午未申酉戌亥"):
        for stem_index, stem in enumerate("甲乙丙丁戊己庚辛壬癸"):
            chart = _chart(horoscope=None)
            chart["daxian"][branch_index]["ganzhi"] = stem + branch
            expected = "ready" if stem_index % 2 == branch_index % 2 else "unavailable"
            assert _report(ziwei_chart=chart)["status"] == expected, (stem, branch)


def test_current_decade_tracks_nominal_age_independently_of_row_order():
    # This fixture begins at age six. Ages on both sides of all twelve intervals
    # are included, along with early childhood and the first age after the chart.
    chart = _chart()
    rows = chart["daxian"]
    chart["daxian"] = list(reversed(rows))
    for age in range(1, 127):
        index = (age - 6) // 10
        row = rows[index] if 0 <= index < len(rows) else None
        chart["horoscope"] = _horoscope("2026-12-07", age, index if row else None,
                                        row["ganzhi"] if row else None)
        report = _report(ziwei_chart=chart)
        assert report["status"] == "ready", age
        marked = [p["branch_index"] for p in report["palaces"] if p["is_current_daxian"]]
        assert marked == ([index] if row else []), age
        if row:
            assert report["current_daxian"]["ganzhi"] == row["ganzhi"]
        else:
            assert report["current_daxian"] is None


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
    _assert_safe_report_text(report)


def _assert_safe_report_text(report):
    body_without_limits = json.dumps({k: v for k, v in report.items() if k != "limits"}, ensure_ascii=False)
    # 並明 in the traditional title and 病名 in medical prose share a Korean spelling.
    body_without_limits = body_without_limits.replace('"label": "일월병명"', '"label": "日月並明"')
    for forbidden in FORBIDDEN_TERMS:
        assert forbidden not in body_without_limits, f"금지 표현 발견: {forbidden}"


@pytest.mark.parametrize("birth_time", [None, "", "   ", "25:00", "09:60", "invalid"])
def test_missing_or_invalid_birth_time_returns_insufficient_input(birth_time):
    report = _report(birth_time=birth_time)
    assert report["status"] == "insufficient_input"
    assert "출생시각" in report["reason"]
    assert report["palaces"] == [] and report["current_daxian"] is None
    assert all(rule["status"] == "insufficient_input" for rule in report["formations"]["rules"])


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
    _chart(stars={k: v for k, v in _SYNTHETIC_CHART["stars"].items() if k != "0"}),
    _chart(stars={**_SYNTHETIC_CHART["stars"], "0": ["武曲", "武曲"]}),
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
    # iztro 운한이 대한 구간·간지와 어긋나거나 다른 나이 규칙이면 추측하지 않는다.
    _chart(horoscope="bad"),
    _chart(horoscope=_horoscope("2026-13-07", 37, 3, "己卯")),
    _chart(horoscope={**_horoscope("2026-12-07", 37, 3, "己卯"), "age_divide": "birthday"}),
    _chart(horoscope=_horoscope("2026-12-07", 0, None, None)),
    _chart(horoscope=_horoscope("2026-12-07", 37, 2, "戊寅")),
    _chart(horoscope=_horoscope("2026-12-07", 37, 3, "戊寅")),
    _chart(horoscope=_horoscope("2026-12-07", 37, None, None)),
    _chart(horoscope=_horoscope("2026-12-07", 3, 0, "戊子")),
])
def test_malformed_chart_is_rejected_without_guessing(bad_chart):
    report = _report(ziwei_chart=bad_chart)
    assert report["status"] == "unavailable"
    assert report["reason"] and report["palaces"] == [] and report["current_daxian"] is None


def test_missing_or_mismatched_horoscope_leaves_current_daxian_none():
    no_horoscope = _report(ziwei_chart=_chart(horoscope=None))
    assert no_horoscope["status"] == "ready"
    assert no_horoscope["reference_date"] == ""
    assert no_horoscope["current_daxian"] is None and no_horoscope["nominal_age"] is None
    assert not any(p["is_current_daxian"] for p in no_horoscope["palaces"])
    assert "기준일 운한 계산을 받지 못해" in no_horoscope["summary"][1]

    other_day = _report(reference_date="2026-12-08")
    assert other_day["status"] == "ready" and other_day["current_daxian"] is None

    childhood = _report(ziwei_chart=_chart(horoscope=_horoscope("1992-03-01", 3, None, None)),
                        reference_date="1992-03-01")
    assert childhood["status"] == "ready" and childhood["current_daxian"] is None
    assert childhood["summary"][1] == "1992-03-01 기준 허세 3세는 이 명반의 대한 구간에 들어 있지 않습니다."


def test_current_daxian_follows_iztro_nominal_age_not_calendar_year_age():
    # 2025-06-01: 연 나이 2025-1990=35(옛 규칙 → 寅 26~35)이지만 음력 설이 지나
    # iztro 허세는 36 → 卯 36~45. 현재 대한은 iztro 값을 따라야 한다.
    after_new_year = _report(
        ziwei_chart=_chart(horoscope=_horoscope("2025-06-01", 36, 3, "己卯")),
        reference_date="2025-06-01")
    assert after_new_year["current_daxian"]["branch"] == "卯"
    assert after_new_year["current_daxian"]["nominal_age"] == 36
    assert "2025-06-01 기준 허세 36세" in after_new_year["summary"][1]
    # 2025-01-28(음력 설 전날): 허세 35 → 寅 26~35.
    before_new_year = _report(
        ziwei_chart=_chart(horoscope=_horoscope("2025-01-28", 35, 2, "戊寅")),
        reference_date="2025-01-28")
    assert before_new_year["current_daxian"]["branch"] == "寅"
    assert not any("연 나이" in line for line in after_new_year["summary"])


@pytest.fixture(scope="module")
def iztro_natal_sihua_by_stem():
    # 가상 날짜 10개를 골라 iztro 명반에서 모든 출생년 천간의 사화를 읽는다.
    result = subprocess.run(
        ["node", "-e", """
const { astro } = require('iztro');
const labels = { 록: 'lu', 권: 'quan', 과: 'ke', 기: 'ji' };
const byStem = {};
for (let year = 2000; year < 2010; year++) {
  const chart = astro.bySolar(year + '-06-01', 6, '男', true, 'ko-KR');
  const stars = chart.palaces.flatMap(p => [...p.majorStars, ...p.minorStars]);
  byStem[chart.rawDates.chineseDate.yearly[0]] = Object.fromEntries(
    stars.filter(s => s.mutagen).map(s => [labels[s.mutagen], { star: s.name }])
  );
}
process.stdout.write(JSON.stringify(byStem));
"""],
        cwd=BRIDGE_SCRIPT.parent, capture_output=True, text=True, check=True, timeout=15,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("adapter", ["ziwei_iztro_adapter.mjs", "iztro_extras_adapter.mjs"])
def test_decadal_sihua_matches_iztro_natal_sihua_for_all_stems(adapter, iztro_natal_sihua_by_stem):
    result = subprocess.run(
        ["node", str(BRIDGE_SCRIPT.with_name(adapter))],
        input=json.dumps({"birth_date": "2000-06-01", "birth_time": "12:00", "gender": "男"}),
        capture_output=True, text=True, check=True, timeout=15,
    )
    chart = json.loads(result.stdout)
    assert chart.get("ok", True), chart
    entries = list(chart["decadal_sihua"].values()) if "decadal_sihua" in chart else chart["daxian"]
    assert len(entries) == 12
    assert {entry["ganzhi"][0] for entry in entries} == set("甲乙丙丁戊己庚辛壬癸")

    xin = next(entry["sihua"] for entry in entries if entry["ganzhi"].startswith("辛"))
    assert xin == {
        "lu": {"star": "거문"},
        "quan": {"star": "태양"},
        "ke": {"star": "문곡"},
        "ji": {"star": "문창"},
    }
    for entry in entries:
        stem = entry["ganzhi"][0]
        assert entry["sihua"] == iztro_natal_sihua_by_stem[stem], entry["ganzhi"]


@pytest.mark.skipif(not BRIDGE_SCRIPT.exists(), reason="iztro 어댑터 스크립트가 필요합니다")
@pytest.mark.parametrize("target_date, nominal_age, branch", [
    ("2025-01-28", 35, "寅"),  # 음력 2024년 12월 29일
    ("2025-01-29", 36, "卯"),  # 음력 2025년 정월 초하루(설)
    ("2025-06-01", 36, "卯"),  # 연 나이 35세지만 허세 36세
    ("2025-12-31", 36, "卯"),
])
def test_real_iztro_current_daxian_switches_at_lunar_new_year(target_date, nominal_age, branch):
    raw = calculate_ziwei_chart("1990-05-17", "09:30", gender="male", target_date=target_date)
    if not raw.get("ok"):
        pytest.skip("node 또는 iztro 패키지가 설치되지 않았습니다")
    assert raw["horoscope"]["target_date"] == target_date
    assert raw["horoscope"]["age_divide"] == "normal"
    report = build_ziwei_report(raw, birth_date="1990-05-17", birth_time="09:30",
                                gender="male", reference_date=target_date)
    assert report["status"] == "ready"
    assert report["nominal_age"] == nominal_age
    assert report["current_daxian"]["branch"] == branch


@pytest.mark.skipif(not BRIDGE_SCRIPT.exists(), reason="iztro 어댑터 스크립트가 필요합니다")
def test_real_iztro_bridge_produces_valid_twelve_palaces_for_synthetic_profiles():
    male_raw = calculate_ziwei_chart("1990-05-17", "09:30", gender="male", target_date="2026-12-07")
    female_raw = calculate_ziwei_chart("1990-05-17", "09:30", gender="female", target_date="2026-12-07")
    if not male_raw.get("ok") or not female_raw.get("ok"):
        pytest.skip("node 또는 iztro 패키지가 설치되지 않았습니다")

    male = build_ziwei_report(male_raw, birth_date="1990-05-17", birth_time="09:30",
                              gender="male", reference_date="2026-12-07")
    female = build_ziwei_report(female_raw, birth_date="1990-05-17", birth_time="09:30",
                                gender="female", reference_date="2026-12-07")
    assert male["status"] == "ready" and female["status"] == "ready"
    assert len(male["palaces"]) == 12 and len(female["palaces"]) == 12
    assert male["empty_palace_count"] >= 1
    assert male["current_daxian"]["palace_id"] != female["current_daxian"]["palace_id"]
    _assert_safe_report_text(male)
    _assert_safe_report_text(female)


@pytest.mark.parametrize("date,calendar,next_day", [
    ("2000-01-31", "solar", "2000-02-01"),
    ("2025-01-28", "solar", "2025-01-29"),
    ("2024-12-29", "lunar", "2025-01-29"),
])
def test_late_zi_uses_next_solar_day(date, calendar, next_day):
    late = calculate_ziwei_chart(date, "23:30", "男", calendar=calendar)
    early = calculate_ziwei_chart(next_day, "00:30", "male")
    assert late["late_zi_rolled_over"] is True
    assert early["late_zi_rolled_over"] is False
    assert late["effective_solar_date"] == next_day
    for key in ("solar", "lunar", "stars", "aux_stars", "sihua", "brightness", "daxian", "ming_gong"):
        assert late[key] == early[key]


@pytest.mark.parametrize("day,index,grade", [(3, 3, "陷"), (5, 4, "陷"), (1, 5, "陷"), (14, 9, "旺")])
def test_qs_moon_brightness(day, index, grade):
    chart = calculate_ziwei_chart(f"1990-01-{day:02}", "09:30", "male")
    assert chart["brightness"][f"{index}_太陰"] == grade


@pytest.mark.parametrize("year,key,hanja,ko,label", [
    (1991, "ji", "文昌", "문창", "화기"),
    (1989, "ji", "文曲", "문곡", "화기"),
    (1992, "ke", "左輔", "좌보", "화과"),
    (1988, "ke", "右弼", "우필", "화과"),
])
def test_natal_aux_transformations(year, key, hanja, ko, label):
    date = f"{year}-10-08"
    chart = calculate_ziwei_chart(date, "14:00", "male", target_date="2026-12-07")
    report = _report(ziwei_chart=chart, birth_date=date, birth_time="14:00")
    natal = report["natal_sihua"]
    assert set(natal) == {"lu", "quan", "ke", "ji"}
    palace = next(p for p in report["palaces"] if ko in p["aux_stars"])
    assert natal[key] == {
        "label": label, "star_hanja": hanja, "star_korean": ko, "star_kind": "aux",
        "palace_id": palace["id"], "branch": palace["branch"], "branch_korean": palace["branch_korean"],
    }
    details = {s["hanja"]: s for p in report["palaces"] for s in p["aux_star_details"]}
    assert len(details) == 14 and details["祿存"]["korean"] == "녹존"
    assert details[hanja]["sihua"] == label
    if year == 1988:
        assert natal["ji"]["branch"] == natal["quan"]["branch"] == "寅"
        assert natal["lu"]["branch"] == natal["ke"]["branch"] == "卯"
        assert natal["lu"]["star_kind"] == "major" and palace["natal_lu_star"] == "탐랑"


def test_quanshu_brightness_all_cells_without_global_override():
    with open(repo_path("tests/fixtures/ziwei_quanshu_vol2_brightness.json"), encoding="utf8") as source:
        fixture = json.load(source)
    script = """
        import {QS_BRIGHTNESS_BY_IZTRO_IDX as table, calculateZiwei} from './ziwei_iztro_adapter.mjs';
        import iztro from 'iztro';
        calculateZiwei({birth_date:'1990-01-14', birth_time:'09:30', gender:'male'});
        console.log(JSON.stringify([table, iztro.astro.getConfig().brightness]));
        process.exit(0);
    """
    table, config = json.loads(subprocess.check_output(
        ["node", "--input-type=module", "-e", script], cwd=BRIDGE_SCRIPT.parent, text=True))
    assert config == {}
    assert fixture["branches"] == "子丑寅卯辰巳午未申酉戌亥"
    assert len(table) == 20 and table.keys() == fixture["stars"].keys()
    for star, row in table.items():
        assert len(row) == 12
        assert list(row[-2:] + row[:-2]) == fixture["stars"][star], star


@pytest.mark.parametrize("day,star,grade", [(1, "太陽", "平"), (14, "太陰", "旺"), (5, "七殺", "旺")])
def test_you_brightness(day, star, grade):
    chart = calculate_ziwei_chart(f"1990-01-{day:02}", "09:30", "male")
    assert chart["brightness"][f"9_{star}"] == grade


@pytest.mark.parametrize("day,index,expected", [(3, 3, "not_detected"), (5, 4, "not_detected"),
                                                  (1, 5, "not_detected"), (14, 9, "detected")])
def test_riyue_bingming_requires_both_bright(day, index, expected):
    from hermes_ext.harujido.ziwei_formations import evaluate_ziwei_formations

    # Isolate the brightness rule with both carriers inside the Ming triad.
    chart = calculate_ziwei_chart(f"1990-01-{day:02}", "09:30", "male")
    moon = chart["brightness"][f"{index}_太陰"]
    palaces = _report()["palaces"]
    for palace in palaces:
        palace["main_stars"] = []
        if palace["id"] == "ming":
            palace["main_stars"] = [{"korean": "태양", "brightness": "廟"}]
        if palace["id"] == "career":
            palace["main_stars"] = [{"korean": "태음", "brightness": moon}]
    rules = evaluate_ziwei_formations(palaces)["rules"]
    assert next(r for r in rules if r["id"] == "form_riyue_bingming")["status"] == expected


@pytest.mark.parametrize("day,time,expected", [
    ("1990-01-04", "10:30", "not_detected"), ("1990-01-09", "16:30", "detected"),
])
def test_riyue_bingming_real_chart(day, time, expected):
    chart = calculate_ziwei_chart(day, time, "male")
    report = build_ziwei_report(chart, birth_date=day, birth_time=time, gender="male")
    rules = report["formations"]["rules"]
    assert next(r for r in rules if r["id"] == "form_riyue_bingming")["status"] == expected


def test_prompt_translates_temple_brightness():
    from hermes_ext.harujido.ziwei_deep_prompt import build_user_prompt, build_ziwei_skeleton

    chart = calculate_ziwei_chart("1990-01-04", "09:30", "male")
    for text in (build_ziwei_skeleton(chart), build_user_prompt(chart)):
        assert "묘" in text and "廟" not in text and "庙" not in text


@pytest.mark.parametrize("key", ["main_stars", "borrowed_stars"])
@pytest.mark.parametrize("grade", ["廟", "庙"])
def test_prompt_translates_direct_brightness(key, grade):
    from hermes_ext.harujido.ziwei_deep_prompt import build_user_prompt, build_ziwei_skeleton

    chart = {"ming_gong": {"branch": "子", "is_empty": key == "borrowed_stars",
                           key: [{"star": "紫微", "brightness": grade}]}}
    for text in (build_ziwei_skeleton(chart), build_user_prompt(chart)):
        assert "자미(묘)" in text
        assert "廟" not in text and "庙" not in text
