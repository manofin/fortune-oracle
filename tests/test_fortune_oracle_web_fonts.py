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


def test_practice_labels_are_covered_by_the_fallback_font():
    labels = "실천 제안 실천 방향 실천할 점 올해의 실천"
    missing = set(map(ord, labels)) - cmap(KOREAN)
    assert not missing, "".join(map(chr, sorted(missing)))


def test_report_and_ui_characters_are_all_covered():
    def Card(method, facts):
        backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
                    "western": "skyfield-jpl-de440s", "vedic": "skyfield-jpl-de440s-lahiri"}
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


def load_build_script():
    import importlib.util
    path = Path(repo_path("scripts/build_fortune_web_font.py"))
    spec = importlib.util.spec_from_file_location("build_fortune_web_font", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_build_never_subsets_an_already_subset_file(tmp_path):
    """A missing original must not narrow the checked-in font any further."""
    module = load_build_script()
    target = tmp_path / "pretendard-variable.woff2"
    target.write_bytes(PRETENDARD.read_bytes())
    before = target.read_bytes()
    assert module.resolve_pretendard_source(tmp_path / "no-source-fonts") is None
    assert module.build_pretendard({0x20}, tmp_path / "no-source-fonts", target) == "skipped"
    assert target.read_bytes() == before


def test_rebuilding_from_the_original_keeps_characters_added_later(tmp_path):
    """Two builds from the same original: a word added in between must still be covered."""
    module = load_build_script()
    original = Path(repo_path("plugins/hermes_ext/fortune_oracle/fonts/NotoSansCJKkr-Regular.otf"))
    if not original.exists():
        pytest.skip("the OFL Noto source font is not in this checkout")
    source = tmp_path / "src"
    source.mkdir()
    # The Noto file stands in for an original: what matters is that the build reads an
    # unsliced font, not the file it wrote on the previous run.
    (source / "PretendardVariable.ttf").write_bytes(original.read_bytes())
    target = tmp_path / "pretendard-variable.woff2"
    module.build_pretendard({ord("가")}, source, target)
    assert ord("나") not in set(TTFont(str(target)).getBestCmap())
    module.build_pretendard({ord("가"), ord("나")}, source, target)
    assert {ord("가"), ord("나")} <= set(TTFont(str(target)).getBestCmap())
