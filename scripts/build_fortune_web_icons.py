"""Build the home-screen app icons from the checked-in brand font, offline.

The mark mirrors the header's `.brand-mark`: 日 in --paper on --accent.
Output is deterministic and contains no profile or reading data. Run once after
changing the brand colors or font; the PNGs are checked in, never generated per request.
Requires Pillow (web/requirements-test.txt).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web/fortune_web/static"
FONT = ROOT / "plugins/hermes_ext/fortune_oracle/fonts/NotoSerifCJKkr-Medium.otf"
ACCENT = (0xA6, 0x42, 0x2D)  # --accent (light)
PAPER = (0xF6, 0xF4, 0xED)   # --paper (light)

# (file name, edge px, glyph height as a share of the edge)
# "maskable" keeps the glyph inside the 80% safe circle that launchers may crop to.
ICONS = (
    ("icon-192.png", 192, 0.62),
    ("icon-512.png", 512, 0.62),
    ("icon-maskable-512.png", 512, 0.46),
    ("apple-touch-icon.png", 180, 0.58),
)


def draw(edge, share):
    image = Image.new("RGB", (edge, edge), ACCENT)
    canvas = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), size=max(8, int(edge * share)))
    left, top, right, bottom = canvas.textbbox((0, 0), "日", font=font)
    x = (edge - (right - left)) / 2 - left
    y = (edge - (bottom - top)) / 2 - top
    canvas.text((x, y), "日", font=font, fill=PAPER)
    return image


def main():
    target = STATIC / "icons"
    target.mkdir(exist_ok=True)
    for name, edge, share in ICONS:
        path = target / name
        draw(edge, share).save(path, format="PNG", optimize=True)
        print(f"Built {name}: {edge}x{edge}, {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
