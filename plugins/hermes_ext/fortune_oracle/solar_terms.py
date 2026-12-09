"""The 24 solar terms as apparent geocentric solar longitude crossings of date."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone, tzinfo
from functools import lru_cache
from threading import Lock
from zoneinfo import ZoneInfo

from . import ephemeris

SCHEMA_VERSION = 1
RULE_VERSION = "skyfield-solar-terms-v1"


@dataclass(frozen=True, slots=True)
class SolarTerm:
    korean: str
    hanja: str
    longitude: int
    is_jie: bool


# Skyfield numbers the sectors eastward from the March equinox. Each 節 (jie)
# opens a solar month and the following 中氣 marks its midpoint in longitude.
SOLAR_TERMS = (
    SolarTerm("춘분", "春分",   0, False),
    SolarTerm("청명", "清明",  15, True),
    SolarTerm("곡우", "穀雨",  30, False),
    SolarTerm("입하", "立夏",  45, True),
    SolarTerm("소만", "小滿",  60, False),
    SolarTerm("망종", "芒種",  75, True),
    SolarTerm("하지", "夏至",  90, False),
    SolarTerm("소서", "小暑", 105, True),
    SolarTerm("대서", "大暑", 120, False),
    SolarTerm("입추", "立秋", 135, True),
    SolarTerm("처서", "處暑", 150, False),
    SolarTerm("백로", "白露", 165, True),
    SolarTerm("추분", "秋分", 180, False),
    SolarTerm("한로", "寒露", 195, True),
    SolarTerm("상강", "霜降", 210, False),
    SolarTerm("입동", "立冬", 225, True),
    SolarTerm("소설", "小雪", 240, False),
    SolarTerm("대설", "大雪", 255, True),
    SolarTerm("동지", "冬至", 270, False),
    SolarTerm("소한", "小寒", 285, True),
    SolarTerm("대한", "大寒", 300, False),
    SolarTerm("입춘", "立春", 315, True),
    SolarTerm("우수", "雨水", 330, False),
    SolarTerm("경칩", "驚蟄", 345, True),
)


@dataclass(frozen=True, slots=True)
class SolarTermInstant:
    term: SolarTerm
    instant: datetime


def solar_term_provenance() -> dict[str, str | int]:
    """Return JSON-ready source metadata for a computed boundary."""
    return {
        "source": "skyfield-de440s",
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "kernel": "DE440s",
        "sha256": ephemeris.KERNEL_SHA256,
    }


_resource_lock = Lock()
_year_locks = defaultdict(Lock)


@lru_cache(maxsize=32)
def _utc_terms(year, kernel, timescale) -> tuple[SolarTermInstant, ...]:
    from skyfield.almanac import find_discrete
    from skyfield.almanac_east_asia import solar_terms

    # The adjacent December solstice and January 小寒 are several days from
    # New Year in every civil zone, so this UTC search serves every timezone.
    times, indices = find_discrete(
        timescale.utc(year), timescale.utc(year + 1), solar_terms(kernel),
    )
    return tuple(
        SolarTermInstant(SOLAR_TERMS[index], instant)
        for index, instant in zip(indices, times.utc_datetime(), strict=True)
    )


def solar_terms_for_year(
    year: int, *, tz: str | tzinfo = "Asia/Seoul",
) -> tuple[SolarTermInstant, ...]:
    """Return chronological boundaries for a full DE440s calendar year (1850–2149).

    The timezone controls presentation. An unavailable kernel or optional
    Skyfield installation raises ephemeris.EphemerisUnavailable.
    """
    if type(year) is not int or not 1850 <= year <= 2149:
        raise ValueError("DE440s covers full calendar years from 1850 through 2149")
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    if not isinstance(zone, tzinfo):
        raise TypeError("tz must be an IANA timezone name or tzinfo")

    # The resource identity follows the loader's path/size/mtime checks, even
    # on a cache hit. Only callers searching the same year wait on its search.
    with _resource_lock:
        resources = ephemeris.resources()
        year_lock = _year_locks[year]
    with year_lock:
        terms = _utc_terms(year, *resources)
    if zone is timezone.utc:
        return terms
    return tuple(SolarTermInstant(t.term, t.instant.astimezone(zone)) for t in terms)


def find_solar_term_instant(
    year: int, longitude: int, *, tz: str | tzinfo = "Asia/Seoul",
) -> datetime:
    """Return the year's crossing of a solar-term longitude (0, 15, …, 345°)."""
    if type(longitude) is not int or longitude not in range(0, 360, 15):
        raise ValueError("longitude must be a multiple of 15 degrees from 0 through 345")
    return next(t.instant for t in solar_terms_for_year(year, tz=tz)
                if t.term.longitude == longitude)


def current_solar_term(dt: datetime) -> SolarTermInstant:
    """Return the most recent boundary at or before dt, in dt's timezone.

    The annual tables cover the first crossing of 1850 through the end of
    2149 UTC. The preceding December 1849 solstice predates the kernel.
    """
    if dt.utcoffset() is None:
        raise ValueError("current_solar_term requires a timezone-aware datetime")
    utc = dt.astimezone(timezone.utc)
    terms = solar_terms_for_year(utc.year, tz=timezone.utc)
    for event in reversed(terms):
        if event.instant <= utc:
            break
    else:
        # Early January belongs to the previous December solstice.
        if utc.year == 1850:
            raise ValueError("The preceding December 1849 solstice predates DE440s")
        event = solar_terms_for_year(utc.year - 1, tz=timezone.utc)[-1]
    return SolarTermInstant(event.term, event.instant.astimezone(dt.tzinfo))
