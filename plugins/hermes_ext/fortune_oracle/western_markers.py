"""Versioned marker facts from tropical Western planet positions and aspects.

Rules search the ten bodies in PLANET_NAMES, including the outer planets.
The traditional domicile and exaltation tables apply only to the seven bodies
from Sun through Saturn. Detriment and fall use the signs opposite those tables.
Chiron is absent from DE440s. Interception is inapplicable to Whole Sign houses.
Void of Course Moon and fixed stars are outside this rule set.
"""

from collections.abc import Mapping
from itertools import combinations
import math

from .western_schema import MAJOR_ASPECTS, PLANET_NAMES, TROPICAL_SIGNS, longitude_separation


SCHEMA_VERSION = 1
RULE_VERSION = "western-markers-v1"

_ELEMENTS = ("fire", "earth", "air", "water")
_DOMICILE_RULERS = dict(zip(TROPICAL_SIGNS, (
    "Mars", "Venus", "Mercury", "Moon", "Sun", "Mercury",
    "Venus", "Mars", "Jupiter", "Saturn", "Saturn", "Jupiter",
)))
_EXALTATIONS = {
    "Sun": "Aries", "Moon": "Taurus", "Mercury": "Virgo", "Venus": "Pisces",
    "Mars": "Capricorn", "Jupiter": "Cancer", "Saturn": "Libra",
}
_NON_LUMINARIES = tuple(name for name in PLANET_NAMES if name not in ("Sun", "Moon"))
_QUINCUNX_ORB = 3
_STELLIUM_THRESHOLD = 3
_SOLAR_LIMITS = (
    ("condition_cazimi", "카지미", 17 / 60),
    ("condition_combust", "컴버스트", 8.5),
    ("condition_under_beams", "언더 더 빔즈", 15),
)


def _rule(rule_id, label, evidence, complete):
    status = "detected" if evidence else ("not_detected" if complete else "insufficient_input")
    return {"id": rule_id, "label": label, "status": status, "evidence": evidence}


def _valid_longitude(value):
    return type(value) in (float, int) and 0 <= value < 360


def _positions(rows):
    """Reject ambiguous (duplicate) names instead of picking an input order."""
    candidates = {}
    for row in rows if isinstance(rows, (list, tuple)) else ():
        if isinstance(row, Mapping) and row.get("name") in PLANET_NAMES:
            name = row["name"]
            candidates[name] = None if name in candidates else row

    positions, retrograde, missing, invalid = {}, {}, [], []
    for name in PLANET_NAMES:
        if name not in candidates:
            missing.append(name)
            continue
        row = candidates[name]
        if row is None or not _valid_longitude(row.get("longitude")):
            invalid.append(name)
            continue
        positions[name] = row["longitude"]
        if type(row.get("retrograde")) is bool:
            retrograde[name] = row["retrograde"]
    return positions, retrograde, missing, invalid


def _major_orbs(orb_table):
    limits = {name: spec["orb_default"] for name, spec in MAJOR_ASPECTS.items()}
    if isinstance(orb_table, Mapping):
        for name, default in limits.items():
            value = orb_table.get(name, default)
            if type(value) is int or (type(value) is float and math.isfinite(value)):
                limits[name] = value
    return limits


def _aspect_graph(positions, aspects, orbs):
    """Undirected neighbors per aspect. Only Yods use the extra quincunx edges."""
    graph = {kind: {name: set() for name in positions} for kind in (*MAJOR_ASPECTS, "quincunx")}

    def connect(kind, left, right):
        graph[kind][left].add(right)
        graph[kind][right].add(left)

    complete = True
    if aspects is not None:
        complete = isinstance(aspects, (list, tuple))
        for aspect in aspects if complete else ():
            if not isinstance(aspect, Mapping):
                complete = False
                continue
            kind, left, right = (aspect.get(k) for k in ("type", "planet1", "planet2"))
            if (not all(isinstance(key, str) for key in (kind, left, right))
                    or kind not in MAJOR_ASPECTS or left == right
                    or left not in positions or right not in positions):
                complete = False
                continue
            distance = longitude_separation(positions[left], positions[right])
            if abs(distance - MAJOR_ASPECTS[kind]["angle"]) > orbs[kind]:
                complete = False
                continue
            connect(kind, left, right)

    for left, right in combinations(positions, 2):
        distance = longitude_separation(positions[left], positions[right])
        if abs(distance - 150) <= _QUINCUNX_ORB:
            connect("quincunx", left, right)
        if aspects is None:
            for kind, spec in MAJOR_ASPECTS.items():
                if abs(distance - spec["angle"]) <= orbs[kind]:
                    connect(kind, left, right)
    return graph, complete


def _pattern_rules(signs, graph, complete):
    trines = graph["trine"]
    squares = graph["square"]
    oppositions = graph["opposition"]
    sextiles = graph["sextile"]
    grand_trines, kites = [], []
    for triangle in combinations(signs, 3):
        if not all(right in trines[left] for left, right in combinations(triangle, 2)):
            continue
        elements = {_ELEMENTS[TROPICAL_SIGNS.index(signs[name]) % 4] for name in triangle}
        element = elements.pop() if len(elements) == 1 else "mixed"
        grand_trines.append({"planets": list(triangle), "element": element})
        for fourth in signs:
            if fourth in triangle:
                continue
            for vertex in triangle:
                if (fourth in oppositions[vertex]
                        and all(fourth in sextiles[name] for name in triangle if name != vertex)):
                    kites.append({"planets": [p for p in signs if p in triangle or p == fourth],
                                  "opposed_vertex": vertex, "opposing_planet": fourth})

    def triangles_with_apex(base_edges, side_edges):
        evidence = []
        for left, right in combinations(signs, 2):
            if right in base_edges[left]:
                for apex in signs:
                    if apex in side_edges[left] and apex in side_edges[right]:
                        evidence.append({"planets": [p for p in signs if p in (left, right, apex)],
                                         "apex": apex})
        return evidence

    axes = [(a, b) for a, b in combinations(signs, 2) if b in oppositions[a]]
    crosses = []
    for first, second in combinations(axes, 2):
        if all(b in squares[a] for a in first for b in second):
            crosses.append({"planets": [p for p in signs if p in first or p in second],
                            "oppositions": [list(first), list(second)]})

    yield _rule("pattern_grand_trine", "그랜드 트라인", grand_trines, complete)
    yield _rule("pattern_t_square", "T-스퀘어", triangles_with_apex(oppositions, squares), complete)
    yield _rule("pattern_grand_cross", "그랜드 크로스", crosses, complete)
    yield _rule("pattern_kite", "카이트", kites, complete)
    yield _rule("pattern_yod", "요드", triangles_with_apex(sextiles, graph["quincunx"]), complete)


def _condition_rules(positions, retrograde):
    retro = [{"planet": p} for p in _NON_LUMINARIES if retrograde.get(p)]
    yield _rule("condition_retrograde", "역행 행성", retro,
                all(p in retrograde for p in _NON_LUMINARIES))

    solar = {rule_id: [] for rule_id, _, _ in _SOLAR_LIMITS}
    if "Sun" in positions:
        for planet in _NON_LUMINARIES:
            if planet not in positions:
                continue
            sun, longitude = positions["Sun"], positions[planet]
            for rule_id, _, limit in _SOLAR_LIMITS:
                # Compare longitude to the inclusive endpoints. Subtracting two
                # longitudes could round an exact 17' endpoint outside the band.
                lower, upper = (sun - limit) % 360, (sun + limit) % 360
                if lower <= upper:
                    inside = lower <= longitude <= upper
                else:
                    inside = longitude >= lower or longitude <= upper
                if inside:
                    solar[rule_id].append({"planet": planet, "separation": longitude_separation(sun, longitude)})
                    break
    complete = "Sun" in positions and all(p in positions for p in _NON_LUMINARIES)
    for rule_id, label, _ in _SOLAR_LIMITS:
        yield _rule(rule_id, label, solar[rule_id], complete)


def _dignity_rules(signs):
    traditional = {name: signs[name] for name in _EXALTATIONS if name in signs}
    complete = len(traditional) == len(_EXALTATIONS)
    opposite = {p: TROPICAL_SIGNS[(TROPICAL_SIGNS.index(sign) + 6) % 12]
                for p, sign in traditional.items()}
    for rule_id, label, placements, domicile in (
        ("dignity_domicile", "도미실", traditional, True),
        ("dignity_exaltation", "이그절테이션", traditional, False),
        ("dignity_detriment", "디트리먼트", opposite, True),
        ("dignity_fall", "폴", opposite, False),
    ):
        evidence = [{"planet": p, "sign": traditional[p]} for p, sign in placements.items()
                    if (_DOMICILE_RULERS[sign] == p if domicile else _EXALTATIONS[p] == sign)]
        yield _rule(rule_id, label, evidence, complete)

    pairs = [{"planets": [a, b], "signs": [traditional[a], traditional[b]]}
             for a, b in combinations(traditional, 2)
             if _DOMICILE_RULERS[traditional[a]] == b and _DOMICILE_RULERS[traditional[b]] == a]
    yield _rule("dignity_mutual_reception", "상호 리셉션", pairs, complete)


def _mean_nodes(north):
    if not _valid_longitude(north):
        return []
    north_sign = int(north // 30)
    south_sign = (north_sign + 6) % 12
    south = north + 180 if north < 180 else north - 180
    # A longitude just below a cusp can round up across the opposite cusp
    # during addition (e.g. 179.99999999999997 + 180 rounds to 360).
    upper = (south_sign + 1) * 30
    if south >= upper:
        south = math.nextafter(upper, -math.inf)
    return [{"node": node, "longitude": lon, "sign": TROPICAL_SIGNS[sign], "degree": north % 30}
            for node, lon, sign in (("north", north, north_sign), ("south", south, south_sign))]


def evaluate_western_markers(planet_positions, aspects=None, mean_node_longitude=None, *, orb_table=None):
    """Evaluate P1 rules on structured bridge facts without mutating the input.

    Rows are planet_positions (name, tropical longitude in [0, 360), optional
    boolean retrograde) and aspect_details (planet1, planet2, type). A supplied
    aspect list is the chart's complete list of major edges (empty means none).
    Supply the chart's orb_table for custom orbs. Malformed or geometrically
    inconsistent edges are discarded and withhold negative pattern results.
    If aspects are omitted, major edges are calculated from longitude. Quincunxes
    always use longitude. The optional node is the tropical mean ascending node.

    An observed match settles a rule on partial input. A negative result needs
    all inputs for that rule. Coverage.complete measures the ten longitudes;
    retrograde flags, supplied aspect records and node have separate coverage.
    Rules and evidence use fixed planet order, independent of input row order.
    """
    positions, retrograde, missing, invalid = _positions(planet_positions)
    signs = {planet: TROPICAL_SIGNS[int(lon // 30)] for planet, lon in positions.items()}
    complete = len(positions) == len(PLANET_NAMES)
    orbs = _major_orbs(orb_table)
    graph, aspects_valid = _aspect_graph(positions, aspects, orbs)
    rules = list(_pattern_rules(signs, graph, complete and aspects_valid))

    stelliums = []
    for sign in TROPICAL_SIGNS:
        planets = [p for p in signs if signs[p] == sign]
        if len(planets) >= _STELLIUM_THRESHOLD:
            stelliums.append({"planets": planets, "sign": sign})
    rules.append(_rule("pattern_stellium", "스텔리움", stelliums, complete))
    rules.extend(_condition_rules(positions, retrograde))
    rules.extend(_dignity_rules(signs))

    for rule_id, label, start in (("degree_critical_zero", "별자리 시작 도수", 0),
                                  ("degree_anaretic_29", "아나레틱 도수", 29)):
        evidence = [{"planet": p, "sign": signs[p], "degree": lon % 30}
                    for p, lon in positions.items() if start <= lon % 30 < start + 1]
        rules.append(_rule(rule_id, label, evidence, complete))

    nodes = _mean_nodes(mean_node_longitude)
    rules.append(_rule("point_lunar_nodes", "평균 달 교점", nodes, bool(nodes)))

    coverage = {
        "expected_planets": list(PLANET_NAMES), "available_planets": list(positions),
        "missing_planets": missing, "invalid_planets": invalid, "complete": complete,
        "missing_retrograde_flags": [p for p in _NON_LUMINARIES if p not in retrograde],
        "mean_node_available": bool(nodes), "aspect_records_valid": aspects_valid,
        "rule_conventions": {
            "zodiac": "tropical", "pattern_planets": list(PLANET_NAMES),
            "major_aspect_source": "planet_longitudes" if aspects is None else "aspect_details",
            "major_aspect_orbs": orbs, "quincunx_angle": 150, "quincunx_orb": _QUINCUNX_ORB,
            "grand_trine_element": "shared sign element, or mixed for out-of-sign trines",
            "stellium_grouping": "same sign", "stellium_threshold": _STELLIUM_THRESHOLD,
            "condition_planets": list(_NON_LUMINARIES),
            "solar_separation_upper_bounds": {rule_id: limit for rule_id, _, limit in _SOLAR_LIMITS},
            "solar_bands": "shortest separation in degrees, first inclusive upper bound",
            "domicile_rulers": dict(_DOMICILE_RULERS), "exaltations": dict(_EXALTATIONS),
            "detriment_and_fall": "opposite the traditional domicile and exaltation signs respectively",
            "mutual_reception": "two traditional planets in each other's domicile",
            "degree_intervals": {"degree_critical_zero": "[0, 1)", "degree_anaretic_29": "[29, 30)"},
            "node": "mean tropical north node and its opposite, excluded from planet counts",
            "excluded": ["chiron", "interception", "void_of_course_moon", "fixed_stars"],
        },
    }
    return {"schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
            "coverage": coverage, "rules": rules}
