"""Build the checked-in web fonts from the OFL-licensed source fonts.

Build dependencies only: fonttools and brotli. No external font request at runtime.
Keep web/fortune_web/static/fonts/OFL.txt and Pretendard-OFL.txt with the outputs.

Issue #12 pins a first-screen transfer budget of about 300KB. The previous
outputs carried the whole Hangul syllable range in both files (about 3.3MB), so
each build now keeps only the characters the web UI and the reading copy can
actually produce:

* ``pretendard-variable.woff2`` — the product font, subset to every character in
  the web sources and the interpreter copy (variable weights stay intact).
* ``fortune-korean.woff2`` — the Noto fallback, subset to the characters that
  Pretendard does not cover (mostly hanja such as 甲子 or 天機).

Glyph coverage is asserted by ``plugins/tests/test_fortune_oracle_web_fonts.py``
against a generated report, so a new word in the copy fails the tests instead of
rendering as a blank box.
"""
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

repo = Path(__file__).resolve().parents[1]
root = repo / "plugins/hermes_ext/fortune_oracle"
web = repo / "web/fortune_web/static"
fonts = web / "fonts"

# ASCII, punctuation used by the UI, and every non-ASCII character that can
# reach the screen from the web sources or the interpreter copy.
base = set(range(0x20, 0x7F)) | {0x00B7, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D,
                                 0x2026, 0x2190, 0x2191, 0x2192, 0x2193, 0x2197, 0x25B2, 0x25BC}
characters = set(base)
for source in list(root.glob("*.py")) + [p for p in web.glob("*") if p.is_file()]:
    if source.suffix in (".py", ".html", ".js", ".css"):
        characters.update(ord(char) for char in source.read_text(encoding="utf-8") if ord(char) > 127)
characters.update(ord(char) for char in "가나다라마바사아자차카타파하")

options = subset.Options()
options.flavor = "woff2"
options.layout_features = []
options.name_IDs = ["*"]


def build(source: Path, target: Path, unicodes) -> None:
    font = subset.load_font(str(source), options)
    builder = subset.Subsetter(options=options)
    builder.populate(unicodes=sorted(unicodes))
    builder.subset(font)
    target.parent.mkdir(parents=True, exist_ok=True)
    subset.save_font(font, str(target), options)
    print(f"Built {target.name}: {target.stat().st_size} bytes, {len(set(unicodes))} characters")


pretendard = fonts / "pretendard-variable.woff2"
# The repository keeps only the built woff2 for Pretendard; subset from it when
# the upstream TTF is not present, writing through a temporary file.
pretendard_source = root / "fonts/PretendardVariable.ttf"
if not pretendard_source.exists():
    pretendard_source = pretendard
target = pretendard
if pretendard_source == pretendard:
    target = fonts / "pretendard-variable.woff2.tmp"
build(pretendard_source, target, characters)
if target != pretendard:
    target.replace(pretendard)
    print(f"Built {pretendard.name}: {pretendard.stat().st_size} bytes, {len(characters)} characters")

covered = set(TTFont(str(pretendard)).getBestCmap())
fallback = characters - covered
build(root / "fonts/NotoSansCJKkr-Regular.otf", fonts / "fortune-korean.woff2", fallback or {0x20})
