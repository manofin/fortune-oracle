"""The 27 birth mansions of the Xiuyao jing, with figures drawn from a modern catalogue.

``star_mansions.json`` keeps the site's own reading apart from its summary of the sutra.
``docs/STAR_SOURCES.md`` records the rule, the edition and what the figures simplify.
"""
from collections import Counter
import json
from math import cos, pi, sin
from pathlib import Path

# The mansion of each lunar month's full moon, months 1 to 12 (volume 2 of the sutra).
FULL_MOONS = "翼角氐心箕女室婁昴觜鬼星"
SOURCES = {
    "rule": "https://kabc.dongguk.edu/m/content/view?dataId=ABC_IT_K1367_T_002",
    "chart": "https://www.gogung.go.kr/gogung/pgm/psgudMng/view.do?psgudSn=360506&menuNo=800065",
}


def _drawing(figure):
    """Circles and segments around the origin; brighter stars are larger."""
    dots = [(x, y, round(max(2.1, 6.2 - .75 * magnitude), 1)) for x, y, magnitude in figure["stars"]]
    xs = [x for x, _, _ in dots]
    ys = [y for _, y, _ in dots]
    max_x = max(abs(x) for x in xs)
    max_y = max(abs(y) for y in ys)
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)
    narrow = (span_x / max(span_y, 1)) < 0.35
    pad = 24
    vx = max(round(max_x + pad), 124)
    vy = 132 if narrow else max(round(max_y + pad), 78)
    return {
        "dots": dots,
        "segments": [(*dots[a][:2], *dots[b][:2]) for line in figure["lines"] for a, b in zip(line, line[1:])],
        "view_box": f"{-vx} {-vy} {2 * vx} {2 * vy}",
        "narrow": narrow,
    }


def _ring(count, outer=154, inner=108, center=160):
    """One cell per mansion, counterclockwise from the top as the sky is seen from below."""
    def point(radius, angle):
        return f"{center + radius * cos(angle):.2f} {center + radius * sin(angle):.2f}"

    step = 2 * pi / count
    r_reading = outer - 12.5
    r_hanja = inner + 12.5
    for index in range(count):
        end = -pi / 2 - (index - .5) * step
        start = end - step
        middle, radius = end - step / 2, (outer + inner) / 2
        yield {
            "path": f"M{point(outer, start)}A{outer} {outer} 0 0 1 {point(outer, end)}"
                    f"L{point(inner, end)}A{inner} {inner} 0 0 0 {point(inner, start)}Z",
            "x": round(center + radius * cos(middle), 2),
            "y": round(center + radius * sin(middle), 2),
            "reading_x": round(center + r_reading * cos(middle), 2),
            "reading_y": round(center + r_reading * sin(middle), 2),
            "hanja_x": round(center + r_hanja * cos(middle), 2),
            "hanja_y": round(center + r_hanja * sin(middle), 2),
        }


_ROWS = json.loads(Path(__file__).with_name("star_mansions.json").read_text(encoding="utf-8"))
_READING_COUNTS = Counter(row["reading"] for row in _ROWS)
MANSIONS = tuple({**row, **_drawing(row["figure"]), "cell": cell,
                  "duplicate_reading": _READING_COUNTS[row["reading"]] > 1}
                 for row, cell in zip(_ROWS, _ring(len(_ROWS)), strict=True))
