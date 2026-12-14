"""Resolve civil birth times and the optional apparent solar clock for Bazi."""
import calendar
from datetime import datetime, timedelta, timezone
import math
from zoneinfo import ZoneInfo


def equation_of_time_minutes(instant: datetime) -> float:
    """Spencer/NOAA fractional-year approximation at the UTC birth instant.

    Coefficients and leap-year convention: https://gml.noaa.gov/grad/solcalc/solareqns.PDF
    """
    utc = instant.astimezone(timezone.utc)
    hour = utc.hour + utc.minute / 60 + utc.second / 3600
    days_in_year = 366 if calendar.isleap(utc.year) else 365
    gamma = math.tau / days_in_year * (utc.timetuple().tm_yday - 1 + (hour - 12) / 24)
    return 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                     - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))


def solar_time_correction(local: datetime | None, longitude: float | None, *,
                          enabled: bool, precision: str) -> dict:
    """Private chart evidence. Only an exact, uniquely resolved civil time is eligible."""
    exact = local is not None and precision == "exact"
    evidence = {
        "applied": False, "reason": "disabled",
        "civil_time": local.replace(tzinfo=None).isoformat(timespec="seconds") if exact else None,
        "true_solar_time": None, "longitude": None, "standard_meridian": None,
        "longitude_offset_minutes": None, "equation_of_time_minutes": None,
        "daylight_saving_minutes": None, "total_offset_minutes": None,
        "pillars_changed": False, "pillar_changes": {},
    }
    if local is None:
        evidence["reason"] = "unknown_time"
        return evidence
    if not enabled:
        return evidence
    if not exact:
        evidence["reason"] = "approximate_time"
        return evidence
    if longitude is None:
        evidence["reason"] = "missing_longitude"
        return evidence

    # Recover the historical standard meridian and remove seasonal time once.
    daylight = (local.dst() or timedelta()).total_seconds() / 60
    meridian = (local.utcoffset().total_seconds() / 60 - daylight) / 4
    # Choose the equivalent meridian nearest the birthplace across the date
    # line (UTC+13 is 195° or −165°). An exact ±180° difference retains its sign.
    meridian += 360 * round((longitude - meridian) / 360)
    longitude_offset = (longitude - meridian) * 4
    equation = equation_of_time_minutes(local)
    total = longitude_offset + equation - daylight
    solar = local.replace(tzinfo=None) + timedelta(minutes=total)
    evidence.update(
        applied=True, reason="applied", longitude=longitude, standard_meridian=meridian,
        longitude_offset_minutes=round(longitude_offset, 6), equation_of_time_minutes=round(equation, 6),
        daylight_saving_minutes=daylight, total_offset_minutes=round(total, 6),
        true_solar_time=solar.isoformat(timespec="seconds"),
    )
    return evidence


def civil_day_utc_bounds(day, zone_name, *, first_hour=0, last_hour=23):
    """Earliest/latest possible instant in the selected civil hours, including DST.

    A skipped date has no interval. Folds retain both candidates; a midnight
    gap does not turn an otherwise valid date into an invented midnight.
    """
    zone = ZoneInfo(zone_name)
    def candidates(minute, second):
        wall = datetime(day.year, day.month, day.day, minute // 60, minute % 60, second)
        values = []
        for fold in (0, 1):
            utc = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            if utc.astimezone(zone).replace(tzinfo=None) == wall:
                values.append(utc)
        return values
    def boundary(minutes, reverse=False):
        endpoint, other = (59, 0) if reverse else (0, 59)
        for minute in minutes:
            if values := candidates(minute, endpoint):
                return values
            # A historical gap can end inside a minute (Abidjan starts at
            # 00:16:08). Keep the coarse search for wholly missing minutes,
            # then refine only the partial boundary minute to exact seconds.
            if candidates(minute, other):
                seconds = range(58, -1, -1) if reverse else range(1, 60)
                return next(values for second in seconds if (values := candidates(minute, second)))
        return None

    minutes = range(first_hour * 60, (last_hour + 1) * 60)
    first = boundary(minutes)
    if first is None:
        raise ValueError('This local date does not exist in the selected time zone')
    last = boundary(reversed(minutes), reverse=True)
    return min(first), max(last)


def resolve_wall_time(wall: datetime, zone_name: str):
    if wall.tzinfo is not None:
        raise ValueError('Expected a naive civil datetime')
    zone = ZoneInfo(zone_name)
    candidates = set()
    for fold in (0, 1):
        utc = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == wall:
            candidates.add(utc)
    if len(candidates) != 1:
        raise ValueError('Birth time is ambiguous or nonexistent in this time zone')
    return candidates.pop()
