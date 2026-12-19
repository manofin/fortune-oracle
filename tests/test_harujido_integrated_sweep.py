"""One live five-engine calculation per shichen and gender, over ten natal year stems."""
from collections import defaultdict
import re

import pytest

from hermes_ext.harujido.integrated_report import POLES, build_integrated_report
from integrated_invariants import QUOTED, SYSTEM, assert_report_grid, record_adapter_facts
from integrated_sihua import NATAL_SIHUA, assert_iztro_sihua

# Each pair lies after its lunar new year. Vary the season within each pair,
# and pin the stem independently of the two astronomy and three calendar engines.
YEARS = (
    (2000, "庚", "03-12", "05-12"), (2001, "辛", "06-13", "08-13"),
    (2002, "壬", "09-14", "11-14"), (2003, "癸", "12-15", "02-15"),
    (2004, "甲", "03-16", "05-16"), (2005, "乙", "06-17", "08-17"),
    (2006, "丙", "09-18", "11-18"), (2007, "丁", "12-19", "02-19"),
    (2008, "戊", "03-20", "05-20"), (2009, "己", "06-21", "08-21"),
    (2000, "庚", "09-22", "11-22"), (2001, "辛", "12-23", "02-23"),
)
LABELS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}


def assert_visible_votes(claims, summary):
    # Short anchor names before this sentence boundary are not a vote attribution.
    _, _, votes = summary["basis_detail"].partition("기준으로 봤어요. ")
    by_method = defaultdict(set)
    for claim in claims:
        by_method[claim["method"]].add(claim["pole"])
    singles = defaultdict(list)
    split = {}
    for method, label in LABELS.items():
        if method not in by_method:
            assert label not in votes, votes
            continue
        assert votes.count(label) == 1, votes
        poles = by_method[method]
        if len(poles) == 1:
            singles[next(iter(poles))].append(method)
        else:
            split[method] = poles

    counts = [int(n) for n in re.findall(r"\((\d+)개\)", votes)]
    assert sorted(counts) == sorted(map(len, singles.values())), votes
    assert sum(counts) + len(split) == len(by_method) <= 5, votes
    for pole, methods in singles.items():
        names = "·".join(LABELS[m] for m in methods)
        group = f"{names}({len(methods)}개)"
        assert re.search(rf"{re.escape(group)}[가-힣 ]*‘{POLES[pole]}’", votes), votes
    for method, poles in split.items():
        tail = votes.partition(LABELS[method])[2]
        clause = re.split(r"\.|" + "|".join(LABELS.values()), tail, maxsplit=1)[0]
        assert set(QUOTED.findall(clause)) == {POLES[p] for p in poles}, votes

    peak = max(map(len, singles.values()), default=0)
    leaders = {p for p, methods in singles.items() if len(methods) == peak}
    assert summary["top_pole"] == (next(iter(leaders)) if peak * 2 > len(by_method) else None)
    words = {2: "두", 3: "세", 4: "네", 5: "다섯"}
    main, _, extra = summary["basis_line"].partition(" · ")
    if summary["top_pole"]:
        assert main == f"{len(by_method)}개 체계 중 {peak}개가 {POLES[summary['top_pole']]}"
        label = POLES[summary["top_pole"]]
        assert summary["headline"] == label
        assert not summary["reading"].endswith("편에 가까워요.")
        counts_by_rank = sorted(counts, reverse=True)
        if len(counts) > 2 and counts_by_rank[1] == counts_by_rank[2]:
            assert summary["mode"] == "solo" and summary["low_pole"] is None
    elif len(leaders) == 1:
        assert summary["mode"] == "divided" and summary["headline"] == "여러 방향"
        assert summary["top_count"] == 0 and not summary["tie_options"]
        assert main.endswith("체계마다 의견이 갈렸어요") and "1순위" not in votes and "그 밖에" not in votes
        assert all(label not in summary["text"] for label in POLES.values())
    elif leaders:
        assert summary["headline"] == "갈림"
        if len(leaders) == 2:
            assert set(QUOTED.findall(summary["reading"])) == {POLES[p] for p in leaders}
            assert summary["reading"].endswith("오가는 편이에요.")
        else:
            assert not any(name in summary["reading"] for name in POLES.values())
            assert {p for p, name in POLES.items() if name in summary["basis_line"]} == leaders
        assert "그중 가까운 쪽" not in summary["practice"]
        if len(leaders) < len(singles):
            assert f"각 {peak}표" in main
            for p, methods in singles.items():
                assert (POLES[p] if p in leaders else f"{POLES[p]} {len(methods)}표") in main
        else:
            assert main == f"{len(by_method)}개 체계에서 {words[len(leaders)]} 방향에 {peak}표씩"
    else:
        extra = main
    assert extra.count("집계 제외") == len(split)
    for method, poles in split.items():
        assert re.search(rf"{LABELS[method]}[은는] {words[len(poles)]} 방향", extra)
    tied = leaders if len(leaders) > 1 else set()
    assert {o["pole"]: o["systems"] for o in summary["tie_options"]} == {
        p: [SYSTEM[m] for m in singles[p]] for p in tied
    }


def assert_live_report(result):
    assert_report_grid(result)  # Includes the narrative and banned-word checks on all generated text.
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    for theme in result["themes"]:
        chapter = chapters[theme["id"]]
        core = chapter["paragraph_blocks"][0]
        assert_visible_votes(theme["claims"], core)
        assert chapter["question"] == f"{theme['title']}: {core['headline']}"
        prefix = core["headline"] + " · " if core["mode"] == "tie" else ""
        assert theme["summary"] == prefix + core["basis_line"]
        if core["mode"] == "divided":
            assert "5개 중 2개가" not in result["lead"]["analogy"]
            assert all(f"{theme['title']}: {theme['title']}" not in line for line in result["summary"])
            assert not any(c["role"] in {"majority", "minority"} for c in chapter["paragraph_blocks"])
        cards = chapter["paragraph_blocks"][1:]
        rows = chapter["why"]["positions"]
        boundary = len(rows) - chapter["why_split_count"]
        for card in cards:
            name = next(LABELS[m] for m, system in SYSTEM.items() if system == card["system"])
            if card["role"] == "split":
                assert not any(row.startswith(name) for row in rows[:boundary])
                assert any(row.startswith(name) for row in rows[boundary:])
            else:
                assert sum(row.startswith(name) for row in rows[:boundary]) == 1
        assert boundary == sum(b["role"] != "split" for b in cards)


@pytest.mark.parametrize("gender", ["female", "male"])
@pytest.mark.parametrize("shichen", range(12), ids=list("子丑寅卯辰巳午未申酉戌亥"))
def test_live_twenty_cells(shichen, gender):
    assert {stem for _, stem, _, _ in YEARS} == set(NATAL_SIHUA)
    year, stem, first, second = YEARS[shichen]
    day = first if gender == "female" else second
    profile = dict(birth_date=f"{year}-{day}", birth_time=f"{shichen * 2:02}:30", gender=gender,
                   timezone="Asia/Seoul", latitude=36.0, longitude=127.0)
    result = build_integrated_report(profile)
    assert_live_report(result)
    assert_iztro_sihua(stem, result)
    if year == 2002 and gender == "female":
        evidence = [e["id"] for e in result["evidence"]]
        assert any(e.startswith("ziwei.borrowed_ming_") for e in evidence)
        assert sum(e.startswith("bazi.elements_") for e in evidence) > 1


@pytest.mark.parametrize("day,clock,anchor,expected", [
    ("2000-03-20", "07:34", "western.sun", "열대황도 물고기자리 29.99…°"),
    ("2000-04-11", "16:44", "vedic.moon", "항성황도 Mithuna 29.99…°"),
])
def test_live_sign_cusps(day, clock, anchor, expected):
    result = build_integrated_report(dict(birth_date=day, birth_time=clock, gender="male",
                                          timezone="UTC", latitude=0.0, longitude=0.0))
    assert_live_report(result)
    assert_iztro_sihua("庚", result)
    assert next(e["value"] for e in result["evidence"] if e["id"] == anchor) == expected


@pytest.mark.parametrize("clock,term,year,month", [
    ("03:20", "大寒", "癸卯", "乙丑"), ("03:35", "立春", "甲辰", "丙寅"),
])
def test_lichun_crossing_in_new_york(monkeypatch, clock, term, year, month):
    cards = record_adapter_facts(monkeypatch)
    result = build_integrated_report(dict(birth_date="2024-02-04", birth_time=clock, gender="female",
                                          timezone="America/New_York", latitude=40.7, longitude=-74.0))
    assert_live_report(result)
    assert_iztro_sihua("癸", result)  # Still before the lunar new year on both sides of 立春.
    assert cards["bazi"]["eight_char"] == dict(year=year, month=month, day="戊戌", time="甲寅")
    assert cards["qimen"]["four_pillars"] == dict(year=year, month=month, day="戊戌", hour="甲寅")
    assert cards["qimen"]["jie_qi"] == term


def test_true_solar_bazi_and_civil_qimen_either_side_of_midnight(monkeypatch):
    cards = record_adapter_facts(monkeypatch)
    result = build_integrated_report(dict(birth_date="2024-02-10", birth_time="00:10", gender="male",
                                          timezone="Asia/Seoul", latitude=36.0, longitude=126.98,
                                          use_true_solar_time=True, solar_longitude=126.98))
    assert_live_report(result)
    assert_iztro_sihua("甲", result)
    assert cards["bazi"]["time_basis"]["true_solar_time"] is True
    assert cards["bazi"]["eight_char"]["day"] == "癸卯"
    assert cards["qimen"]["four_pillars_source"] == "local-civil"
    assert cards["qimen"]["four_pillars"]["day"] == "甲辰"


def test_split_ziwei_leaves_a_two_two_work_tie(monkeypatch):
    cards = record_adapter_facts(monkeypatch)
    result = build_integrated_report(dict(birth_date="1985-01-23", birth_time="12:00", gender="male",
                                          timezone="Asia/Seoul", latitude=37.5665, longitude=126.978))
    assert_live_report(result)
    assert_iztro_sihua("甲", result)
    assert cards["bazi"]["eight_char"] == dict(year="甲子", month="丁丑", day="壬戌", time="丙午")
    work = result["chapters"][3]["paragraph_blocks"][0]
    assert work["mode"] == "tie"
    assert "사주·서양 점성술(2개)의 ‘꾸준함’, 베딕 점성술·기문둔갑(2개)의 ‘유연함’" in work["basis_detail"]
    assert "자미두수는 ‘꾸준함’과 ‘유연함’ 두 방향에 걸쳐 어느 쪽에도 표를 더하지 않았어요." in work["basis_detail"]
    vedic = next(b for b in result["chapters"][5]["paragraph_blocks"] if b["system"] == "vedic")
    assert "기질에서는 달의 라시를 해석할 때 산책로가 공사 중이면 평소 걷던 길 대신 강변을 택하는지 확인해요." in vedic["text"]
