"""Regression grid using one Node process for the real iztro adapter."""
import json
from pathlib import Path
import subprocess
import sys

from _harujido_paths import repo_path

sys.path.insert(0, repo_path("plugins"))
from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
from hermes_ext.harujido.ziwei_extras import build_ziwei_palace_extras, build_ziwei_period_overlay
from hermes_ext.harujido.ziwei_report import PALACE_SPECS, build_ziwei_report

BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
TARGET = "2027-03-01"


def _grid():
    inputs = [dict(birth_date=f"{year}-{quarter * 3 + 2:02}-{day:02}",
                   birth_time=f"{2 * ((i * 4 + quarter + j * 6) % 12):02}:00",
                   gender=gender, target_date=TARGET)
              for i, year in enumerate((1965, 1976, 1987, 1998, 2009, 2015))
              for quarter in range(4) for j, day in enumerate((7, 23)) for gender in ("男", "女")]
    script = """
      import {calculateZiwei} from './ziwei_iztro_adapter.mjs';
      process.stdout.write(JSON.stringify(JSON.parse(process.argv[1]).map(calculateZiwei)));
      process.stdin.removeAllListeners('end');
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script, json.dumps(inputs)],
                            cwd=Path(repo_path("plugins/hermes_ext/harujido/scripts")),
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True, timeout=10)
    return zip(inputs, json.loads(result.stdout), strict=True)


def _report(raw, data):
    report = build_ziwei_report(raw, birth_date=data["birth_date"], birth_time=data["birth_time"],
                                gender="male" if data["gender"] == "男" else "female", reference_date=TARGET)
    assert report["status"] == "ready", data
    return report


def test_grid():
    conjunctions = set()
    for data, raw in _grid():
        cards = _report(raw, data)["palaces"]
        ming = raw["ming_gong"]["index"]
        assert len(cards) == 12
        assert len({p["name"] for p in cards}) == len({p["id"] for p in cards}) == 12
        for order, (card, spec) in enumerate(zip(cards, PALACE_SPECS, strict=True)):
            assert (card["id"], card["name"]) == spec[:2]
            assert card["branch_index"] == (ming - order) % 12
            assert card["branch"] == BRANCHES[card["branch_index"]]
        stars = {s: int(i) for i, names in raw["stars"].items() for s in names}
        if stars["天機"] == stars["天梁"]:
            conjunctions.add(stars["天機"])
            assert stars["天機"] in (4, 10)
        assert (stars["紫微"] + stars["天府"]) % 12 == 4

        extras = build_ziwei_palace_extras(raw)
        markers = {s["korean"]: int(i) for i, e in extras.items() for s in e["adjective_stars"]}
        branch = BRANCHES.index(raw["year_ganzhi"][1])
        assert markers["홍란"] == (3 - branch) % 12
        assert markers["천희"] == (markers["홍란"] + 6) % 12
        for key in ("boshi12", "jiangqian12", "suiqian12", "changsheng12"):
            assert len({e[key]["hanja"] for e in extras.values()}) == 12
        start = BRANCHES.index(raw["aux_stars"]["녹존"])
        step = 1 if (branch % 2 == 0) == (data["gender"] == "男") else -1
        for n, name in enumerate("博士 力士 青龍 小耗 將軍 奏書 飛廉 喜神 病符 大耗 伏兵 官府".split()):
            assert extras[str((start + step * n) % 12)]["boshi12"]["hanja"] == name, data
        overlay = build_ziwei_period_overlay(raw, cards, TARGET)
        for key in ("yearly", "monthly"):
            assert len(overlay[key]["sihua"]) == 4
            assert all(item["palace"] for item in overlay[key]["sihua"])
    assert conjunctions


def test_leap_month_split():
    positions = []
    for day, lunar_day in ((3, 10), (8, 15), (9, 16), (10, 17), (18, 25)):
        raw = calculate_ziwei_chart(f"2025-08-{day:02}", "14:00", "male")
        assert raw["ok"] and raw["lunar"] == dict(year=2025, month=6, day=lunar_day, isLeap=True)
        positions.append(raw["ming_gong"]["index"])
    early, late = positions[0], (positions[0] + 1) % 12
    assert positions == [early, early, late, late, late]


def test_double_mutagens_and_childhood():
    raw = calculate_ziwei_chart("1988-10-08", "14:00", "male", target_date=TARGET)
    assert {k: v["palace_index"] for k, v in raw["sihua"].items()} == dict(ji=2, quan=2, lu=3, ke=3)
    report = _report(raw, raw["input"])
    period = build_ziwei_period_overlay(raw, report["palaces"], TARGET)
    assert period["yearly"]["ganzhi"] == "丁未" and period["overlay"]
    assert not build_ziwei_period_overlay(raw, report["palaces"], "2026-01-01")
    for age, offset in enumerate((0, -4, -5, -2, 2), 1):
        raw["horoscope"].update(nominal_age=age, decadal_index=None, decadal_ganzhi=None)
        raw["daxian"][0]["range"][0] = 6
        period = build_ziwei_period_overlay(raw, report["palaces"], TARGET)
        assert period["childhood_period"]["index"] == (2 + offset) % 12
        assert not period["overlay"]


def test_real_childhood_has_no_current_decade():
    raw = calculate_ziwei_chart("2027-02-14", "10:00", "male", target_date=TARGET)
    report = _report(raw, raw["input"])
    assert report["current_daxian"] is None
    child = build_ziwei_period_overlay(raw, report["palaces"], TARGET)["childhood_period"]
    assert child["is_childhood"] and child["palace"] == "명궁"
