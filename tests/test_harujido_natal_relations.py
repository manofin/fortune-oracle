"""Natal stem/branch relation detection, API caching, JS tiering, lazy-load & core font tests."""
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys

from fontTools.ttLib import TTFont
import pytest

from _harujido_paths import repo_path

sys.path.insert(0, repo_path("plugins"))
sys.path.insert(0, repo_path("web"))

from hermes_ext.harujido.bazi_relations import FANG_HE
from hermes_ext.harujido.natal_relations import evaluate_natal_relations
from harujido_web import app as web_app, chart_boundary, service

STATIC = Path(repo_path("web/harujido_web/static"))


def _by_kind(result, kind):
    return [item for item in result["items"] if item["kind"] == kind]


def test_fang_he_table_completeness():
    assert len(FANG_HE) == 4
    expected = {
        frozenset(("寅", "卯", "辰")): ("목", "봄"),
        frozenset(("巳", "午", "未")): ("화", "여름"),
        frozenset(("申", "酉", "戌")): ("금", "가을"),
        frozenset(("亥", "子", "丑")): ("수", "겨울"),
    }
    for key, (elem, season) in expected.items():
        assert key in FANG_HE
        assert FANG_HE[key]["combined_element"] == elem
        assert FANG_HE[key]["season"] == season
        assert FANG_HE[key]["relation"] == "방합"


def test_detects_all_nine_relation_kinds_and_subtypes():
    stem_and_chong = evaluate_natal_relations({"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"})
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "tiangan_he")] == [
        (["year", "month"], ["甲", "己"]),
        (["day", "time"], ["庚", "乙"]),
    ]
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "tiangan_chong")] == [
        (["year", "day"], ["甲", "庚"]),
    ]
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "liu_he")] == [
        (["year", "time"], ["寅", "亥"]),
        (["month", "day"], ["巳", "申"]),
    ]
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "liu_chong")] == [
        (["year", "day"], ["寅", "申"]),
        (["month", "time"], ["巳", "亥"]),
    ]
    assert [(i["positions"], i["label"]) for i in _by_kind(stem_and_chong, "xing")] == [
        (["year", "month", "day"], "지지 형(인사신)"),
    ]
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "po")] == [
        (["year", "time"], ["寅", "亥"]),
        (["month", "day"], ["巳", "申"]),
    ]
    assert [(i["positions"], i["chars"]) for i in _by_kind(stem_and_chong, "hai")] == [
        (["year", "month"], ["寅", "巳"]),
        (["day", "time"], ["申", "亥"]),
    ]

    san_he = evaluate_natal_relations({"year": "甲申", "month": "丙子", "day": "戊辰", "time": "丁卯"})
    assert [(i["positions"], i["label"]) for i in _by_kind(san_he, "san_he")] == [
        (["year", "month", "day"], "지지 삼합"),
    ]
    assert any("자묘형" in i["label"] for i in _by_kind(san_he, "xing"))

    fang_he = evaluate_natal_relations({"year": "甲寅", "month": "乙卯", "day": "丙辰", "time": "丁未"})
    assert [(i["positions"], i["label"]) for i in _by_kind(fang_he, "fang_he")] == [
        (["year", "month", "day"], "지지 방합"),
    ]

    chou_xu_wei = evaluate_natal_relations({"year": "乙丑", "month": "甲戌", "day": "丁未", "time": "丙辰"})
    assert any(i["label"] == "지지 형(축술미)" for i in _by_kind(chou_xu_wei, "xing"))

    self_xing = evaluate_natal_relations({"year": "甲辰", "month": "丙辰", "day": "戊午", "time": "庚午"})
    labels = [(i["positions"], i["label"]) for i in _by_kind(self_xing, "xing")]
    assert labels == [(["year", "month"], "지지 자형"), (["day", "time"], "지지 자형")]


def test_preserves_repeated_pillar_matches_and_unique_ids():
    result = evaluate_natal_relations({"year": "甲寅", "month": "乙卯", "day": "丙辰", "time": "戊寅"})
    fang = _by_kind(result, "fang_he")
    assert [i["positions"] for i in fang] == [["year", "month", "day"], ["month", "day", "time"]]
    ids = [i["id"] for i in result["items"]]
    assert len(ids) == len(set(ids))


def test_unknown_time_invalid_pillars_and_zero_relations():
    three = evaluate_natal_relations({"year": "甲子", "month": "己丑", "day": "丙寅", "time": ""})
    assert three["coverage"] == {
        "expected_positions": ["year", "month", "day", "time"],
        "available_positions": ["year", "month", "day"],
        "missing_positions": ["time"],
        "invalid_positions": [],
        "complete": False,
    }
    assert all("time" not in item["positions"] for item in three["items"])
    assert _by_kind(three, "tiangan_he") and _by_kind(three, "liu_he")

    one = evaluate_natal_relations({"year": "", "month": "", "day": "庚子", "time": ""})
    assert one["items"] == [] and one["coverage"]["available_positions"] == ["day"]

    invalid = evaluate_natal_relations({"year": "甲子", "month": "private-bad", "day": "己丑", "time": ""})
    assert invalid["coverage"]["invalid_positions"] == ["month"]
    assert "private-bad" not in json.dumps(invalid, ensure_ascii=False)
    assert all("month" not in item["positions"] for item in invalid["items"])

    # Mathematically verified valid sexagenary zero-relation chart (distinct branch graph has α = 3; 子 is not 자형)
    empty = evaluate_natal_relations({"year": "甲子", "month": "丙子", "day": "丁巳", "time": "戊戌"})
    assert empty["items"] == []


def test_neutral_tone_and_forbidden_words():
    samples = [
        {"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"},
        {"year": "甲申", "month": "丙子", "day": "戊辰", "time": "丁卯"},
        {"year": "甲寅", "month": "乙卯", "day": "丙辰", "time": "丁未"},
        {"year": "乙丑", "month": "甲戌", "day": "丁未", "time": "丙辰"},
        {"year": "甲辰", "month": "丙辰", "day": "戊午", "time": "庚午"},
        {"year": "甲午", "month": "己未", "day": "丙子", "time": "辛丑"},
    ]
    forbidden = ("좋다", "나쁘다", "길하다", "흉하다", "파국", "반드시", "이혼", "사고", "읽습니다", "합니다")
    summaries = set()
    for ec in samples:
        for item in evaluate_natal_relations(ec)["items"]:
            text = " ".join((item["label"], item["short_label"], item["summary"]))
            for word in forbidden:
                assert word not in text, (word, text)
            assert item["summary"].endswith("읽어요."), item["summary"]
            summaries.add(item["summary"])
    assert len(summaries) >= 9


def test_cache_validator_and_boundary_projection_copy_lists():
    raw = evaluate_natal_relations({"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"})
    raw["secret"] = "drop-me"
    raw["coverage"]["secret"] = "drop-me"
    raw["items"][0]["secret"] = "drop-me"
    projected = chart_boundary.free_natal_relations(raw)
    assert "secret" not in json.dumps(projected)
    assert projected["coverage"]["available_positions"] is not raw["coverage"]["available_positions"]
    assert projected["items"][0]["positions"] is not raw["items"][0]["positions"]

    base_chart = service.chart(service.validate_birth({
        "birth_date": "1992-03-08", "birth_time": "07:30", "gender": "female", "timezone": "Asia/Seoul",
    }))
    assert web_app._cacheable_chart(base_chart) is True

    bad_version = deepcopy(base_chart)
    bad_version["natal_relations"]["schema_version"] = 2
    assert web_app._cacheable_chart(bad_version) is False

    bad_kind = deepcopy(base_chart)
    bad_kind["natal_relations"] = {
        **raw,
        "items": [{**projected["items"][0], "kind": "unknown_kind"}],
    }
    assert web_app._cacheable_chart(bad_kind) is False

    bad_pos = deepcopy(base_chart)
    bad_pos["natal_relations"] = {
        **raw,
        "items": [{**projected["items"][0], "positions": ["year", "year"]}],
    }
    assert web_app._cacheable_chart(bad_pos) is False

    # Review finding #6: reject unknown-time position leak, char mismatch, empty label, wrong row, duplicate id.
    unknown_chart = service.chart(service.validate_birth({
        "birth_date": "1992-03-08", "birth_time": "", "gender": "female", "timezone": "Asia/Seoul",
    }))
    bad_unknown = deepcopy(unknown_chart)
    bad_unknown["natal_relations"]["items"] = [{
        **projected["items"][0], "positions": ["year", "time"],
        "chars": [unknown_chart["pillars"]["year"][0], "甲"], "chars_korean": ["임", "갑"],
    }]
    assert web_app._cacheable_chart(bad_unknown) is False

    bad_char = deepcopy(base_chart)
    item0 = deepcopy(base_chart["natal_relations"]["items"][0])
    item0["chars"][0] = "丁" if item0["chars"][0] != "丁" else "丙"
    bad_char["natal_relations"]["items"][0] = item0
    assert web_app._cacheable_chart(bad_char) is False

    bad_label = deepcopy(base_chart)
    bad_label["natal_relations"]["items"][0]["label"] = "   "
    assert web_app._cacheable_chart(bad_label) is False

    bad_row = deepcopy(base_chart)
    bad_row["natal_relations"]["items"] = [{
        **projected["items"][0], "kind": "tiangan_he", "row": "branch",
        "chars": [base_chart["pillars"]["year"][1], base_chart["pillars"]["month"][1]],
    }]
    assert web_app._cacheable_chart(bad_row) is False

    dup_id = deepcopy(base_chart)
    dup_id["natal_relations"]["items"].append(deepcopy(dup_id["natal_relations"]["items"][0]))
    assert web_app._cacheable_chart(dup_id) is False


def test_js_helpers_tiering_validation_and_detail():
    script = (STATIC / "natal-relations.js").read_text(encoding="utf-8") + """
import { readFileSync } from "node:fs";
const [dense, mismatched] = JSON.parse(readFileSync(0, "utf8"));
const items = validItems(dense);
const branch = assignTiers(items.filter(i => i.row === "branch"));
const stem = assignTiers(items.filter(i => i.row === "stem"));
const detail = formatDetail(items[0]);
const dropped = validItems(mismatched);
process.stdout.write(JSON.stringify({itemsCount: items.length, branch, stem, detail, droppedCount: dropped.length}));
"""
    dense_pillars = {"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"}
    dense_rel = evaluate_natal_relations(dense_pillars)
    dense = {"ok": True, "pillars": dense_pillars, "natal_relations": dense_rel}
    mismatched = {"ok": True, "pillars": {**dense_pillars, "year": "丙寅"}, "natal_relations": dense_rel}

    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps([dense, mismatched]),
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["itemsCount"] == len(dense_rel["items"])
    # Mutating year stem drops stem items touching year while leaving branch items intact.
    assert data["droppedCount"] < data["itemsCount"]

    for plan in (data["stem"], data["branch"]):
        by_tier = {}
        for arc in plan["arcs"]:
            for other in by_tier.get(arc["tier"], []):
                assert arc["right"] <= other["left"] or other["right"] <= arc["left"], (arc, other)
            by_tier.setdefault(arc["tier"], []).append(arc)
        # Same-pair arcs (e.g. 寅·亥 육합 and 파) must sit on distinct tiers.
        seen_pairs = {}
        for arc in plan["arcs"]:
            key = tuple(arc["cols"])
            if key in seen_pairs:
                assert arc["tier"] != seen_pairs[key], (key, arc["tier"])
            seen_pairs[key] = arc["tier"]
        # Check crossing-free ordering at every shared column.
        by_col = {}
        for arc in plan["arcs"]:
            for col in arc["cols"]:
                by_col.setdefault(col, []).append(arc)
        for col, arcs in by_col.items():
            for i in range(len(arcs)):
                for j in range(i + 1, len(arcs)):
                    a, b = arcs[i], arcs[j]
                    role_a = 0 if col == a["right"] else 2 if col == a["left"] else 1
                    role_b = 0 if col == b["right"] else 2 if col == b["left"] else 1
                    if role_a == 0 and role_b == 0:
                        assert (a["tier"] < b["tier"]) == (a["dx"][str(col)] < b["dx"][str(col)])
                    elif role_a == 2 and role_b == 2:
                        assert (a["tier"] > b["tier"]) == (a["dx"][str(col)] < b["dx"][str(col)])
                    elif role_a < role_b:
                        assert a["dx"][str(col)] < b["dx"][str(col)]
    assert data["detail"]["label"] == "천간합"
    assert "갑(甲)·기(己)" in data["detail"]["glyphs"]


def test_js_chip_labels_disambiguate_repeated_branches():
    repeated_pillars = {"year": "甲寅", "month": "丙寅", "day": "乙亥", "time": "丁亥"}
    rel = evaluate_natal_relations(repeated_pillars)
    script = (STATIC / "natal-relations.js").read_text(encoding="utf-8") + """
import { readFileSync } from "node:fs";
const input = JSON.parse(readFileSync(0, "utf8"));
const items = validItems(input);
process.stdout.write(JSON.stringify(chipLabels(items)));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps({"ok": True, "pillars": repeated_pillars, "natal_relations": rel}),
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    labels = json.loads(proc.stdout)
    assert len(labels) == len(rel["items"])
    texts = [entry["text"] for entry in labels]
    arias = [entry["ariaLabel"] for entry in labels]
    assert len(texts) == len(set(texts)), texts
    assert len(arias) == len(set(arias)), arias
    assert any("육합 · 인·해 (년·일)" == entry["text"] for entry in labels)
    assert any("육합 · 인·해 (년·일 · 년주·일주)" == entry["ariaLabel"] for entry in labels)


def test_lazy_load_static_invariants():
    index_html = (STATIC / "index.html").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    module = (STATIC / "natal-relations.js").read_text(encoding="utf-8")
    assert "natal-relations.js" not in index_html
    assert "natal-relations.css" not in index_html
    assert app_js.count('import("/assets/natal-relations.js")') == 1
    assert "clearRel?.(); clearRel = null;" in app_js[app_js.index("function resetChartDeck()"):app_js.index("const VIEW_PAGES")]
    without_svg_ns = module.replace('const SVG_NS = "http://www.w3.org/2000/svg";', "")
    assert not re.search(r"\bfetch\b|XMLHttp|sendBeacon|localStorage|sessionStorage|document\.cookie|https?:", without_svg_ns)
    assert "<style" not in module


def test_all_ui_and_relation_copy_uses_core_font():
    with TTFont(STATIC / "fonts/pretendard-core.woff2") as font:
        core = set(font.getBestCmap())
    texts = [
        (STATIC / "natal-relations.js").read_text(encoding="utf-8"),
        (STATIC / "natal-relations.css").read_text(encoding="utf-8"),
    ]
    sample_charts = (
        {"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"},
        {"year": "甲申", "month": "丙子", "day": "戊辰", "time": "丁卯"},
        {"year": "甲寅", "month": "乙卯", "day": "丙辰", "time": "丁未"},
        {"year": "乙丑", "month": "甲戌", "day": "丁未", "time": "丙辰"},
        {"year": "甲辰", "month": "丙辰", "day": "戊午", "time": "庚午"},
        {"year": "甲午", "month": "己未", "day": "丙子", "time": "辛丑"},
        {"year": "甲子", "month": "己丑", "day": "戊寅", "time": "癸卯"},
        {"year": "乙卯", "month": "庚辰", "day": "辛巳", "time": "丙午"},
        {"year": "丁未", "month": "壬申", "day": "己酉", "time": "戊戌"},
    )
    for ec in sample_charts:
        for item in evaluate_natal_relations(ec)["items"]:
            texts.extend([item["label"], item["short_label"], item["summary"], *item["chars"], *item["chars_korean"]])
    missing = sorted({
        ch for text in texts for ch in text
        if (ord(ch) >= 0xAC00 and ord(ch) <= 0xD7A3) or (0x3400 <= ord(ch) <= 0x9FFF)
        if ord(ch) not in core
    })
    assert not missing, "".join(missing)
