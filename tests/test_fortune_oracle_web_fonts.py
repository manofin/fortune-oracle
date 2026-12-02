"""The bundled web fonts must stay subset and still cover every report character."""
from pathlib import Path

import pytest

from _fo_paths import repo_path

fontTools = pytest.importorskip("fontTools")
from fontTools.ttLib import TTFont  # noqa: E402

from hermes_ext.fortune_oracle import integrated_report as report  # noqa: E402

FONTS = Path(repo_path("web/fortune_web/static/fonts"))
PRETENDARD = FONTS / "pretendard-variable.woff2"
KOREAN = FONTS / "fortune-korean.woff2"
PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "timezone": "Asia/Seoul", "gender": "male"}


def cmap(path):
    return set(TTFont(str(path)).getBestCmap())


def test_fonts_are_subset_not_the_full_hangul_range():
    for path in (PRETENDARD, KOREAN):
        assert path.exists()
        glyphs = cmap(path)
        hangul = sum(1 for code in glyphs if 0xAC00 <= code <= 0xD7A3)
        assert hangul < 3000, (path.name, hangul)          # the full range is 11,172 syllables
        assert path.stat().st_size < 200 * 1024, (path.name, path.stat().st_size)


def test_report_and_ui_characters_are_all_covered():
    def Card(method, facts):
        backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
                    "western": "skyfield-jpl-de440s", "vedic": "swisseph-moshier"}
        return report.OracleMethodCard(method=method, status="runnable", backend=backends[method],
                                       calculation_mode="computed", facts=facts)

    cards = [
        Card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "壬戌", "time": "己巳"},
                      "elements": {"목(木)": 2, "화(火)": 1, "토(土)": 1, "금(金)": 2, "수(水)": 2}}),
        Card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["天機"]},
                       "sihua": {"權": {"star": "天機"}, "科": {"star": "文昌"}, "祿": {"star": "天梁"}}}),
    ]
    original = report.adapt_all
    report.adapt_all = lambda *_a, **_kw: cards
    try:
        data = report.build_integrated_report(PROFILE)
    finally:
        report.adapt_all = original
    assert data["computed"] and data["evidence"], "the coverage sample must produce a real report"
    text = data["text"]
    for chapter in data["chapters"]:
        text += "".join(chapter["paragraphs"]) + chapter["question"] + chapter["basis"]
        text += chapter["scene"] + chapter["practice"] + chapter["closing"]
    for entry in data["glossary"]:
        text += entry["term"] + entry["one_line"] + entry["detail"]
    covered = cmap(PRETENDARD) | cmap(KOREAN)
    missing = sorted({char for char in text if ord(char) > 0x1F and ord(char) not in covered})
    assert not missing, "".join(missing)


def test_font_faces_swap_and_declare_the_subset_files():
    css = Path(repo_path("web/fortune_web/static/style.css")).read_text(encoding="utf-8")
    assert "font-display: swap" in css
    assert "/assets/fonts/pretendard-variable.woff2" in css
    assert "/assets/fonts/fortune-korean.woff2" in css
