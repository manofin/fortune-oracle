"""Check the character maps and metadata of the bundled WOFF2 faces."""
from itertools import combinations, product
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

import pytest
from fontTools.ttLib import TTFont

from _harujido_paths import repo_path
from hermes_ext.harujido import integrated_report as report, reading_narrative as story
from test_harujido_integrated_boundary import qimen_card
from test_harujido_web import app  # noqa: F401  (pytest fixture)

STATIC = Path(repo_path("web/harujido_web/static"))
FONTS = STATIC / "fonts"
PLUGIN = Path(repo_path("plugins/hermes_ext/harujido"))
BUILD = Path(repo_path("scripts/build_harujido_web_font.py"))
DEDICATED_FACES = {"harujido-keyword-hanja.woff2": ("Harujido Keyword Hanja", "new-year.css"),
                   "harujido-serif.woff2": ("Harujido Serif", "home.css"),
                   "harujido-new-year.woff2": ("Harujido New Year", "new-year.css"),
                   "harujido-yut.woff2": ("Harujido Yut", "yut.css"),
                   "harujido-stars.woff2": ("Harujido Stars", "stars.css")}
PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "timezone": "Asia/Seoul", "gender": "male"}


@pytest.fixture(scope="module")
def cmaps():
    result = {}
    for path in FONTS.glob("*.woff2"):
        with TTFont(path) as font:
            assert font.flavor == "woff2", path.name
            if path.name.startswith("pretendard-"):
                axes = {axis.axisTag: axis for axis in font["fvar"].axes}
                assert (axes["wght"].minValue, axes["wght"].maxValue) == (45, 930), path.name
            result[path.name] = set(font.getBestCmap())
            unicode_points = {point for table in font["cmap"].tables if table.isUnicode() for point in table.cmap}
            assert unicode_points == result[path.name], path.name
        assert result[path.name], path.name
    return result


def test_tracked_fonts_declare_harujido_family_and_keep_ofl_notices():
    root = Path(repo_path())
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.woff2"], cwd=root, text=True,
    ).removesuffix("\0")
    assert tracked
    for path in tracked.split("\0"):
        with TTFont(root / path) as font:
            names = font["name"].names
            records = [(record.nameID, record.toUnicode()) for record in names]
            family = "Harujido Serif" if path.endswith("/harujido-serif.woff2") else "Harujido Sans"
            for name_id in (1, 4, 16):
                assert {value for key, value in records if key == name_id} == {family}, (path, name_id)
            assert all(not re.search(r"fortune\s*sans", value, re.I) for _, value in records), path
            assert any(key == 0 and value.strip() for key, value in records), path
            assert any(key == 13 and "sil open font license" in value.casefold()
                       for key, value in records), path


def test_each_face_declares_exactly_its_cmap(cmaps):
    referenced = set()
    seen_codepoints = set()
    for sheet in STATIC.glob("*.css"):
        for block in re.findall(r"@font-face\s*\{([^}]+)\}", sheet.read_text(encoding="utf-8")):
            face = dict(prop.strip().split(":", 1) for prop in block.split(";") if prop.strip())
            assert face["font-display"].strip() == "swap"
            family = face["font-family"].strip().strip("\"'")
            source = re.fullmatch(
                r"""url\(["']?/assets/fonts/([\w.-]+\.woff2)["']?\)\s+format\(["']woff2["']\)""",
                face["src"].strip(),
            )
            assert source, face["src"]
            name = source.group(1)
            assert name not in referenced, name
            referenced.add(name)

            declared = set()
            for entry in face["unicode-range"].strip().split(","):
                match = re.fullmatch(r"U\+([0-9A-F]{1,6})(?:-([0-9A-F]{1,6}))?", entry.strip(), re.I)
                assert match, (name, entry)
                first, last = match.groups()
                declared.update(range(int(first, 16), int(last or first, 16) + 1))
            assert declared == cmaps[name], name
            if name in DEDICATED_FACES:
                expected_family, expected_sheet = DEDICATED_FACES[name]
                assert family == expected_family, (name, family)
                assert sheet.name == expected_sheet, (name, sheet.name)
            else:
                assert family == "Pretendard", (name, family)
                assert sheet.name == "fonts.css", (name, sheet.name)
                assert declared.isdisjoint(seen_codepoints), name
                seen_codepoints.update(declared)
    assert referenced == set(cmaps)


def test_keyword_hanja_face_is_isolated_to_new_year_and_covers_year_keywords(cmaps):
    from harujido_web import service

    assert len(service._YEAR_KEYWORDS) == 10
    hanja_points = set()
    initial_hangul = cmaps["pretendard-core.woff2"] | cmaps["pretendard-report.woff2"]
    for ten_god, (keyword, action) in service._YEAR_KEYWORDS.items():
        match = re.fullmatch(r"([\u3400-\u9FFF\uF900-\uFAFF]) ([가-힣]+)", keyword)
        assert match, (ten_god, keyword)
        glyph, meaning = match.groups()
        assert is_hanja(glyph), (ten_god, glyph)
        hanja_points.add(ord(glyph))
        extra_hangul = {ord(char) for char in meaning} - initial_hangul
        if extra_hangul:
            # Reuse the chunk already triggered by the keyword's own action sentence (겁재 '뒷').
            action_extra = {ord(char) for char in action} - initial_hangul
            assert action_extra and extra_hangul <= cmaps["pretendard-ksx-01.woff2"], (ten_god, keyword)
            assert action_extra <= cmaps["pretendard-ksx-01.woff2"], (ten_god, action)
    name = "harujido-keyword-hanja.woff2"
    assert cmaps[name] == hanja_points
    assert (FONTS / name).stat().st_size <= 8 * 1024
    assert name not in (STATIC / "fonts.css").read_text(encoding="utf-8")


def test_new_year_page_text_needs_no_other_hangul_chunk(cmaps):
    """One syllable outside these faces adds a 120-150 KB file. Rebuild with --new-year-only."""
    own = cmaps["harujido-new-year.woff2"]
    text = {ord(char) for char in (STATIC / "new-year.html").read_text(encoding="utf-8") if "가" <= char <= "힣"}
    assert own == text - cmaps["pretendard-core.woff2"] - cmaps["pretendard-report.woff2"]
    assert 'body { font-family: "Harujido New Year", Pretendard,' in (STATIC / "new-year.css").read_text(encoding="utf-8")


def test_heading_serif_holds_exactly_the_marked_home_text(cmaps):
    """The face carries the .serif headings only, so changing one needs a font build."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    marked = re.findall(r'<(\w+)[^>]*class="serif(?: old)?"[^>]*>(.*?)</\1>', html)
    assert len(marked) == html.count('class="serif')
    text = {ord(char) for _, markup in marked for char in re.sub(r"<[^>]+>", "", markup)}
    assert cmaps["harujido-serif.woff2"] - text <= {0x20, 0xA0} and text <= cmaps["harujido-serif.woff2"]
    assert (FONTS / "harujido-serif.woff2").stat().st_size <= 20 * 1024


def test_public_pages_load_the_shared_font_stylesheet():
    for template in STATIC.glob("*.html"):
        html = template.read_text(encoding="utf-8")
        assert '<link rel="stylesheet" href="/assets/fonts.css">' in html, template.name


def test_core_and_on_demand_tiers_cover_every_hangul_syllable_and_jamo(cmaps):
    covered = set.union(*cmaps.values())
    modern = set(range(0xAC00, 0xD7A4))
    assert len(modern) == 11172 and modern <= covered

    # KS X 1001 rows 16–40, independently decoded from the standard EUC-KR table.
    ksx = {ord(bytes([row, col]).decode("euc_kr"))
           for row in range(0xB0, 0xC9) for col in range(0xA1, 0xFF)}
    core = cmaps["pretendard-core.woff2"]
    standard_faces = [codes for name, codes in cmaps.items() if name.startswith("pretendard-ksx")]
    assert standard_faces and len(ksx) == 2350
    report = cmaps["pretendard-report.woff2"]
    assert ksx <= core.union(report, *standard_faces)
    assert set(map(ord, "베딕탐구拆補轉盤寄坤")) <= core | report
    assert set(map(ord, "이 체계는 지금 계산하지 못했어요.")) <= core | report
    assert set(map(ord, "巨門")) <= cmaps["harujido-hanja.woff2"]
    assert set(map(ord, "똑럴램넷떼웠힣뷁")) <= covered
    rare_faces = [codes for name, codes in cmaps.items() if name.startswith("pretendard-hangul-")]
    assert set(map(ord, "힣뷁")) <= set.union(*rare_faces)

    for start, end in ((0x1100, 0x11FF), (0x3131, 0x318E), (0xA960, 0xA97C),
                       (0xD7B0, 0xD7C6), (0xD7CB, 0xD7FB)):
        assert set(range(start, end + 1)) <= covered
    assert set(range(0x20, 0x7F)) <= core
    for name, chars in cmaps.items():
        assert len(modern & chars) < 3000, name
        limit_kib = 65 if name.startswith("pretendard-hangul-") else 200
        assert (FONTS / name).stat().st_size <= limit_kib * 1024, name


def is_hanja(char):
    return unicodedata.name(char, "").startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))


@pytest.mark.parametrize("stars", [False, True])
def test_home_with_an_everyday_address_needs_only_the_core_face(cmaps, app, stars):
    """One syllable outside the core face costs each new visitor a 120-150 KB file.

    The footer shows the operator's details, which live on the server only. Test everyday words
    here, never the real address; the deploy check compares that one.
    """
    address = ("서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주 특별자치도 광역시 "
               "시군구 읍면동리 대로 번길 번지 지하 층 호 빌딩 타워 센터 상가 플라자 스퀘어 오피스텔 아파트 중앙")
    app.config.update(STARS_ENABLED=stars, OPERATOR_BUSINESS_INFO=address, MAIL_ORDER_NUMBER="2099-가상구-0001", SUPPORT_PHONE="02-0000-0000")
    home = app.test_client().get("/").text
    assert f'<p class="footer-business">{address} · 통신판매업 신고번호' in home
    extra = {char for char in home if char >= " " and ord(char) not in cmaps["pretendard-core.woff2"]}
    assert not extra, "".join(sorted(extra))


def test_ui_reading_copy_and_hanja_are_covered(cmaps):
    covered = set.union(*cmaps.values())
    # Include UI text, CSS content, JS templates, and copy returned by the web service.
    web_sources = list(STATIC.parent.glob("*.py")) + [
        path for path in STATIC.iterdir() if path.suffix in {".html", ".js", ".css"}
    ]
    reading_sources = [*PLUGIN.glob("*_report.py"), PLUGIN / "reading_narrative.py",
                       PLUGIN / "daily_fortune_engine.py", PLUGIN / "localization.py"]
    for path in web_sources + reading_sources:
        required = {ord(char) for char in path.read_text(encoding="utf-8") if ord(char) >= 0x20}
        assert not (missing := required - covered), (path.name, "".join(map(chr, sorted(missing))))

    # Non-Hanja text alone should never trigger the Hanja download.
    fallback = cmaps["harujido-hanja.woff2"]
    assert all(is_hanja(chr(cp)) for cp in fallback)

    # Also include Hanja from all the calculation tables and bridge inputs/outputs.
    sources = [*PLUGIN.glob("*.py"), *(PLUGIN / "scripts").glob("*.mjs"), *(PLUGIN / "scripts").glob("*.py")]
    for path in sources:
        hanja = {ord(char) for char in set(path.read_text(encoding="utf-8")) if is_hanja(char)}
        assert not (missing := hanja - covered), (path.name, "".join(map(chr, sorted(missing))))


def test_generated_report_characters_are_covered(cmaps, monkeypatch):
    def card(method, facts):
        backends = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter"}
        return report.OracleMethodCard(method=method, status="runnable", backend=backends[method],
                                       calculation_mode="computed", facts=facts)

    cards = [
        card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "壬戌", "time": "己巳"},
                      "elements": {"목(木)": 2, "화(火)": 1, "토(土)": 1, "금(金)": 2, "수(水)": 2}}),
        card("ziwei", {"ming_gong": {"index": 0, "branch": "子"}, "stars": {"0": ["天機"]},
                       "sihua": {"權": {"star": "天機"}, "科": {"star": "文昌"}, "祿": {"star": "天梁"}}}),
        qimen_card(),
    ]
    monkeypatch.setattr(report, "adapt_all", lambda *_a, **_kw: cards)
    data = report.build_integrated_report(PROFILE)
    assert data["computed"] and data["evidence"], "the coverage sample must produce a real report"
    assert sum(item["method"] == "qimen" for item in data["evidence"]) == 4
    # A single extra syllable in the visible lead can fetch a whole KS X 1001 chunk.
    intro = data["chapters"][0]
    opening = "".join([data["cross_summary"], data["lead"]["kicker"], data["lead"]["conclusion"], data["lead"]["analogy"],
                       intro["question"], *intro["paragraphs"], intro["closing"]])
    initial = cmaps["pretendard-core.woff2"] | cmaps["pretendard-report.woff2"]
    assert not (extra := set(map(ord, opening)) - initial), "".join(map(chr, sorted(extra)))
    text = data["text"]
    for chapter in data["chapters"]:
        text += "".join(chapter["paragraphs"]) + chapter["question"] + chapter["basis"]
        text += chapter["scene"] + chapter["practice"] + chapter["closing"]
    for entry in data["glossary"]:
        text += entry["term"] + entry["one_line"] + entry["detail"]
    covered = set.union(*cmaps.values())
    missing = sorted({char for char in text if ord(char) >= 0x20 and ord(char) not in covered})
    assert not missing, "".join(missing)


def test_every_lead_and_intro_variant_uses_initial_font_syllables(cmaps):
    initial = cmaps["pretendard-core.woff2"] | cmaps["pretendard-report.woff2"]
    # One missing syllable can cost a full KS X 1001 chunk on a return visit.
    assert set(map(ord, "나만의 사실 시간의 뼈대")) <= initial
    for i in range(60):
        pillar = "甲乙丙丁戊己庚辛壬癸"[i % 10] + "子丑寅卯辰巳午未申酉戌亥"[i % 12]
        day_only = report._personal_fact({"day": pillar}, time_known=False)
        full = report._personal_fact(dict.fromkeys(("year", "month", "day", "time"), pillar), time_known=True)
        assert set(map(ord, day_only + full)) <= initial
    poles = story.POLE_LABELS
    statuses = (*poles, "tie", "split", None)
    for systems in (["saju"], ["saju", "ziwei"]):
        for votes in product(statuses, repeat=4):
            chapters = [
                dict(id=theme, paragraph_blocks=[dict(top_pole=vote if vote in poles else None,
                                                     mode=vote, systems=list(systems) if vote else [],
                                                     system_count=len(systems),
                                                     top_count=len(systems) if vote in poles else 0)])
                for theme, vote in zip(story.CHAPTERS, votes, strict=True)
            ]
            lead = story.build_lead(chapters, "독자")
            opening = [lead[key] for key in ("kicker", "conclusion", "analogy")]
            opening.extend(item["text"] for item in lead["boundary"])
            assert set(map(ord, "".join(opening))) <= initial, (systems, votes, opening)

    # Also sweep explicit multi-system ratios (e.g. 5개 중 2개) and dynamic titles.
    explicit_chapters = [
        dict(id=theme, paragraph_blocks=[dict(top_pole=pole, mode="solo", systems=["saju", "ziwei", "western", "vedic", "qimen"],
                                             system_count=5, top_count=top_k)])
        for theme, pole, top_k in zip(story.CHAPTERS, list(poles)[:4], (2, 3, 4, 5), strict=True)
    ]
    explicit_lead = story.build_lead(explicit_chapters, "독자")
    assert set(map(ord, explicit_lead["conclusion"] + explicit_lead["analogy"])) <= initial
    for label in story.METHOD_LABELS.values():
        title = story.report_title([{"label": label, "used_in_reading": True}])
        assert set(map(ord, title)) <= initial, title
    for count in (0, 2, 3, 4, 5):
        title = story.report_title([{"label": l, "used_in_reading": True} for l in list(story.METHOD_LABELS.values())[:count]])
        assert set(map(ord, title)) <= initial, title

    names = list(story.METHOD_LABELS.values())
    for count in range(len(names) + 1):
        for used in combinations(names, count):
            intro = story.build_intro_chapter(used, [name for name in names if name not in used], "독자")
            assert set(map(ord, intro["title"] + intro["closing"] + "".join(intro["paragraphs"]))) <= initial


@pytest.mark.parametrize("subset_as_source", [False, True], ids=["missing-source", "already-subset"])
def test_build_requires_an_original_source_before_touching_shipped_assets(tmp_path, subset_as_source):
    original = tmp_path / "PretendardVariable.ttf"
    output = tmp_path / "static"
    target = output / "fonts/pretendard-core.woff2"
    target.parent.mkdir(parents=True)
    core = (FONTS / target.name).read_bytes()
    target.write_bytes(core)
    if subset_as_source:
        original.write_bytes(core)
    result = subprocess.run([sys.executable, str(BUILD), "--pretendard", str(original), "--output-dir", str(output)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 1
    expected_error = "expected the original" if subset_as_source else str(original)
    assert expected_error in result.stderr, result.stderr
    assert target.read_bytes() == core
    assert set(output.rglob("*.*")) == {target}
