"""Draw the 27 mansion figures of /stars from the Yale Bright Star Catalogue.

Download bsc5.dat.gz from http://tdc-www.harvard.edu/catalogs/bsc5.html, then run:

    python scripts/build_harujido_star_figures.py --catalog /path/to/bsc5.dat.gz

Only ``figure`` in ``web/harujido_web/star_mansions.json`` changes. Which stars belong
to a mansion, and what is simplified, is recorded in ``docs/STAR_SOURCES.md``.
"""
import argparse
import gzip
import json
from math import atan2, cos, degrees, hypot, radians, sin
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "web/harujido_web/star_mansions.json"
SPAN = 200  # Every figure is scaled so its longer side has this length.
# "|" separates strokes and a trailing "*" closes one.
FIGURES = {
    "角": "Alp Vir,Zet Vir",
    "亢": "Lam Vir,Kap Vir,Iot Vir,Phi Vir",
    "氐": "Alp2 Lib,Iot Lib,Gam Lib,Bet Lib*",
    "房": "Bet1 Sco,Del Sco,Pi Sco,Rho Sco",
    "心": "Sig Sco,Alp Sco,Tau Sco",
    "尾": "Eps Sco,Mu1 Sco,Zet2 Sco,Eta Sco,The Sco,Iot1 Sco,Kap Sco,Lam Sco,Ups Sco",
    "箕": "Gam Sgr,Del Sgr,Eps Sgr,Eta Sgr*",
    "斗": "Mu Sgr,Lam Sgr,Phi Sgr,Sig Sgr,Tau Sgr,Zet Sgr,Phi Sgr",
    "女": "Eps Aqr,Mu Aqr,4 Aqr,3 Aqr*",
    "虛": "Bet Aqr,Alp Equ",
    "危": "Alp Aqr,The Peg,Eps Peg",
    "室": "Alp Peg,Bet Peg",
    "壁": "Gam Peg,Alp And",
    "奎": "Eta And,Zet And,65 Psc,Eps And,Del And,Pi And,Nu And,Mu And,Bet And,Sig Psc,Tau Psc,91 Psc,Ups Psc,Phi Psc,Chi Psc,Psi1 Psc*",
    "婁": "Gam Ari,Bet Ari,Alp Ari",
    "胃": "35 Ari,39 Ari,41 Ari*",
    "昴": "19 Tau,17 Tau,23 Tau,Eta Tau,20 Tau,21 Tau,19 Tau|Eta Tau,27 Tau",
    "畢": "Eps Tau,Del3 Tau,Del1 Tau,Gam Tau,71 Tau,The1 Tau,Alp Tau|Gam Tau,Lam Tau",
    "觜": "Lam Ori,Phi1 Ori,Phi2 Ori*",
    "參": "Zet Ori,Eps Ori,Del Ori|Alp Ori,Zet Ori,Kap Ori|Gam Ori,Del Ori,Bet Ori|42 Ori,The1 Ori,Iot Ori",
    "井": "Mu Gem,Nu Gem,Gam Gem,Xi Gem|Eps Gem,36 Gem,Zet Gem,Lam Gem|Mu Gem,Eps Gem|Nu Gem,36 Gem|Gam Gem,Zet Gem|Xi Gem,Lam Gem",
    "鬼": "The Cnc,Eta Cnc,Gam Cnc,Del Cnc*|Eps Cnc",
    "柳": "Del Hya,Sig Hya,Eta Hya,Rho Hya,Eps Hya,Zet Hya,Ome Hya,The Hya",
    "星": "Iot Hya,Tau2 Hya,Tau1 Hya,Alp Hya,27 Hya,26 Hya",
    "張": "Ups1 Hya,Lam Hya,Mu Hya,HD87344*|Ups1 Hya,Kap Hya|Mu Hya,Phi3 Hya",
    "翼": "Alp Crt,Gam Crt,Zet Crt,Eta Crt|Gam Crt,Del Crt,Alp Crt|Bet Crt,Alp Crt,Nu Hya|Bet Crt,Gam Crt|Del Crt,Eps Crt,The Crt|Eps Crt,Iot Crt,Kap Crt|Lam Crt,Eps Crt",
    "軫": "Gam Crv,Eps Crv,Bet Crv,Del Crv*",
}


def catalog(path):
    """Bayer, Flamsteed or HD name -> right ascension, declination, magnitude (J2000)."""
    names = {}
    with gzip.open(path, "rt", encoding="latin-1") as lines:
        for line in lines:
            try:
                ascension = 15 * (int(line[75:77]) + int(line[77:79]) / 60 + float(line[79:83]) / 3600)
                declination = int(line[84:86]) + int(line[86:88]) / 60 + int(line[88:90]) / 3600
                star = (ascension, -declination if line[83] == "-" else declination, float(line[102:107]))
            except ValueError:
                continue  # Fourteen entries are novae or clusters without a position.
            number, letter, index, area = (line[a:b].strip() for a, b in ((4, 7), (7, 10), (10, 11), (11, 14)))
            for name in (letter and f"{letter}{index} {area}", letter and f"{letter} {area}",
                         number and f"{number} {area}", line[25:31].strip() and f"HD{line[25:31].strip()}"):
                # Components of a double star share one name. Draw the brightest.
                if name and (name not in names or star[2] < names[name][2]):
                    names[name] = star
    return names


def figure(spec, names):
    strokes = [stroke.rstrip("*").split(",") + ([stroke.split(",")[0]] if stroke.endswith("*") else [])
               for stroke in spec.split("|")]
    order = list(dict.fromkeys(name for stroke in strokes for name in stroke))
    sky = [(radians(names[name][0]), radians(names[name][1])) for name in order]
    x, y, z = (sum(values) for values in zip(*((cos(d) * cos(a), cos(d) * sin(a), sin(d)) for a, d in sky)))
    a0, d0 = atan2(y, x), atan2(z, hypot(x, y))
    points = []
    for a, d in sky:  # Gnomonic projection, north up and east left, as seen from the ground.
        depth = sin(d0) * sin(d) + cos(d0) * cos(d) * cos(a - a0)
        points.append((-degrees(cos(d) * sin(a - a0) / depth),
                       -degrees((cos(d0) * sin(d) - sin(d0) * cos(d) * cos(a - a0)) / depth)))
    xs, ys = zip(*points)
    scale = SPAN / max(max(xs) - min(xs), max(ys) - min(ys))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return {"stars": [[round((px - cx) * scale, 1), round((py - cy) * scale, 1), round(names[name][2], 1)]
                      for name, (px, py) in zip(order, points, strict=True)],
            "lines": [[order.index(name) for name in stroke] for stroke in strokes if len(stroke) > 1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--catalog", type=Path, required=True)
    names = catalog(parser.parse_args().catalog)
    mansions = json.loads(DATA.read_text(encoding="utf-8"))
    for mansion in mansions:
        mansion["figure"] = figure(FIGURES[mansion["hanja"]], names)
    rows = ",\n".join(json.dumps(mansion, ensure_ascii=False) for mansion in mansions)
    DATA.write_text(f"[\n{rows}\n]\n", encoding="utf-8")
    print(f"{len(mansions)} figures, {sum(len(m['figure']['stars']) for m in mansions)} stars")


if __name__ == "__main__":
    main()
