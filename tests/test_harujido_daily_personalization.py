"""Seeded synthetic adult cohort from the 2026-12-12 daily and D-day audit."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import random
import sys

import pytest
from fontTools.ttLib import TTFont

from _harujido_copy import ACCIDENT, check_copy

from hermes_ext.harujido import bazi_runtime
from hermes_ext.harujido.daily_fortune_engine import (
    _BRANCHES,
    _BRANCH_FOCUS,
    _STEM_PRACTICE,
    _daily_from_chart,
    _daily_practice,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import service

NOW = datetime(2026, 12, 12, 3, tzinfo=timezone.utc)
TARGET = NOW.date()
BANNED = ("반드시", "틀림없", "보장됩니다", "확실히", "불운", "재앙", "질병",
          "치료", "위험", "운명", "대박", "예언", "적중", "읽습니다")


@pytest.fixture(scope="module")
def profiles():
    rng = random.Random(12122026)
    start = date(1960, 1, 1)
    offsets = rng.sample(range((date(2005, 1, 1) - start).days), 240)
    return [service.validate_birth({
        "birth_date": (start + timedelta(days=n)).isoformat(),
        "birth_time": f"{rng.randrange(24):02d}:{rng.randrange(60):02d}",
        "gender": ("female", "male")[i % 2], "timezone": "Asia/Seoul",
    }) for i, n in enumerate(offsets)]


def visible(reading):
    words = tuple(reading["keywords"])
    assert len(set(words)) == len(words) == 3
    assert all(not ACCIDENT.search(keyword) and not any(word in keyword for word in BANNED) for keyword in words)
    return (words, *section_texts(reading["sections"]))


def section_texts(sections):
    parts = tuple(sections[key]["text"] for key in ("theme", "action", "caution"))
    for part in parts:
        assert part.endswith("요.") and not ACCIDENT.search(part) and not any(word in part for word in BANNED)
    return parts


def test_december_scores_vary_across_charts_and_within_each_month(profiles):
    dates = [date(2026, 12, day) for day in range(1, 32)]
    months = []
    with bazi_runtime.reuse_runtime():
        for profile in profiles[:24]:
            chart = service.calculate_bazi_from_profile(profile)
            scores = [_daily_from_chart(profile, chart, day, "종합")["score"] for day in dates]
            months.append(scores)
            assert scores[:12] != scores[12:24]
            assert len(set(scores)) >= 12
            assert max(scores) - min(scores) > 12
            # Slide a five-point window across all scores, including bucket boundaries.
            tenths = [round(score * 10) for score in scores]
            assert max(sum(low <= value < low + 50 for value in tenths) for low in tenths) <= 15

    for day, same_day in zip(dates, zip(*months)):
        assert len(set(same_day)) >= 12, day


def test_pinned_daily_and_scenario_determinism():
    profile = service.validate_birth({
        "birth_date": "1990-05-17", "birth_time": "12:30", "gender": "male", "timezone": "Asia/Seoul",
    })
    expected = {
        "today": (
            44.8, ["관심", "배움", "마무리"],
            "답이 막히면 다른 분야에서 닮은 문제를 찾아요. 전에 써 본 방법은 그때의 결과도 짚어요.",
            "닮은 사례가 있다면 풀이 순서를 따라가 보세요. 다시 써 볼 방법을 골라 두세요.",
            "같은 방법을 쓰기 전에 조건이 다른 곳부터 살펴보세요.",
        ),
        "meeting": (
            44.8, ["관심", "배움", "마무리"],
            "“또 보자”가 다시 만나자는 뜻인지, 헤어질 때 건넨 인사인지 헷갈릴 때가 있어요.",
            "다시 만나자는 뜻인지 알고 싶다면 “다음에 언제 볼까요?” 하고 물어보세요.",
            "풀이 점수로 상대의 마음이나 만남의 결과를 단정하지 말고, 상대의 뜻은 대화로 확인하세요.",
        ),
        "exam": (
            44.8, ["관심", "배움", "마무리"],
            "익숙한 문제도 조건 하나를 바꾸면 같은 풀이가 어디까지 통하는지 보여요.",
            "원래 풀이에서 처음으로 막히는 줄을 짚고 이유를 말해 보세요.",
            "풀이 점수로 시험 결과를 예상하거나, 준비 계획을 무리하게 바꾸지 마세요.",
        ),
    }
    for mode, golden in expected.items():
        if mode == "today":
            first, second = [service.daily(profile, "today", now=NOW) for _ in range(2)]
        else:
            payload = {"date": "2026-12-12", "scenario": mode}
            first, second = [service.dated_reading(profile, payload, now=NOW) for _ in range(2)]
        assert first == second, mode
        assert first["computed"], mode
        reading = first["reading"]
        actual = (reading["score"], reading["keywords"], *section_texts(first["sections"]))
        assert actual == golden, mode


@pytest.mark.parametrize("phrase", ["할수록", "가다 보면", "기운", "흐름", "호흡", "마음", "불안", "부담",
                                    "사고수", "교통사고", "좋은 날이에요", "15분"])
def test_copy_guard_rejects_filler_and_predictions(phrase):
    with pytest.raises(AssertionError):
        check_copy(phrase)


def test_daily_and_dday_copy_inventory():
    assert len(_STEM_PRACTICE) == 10 and len(_BRANCH_FOCUS) == 8
    lines = [theme for theme, _, _ in _STEM_PRACTICE.values()]
    lines.extend(focus for _, variants in _BRANCH_FOCUS.values() for focus in variants)
    assert all("세요" not in theme for theme in lines)
    for scenario in ("meeting", "exam"):
        entries = service.SCENARIO_PRACTICES[scenario]
        assert entries.keys() == _STEM_PRACTICE.keys()
        for theme, action in entries.values():
            lines.extend((theme, action))
    assert len(lines) == len(set(lines)) == 66
    for line in lines:
        check_copy(line)
        assert line.endswith("요.") and line.count(".") == 1, line
        assert not any(word in line for word in BANNED), line


def test_every_daily_theme_has_two_distinct_sentences_in_the_core_font():
    font_path = Path(__file__).resolve().parents[1] / "web/harujido_web/static/fonts/pretendard-core.woff2"
    with TTFont(font_path) as font:
        core_characters = set(map(chr, font.getBestCmap()))

    branch_cases = {
        **{key: (("갑자", "인", key, ""), ("을묘", "해", key, ""))
           for key in ("same", "output", "input", "pressure", "wealth")},
        "육충": (("갑자", "오", "same", ""), ("을묘", "유", "same", "")),
        "육합": (("을축", "자", "same", ""), ("갑자", "축", "same", "")),
        "삼합": (("갑자", "신", "same", "무진"), ("을묘", "해", "same", "기미")),
    }
    themes = {}
    for stem in "갑을병정무기경신임계":
        for key, cases in branch_cases.items():
            for natal, branch, relation, hour in cases:
                practice = _daily_practice(natal, stem + branch, relation, hour=hour)
                theme = practice.theme
                polarity = _BRANCHES.index(branch) % 2
                pair = (practice.ten_god, key, polarity)
                assert theme.count(".") == 2, (pair, theme)
                first, second = theme.split(". ")
                assert first.endswith("요") and second.endswith("요."), (pair, theme)
                assert first.split()[-1] != second[:-1].split()[-1], (pair, theme)
                focus = _BRANCH_FOCUS[key][1][polarity]
                assert theme == f"{_STEM_PRACTICE[practice.ten_god][0]} {focus}", pair
                assert not any(word in theme for word in BANNED), (pair, theme)
                assert not (missing := set(theme) - core_characters), (pair, missing)
                themes[pair] = theme
    assert set(themes) == {(god, key, p) for god in _STEM_PRACTICE for key in _BRANCH_FOCUS for p in (0, 1)}
    assert len(set(themes.values())) == 160


@pytest.mark.parametrize(
    "natal_day,daily_pillar,progress_detail",
    [("임자", "무인", "어디까지 마쳤는지"), ("계해", "기묘", "아직 끝내지 못한 일")],
    ids=["yang", "yin"],
)
def test_pressure_stem_output_action_adds_progress_without_repeating_reply_time(
    natal_day, daily_pillar, progress_detail,
):
    practice = _daily_practice(natal_day, daily_pillar, "output")
    assert practice.ten_god == "편관" and not practice.natal_relation
    task, follow_up = practice.action.split(". ")
    assert "답할 시각" in task
    assert progress_detail in follow_up
    assert "시각" not in follow_up


def test_rolling_week_and_consecutive_days_vary_across_synthetic_profiles():
    inputs = (
        ("1990-05-17", "12:30", "male"),
        ("1992-08-14", "10:30", "male"),
        ("1988-11-28", "19:10", "female"),
        ("1996-03-21", "", "female"),
    )
    with bazi_runtime.reuse_runtime():
        for day, clock, gender in inputs:
            profile = service.validate_birth({
                "birth_date": day, "birth_time": clock, "gender": gender, "timezone": "Asia/Seoul",
            })
            chart = service.calculate_bazi_from_profile(profile)
            series = [visible(_daily_from_chart(profile, chart, TARGET + timedelta(days=offset), "종합"))[1:]
                      for offset in range(30)]
            for blocks in zip(*series):
                for start in range(len(blocks) - 6):
                    assert len(set(blocks[start:start + 7])) == 7, (day, start, blocks[start:start + 7])
            # Theme and action contain the practice only. Safety sentences belong to caution.
            sentences = [set(" ".join(row[:2]).removesuffix(".").split(". ")) for row in series]
            for offset, (first, second) in enumerate(zip(sentences, sentences[1:])):
                assert first.isdisjoint(second), (day, offset, first & second)


def test_seeded_daily_cohort(profiles):
    pairs, readings = set(), set()
    changed_hours = visible_changes = repeats = series_repeats = 0
    with bazi_runtime.reuse_runtime():
        for i, profile in enumerate(profiles):
            hour, minutes = profile["birth_time"].split(":")
            shifted = {**profile, "birth_time": f"{(int(hour) + 8) % 24:02d}:{minutes}"}
            chart, other = (service.calculate_bazi_from_profile(p) for p in (profile, shifted))
            today = visible(_daily_from_chart(profile, chart, TARGET, "종합"))
            later = visible(_daily_from_chart(shifted, other, TARGET, "종합"))
            pairs.add(today[0][:2])
            readings.add(today)
            if chart.eight_char["time"] != other.eight_char["time"]:
                changed_hours += 1
                visible_changes += today[:3] != later[:3]
            ten_days = _daily_from_chart(profile, chart, TARGET + timedelta(days=10), "종합")
            repeats += today[1] == ten_days["sections"]["theme"]["text"]
            if i < 12:
                series = [visible(_daily_from_chart(profile, chart, TARGET + timedelta(days=d), "종합"))[1]
                          for d in range(30)]
                series_repeats += sum(a == b for a, b in zip(series, series[10:]))
    assert len(pairs) >= 8 and len(readings) >= 50
    assert changed_hours == 240 and visible_changes >= changed_hours // 2
    assert repeats < 120 and series_repeats < 120


@pytest.mark.parametrize("scenario", ["meeting", "exam"])
def test_seeded_scenario_cohorts(profiles, scenario):
    # The live audit used 12 people x 10 days. Also compare 120 people on one date.
    cohorts = ([(p, d) for p in profiles[:12] for d in range(10)], [(p, 0) for p in profiles[:120]])
    with bazi_runtime.reuse_runtime():
        for cohort in cohorts:
            themes, actions = set(), set()
            for profile, offset in cohort:
                target = TARGET + timedelta(days=offset)
                result = service.dated_reading(profile, {"date": target.isoformat(), "scenario": scenario}, now=NOW)
                assert result["computed"]
                theme, action, caution = section_texts(result["sections"])
                assert all(term not in result["text"] for term in ("고정 지출", "매달 나가는 반복 비용", "정기 결제"))
                assert caution == service.SCENARIO_CAUTIONS[scenario]
                themes.add(theme)
                actions.add(action)
            assert len(themes) == len(actions) == 10


def test_birth_clock_changes_within_one_pillar_preserve_visible_copy(profiles):
    # A minute within a pillar and repeated date-only input both preserve the reading.
    for times in (("09:40", "09:41"), ("", "")):
        with bazi_runtime.reuse_runtime():
            profiles_at_time = [{**profiles[0], "birth_time": t} for t in times]
            a, b = [service.daily(p, "today", now=NOW) for p in profiles_at_time]
        assert a["computed"] and b["computed"]
        assert visible(a["reading"]) == visible(b["reading"])
