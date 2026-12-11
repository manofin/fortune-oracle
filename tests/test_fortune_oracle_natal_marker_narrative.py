"""Editorial and evidence contracts for the free marker reading."""
from itertools import combinations
import re

import pytest

from hermes_ext.fortune_oracle import natal_marker_narrative as narrative
from hermes_ext.fortune_oracle.natal_markers import evaluate_natal_markers


BANNED = ("불행", "재앙", "사고", "파산", "이혼", "질병", "단명", "흉살", "액운", "화근", "비극", "파국",
          "저주", "흉하", "해롭", "불길", "위험하", "고통", "불안", "신경쇠약", "우울", "귀신", "병들",
          "다친", "망한", "망할", "큰일", "반드시", "무조건", "확실히", "틀림없", "적중", "예언", "운명",
          "전통 풀이에서", "돌아보는 소재", "읽습니다", "합니다", "습니다")
ACTION = re.compile(r"(?:보세요|주세요|쉬어 가세요|하면 좋아요|도움이 돼요)\.$")


def calm(text):
    assert not any(word in text for word in BANNED), text


def test_each_v4_rule_has_one_group_and_a_distinct_two_sentence_reading():
    expected = {rule["id"] for rule in evaluate_natal_markers({})["rules"]}
    mapped = [key for catalog in narrative.READINGS.values() for key in catalog]
    assert len(expected) == len(mapped) == 34
    assert set(mapped) == expected
    for _, scene in narrative.AREAS.values():
        readings = [template.format(scene=scene) for catalog in narrative.READINGS.values()
                    for template in catalog.values()]
        assert len(set(readings)) == len(expected)
        for reading in readings:
            calm(reading)
            first, action = reading.split(". ")
            assert first.endswith("요") and ACTION.search(action) and scene in reading


@pytest.mark.parametrize("keys", [keys for n in range(4) for keys in combinations(narrative.TITLES, n)])
def test_lead_and_closing_for_every_set_of_buckets(keys):
    groups = [{"id": key, "items": [{"label": f"{key}{i}"} for i in range(5)]} for key in keys]
    lead = narrative.bucket_lead(groups)
    closing = narrative.action_closing(groups)
    calm(lead)
    calm(closing)
    assert ACTION.search(closing)
    assert ("아직 없어요" in lead) == (not keys)
    for key in keys:
        assert all((f"{key}{i}" in lead) == (i < 3) for i in range(5))
    priority = next((key for key in ("caution", "expression", "nobles") if key in keys), None)
    assert closing == narrative.CLOSINGS.get(priority, "오늘 편안했던 순간 하나를 떠올려 보세요.")


@pytest.mark.parametrize("pos", narrative.AREAS)
def test_each_dominant_pillar(pos):
    focus = narrative.pillar_focus({pos: 3, **{p: 1 for p in narrative.AREAS if p != pos}}, narrative.AREAS)
    calm(focus)
    assert focus == narrative.AREAS[pos][0] + "에 표시가 모여 있어요."


@pytest.mark.parametrize("counts,available,expected", [
    ({}, [], "지금은 확인할 수 있는 기둥이 없어요."),
    ({}, list(narrative.AREAS), "특정 자리에 모인 표시는 없어요."),
    (dict(year=2, day=2), list(narrative.AREAS),
     "초년·집안 자리(년주)와 나 자신·가까운 관계 자리(일주)에 표시가 모여 있어요."),
    (dict.fromkeys(narrative.AREAS, 2), list(narrative.AREAS), "확인된 자리마다 표시가 고르게 보여요."),
    ({"month": 2}, ["year", "month", "day"], "시주를 알 수 없어 확인된 자리만 살폈어요. 일터·사회 자리(월주)에 표시가 모여 있어요."),
    ({}, ["time"], "확인된 자리만 살폈어요."),
])
def test_pillar_focus_coverage_and_ties(counts, available, expected):
    result = narrative.pillar_focus(counts, available)
    calm(result)
    assert result == expected


@pytest.mark.parametrize("pillars,text", [
    (dict(year="庚午", month="辛巳", day="己丑", time="戊辰"),
     "도움을 주고받는 실마리는 천을귀인·태극귀인·문곡귀인에서 찾아볼 수 있어요. "
     "감각을 살리고 표현하는 쪽에는 도화·장성살·현침살 표시가 있어요. 관계와 생활 리듬을 돌아볼 단서는 원진·귀문관살·천살에서 보여요. "
     "초년·집안 자리(년주)에 표시가 모여 있어요. 오늘 나눌 대화 하나를 골라 상대의 말을 끝까지 들어 보세요."),
    (dict(day="庚子"), "감각을 살리고 표현하는 쪽에는 도화 표시가 있어요. 시주를 알 수 없어 확인된 자리만 살폈어요. "
     "나 자신·가까운 관계 자리(일주)에 표시가 모여 있어요. 지금 떠오른 생각을 내 방식으로 짧게 표현해 보세요."),
    ({}, "확인한 자리에서 읽을 신살이나 귀인은 아직 없어요. 지금은 확인할 수 있는 기둥이 없어요. 오늘 편안했던 순간 하나를 떠올려 보세요."),
])
def test_chart_summary_fixtures(pillars, text):
    result = narrative.build_natal_marker_reading(evaluate_natal_markers(pillars))
    summary = result["summary"]
    calm(summary["headline"])
    calm(summary["text"])
    assert summary["text"] == text == " ".join(summary["parts"].values())
    assert all(g["items"] for g in result["groups"])
    ids = [g["id"] for g in result["groups"]]
    assert ids == [key for key in ("nobles", "expression", "caution") if key in ids]


def test_dohwa_combines_all_four_aliases_and_their_distinct_hit_positions():
    markers = evaluate_natal_markers(dict(year="庚午", month="乙卯", day="庚午", time="乙酉"))
    assert all(r["status"] == "detected" for r in markers["rules"] if r["id"] in narrative.DOHWA)
    groups = narrative.build_natal_marker_reading(markers)["groups"]
    expression = next(g for g in groups if g["id"] == "expression")
    card, = [i for i in expression["items"] if i["label"] == "도화"]
    assert card["id"] == "dohwa"
    assert card["pillar_label"] == " · ".join(area for area, _ in narrative.AREAS.values())
