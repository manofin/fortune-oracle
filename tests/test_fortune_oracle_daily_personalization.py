"""Seeded synthetic adult cohort from the 2026-12-12 daily and D-day audit."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import random
import sys

import pytest
from fontTools.ttLib import TTFont

from hermes_ext.fortune_oracle import bazi_runtime
from hermes_ext.fortune_oracle.daily_fortune_engine import (
    _BRANCH_FOCUS,
    _STEM_PRACTICE,
    _daily_from_chart,
    _daily_practice,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from fortune_web import service

NOW = datetime(2026, 12, 12, 3, tzinfo=timezone.utc)
TARGET = NOW.date()
BANNED = ("반드시", "틀림없", "보장됩니다", "확실히", "불운", "재앙", "사고", "질병",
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
    assert not any(word in keyword for word in BANNED for keyword in words)
    return (words, *section_texts(reading["sections"]))


def section_texts(sections):
    parts = tuple(sections[key]["text"] for key in ("theme", "action", "caution"))
    for part in parts:
        assert part.endswith("요.") and not any(word in part for word in BANNED)
    return parts


def test_pinned_daily_and_scenario_determinism():
    profile = service.validate_birth({
        "birth_date": "1990-05-17", "birth_time": "12:30", "gender": "male", "timezone": "Asia/Seoul",
    })
    expected = {
        "today": (
            49.8, ["관심", "배움", "마무리"],
            "익숙한 문제를 다른 각도에서 보면 새로운 답이 보여요. 전에 써 본 방법에서도 실마리를 찾을 수 있어요.",
            "막힌 질문이 있다면, 다른 분야의 비슷한 사례를 찾아보세요. 다시 써볼 방법 하나를 골라 두세요.",
            "다른 분야의 방법은 조건이 맞는지 먼저 확인해 보세요.",
        ),
        "meeting": (
            49.8, ["관심", "배움", "마무리"],
            "서로 다르게 본 장면도 만남의 이야깃거리가 돼요.",
            "뜻밖의 대답을 들었다면 어떤 점이 그렇게 느껴졌는지 물어보세요.",
            "풀이 점수로 상대의 마음이나 만남의 결과를 단정하지 말고, 상대의 뜻은 대화로 확인하세요.",
        ),
        "exam": (
            49.8, ["관심", "배움", "마무리"],
            "낯선 질문도 익숙한 예와 연결해 연습할 수 있어요.",
            "어려운 개념이 있다면 다른 예시에 대입해 설명해 보세요.",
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


def test_every_daily_theme_has_two_distinct_sentences_in_the_core_font():
    font_path = Path(__file__).resolve().parents[1] / "web/fortune_web/static/fonts/pretendard-core.woff2"
    with TTFont(font_path) as font:
        core_characters = set(map(chr, font.getBestCmap()))

    # With a 자 day branch, 인 leaves the element relation in place. 오 clashes
    # with 자, 축 combines with it, and 신 with a 진 hour completes a 삼합.
    branch_cases = {
        **{key: ("인", key, "") for key in ("same", "output", "input", "pressure", "wealth")},
        "육충": ("오", "same", ""),
        "육합": ("축", "same", ""),
        "삼합": ("신", "same", "무진"),
    }
    themes = {}
    for stem in "갑을병정무기경신임계":
        for key, (branch, relation, hour) in branch_cases.items():
            practice = _daily_practice(stem + branch, "갑자", relation, hour=hour)
            theme = practice.theme
            pair = (practice.ten_god, key)
            assert theme.count(".") == 2, (pair, theme)
            first, second = theme.split(". ")
            assert first.endswith("요") and second.endswith("요."), (pair, theme)
            assert first.split()[-1] != second[:-1].split()[-1], (pair, theme)
            assert theme == f"{_STEM_PRACTICE[practice.ten_god][0]} {_BRANCH_FOCUS[key][1]}", pair
            assert not any(word in theme for word in BANNED), (pair, theme)
            assert not (missing := set(theme) - core_characters), (pair, missing)
            themes[pair] = theme
    assert set(themes) == {(god, key) for god in _STEM_PRACTICE for key in _BRANCH_FOCUS}
    assert len(set(themes.values())) == 80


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
