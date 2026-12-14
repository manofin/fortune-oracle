"""Offline Lahiri sidereal positions from apparent geocentric DE440s positions."""
from __future__ import annotations

import math
import re

from . import ephemeris

BACKEND = "skyfield-jpl-de440s-lahiri"
GRAHAS = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn")


class VedicEphemerisUnavailable(ephemeris.EphemerisUnavailable):
    pass


def backend_info():
    try:
        ephemeris.resources()
    except ephemeris.EphemerisUnavailable:
        return {"backend": BACKEND, "status": "unavailable"}
    from skyfield import __version__
    return {"backend": BACKEND, "status": "computed", "version": __version__}


def _precession(jd_tt):
    """IAU 2006 general precession in longitude p_A, in arcseconds."""
    t = (jd_tt - 2451545.0) / 36525.0
    return (5028.796195 * t + 1.1054348 * t**2 + 0.00007964 * t**3
            - 0.000023857 * t**4 - 0.0000000383 * t**5)


def lahiri_ayanamsa(jd_tt):
    """Mean Lahiri in degrees. Indian Astronomical Ephemeris (1989), p. 556.

    At 1956-03-21 0h TT the true offset is 23°15′00.658″, including
    16.7689″ of longitude nutation. Carry the mean offset forward with p_A.
    """
    mean_reference = 23.25 + (0.658 - 16.7689) / 3600.0
    return mean_reference + (_precession(jd_tt) - _precession(2435553.5)) / 3600.0


def mean_lunar_node(jd_tt):
    """Mean tropical ascending node (degrees, degrees/day), USNO Circ. 179 §5."""
    t = (jd_tt - 2451545.0) / 36525.0
    omega = (450160.398036 - 6962890.5431 * t + 7.4722 * t**2
             + 0.007702 * t**3 - 0.00005939 * t**4)
    rate = -6962890.5431 + 2 * 7.4722 * t + 3 * 0.007702 * t**2 - 4 * 0.00005939 * t**3
    return (omega / 3600.0) % 360, rate / (3600 * 36525)


def _sidereal(longitude, offset):
    if not 0 <= longitude < 360 or not math.isfinite(offset):
        raise VedicEphemerisUnavailable("Invalid ephemeris longitude")
    return (longitude - offset) % 360


def natal_positions(birth_input):
    """Return sidereal grahas, optional ascendant and calculation provenance."""
    if not isinstance(birth_input.birth_datetime, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{1,2}:[0-9]{2}", birth_input.birth_datetime.strip()):
        raise ValueError("An explicit birth time is required")
    utc = ephemeris.birth_utc(birth_input)  # validate before requesting a backend
    lat, lon = birth_input.latitude, birth_input.longitude
    if (lat is None) != (lon is None):
        raise ValueError("Both birth coordinates are required")
    if lat is not None:
        if (isinstance(lat, bool) or isinstance(lon, bool)
                or not isinstance(lat, (float, int)) or not isinstance(lon, (float, int))
                or not math.isfinite(lat) or not math.isfinite(lon)
                or not -90 <= lat <= 90 or not -180 <= lon <= 180):
            raise ValueError("Invalid birth coordinates")
    try:
        tropical, time = ephemeris.positions(utc)
    except ephemeris.EphemerisUnavailable as error:
        raise VedicEphemerisUnavailable(str(error)) from error

    from skyfield import __version__
    from skyfield.nutationlib import iau2000a_radians

    # Match the true equinox and ±1 hour speed samples in ephemeris.positions.
    jd = float(time.tt)
    epochs = time.ts.tt_jd([jd - 1 / 24, jd, jd + 1 / 24])
    dpsi, _ = iau2000a_radians(epochs)
    mean = lahiri_ayanamsa(epochs.tt)
    true_offset = float(mean[1]) + math.degrees(dpsi[1])
    mean_rate = float(mean[2] - mean[0]) * 12
    true_rate = mean_rate + math.degrees(dpsi[2] - dpsi[0]) * 12

    planets = {row["name"]: row for row in tropical}
    rows = []
    for name in GRAHAS:
        planet = planets[name]
        longitude = _sidereal(planet["longitude"], true_offset)
        speed = planet["speed"] - true_rate
        if not math.isfinite(speed):
            raise VedicEphemerisUnavailable("Invalid ephemeris speed")
        rows.append({"name": name, "longitude": longitude, "speed": speed})

    node, rate = mean_lunar_node(jd)
    rahu = _sidereal(node, float(mean[1]))
    node_speed = rate - mean_rate
    if not math.isfinite(node_speed):
        raise VedicEphemerisUnavailable("Invalid node speed")
    for name, longitude in (("Rahu", rahu), ("Ketu", (rahu + 180) % 360)):
        rows.append({"name": name, "longitude": longitude, "speed": node_speed})

    ascendant = None
    if birth_input.has_location and abs(lat) < 89.99:
        rising, _ = ephemeris.horizon_angles(time, lat, lon)
        ascendant = _sidereal(rising, true_offset)
    provenance = {"ephemeris": "JPL DE440s", "library": "Skyfield", "version": __version__,
                  "source": ephemeris.KERNEL_URL, "sha256": ephemeris.KERNEL_SHA256,
                  "zodiac": "sidereal", "ayanamsa": "Lahiri (Chitra Paksha)",
                  "node": "mean lunar node", "frame": "geocentric sidereal ecliptic of date",
                  "time_conversion": "IANA civil time → UTC → TT",
                  "house_system": "Whole Sign" if ascendant is not None else None,
                  "scope": "natal; no current dasha or transit interpretation"}
    return rows, ascendant, provenance
