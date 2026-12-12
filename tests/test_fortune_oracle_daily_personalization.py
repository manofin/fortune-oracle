"""Seeded synthetic adult cohort from the 2026-12-12 daily and D-day audit."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import random
import sys

import pytest

from hermes_ext.fortune_oracle import bazi_runtime
from hermes_ext.fortune_oracle.daily_fortune_engine import _daily_from_chart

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
