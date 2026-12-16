"""Editorial and evidence contracts for the free marker reading."""
from itertools import combinations
import re

import pytest

from _harujido_copy import check_narrative
from hermes_ext.harujido import natal_marker_narrative as narrative
from hermes_ext.harujido.natal_markers import evaluate_natal_markers


BANNED = ("불행", "재앙", "사고", "파산", "이혼", "질병", "단명", "흉살", "액운", "화근", "비극", "파국",
          "저주", "흉하", "해롭", "불길", "위험하", "고통", "불안", "신경쇠약", "우울", "귀신", "병들",
          "다친", "망한", "망할", "큰일", "반드시", "무조건", "확실히", "틀림없", "적중", "예언", "운명",
          "전통 풀이에서", "돌아보는 소재", "읽습니다", "합니다", "습니다", "표시가",
          "기운", "할수록", "마음", "하기 쉬워요", "느껴져요")
ACTION = re.compile(r"(?:보세요|주세요|쉬어 가세요|하면 좋아요|도움이 돼요)\.$")


def calm(text):
    check_narrative(text)
    assert not any(word in text for word in BANNED), text


def test_each_v4_rule_has_one_reading_template():
    expected = {rule["id"] for rule in evaluate_natal_markers({})["rules"]}
    mapped = [key for catalog in narrative.READINGS.values() for key in catalog]
    assert len(expected) == len(mapped) == 34
    assert set(mapped) == expected


@pytest.mark.parametrize("pos", narrative.AREAS)
def test_every_rule_renders_fluently_in_each_pillar(pos):
    _, scene = narrative.AREAS[pos]
    readings = set()
    for rule in evaluate_natal_markers({})["rules"]:
        template = next(catalog[rule["id"]] for catalog in narrative.READINGS.values() if rule["id"] in catalog)
        assert template.startswith("{scene} ") and template.count("{scene}") == 1, rule["id"]
        markers = {
            "rules": [dict(rule, status="detected", evidence=[{"position": pos}])],
            "coverage": {"available_positions": list(narrative.AREAS)},
        }
        result = narrative.build_natal_marker_reading(markers)
        group, = result["groups"]
        card, = group["items"]
        reading = card["reading"]
        calm(reading)
        calm(result["summary"]["text"])
        question, action = reading.split("? ")
        assert question.startswith(scene + " ") and question.endswith("나요")
        assert ACTION.search(action), reading
        readings.add(reading)
    assert len(readings) == 34


@pytest.mark.parametrize("bucket,labels,expected", [
    ("nobles", ["금여"], "금여가 "),
    ("nobles", ["금여", "태극귀인"], "금여·태극귀인이 "),
    ("expression", ["장성살", "도화"], "장성살·도화가 "),
    ("caution", ["월살"], "월살이 "),
])
def test_bucket_lead_particle_follows_the_last_marker(bucket, labels, expected):
    groups = [{"id": bucket, "items": [{"label": label} for label in labels]}]
    assert narrative.bucket_lead(groups).startswith(expected)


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
    assert closing == narrative.CLOSINGS.get(priority, "입력한 출생 정보를 확인해 보세요.")


@pytest.mark.parametrize("pos", narrative.AREAS)
def test_each_dominant_pillar(pos):
    focus = narrative.pillar_focus({pos: 3, **{p: 1 for p in narrative.AREAS if p != pos}}, narrative.AREAS)
    calm(focus)
    assert focus == f"{narrative.AREAS[pos][0]}에서 조건에 맞는 기록이 3건으로 가장 많아요."


@pytest.mark.parametrize("counts,available,expected", [
    ({}, [], "지금은 확인할 수 있는 기둥이 없어요."),
    ({}, list(narrative.AREAS), "두드러지는 자리는 없어요."),
    (dict(year=2, day=2), list(narrative.AREAS),
     "초년·집안 자리(년주)와 나 자신·가까운 관계 자리(일주)에서 조건에 맞는 기록이 각 2건으로 가장 많아요."),
    (dict.fromkeys(narrative.AREAS, 2), list(narrative.AREAS), "확인된 자리마다 조건에 맞는 기록이 2건씩 있어요."),
    ({"month": 2}, ["year", "month", "day"],
     "시주를 알 수 없어 확인된 자리만 살펴봤어요. 일터·사회 자리(월주)에서 조건에 맞는 기록이 2건으로 가장 많아요."),
    ({}, ["time"], "확인된 자리만 살펴봤어요."),
])
def test_pillar_focus_coverage_and_ties(counts, available, expected):
    result = narrative.pillar_focus(counts, available)
    calm(result)
    assert result == expected


@pytest.mark.parametrize("pillars,text", [
    (dict(year="庚午", month="辛巳", day="己丑", time="戊辰"),
     "천을귀인·태극귀인·문곡귀인이 도움과 배움에 관한 귀인으로 나왔어요. "
     "도화·장성살·현침살이 표현과 움직임을 다루는 카드에 있어요. 원진·귀문관살·천살이 관계와 생활 리듬을 살피는 항목이에요. "
     "초년·집안 자리(년주)에서 조건에 맞는 기록이 8건으로 가장 많아요. "
     "아래 카드에서 최근 약속이나 일정과 관련된 질문을 골라 보세요."),
    (dict(day="庚子"), "도화가 표현과 움직임을 다루는 카드에 있어요. 시주를 알 수 없어 확인된 자리만 살펴봤어요. "
     "나 자신·가까운 관계 자리(일주)에서 조건에 맞는 기록을 1건 찾았어요. "
     "아래 카드의 질문에 최근에 한 행동을 예로 들어 답해 보세요."),
    ({}, "확인한 자리에서 읽을 신살이나 귀인은 아직 없어요. 지금은 확인할 수 있는 기둥이 없어요. 입력한 출생 정보를 확인해 보세요."),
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


def test_every_card_has_everyday_title_without_traditional_jargon():
    expected_ids = {"dohwa" if cid in narrative.DOHWA else cid
                    for group in narrative.READINGS.values() for cid in group}
    assert set(narrative.PLAIN_TITLES) == expected_ids
    for cid, title in narrative.PLAIN_TITLES.items():
        calm(title)
        assert len(title) >= 4
    reading = narrative.build_natal_marker_reading(
        evaluate_natal_markers(dict(year="庚午", month="乙卯", day="庚午", time="乙酉"))
    )
    items = [item for group in reading["groups"] for item in group["items"]]
    assert items and all(item["title"] == narrative.PLAIN_TITLES[item["id"]] for item in items)
