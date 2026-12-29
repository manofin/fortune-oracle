"""Structured Korean display contracts; existing text remains a stable fallback."""
from copy import deepcopy
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hermes_ext.harujido import daily_fortune_engine as engine
from hermes_ext.harujido.localization import localize_daily

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "web"))
from harujido_web import service

PROFILE = {"birth_date": "1990-01-01"}
TARGET = date(2026, 10, 3)
NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)

# Frozen text from the pre-sections implementation (6b892e5), synthetic chart.
LEGACY_LINES = [
    "종합 운세 · 66점 — 순풍",
    "이날의 해석: 쓸 수 있는 자원과 맡을 책임을 살피는 주제로 읽습니다.",
    "실천 제안: 지출이나 약속을 앞두고 있다면 조건 하나를 확인해 보세요.",
    "주의할 점: 금전적 이익이나 손실을 예고하는 뜻은 아니니 중요한 결정은 실제 정보로 판단하세요.",
    "해석 근거: 일간(나를 나타내는 기준) 목 · 일진 경술의 지지(날짜의 아래 글자) 토. "
    "내 오행이 날짜의 오행을 제어하는 관계이므로, 자원과 책임을 점검하는 주제로 읽습니다.",
    "점수 근거: 계산된 오행 수는 목 3 · 화 2 · 토 1 · 금 0 · 수 2입니다. 개수가 적은 순서로 두 오행을 선택하고, "
    "같은 개수일 때는 목·화·토·금·수 순서를 따릅니다.",
    "이 점수 규칙에서 선택한 오행은 금·토입니다. 해당 날짜의 오행(토)이 포함되어 가점됩니다. 정밀한 용신 분석은 아닙니다.",
    "2026-10-03의 키워드는 안정 · 묵묵함 · 시작입니다.",
    "대운 보정 미적용: 계산 결과에서 이 날짜에 적용할 대운 구간을 확인하지 못했습니다.",
]
LEGACY_DISCLAIMER = (
    "해석의 한계: 점수와 조언은 경험적 해석이며 예측 확률이 아닙니다. 실제 성격·상황이나 미래를 확인한 결과가 아닙니다. "
    "이 운세는 오락과 자기성찰용이며 의학, 투자, 법률 결정을 지시하지 않습니다."
)
# Freeze the personalized copy and the daily stem, branch and cycle evidence.
REVIEWED_LINES = [*LEGACY_LINES]
REVIEWED_LINES[0] = "종합 운세 · 59점 — 평온"
REVIEWED_LINES[1:5] = [
    "이날의 해석: 급한 요청을 받으면 마감부터 물어요. 들인 시간과 비용도 예상과 맞춰 봐요.",
    "실천 제안: 기다리는 사람이 있다면 답할 시각을 알려 주세요. 시간·비용의 한도도 정하세요.",
    # The 편관 caution stays; the money safety line is appended, never substituted.
    "주의할 점: 내 일정을 보기 전에 맡겠다고 답하지 마세요. "
    "점수와 상관없이 이익을 보장하지 않습니다. 중요한 결정은 실제 조건을 보고 정하세요.",
    # Issue #20: the legacy calculation facts are kept verbatim as a prefix;
    # the relation sentence is rewritten in plain 해요체 (no "~로 읽습니다"),
    # and the ten-god and branch-relation basis for the action is appended.
    LEGACY_LINES[4].split(". ")[0] + ". "
    "내 오행이 날짜의 오행을 제어하는 상극 관계예요. "
    "일진 천간 경의 십신(편관)과 지지(술)를 봤어요. 셋째 키워드는 일지 자 기준이에요.",
]
REVIEWED_LINES[5] = (
    "점수 근거: 계산된 오행 수는 목 3 · 화 2 · 토 1 · 금 0 · 수 2입니다. "
    "적은 순으로 고른 두 오행은 금·토입니다. 같은 개수일 때는 목·화·토·금·수 순입니다."
)
REVIEWED_LINES[6] = (
    "일간과의 관계로 일진 천간 경(금) -8점, 지지 술(토) -1점, "
    "금·토 포함 여부로 천간 +4점, 지지 +8점을 매겼습니다. 정밀한 용신 분석은 아닙니다."
)
REVIEWED_LINES[7] = "2026-10-03의 키워드는 결단 · 묵묵함 · 정돈입니다."


def chart(stem="甲", *, basis=None, dayun=None):
    return SimpleNamespace(
        ok=True, eight_char={"year": "庚午", "month": "戊寅", "day": stem + "子"},
        elements={"목": 3, "화": 2, "토": 1, "금": 0, "수": 2},
        dayun=dayun, time_basis=basis or {},
    )


def test_reviewed_copy_preserves_legacy_calculation_evidence_and_web_contract():
    reading = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    assert reading["lines"] == REVIEWED_LINES
    assert reading["lines"][5].split(". ")[0] == LEGACY_LINES[5].split(". ")[0]
    assert reading["lines"][8] == LEGACY_LINES[8]
    assert reading["lines"][4].startswith(LEGACY_LINES[4].split(". ")[0] + ". ")
    assert not any("읽습니다" in line for line in reading["lines"])
    assert reading["disclaimer"] == LEGACY_DISCLAIMER
    assert reading["score"] == 59.2
    with patch("hermes_ext.harujido.bazi_bridge.calculate_bazi_from_profile", return_value=chart()):
        result = service.daily(PROFILE, "today", now=NOW)
    assert result["text"] == "\n".join([
        "계산된 사주·일진을 바탕으로 한 해석입니다.", "2026-10-03 · Asia/Seoul",
        *REVIEWED_LINES, LEGACY_DISCLAIMER,
    ])
    assert result["sections"] == result["reading"]["sections"]
    assert result["sections"] is not result["reading"]["sections"]


@pytest.mark.parametrize("score,korean,english", [
    (31.9, "여유를 두는 날", "Leave more room"),
    (32, "속도 조절", "Pace yourself"),
    (45.9, "속도 조절", "Pace yourself"),
    (46, "평온", "Steady"),
    (61.9, "평온", "Steady"),
    (62, "순풍", "Supportive"),
    (77.9, "순풍", "Supportive"),
    (78, "힘을 모으는 날", "Focus your energy"),
])
def test_daily_pacing_grade_boundaries(score, korean, english):
    with patch.object(engine, "_score_for", return_value=score):
        reading = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    for result, expected in ((reading, korean), (localize_daily(reading, "en"), english)):
        assert result["grade"] == expected
        assert result["lines"][0].endswith(f" — {expected}")


def test_high_grade_uses_focus_copy_across_daily_kline_and_week():
    from datetime import timedelta
    from hermes_ext.harujido import daily_reading, kline

    with patch.object(engine, "_score_for", return_value=78.0):
        reading = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    assert reading["grade"] == "힘을 모으는 날"
    assert "아주 좋은 날" not in "\n".join(reading["lines"])
    assert " · 78점 — 힘을 모으는 날" in engine.render_daily_channel_text(reading)

    english = localize_daily(reading, "en")
    assert english["grade"] == "Focus your energy"
    assert english["lines"][0] == "Overall · 78/100 — Focus your energy"
    assert "Strong momentum" not in "\n".join(english["lines"])

    prev = {**reading, "date": (TARGET - timedelta(days=1)).isoformat(), "score": 70.0}
    with patch("hermes_ext.harujido.daily_fortune_engine.build_personalized_series", return_value=[prev, reading]):
        for lang, expected in (("ko", "힘을 모으는 날"), ("en", "Focus your energy")):
            candle = kline.build_daily_candle({**PROFILE, "language": lang}, target_date=TARGET)
            assert candle.label.endswith(f" · {expected}")
            summary = kline.summarize_kline([candle], language=lang)
            assert expected in summary
            assert "아주 좋은 날" not in summary and "Strong momentum" not in summary

    series = [{**reading, "date": (TARGET + timedelta(days=i)).isoformat()} for i in range(7)]
    with patch("hermes_ext.harujido.daily_reading.build_personalized_series", return_value=series):
        for lang, expected in (("ko", "힘을 모으는 날"), ("en", "Focus your energy")):
            week = daily_reading.prepare_daily_reading({**PROFILE, "language": lang}, day="week", now=NOW)
            assert f"{TARGET.isoformat()} · 78/100 · {expected}" in week["text"]
            assert "아주 좋은 날" not in week["text"] and "Strong momentum" not in week["text"]


def test_numeric_score_and_grade_cannot_select_daily_prose():
    def reading_at(score):
        with patch.object(engine, "_score_for", return_value=score):
            return engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")

    low, high = reading_at(25.0), reading_at(85.0)
    assert low["grade"] != high["grade"]
    assert low["lines"][0] != high["lines"][0]
    assert low["keywords"] == high["keywords"]
    for key in ("theme", "action", "caution"):
        assert low["sections"][key] == high["sections"][key]


@pytest.mark.parametrize("stem", list("甲丙戊庚壬"))
def test_sections_schema_preserves_each_content_body_once(stem):
    reading = engine._daily_from_chart(PROFILE, chart(stem), TARGET, "종합")
    sections = reading["sections"]
    assert set(sections) == {"schema_version", "theme", "action", "caution", "evidence"}
    assert sections["schema_version"] == 1
    for key, title in (("theme", "이날의 해석"), ("action", "실천 제안"), ("caution", "주의할 점")):
        assert set(sections[key]) == {"title", "text", "qualifier"}
        assert sections[key]["title"] == title and sections[key]["qualifier"] == ""
        assert f"{title}: {sections[key]['text']}" in reading["lines"]
    evidence = {item["id"]: item for item in sections["evidence"]}
    assert set(evidence) == {"relation", "score", "cycle", "limitations"}
    for item in evidence.values():
        assert set(item) == {"id", "title", "paragraphs"}
        assert all(isinstance(text, str) and text for text in item["paragraphs"])
        assert all(not text.startswith(item["title"] + ":") for text in item["paragraphs"])
    bodies = [paragraph for item in evidence.values() for paragraph in item["paragraphs"]]
    assert len(bodies) == len(set(bodies))
    assert reading["lines"][0] in evidence["score"]["paragraphs"]
    keyword_line = f"{reading['date']}의 키워드는 {' · '.join(reading['keywords'])}입니다."
    assert bodies.count(keyword_line) == 1
    assert f"해석의 한계: {evidence['limitations']['paragraphs'][0]}" == reading["disclaimer"]
    assert json.loads(json.dumps(sections, ensure_ascii=False)) == sections


@pytest.mark.parametrize("basis,expected", [
    ({"solar_terms": "birth_instant_utc_plus_8"}, "진태양시 보정은 적용하지 않았습니다"),
    ({"solar_terms": "civil_day_interval_confirmed"}, "시주와 대운은 제외합니다"),
    ({"solar_terms": "date_only_uncertain"}, "절기 경계의 년·월주는 불확실합니다"),
])
def test_time_evidence_keeps_the_complete_uncertainty_notice(basis, expected):
    reading = engine._daily_from_chart(PROFILE, chart(basis={"day_hour": "local_civil_time",
                                                          "true_solar_time": False, **basis}), TARGET, "종합")
    time = next(item for item in reading["sections"]["evidence"] if item["id"] == "time")
    assert expected in "\n".join(time["paragraphs"])
    assert all(paragraph in reading["lines"] for paragraph in time["paragraphs"])


def test_cycle_evidence_preserves_available_cycle_and_adjustment():
    dayun = {"cycles": [{"pillar": "戊寅", "start_year": 2020, "end_year": 2029}]}
    reading = engine._daily_from_chart(PROFILE, chart(dayun=dayun), TARGET, "종합")
    cycle = next(item for item in reading["sections"]["evidence"] if item["id"] == "cycle")
    assert cycle["paragraphs"] == ["절기 기반 대운 戊寅(토) · 연도 구간 2020–2029 · 해석 보정 +1점 (예측 확률이 아님)."]
    assert cycle["paragraphs"][0] in reading["lines"]


def test_display_sections_are_deep_copies_even_without_scenario_overrides():
    reading = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    original = deepcopy(reading)
    display = engine.daily_display_sections(reading)
    display["action"]["text"] = "display edit"
    display["evidence"][0]["paragraphs"].append("display-only paragraph")
    assert reading == original


@pytest.mark.parametrize("scenario", ["general", "exam", "meeting"])
def test_dated_display_sections_match_text_and_leave_raw_reading_unchanged(scenario):
    with patch("hermes_ext.harujido.bazi_bridge.calculate_bazi_from_profile", return_value=chart()):
        daily = service.daily(PROFILE, "today", now=NOW)
        dated = service.dated_reading(PROFILE, {"date": TARGET.isoformat(), "scenario": scenario}, now=NOW)
    assert dated["reading"] == daily["reading"]
    assert dated["reading"]["lines"] == REVIEWED_LINES
    display = dated["sections"]
    assert display["evidence"] == dated["reading"]["sections"]["evidence"]
    for key in ("theme", "action", "caution"):
        section = display[key]
        qualifier = f" ({section['qualifier']})" if section["qualifier"] else ""
        expected = f"{section['title']}{qualifier}: {section['text']}"
        assert dated["text"].count(expected) == 1
    if scenario == "general":
        assert display == dated["reading"]["sections"]
        assert dated["text"] == daily["text"]
    else:
        assert display["action"]["text"] == service.SCENARIO_PRACTICES[scenario][dated["reading"]["ten_god"]][1]
        assert display["caution"]["text"] == service.SCENARIO_CAUTIONS[scenario]
        assert display["action"]["qualifier"] == "선택한 상황에 맞춘 제안 · 별도 점수·성공 확률 아님"
        assert display["caution"]["qualifier"] == "선택한 상황에 맞춘 제안"
        assert dated["reading"]["sections"]["action"]["qualifier"] == ""
        assert dated["reading"]["sections"]["caution"]["qualifier"] == ""


@pytest.mark.parametrize("stem", list("甲丙戊庚壬"))
@pytest.mark.parametrize("scenario", ["exam", "meeting"])
def test_scenario_replacement_cannot_leave_the_base_instruction_in_the_theme(stem, scenario):
    with patch("hermes_ext.harujido.bazi_bridge.calculate_bazi_from_profile", return_value=chart(stem)):
        result = service.dated_reading(PROFILE, {"date": TARGET.isoformat(), "scenario": scenario}, now=NOW)
    base = result["reading"]["sections"]
    display = result["sections"]
    for key in ("theme", "action", "caution"):
        assert base[key]["text"] not in result["text"]
        assert base[key]["text"] not in display["theme"]["text"]
        assert result["text"].count(display[key]["text"]) == 1
    assert display["evidence"] == base["evidence"]


def test_english_translates_personalized_keywords_and_omits_korean_sections():
    korean = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    original = deepcopy(korean)
    english = localize_daily(korean, "en")
    assert "sections" not in english and korean == original
    assert english["lines"] == [
        "Overall · 59/100 — Steady",
        "Day pillar Geng-Xu (Earth) · A useful theme is reviewing resources and responsibilities.",
        "Reflection keywords: decisiveness · steadiness · order.",
        "Ten-year cycle adjustment omitted: required inputs or an applicable cycle are unavailable.",
        "This score is an interpretive index, not a predicted probability.",
    ]
    assert english["disclaimer"] == "For entertainment and self-reflection. Not medical, investment or legal advice."
    with patch("hermes_ext.harujido.bazi_bridge.calculate_bazi_from_profile", return_value=chart()):
        result = service.daily({**PROFILE, "language": "en"}, "today", now=NOW)
    assert "sections" not in result and "sections" not in result["reading"]


def test_failed_and_weekly_readings_have_no_top_level_sections():
    assert "sections" not in service.daily({}, "today", now=NOW)
    with patch("hermes_ext.harujido.bazi_bridge.calculate_bazi_from_profile", return_value=chart()):
        week = service.daily(PROFILE, "week", now=NOW)
    assert week["computed"] and "sections" not in week


def test_display_score_uses_half_up_rounding():
    from datetime import timedelta
    from hermes_ext.harujido import daily_reading, kline

    assert engine._display_score(44.5) == 45
    assert engine._display_score(44.6) == 45
    assert engine._display_score(58.5) == 59
    assert engine._display_score(44.4) == 44
    sample = engine._daily_from_chart(PROFILE, chart(), TARGET, "종합")
    assert " · 59점 — " in engine.render_daily_channel_text({**sample, "score": 58.5})

    candles = [
        kline.FortuneCandle(
            date=TARGET + timedelta(days=i), open=50.0, high=58.5, low=40.0,
            close=58.5 if i == 0 else 50.0, label="보통",
        )
        for i in range(7)
    ]
    for lang in ("ko", "en"):
        summary = kline.summarize_kline(candles, language=lang)
        assert "(59)" in summary and " 59 " in summary and "(58)" not in summary and " 58 " not in summary

    series = [{**sample, "date": (TARGET + timedelta(days=i)).isoformat(), "score": 58.5, "grade": "평온"} for i in range(7)]
    with patch("hermes_ext.harujido.daily_reading.build_personalized_series", return_value=series):
        week = daily_reading.prepare_daily_reading({**PROFILE, "language": "ko"}, day="week", now=NOW)
    assert f"{TARGET.isoformat()} · 59/100 · 평온" in week["text"]
    assert localize_daily({**sample, "score": 58.5}, "en")["lines"][0] == "Overall · 59/100 — Steady"
