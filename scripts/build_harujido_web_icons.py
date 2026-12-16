"""Build the home-screen app icons from the OG brand mark, offline.

The five-color ring from build_harujido_web_og_image.py sits on the dark brand paper.
The deterministic PNGs are checked in and rebuilt when the brand mark changes.
Requires Pillow (web/requirements-test.txt).
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web/harujido_web/static"
PAPER = "#17231f"  # colors.dark.paper
RING_COLORS = ("#3f9a6c", "#d6513c", "#b4841f", "#7d8794", "#2e4b7c")
SUPERSAMPLE = 4

# (file name, edge px, ring diameter as a share of the edge)
# The maskable ring fits inside the 80% safe circle that launchers may crop to.
ICONS = (
    ("icon-192.png", 192, 0.62),
    ("icon-512.png", 512, 0.62),
    ("icon-maskable-512.png", 512, 0.46),
    ("apple-touch-icon.png", 180, 0.58),
)


def draw(edge, share):
    size = edge * SUPERSAMPLE
    center = (size - 1) / 2
    outer = size * share / 2
    inner = outer * 13 / 21
    image = Image.new("RGB", (size, size), PAPER)
    canvas = ImageDraw.Draw(image)
    outer_box = (center - outer, center - outer, center + outer, center + outer)
    for index, color in enumerate(RING_COLORS):
        canvas.pieslice(outer_box, -90 + index * 72, -90 + (index + 1) * 72, fill=color)
    canvas.ellipse((center - inner, center - inner, center + inner, center + inner), fill=PAPER)
    return image.resize((edge, edge), Image.Resampling.LANCZOS)


def main():
    target = STATIC / "icons"
    target.mkdir(exist_ok=True)
    for name, edge, share in ICONS:
        path = target / name
        draw(edge, share).save(path, format="PNG", optimize=True)
        print(f"Built {name}: {edge}x{edge}, {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
