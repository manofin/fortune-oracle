"""The 27 birth mansions of the Xiuyao jing, with figures drawn from a modern catalogue.

``star_mansions.json`` keeps the site's own reading apart from its summary of the sutra.
``docs/STAR_SOURCES.md`` records the rule, the edition and what the figures simplify.
"""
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
    return {"dots": dots, "segments": [(*dots[a][:2], *dots[b][:2])
                                       for line in figure["lines"] for a, b in zip(line, line[1:])]}


def _ring(count, outer=152, inner=112, center=160):
    """One cell per mansion, counterclockwise from the top as the sky is seen from below."""
    def point(radius, angle):
        return f"{center + radius * cos(angle):.2f} {center + radius * sin(angle):.2f}"

    step = 2 * pi / count
    for index in range(count):
        end = -pi / 2 - (index - .5) * step
        start = end - step
        middle, radius = end - step / 2, (outer + inner) / 2
        yield {"path": f"M{point(outer, start)}A{outer} {outer} 0 0 1 {point(outer, end)}"
                       f"L{point(inner, end)}A{inner} {inner} 0 0 0 {point(inner, start)}Z",
               "x": round(center + radius * cos(middle), 2), "y": round(center + radius * sin(middle), 2)}


_ROWS = json.loads(Path(__file__).with_name("star_mansions.json").read_text(encoding="utf-8"))
MANSIONS = tuple({**row, **_drawing(row["figure"]), "cell": cell}
                 for row, cell in zip(_ROWS, _ring(len(_ROWS)), strict=True))
