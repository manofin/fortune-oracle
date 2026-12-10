"""Issue #20: chapter 01 of the paid reading is its own text, inside the free boundary.

* It differs from the free reading's first chapter (and shares no sentence with the
  free integrated report or today's free reading).
* It is a function of the projected free chart only: the same values the free
  ``/api/chart`` response already carries, nothing the boundary removed.
* Missing calculations are named instead of silently shrinking the chapter.
"""
from datetime import datetime, timezone
import re

import pytest

import test_fortune_oracle_web  # noqa: F401  (puts plugins/ and web/ on sys.path)
from fortune_web import premium_intro, service

NOW = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
PROFILE = {"birth_date": "1990-05-17", "birth_time": "12:30", "gender": "female",
           "timezone": "Asia/Seoul", "birth_calendar": "solar"}


def sentences(text):
    return {part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if len(part.strip()) > 12}


def intro_text(intro):
    return "\n".join(intro["paragraphs"] + [intro["basis"]])


def test_chapter_one_differs_from_the_free_reading():
    chart = service.chart(PROFILE, NOW)
    intro = chart["premium_intro"]
    assert intro["status"] == "ready" and intro["rule_version"] == "premium-intro-v1"
    report = service.integrated(PROFILE)
    first = report["chapters"][0]
    free_first = "\n".join(first["paragraphs"] + [first["closing"]])
    assert intro["paragraphs"] != first["paragraphs"]
    assert not sentences(intro_text(intro)) & sentences(free_first)
    # No sentence of chapter 01 is already in the free integrated report or today's reading.
    daily = service.daily(PROFILE, "today", NOW)
    free_texts = [report["text"], daily.get("text", "")]
    for free in free_texts:
        assert not sentences(intro_text(intro)) & sentences(free)


def test_chapter_one_is_built_only_from_the_projected_free_chart():
    chart = service.chart(PROFILE, NOW)
    assert chart["premium_intro"] == premium_intro.build(chart["dayun"], chart["seun"], chart["ziwei"])
    cycle, = chart["dayun"]["cycles"]
    month, = chart["seun"]["months"]
    ming, = chart["ziwei"]["palaces"]
    text = intro_text(chart["premium_intro"])
    for value in (cycle["pillar"], f"{cycle['start_year']}~{cycle['end_year']}년", chart["seun"]["seun"]["pillar"],
                  month["pillar"], month["label"], ming["ganzhi_korean"], ming["reading"]):
        assert value in text, value


def test_chapter_one_cannot_quote_what_the_boundary_removed(monkeypatch):
    # Every full engine report grows a private field; the chapter must not see it.
    original = {name: getattr(service, f"build_{name}_report") for name in ("dayun", "seun", "ziwei")}
    captured = {}

    def wrap(name):
        def build(*args, **kwargs):
            report = original[name](*args, **kwargs)
            captured[name] = report
            report["private_marker"] = "PRIVATE-ENGINE-TEXT"
            for row in report.get("cycles", []) + report.get("months", []) + report.get("palaces", []):
                row["interpretation"] = "PRIVATE-INTERPRETATION"
            return report
        return build

    for name in original:
        monkeypatch.setattr(service, f"build_{name}_report", wrap(name))
    chart = service.chart(PROFILE, NOW)
    text = intro_text(chart["premium_intro"])
    assert "PRIVATE" not in text
    current = chart["dayun"]["current_index"]
    for cycle in captured["dayun"]["cycles"]:
        if cycle["index"] != current:
            assert f"{cycle['start_year']}~{cycle['end_year']}년" not in text
    for month in captured["seun"]["months"]:
        if month["index"] != chart["seun"]["current_month_index"]:
            assert f"{month['start_date'].replace('-', '.')}~" not in text
    for palace in captured["ziwei"]["palaces"]:
        if palace["id"] != "ming" and palace.get("reading"):
            assert palace["reading"] not in text


def test_unknown_birth_time_names_what_was_left_out():
    chart = service.chart({**PROFILE, "birth_time": None}, NOW)
    intro = chart["premium_intro"]
    assert intro["status"] == "ready"
    assert "명궁은 계산값이 없어 이 장에서 뺐습니다." in intro["basis"]
    assert not any("명궁은" in paragraph and "주성" in paragraph for paragraph in intro["paragraphs"])
    if not chart["dayun"]["cycles"]:
        assert "대운은 계산값이 없어 이 장에서 뺐습니다." in intro["basis"]
        assert not any("대운 구간입니다" in paragraph for paragraph in intro["paragraphs"])


def test_empty_ming_palace_is_stated_without_borrowed_stars():
    chart = service.chart({**PROFILE, "birth_date": "1990-05-07", "birth_time": "09:30"}, NOW)
    ming, = chart["ziwei"]["palaces"]
    assert ming["is_empty"] is True
    intro = chart["premium_intro"]
    assert any("주성이 없는 공궁입니다." in paragraph for paragraph in intro["paragraphs"])
    assert "명궁 풀이 외의" not in intro["basis"] and "영역별 해석은 2장부터" in intro["basis"]


@pytest.mark.parametrize("reports", [
    (None, None, None),
    ({"status": "unavailable"}, {"status": "unavailable"}, {"status": "unavailable"}),
    ({"status": "ready", "cycles": []}, {"status": "ready", "seun": None, "months": []},
     {"status": "ready", "palaces": []}),
])
def test_no_period_values_returns_an_unavailable_chapter(reports):
    intro = premium_intro.build(*reports)
    assert intro["status"] == "unavailable" and intro["paragraphs"] == [] and intro["reason"]


def test_partial_values_keep_the_closing_and_name_the_omissions():
    chart = service.chart(PROFILE, NOW)
    intro = premium_intro.build(None, chart["seun"], None)
    assert intro["status"] == "ready" and len(intro["paragraphs"]) == 2
    assert intro["paragraphs"][-1] == premium_intro.CLOSING
    assert "대운은 계산값이 없어" in intro["basis"] and "명궁은 계산값이 없어" in intro["basis"]
