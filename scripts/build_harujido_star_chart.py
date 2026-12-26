"""Draw the home page's star chart (web/harujido_web/static/icons/star-chart.svg).

The layout follows 「천상열차분야지도」: the pole in the centre, east on the left and
north at the top, circles for the stars that never set and never rise at Hanyang, the
celestial equator, an ecliptic drawn as an offset circle of the same size, and radial
lines for the 28 lodges. Source for that description: 한국민족문화대백과사전 E0055909.

It is a new drawing, not a tracing. Star positions come from the Yale Bright Star
Catalogue (5th ed.) and are carried back to 1395 by precession. Asterism lines are
limited to the Big Dipper. The drawing is decoration; no reading uses it.

Download bsc5-short.json (MIT) from github.com/brettonw/YaleBrightStarCatalog, then:

    python scripts/build_harujido_star_chart.py --catalogue /path/to/bsc5-short.json
"""
import argparse
from hashlib import sha256
import json
from math import asin, atan2, cos, degrees, pi, radians, sin
from pathlib import Path
import re

REPO = Path(__file__).resolve().parents[1]
OUTPUT = REPO / "web/harujido_web/static/icons/star-chart.svg"
CATALOGUE_SHA256 = "94b0581379ef9ea49f1ce664734a06d2fbbff2d7487f926acad3e9ef0960e0d8"
YEAR = 1395
HANYANG_LATITUDE = 37.57
OBLIQUITY = 23.5
CENTRE, OUTER = 500, 478
FAINTEST = 3.3
# Upper magnitude limit and dot width in the 1000-unit drawing.
DOTS = ((1.0, 11), (2.0, 8), (2.75, 6), (FAINTEST, 4))
# The star that opens each lodge, from 각 to 진. Their spacing in 100 BCE matches the
# traditional widths (12, 9, 15, 5, 5, 18, 11, 26¼, …) within two degrees.
LODGES = (
    ("각", "α", "Vir"), ("항", "κ", "Vir"), ("저", "α²", "Lib"), ("방", "π", "Sco"),
    ("심", "σ", "Sco"), ("미", "μ¹", "Sco"), ("기", "γ²", "Sgr"), ("두", "φ", "Sgr"),
    ("우", "β¹", "Cap"), ("여", "ε", "Aqr"), ("허", "β", "Aqr"), ("위", "α", "Aqr"),
    ("실", "α", "Peg"), ("벽", "γ", "Peg"), ("규", "ζ", "And"), ("루", "β", "Ari"),
    ("위", "35", "Ari"), ("묘", "17", "Tau"), ("필", "ε", "Tau"), ("자", "φ¹", "Ori"),
    ("삼", "δ", "Ori"), ("정", "μ", "Gem"), ("귀", "θ", "Cnc"), ("류", "δ", "Hya"),
    ("성", "α", "Hya"), ("장", "υ¹", "Hya"), ("익", "α", "Crt"), ("진", "γ", "Crv"),
)
DIPPER = "αβγδεζη"


def position(star):
    """Return J2000 right ascension and declination in radians."""
    hours, minutes, seconds = map(float, re.fullmatch(r"(\d+)h (\d+)m ([\d.]+)s", star["RA"]).groups())
    sign, deg, arcmin, arcsec = re.fullmatch(r"([+-])(\d+)° (\d+)′ (\d+)″", star["Dec"]).groups()
    dec = float(deg) + float(arcmin) / 60 + float(arcsec) / 3600
    return radians((hours + minutes / 60 + seconds / 3600) * 15), radians(-dec if sign == "-" else dec)


def precess(ra, dec, year):
    """Carry a J2000 position to another equinox (Lieske 1977). Proper motion is ignored."""
    t, arcsec = (year - 2000) / 100, radians(1 / 3600)
    zeta = (2306.2181 * t + .30188 * t**2 + .017998 * t**3) * arcsec
    z = (2306.2181 * t + 1.09468 * t**2 + .018203 * t**3) * arcsec
    theta = (2004.3109 * t - .42665 * t**2 - .041833 * t**3) * arcsec
    a = cos(dec) * sin(ra + zeta)
    b = cos(theta) * cos(dec) * cos(ra + zeta) - sin(theta) * sin(dec)
    c = sin(theta) * cos(dec) * cos(ra + zeta) + cos(theta) * sin(dec)
    return (atan2(a, b) + z) % (2 * pi), asin(c)


def find(stars, name, constellation):
    field = "F" if name.isdigit() else "B"
    # The catalogue leaves the superscript off some double stars.
    for candidate in dict.fromkeys((name, name.rstrip("¹²"), name + "¹", name + "²")):
        for star in stars:
            if star.get(field) == candidate and star.get("C") == constellation:
                return star
    raise ValueError(f"star not found: {name} {constellation}")


def draw(stars):
    stars = [star for star in stars if "RA" in star]
    lodge_ra = [precess(*position(find(stars, name, constellation)), YEAR)[0]
                for _, name, constellation in LODGES]
    north = lodge_ra[10]  # 허수(虛宿), the middle lodge of the north, sits at the top.
    lowest = HANYANG_LATITUDE - 90
    scale = OUTER / (90 - lowest)

    def radius(dec):
        return (90 - dec) * scale

    def point(ra, distance):
        angle = ra - north  # Clockwise, as the sky looks from below.
        return round(CENTRE + distance * sin(angle)), round(CENTRE - distance * cos(angle))

    inner, equator = radius(-lowest), radius(0)
    lines = []
    for ra in lodge_ra:
        (x1, y1), (x2, y2) = point(ra, inner), point(ra, OUTER)
        lines.append(f"M{x1} {y1}L{x2} {y2}")
    # The ecliptic runs from 23.5° north (summer solstice, 6h) to 23.5° south (18h).
    offset = OBLIQUITY * scale
    ecliptic = point(radians(270), offset)

    dots = [[] for _ in DOTS]
    for star in stars:
        magnitude = float(star["V"])
        ra, dec = precess(*position(star), YEAR)
        if magnitude > FAINTEST or degrees(dec) <= lowest:
            continue
        size = next(i for i, (limit, _) in enumerate(DOTS) if magnitude <= limit)
        dots[size].append(point(ra, radius(degrees(dec))))
    dipper = []
    for name in DIPPER:
        ra, dec = precess(*position(find(stars, name, "UMa")), YEAR)
        dipper.append("{} {}".format(*point(ra, radius(degrees(dec)))))
    counts = [len(group) for group in dots]

    def dot_path(points):
        """Zero-length strokes with round caps. Short steps from left to right compress best."""
        points = sorted(points)
        steps = [(x - px, y - py) for (px, py), (x, y) in zip(points, points[1:])]
        return "M{} {}h0".format(*points[0]) + "".join(f"m{x}{y}h0" if y < 0 else f"m{x} {y}h0" for x, y in steps)

    # One mid-tone per role keeps the file usable on both page themes.
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" fill="none" '
        'stroke="#748374" stroke-linecap="round">'
        f'<g stroke-opacity=".5"><circle cx="500" cy="500" r="{inner:.0f}"/>'
        f'<circle cx="500" cy="500" r="{equator:.0f}"/>'
        f'<circle cx="500" cy="500" r="{OUTER}"/><circle cx="500" cy="500" r="499"/>'
        f'<path d="{"".join(lines)}"/></g>'
        f'<circle cx="{ecliptic[0]}" cy="{ecliptic[1]}" r="{equator:.0f}" stroke="#b5604a" stroke-opacity=".7"/>'
        # 365¼ divisions, the old count of degrees in a full circle.
        '<circle cx="500" cy="500" r="488" stroke-width="14" stroke-opacity=".45" stroke-linecap="butt" '
        'pathLength="365.25" stroke-dasharray=".14 .86"/>'
        f'<path d="M{"L".join(dipper)}" stroke-width="1.6"/>'
        + "".join(f'<path d="{dot_path(group)}" stroke-width="{width}"/>'
                  for group, (_, width) in zip(dots, DOTS, strict=True))
        + "</svg>\n"
    )
    return svg, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    data = args.catalogue.read_bytes()
    if sha256(data).hexdigest() != CATALOGUE_SHA256:
        parser.exit(1, "expected bsc5-short.json from brettonw/YaleBrightStarCatalog\n")
    svg, counts = draw(json.loads(data))
    args.output.write_text(svg, encoding="utf-8")
    print(f"{args.output.name}: {sum(counts)} stars {counts}, {len(svg):,} bytes")


if __name__ == "__main__":
    main()
