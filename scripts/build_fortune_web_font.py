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
  Pretendard does not cover (mostly hanja such as 甲子 or 天機) and practice labels.

Every build starts from the original, unsliced font. A subset output is never
used as the source of another build: a character dropped by one build could
never come back, and a later build would silently mix in the fallback font. When
the original Pretendard file is not in ``plugins/hermes_ext/fortune_oracle/fonts``
this script leaves the checked-in ``woff2`` untouched and says so instead of
narrowing it further.

Glyph coverage is asserted by ``plugins/tests/test_fortune_oracle_web_fonts.py``
against a generated report, so a new word in the copy fails the tests instead of
rendering as a blank box.
"""
from pathlib import Path
import sys

from fontTools import subset
from fontTools.ttLib import TTFont

repo = Path(__file__).resolve().parents[1]
root = repo / "plugins/hermes_ext/fortune_oracle"
web = repo / "web/fortune_web/static"
fonts = web / "fonts"

PRETENDARD_NAMES = ("PretendardVariable.ttf", "PretendardVariable.otf")
NOTO_NAME = "NotoSansCJKkr-Regular.otf"

# ASCII, punctuation used by the UI, and every non-ASCII character that can
# reach the screen from the web sources or the interpreter copy.
BASE = set(range(0x20, 0x7F)) | {0x00B7, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D,
                                 0x2026, 0x2190, 0x2191, 0x2192, 0x2193, 0x2197, 0x25B2, 0x25BC}
FALLBACK_PRACTICE_LABELS = set(map(ord, "실천 제안 실천 방향 실천할 점 올해의 실천"))


def collect_characters(source_root: Path = root, web_root: Path = web) -> set:
    characters = set(BASE)
    for source in list(source_root.glob("*.py")) + [p for p in web_root.glob("*") if p.is_file()]:
        if source.suffix in (".py", ".html", ".js", ".css"):
            characters.update(ord(char) for char in source.read_text(encoding="utf-8") if ord(char) > 127)
    characters.update(ord(char) for char in "가나다라마바사아자차카타파하")
    return characters


def resolve_pretendard_source(source_dir: Path = root / "fonts"):
    """The original, unsliced Pretendard file, or None when this checkout lacks it."""
    for name in PRETENDARD_NAMES:
        candidate = source_dir / name
        if candidate.is_file():
            return candidate
    return None


def build(source: Path, target: Path, unicodes) -> None:
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = []
    options.name_IDs = ["*"]
    font = subset.load_font(str(source), options)
    builder = subset.Subsetter(options=options)
    builder.populate(unicodes=sorted(unicodes))
    builder.subset(font)
    target.parent.mkdir(parents=True, exist_ok=True)
    subset.save_font(font, str(target), options)
    print(f"Built {target.name}: {target.stat().st_size} bytes, {len(set(unicodes))} characters")


def build_pretendard(characters, source_dir: Path = root / "fonts", target: Path = fonts / "pretendard-variable.woff2") -> str:
    """Rebuild the product font only from the original; never from its own output."""
    source = resolve_pretendard_source(source_dir)
    if source is None:
        print(f"Skipped {target.name}: no original Pretendard font ({', '.join(PRETENDARD_NAMES)}) "
              f"in {source_dir}. The checked-in subset is left as it is — rebuild it where the "
              f"original font is available instead of slicing an already subset file.")
        return "skipped"
    build(source, target, characters)
    return "built"


def build_fallback(characters, target_pretendard: Path = fonts / "pretendard-variable.woff2",
                   target: Path = fonts / "fortune-korean.woff2", source_dir: Path = root / "fonts") -> str:
    """Keep missing characters and practice labels in the Noto subset."""
    noto = source_dir / NOTO_NAME
    if not noto.is_file():
        print(f"Skipped {target.name}: {noto} is missing.")
        return "skipped"
    covered = set(TTFont(str(target_pretendard)).getBestCmap())
    fallback = (characters - covered) | FALLBACK_PRACTICE_LABELS
    build(noto, target, fallback)
    return "built"


def main() -> int:
    characters = collect_characters()
    build_pretendard(characters)
    build_fallback(characters)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
