"""Build self-hosted web fonts using the packages in web/requirements-test.txt.

Download Pretendard-1.3.9.zip from the orioncactus/pretendard v1.3.9 GitHub
release and extract public/variable/PretendardVariable.ttf. Then run:

    python scripts/build_harujido_web_font.py --pretendard /path/to/PretendardVariable.ttf

The repository supplies the Noto original and both OFL licenses. Subsets never
serve as inputs. The generated stylesheet records the exact on-disk cmaps.
"""
import argparse
from hashlib import sha256
from html import unescape
from itertools import batched, groupby
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from fontTools import subset
from fontTools.misc.roundTools import otRound
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins/hermes_ext/harujido"
STATIC = REPO / "web/harujido_web/static"
PRETENDARD_SHA256 = "3090ccde0442bb347aa7685d9ba8b17436a60682df6e8f92a9a670de14056e22"
HANGUL = set(range(0xAC00, 0xD7A4))
JAMO = (set(range(0x1100, 0x1200)) | set(range(0x3131, 0x318F))
        | set(range(0xA960, 0xA97D)) | set(range(0xD7B0, 0xD7C7)) | set(range(0xD7CB, 0xD7FC)))
KSX = {ord(bytes((row, col)).decode("euc_kr")) for row in range(0xB0, 0xC9)
       for col in range(0xA1, 0xFF)}
CORE_SOURCES = (STATIC / "index.html", STATIC / "app.js", STATIC / "share-card.js",
                STATIC / "integrated-card.js", STATIC / "birth-cities.js", PLUGIN / "daily_fortune_engine.py",
                PLUGIN / "natal_profile.py", PLUGIN / "natal_summary.py",
                REPO / "scripts/build_harujido_web_og_image.py")
KEYWORD_HANJA = "步分芽改擇節先結觀習"
# The footer shows the operator's address, which only the server knows. Keep everyday address
# words in the core face, since one syllable outside it costs each new visitor a 120-150 KB file.
# Never write the real address here. The deploy check names any syllable that is still missing.
ADDRESS_WORDS = ("서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주 특별자치도 광역시 "
                 "시군구 읍면동리 대로 번길 번지 지하 층 호 빌딩 타워 센터 상가 플라자 스퀘어 오피스텔 아파트 중앙")


def characters(paths):
    return {ord(c) for path in paths for c in path.read_text(encoding="utf-8") if ord(c) >= 32}


def cmap(path):
    with TTFont(path) as font:
        return set(font.getBestCmap())


def subset_font(source, points, features=()):
    font = TTFont(source, recalcTimestamp=False)
    options = subset.Options()
    options.hinting = False
    options.layout_features = list(features)
    options.desubroutinize = True
    # Keep source copyright and OFL metadata with each derived file.
    options.name_IDs = ["*"]
    builder = subset.Subsetter(options=options)
    builder.populate(unicodes=points)
    builder.subset(font)
    # Subsetting retains aliases that point to a selected glyph. Confine
    # those cmap entries to the face that owns the codepoint.
    for table in font["cmap"].tables:
        if table.isUnicode() and hasattr(table, "cmap"):
            table.cmap = {cp: glyph for cp, glyph in table.cmap.items() if cp in points}
    return font


def add_noto_glyphs(font, noto_path, points):
    # Pretendard contains no Hanja. Copy the selected Noto outlines at
    # Pretendard's native UPM. These regular outlines stay fixed across weights.
    with TTFont(noto_path) as noto:
        outlines = noto.getGlyphSet()
        source_cmap = noto.getBestCmap()
        scale = font["head"].unitsPerEm / noto["head"].unitsPerEm
        order = list(font.getGlyphOrder())
        for cp in sorted(points):
            name = f"uni{cp:04X}"
            source_name = source_cmap[cp]
            pen = TTGlyphPen(None)
            quad = Cu2QuPen(pen, max_err=1, reverse_direction=True)
            outlines[source_name].draw(TransformPen(quad, (scale, 0, 0, scale, 0, 0)))
            font["glyf"][name] = pen.glyph()
            font["hmtx"][name] = tuple(otRound(n * scale) for n in noto["hmtx"][source_name])
            order.append(name)
            for table in font["cmap"].tables:
                if table.isUnicode() and table.format in (4, 12):
                    table.cmap[cp] = name
        font.setGlyphOrder(order)
        font["OS/2"].recalcUnicodeRanges(font)
        font["OS/2"].recalcCodePageRanges(font)
        names = font["name"]
        notices = names.getDebugName(0) + " / " + noto["name"].getDebugName(0)
        for record in names.names:
            if record.nameID == 0:
                record.string = notices


def write_font(font, dest, family="Harujido Sans"):
    # Pretendard is a reserved primary font name. CSS uses a family alias.
    compact = family.replace(" ", "")
    names = font["name"]
    for record in names.names:
        if record.nameID in (1, 4, 16):
            record.string = family
        elif record.nameID in (3, 6, 25):
            record.string = {3: dest.stem, 6: f"{compact}-Regular", 25: compact}[record.nameID]
        elif record.nameID >= 256 and "Pretendard" in record.toUnicode():
            record.string = record.toUnicode().replace("PretendardVariable", compact)
    for record in list(names.names):
        if record.nameID == 1:
            names.setName(family, 16, record.platformID, record.platEncID, record.langID)
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames[0] = f"{compact}-Regular"
        top = cff.topDictIndex[0]
        top.FamilyName = top.FullName = family
    if "gvar" in font:
        # A 512-unit web em keeps the full weight axis and reduces the
        # encoded size of outlines and variation deltas. Positions round
        # to the nearest grid point (less than 0.001 em per coordinate).
        scale_upem(font, 512)
    font.flavor = "woff2"
    font.save(dest)
    font.close()


def unicode_ranges(points):
    ranges = []
    for _, group in groupby(enumerate(sorted(points)), key=lambda item: item[1] - item[0]):
        values = [value for _, value in group]
        span = f"U+{values[0]:X}"
        if len(values) > 1:
            span += f"-{values[-1]:X}"
        ranges.append(span)
    return ",".join(ranges)


def build(pretendard, noto, output):
    if sha256(pretendard.read_bytes()).hexdigest() != PRETENDARD_SHA256:
        raise ValueError("expected the original PretendardVariable.ttf from the v1.3.9 release")
    pret = cmap(pretendard)
    noto_points = cmap(noto)
    ui_paths = [p for p in STATIC.iterdir() if p.suffix in (".html", ".js", ".css") and p.name != "fonts.css"]
    ui = characters(ui_paths + list(STATIC.parent.glob("*.py")))
    copy = characters([*PLUGIN.glob("*.py"), *PLUGIN.glob("scripts/*.py"), *PLUGIN.glob("scripts/*.mjs")])
    required = ui | HANGUL | JAMO | (copy & (pret | noto_points))
    hanja = {cp for cp in ui | copy if 0x3400 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFAFF}
    required |= hanja
    missing = required - pret - noto_points
    if missing:
        raise ValueError(f"missing source glyphs: {unicode_ranges(missing)}")

    # Common Korean copy changes with the product. Keep all landing-page text
    # and daily labels together, then take the rest of the KS X 1001 block.
    home = characters(CORE_SOURCES) | set(map(ord, ADDRESS_WORDS))
    core_noto = (home & hanja) | (required - pret - hanja - JAMO)
    core = (home & HANGUL) | ((required & pret) - HANGUL - JAMO) | set(range(32, 127))
    # Around 270 variable syllables per file yields ~40–55 KiB transfers.
    chunks = [("pretendard-core", core | core_noto, pretendard)]
    # The integrated landing has a small vocabulary beyond the anonymous home.
    # Keep it on demand and leave rare profile names in the normal Hangul tiers.
    report = characters([STATIC / "reading-flow.js", PLUGIN / "reading_narrative.py",
                         PLUGIN / "integrated_report.py"]) & (KSX - core)
    # The always-visible Qimen scope note spells out the calculation method.
    report_noto = set(map(ord, "拆補轉盤寄坤")) - core_noto
    chunks.append(("pretendard-report", report | report_noto, pretendard))
    for i, codes in enumerate(batched(sorted(KSX - core - report), 1000), 1):
        chunks.append((f"pretendard-ksx-{i:02}", set(codes), pretendard))
    for i, codes in enumerate(batched(sorted(HANGUL - core - KSX), 270), 1):
        points = set(codes)
        if i == 1:
            points |= JAMO & pret
        chunks.append((f"pretendard-hangul-{i:02}", points, pretendard))
    chunks.append(("harujido-jamo", JAMO - pret, noto))
    chunks.append(("harujido-hanja", required - pret - core_noto - report_noto - JAMO, noto))

    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as scratch:
        tmp = Path(scratch)
        rules = []
        seen = set()
        total = 0
        print("Font                           cmap  glyphs     bytes", flush=True)
        for name, points, source in chunks:
            extra = points & (core_noto | report_noto)
            features = ("ljmo", "vjmo", "tjmo", "ccmp") if name == "harujido-jamo" else ()
            font = subset_font(source, points - extra, features)
            if extra:
                add_noto_glyphs(font, noto, extra)
            dest = tmp / f"{name}.woff2"
            write_font(font, dest)
            with TTFont(dest) as result:
                actual = set(result.getBestCmap())
                glyph_count = len(result.getGlyphOrder())
            if actual != points or (seen & actual):
                raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, "
                                 f"extra {unicode_ranges(actual - points)}, overlap {unicode_ranges(seen & actual)}")
            seen |= actual
            size = dest.stat().st_size
            total += size
            print(f"{dest.name:<29} {len(actual):5} {glyph_count:7} {size:9,}", flush=True)
            # The range declarations ship on Home even for on-demand faces.
            rules.append("@font-face{font-family:Pretendard;"
                         f"src:url('/assets/fonts/{dest.name}') format('woff2');"
                         "font-style:normal;font-weight:45 930;font-display:swap;"
                         f"unicode-range:{unicode_ranges(actual)};}}")
        if required - seen or len(KSX & seen) != 2350:
            raise ValueError(f"incomplete font union: {unicode_ranges(required - seen)}")
        css = "/* Generated by scripts/build_harujido_web_font.py */\n" + "\n".join(rules) + "\n"
        (tmp / "fonts.css").write_text(css, encoding="utf-8")
        fonts = output / "fonts"
        fonts.mkdir(exist_ok=True)
        for name, _, _ in chunks:
            (tmp / f"{name}.woff2").replace(fonts / f"{name}.woff2")
        (tmp / "fonts.css").replace(output / "fonts.css")
        names = {name for name, _, _ in chunks}
        old_fonts = [fonts / "harujido-korean.woff2", fonts / "pretendard-variable.woff2",
                     *fonts.glob("pretendard-ksx-[0-9][0-9].woff2"),
                     *fonts.glob("pretendard-hangul-[0-9][0-9].woff2")]
        for stale in old_fonts:
            if stale.is_file() and stale.stem not in names:
                stale.unlink()
    print(f"{len(chunks)} chunks, {total:,} bytes, {len(seen):,} unique cmap codepoints")
    print(f"Modern Hangul {len(HANGUL & seen):,} / 11,172; KS X 1001 {len(KSX & seen):,} / 2,350; "
          f"Jamo {len(JAMO & seen)} / {len(JAMO)}; app Hanja {len(hanja & seen)} / {len(hanja)}")


def build_keyword_hanja(noto, output):
    """Build the isolated 10-Hanja subset used only by /2027 keywords."""
    points = {ord(char) for char in KEYWORD_HANJA}
    missing = points - cmap(noto)
    if missing:
        raise ValueError(f"missing keyword Hanja glyphs: {unicode_ranges(missing)}")
    fonts = output / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as scratch:
        dest = Path(scratch) / "harujido-keyword-hanja.woff2"
        write_font(subset_font(noto, points, ()), dest)
        with TTFont(dest) as result:
            actual = set(result.getBestCmap())
            glyph_count = len(result.getGlyphOrder())
        if actual != points:
            raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, "
                             f"extra {unicode_ranges(actual - points)}")
        size = dest.stat().st_size
        target = fonts / dest.name
        dest.replace(target)
    print(f"{target.name} ({glyph_count} glyphs, {size:,} bytes): {unicode_ranges(points)}")


def build_new_year(pretendard, output):
    """Build the /2027 face: the few syllables outside the core and report faces that page already loads."""
    if sha256(pretendard.read_bytes()).hexdigest() != PRETENDARD_SHA256:
        raise ValueError("expected the original PretendardVariable.ttf from the v1.3.9 release")
    sheet, dest = output / "new-year.css", output / "fonts/harujido-new-year.woff2"
    points = ((characters([STATIC / "new-year.html"]) & HANGUL)
              - cmap(STATIC / "fonts/pretendard-core.woff2") - cmap(STATIC / "fonts/pretendard-report.woff2"))
    write_font(subset_font(pretendard, points), dest)
    if (actual := cmap(dest)) != points:
        raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, extra {unicode_ranges(actual - points)}")
    css, count = re.subn(r"(harujido-new-year\.woff2[^}]*unicode-range:)[^;]+;",
                         lambda match: f"{match[1]}{unicode_ranges(points)};", sheet.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError("expected one Harujido New Year face in new-year.css")
    sheet.write_text(css, encoding="utf-8")
    print(f"{dest.name}: {len(points)} codepoints, {dest.stat().st_size:,} bytes")


def build_yut(pretendard, noto, output):
    """Build the /yut face: its Hanja and every syllable outside the home's core face."""
    if sha256(pretendard.read_bytes()).hexdigest() != PRETENDARD_SHA256:
        raise ValueError("expected the original PretendardVariable.ttf from the v1.3.9 release")
    fonts, sheet = output / "fonts", output / "yut.css"
    copy = characters([STATIC / "yut.html", STATIC / "yut.js", STATIC.parent / "yut_lots.json"])
    points = {cp for cp in copy if cp > 0x2000} - cmap(STATIC / "fonts/pretendard-core.woff2")
    hanja = points - cmap(pretendard)
    if missing := hanja - cmap(noto):
        raise ValueError(f"missing yut glyphs: {unicode_ranges(missing)}")
    font = subset_font(pretendard, points - hanja)
    add_noto_glyphs(font, noto, hanja)
    dest = fonts / "harujido-yut.woff2"
    write_font(font, dest)
    if (actual := cmap(dest)) != points:
        raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, extra {unicode_ranges(actual - points)}")
    css, count = re.subn(r"(harujido-yut\.woff2[^}]*unicode-range:)[^;]+;",
                         lambda match: f"{match[1]}{unicode_ranges(points)};", sheet.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError("expected one Harujido Yut face in yut.css")
    sheet.write_text(css, encoding="utf-8")
    print(f"{dest.name}: {len(points)} codepoints ({len(hanja)} Hanja), {dest.stat().st_size:,} bytes")


def build_stars(pretendard, noto, output):
    """Build the /stars face: its Hanja and every syllable outside the home's core face."""
    if sha256(pretendard.read_bytes()).hexdigest() != PRETENDARD_SHA256:
        raise ValueError("expected the original PretendardVariable.ttf from the v1.3.9 release")
    sheet, dest = output / "stars.css", output / "fonts/harujido-stars.woff2"
    copy = characters([STATIC / "stars.html", STATIC / "stars.js", STATIC / "birth-calendar.js",
                       STATIC.parent / "star_mansions.json"])
    points = {cp for cp in copy if cp > 0x2000} - cmap(STATIC / "fonts/pretendard-core.woff2")
    hanja = points - cmap(pretendard)
    if missing := hanja - cmap(noto):
        raise ValueError(f"missing star glyphs: {unicode_ranges(missing)}")
    font = subset_font(pretendard, points - hanja)
    add_noto_glyphs(font, noto, hanja)
    write_font(font, dest)
    if (actual := cmap(dest)) != points:
        raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, extra {unicode_ranges(actual - points)}")
    css, count = re.subn(r"(harujido-stars\.woff2[^}]*unicode-range:)[^;]+;",
                         lambda match: f"{match[1]}{unicode_ranges(points)};", sheet.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError("expected one Harujido Stars face in stars.css")
    sheet.write_text(css, encoding="utf-8")
    print(f"{dest.name}: {len(points)} codepoints ({len(hanja)} Hanja), {dest.stat().st_size:,} bytes")


def serif_text(html):
    """Return the text of every element with class="serif", the scope of the .serif rule in home.css."""
    blocks = re.findall(r'<(\w+)\b[^>]*\bclass="[^"]*\bserif\b[^"]*"[^>]*>(.*?)</\1>', html, re.S)
    return unescape("".join(re.sub(r"<[^>]+>", "", text) for _, text in blocks))


def build_serif(noto_serif, output):
    """Build the heading face of the home page. No other page loads it."""
    sheet = output / "home.css"
    points = {ord(char) for char in serif_text((STATIC / "index.html").read_text(encoding="utf-8")) if ord(char) >= 32}
    if missing := points - cmap(noto_serif):
        raise ValueError(f"missing serif glyphs: {unicode_ranges(missing)}")
    dest = output / "fonts/harujido-serif.woff2"
    write_font(subset_font(noto_serif, points), dest, "Harujido Serif")
    if (actual := cmap(dest)) != points:
        raise ValueError(f"{dest.name}: missing {unicode_ranges(points - actual)}, extra {unicode_ranges(actual - points)}")
    css, count = re.subn(r"(harujido-serif\.woff2[^}]*unicode-range:)[^;]+;",
                         lambda match: f"{match[1]}{unicode_ranges(points)};", sheet.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError("expected one Harujido Serif face in home.css")
    sheet.write_text(css, encoding="utf-8")
    print(f"{dest.name}: {len(points)} codepoints, {dest.stat().st_size:,} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pretendard", type=Path)
    parser.add_argument("--noto", type=Path, default=PLUGIN / "fonts/NotoSansCJKkr-Regular.otf")
    parser.add_argument("--noto-serif", type=Path, default=PLUGIN / "fonts/NotoSerifCJKkr-Medium.otf")
    parser.add_argument("--output-dir", type=Path, default=STATIC, help="static directory for fonts/ and fonts.css")
    parser.add_argument("--keyword-hanja-only", action="store_true",
                        help="build only fonts/harujido-keyword-hanja.woff2 without touching fonts.css")
    parser.add_argument("--new-year-only", action="store_true",
                        help="build only fonts/harujido-new-year.woff2 and its range in new-year.css (needs --pretendard)")
    parser.add_argument("--yut-only", action="store_true",
                        help="build only fonts/harujido-yut.woff2 and its range in yut.css (needs --pretendard)")
    parser.add_argument("--stars-only", action="store_true",
                        help="build only fonts/harujido-stars.woff2 and its range in stars.css (needs --pretendard)")
    parser.add_argument("--serif-only", action="store_true",
                        help="build only fonts/harujido-serif.woff2 and its range in home.css")
    args = parser.parse_args()
    if not (args.keyword_hanja_only or args.serif_only) and args.pretendard is None:
        parser.error("--pretendard is required unless --keyword-hanja-only or --serif-only is specified")
    try:
        if args.keyword_hanja_only:
            build_keyword_hanja(args.noto, args.output_dir)
        elif args.serif_only:
            build_serif(args.noto_serif, args.output_dir)
        elif args.new_year_only:
            build_new_year(args.pretendard, args.output_dir)
        elif args.yut_only:
            build_yut(args.pretendard, args.noto, args.output_dir)
        elif args.stars_only:
            build_stars(args.pretendard, args.noto, args.output_dir)
        else:
            build(args.pretendard, args.noto, args.output_dir)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
