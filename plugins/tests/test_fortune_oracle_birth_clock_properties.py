"""Generated and finite-domain checks for civil-time inversion.

Public history: 412f969 fixed shichen/solar-term boundaries by adding selected
hour bounds; the concrete pillar examples remain in test_fortune_oracle_birth_clock.

The oracle below travels UTC -> local only. It never attaches a zone to a local
wall time, chooses fold=0/1, or calls either production inverse function. It
shares the installed IANA database, so it checks inversion, not tzdata accuracy.
No network, astronomy kernel, or property-testing dependency is required.
"""
from datetime import date, datetime, timedelta, timezone
import random
from zoneinfo import ZoneInfo

import pytest

from hermes_ext.fortune_oracle.birth_clock import (
    civil_day_utc_bounds,
    equation_of_time_minutes,
    resolve_wall_time,
)

UTC = timezone.utc
SECOND = timedelta(seconds=1)
FIXED_OFFSETS = range(-12, 15)


def fixed_zone(offset):
    # IANA Etc/GMT uses the POSIX (reversed) sign convention.
    return "Etc/GMT" if not offset else f"Etc/GMT{-offset:+d}"


def forward_day(day, zone_name):
    """Enumerate every UTC second capable of mapping to this civil date.

    datetime's UTC offsets are strictly between -24h and +24h. Consequently
    [day-24h, day+48h) contains every possible preimage of the selected date.
    IANA transitions and offsets use integer seconds; this is exhaustive on the
    second-resolution domain consumed/returned by civil_day_utc_bounds.
    """
    zone = ZoneInfo(zone_name)
    midnight = datetime.combine(day, datetime.min.time(), UTC)
    first_by_hour, last_by_hour, minute_preimages = {}, {}, {}
    instant = midnight - timedelta(days=1)
    end = midnight + timedelta(days=2)
    while instant < end:
        local = instant.astimezone(zone)
        if local.date() == day:
            first_by_hour.setdefault(local.hour, instant)
            last_by_hour[local.hour] = instant
            if local.second == 0:
                wall = local.replace(tzinfo=None, fold=0)
                minute_preimages.setdefault(wall, set()).add(instant)
        instant += SECOND
    return first_by_hour, last_by_hour, minute_preimages


def test_abidjan_partial_minute_gap_regression():
    # Before this fix the first 52 valid seconds were omitted: 00:17:00 UTC.
    first, last = civil_day_utc_bounds(date(1912, 1, 1), "Africa/Abidjan")
    assert first == datetime(1912, 1, 1, 0, 16, 8, tzinfo=UTC)
    assert last == datetime(1912, 1, 1, 23, 59, 59, tzinfo=UTC)
    assert (first - SECOND).astimezone(ZoneInfo("Africa/Abidjan")).date() == date(1911, 12, 31)


@pytest.mark.parametrize("day,zone_name", [
    (date(1912, 1, 1), "Africa/Abidjan"),  # 16 minute 8 second midnight gap
    (date(1937, 7, 1), "Europe/Amsterdam"),  # gap shorter than one minute
    (date(2018, 11, 4), "America/Sao_Paulo"),  # midnight gap
    (date(2024, 3, 10), "America/New_York"),  # one-hour gap
    (date(2024, 11, 3), "America/New_York"),  # one-hour fold
    (date(2024, 4, 7), "Australia/Lord_Howe"),  # half-hour fold
    (date(2011, 12, 30), "Pacific/Apia"),  # whole date skipped
])
def test_transition_day_inverse_matches_exhaustive_forward_seconds(day, zone_name):
    firsts, lasts, preimages = forward_day(day, zone_name)
    midnight = datetime.combine(day, datetime.min.time())
    # All 1,440 minute-resolution input times on each selected date.
    for minute in range(1440):
        wall = midnight + timedelta(minutes=minute)
        expected = preimages.get(wall, set())
        if len(expected) == 1:
            assert resolve_wall_time(wall, zone_name) == next(iter(expected)), (zone_name, wall)
        else:
            with pytest.raises(ValueError):
                resolve_wall_time(wall, zone_name)
    # All 300 nonempty hour windows preserve the selected-hours contract from
    # 412f969, including wholly skipped dates and gaps inside a one-hour window.
    windows = ((first, last) for first in range(24) for last in range(first, 24))
    for first_hour, last_hour in windows:
        hours = [h for h in range(first_hour, last_hour + 1) if h in firsts]
        if not hours:
            with pytest.raises(ValueError):
                civil_day_utc_bounds(day, zone_name, first_hour=first_hour, last_hour=last_hour)
        else:
            expected = min(firsts[h] for h in hours), max(lasts[h] for h in hours)
            assert civil_day_utc_bounds(day, zone_name, first_hour=first_hour,
                                        last_hour=last_hour) == expected, (day, zone_name, first_hour, last_hour)


def test_every_hour_window_in_every_iana_fixed_offset():
    """Finite proof: 27 fixed zones x all 300 nonempty hour intervals = 8,100.

    For a constant offset d, UTC = wall - d is a bijection preserving order;
    the inverse of a closed interval is therefore its translated endpoints.
    The arithmetic oracle does not use ZoneInfo or production resolution.
    """
    day = date(2024, 2, 29)
    for offset in FIXED_OFFSETS:
        delta = timedelta(hours=offset)
        for first_hour in range(24):
            for last_hour in range(first_hour, 24):
                first = datetime(2024, 2, 29, first_hour, tzinfo=UTC) - delta
                last = datetime(2024, 2, 29, last_hour, 59, 59, tzinfo=UTC) - delta
                assert civil_day_utc_bounds(day, fixed_zone(offset), first_hour=first_hour,
                                            last_hour=last_hour) == (first, last)


def test_generated_fixed_offset_resolution_and_interval_containment():
    """Reproducible generated cases; this samples dates, it is not a universal proof."""
    rng = random.Random(0x412F969)
    start = datetime(1900, 1, 1)
    span = (datetime(2101, 1, 1) - start).days
    for _ in range(1000):
        wall = start + timedelta(days=rng.randrange(span), seconds=rng.randrange(86400),
                                 microseconds=rng.randrange(1000000))
        offset = rng.choice(tuple(FIXED_OFFSETS))
        expected = wall.replace(tzinfo=UTC) - timedelta(hours=offset)
        assert resolve_wall_time(wall, fixed_zone(offset)) == expected
        first_hour, last_hour = rng.randrange(wall.hour + 1), rng.randrange(wall.hour, 24)
        first, last = civil_day_utc_bounds(wall.date(), fixed_zone(offset),
                                         first_hour=first_hour, last_hour=last_hour)
        assert first <= expected.replace(microsecond=0) <= last


def test_generated_equation_of_time_depends_on_instant_not_display_zone():
    rng = random.Random(0xE07)
    zones = [ZoneInfo(name) for name in ("Asia/Seoul", "America/New_York", "Pacific/Apia",
                                       "Australia/Lord_Howe", "Asia/Kathmandu")]
    start = datetime(1900, 1, 1, tzinfo=UTC)
    for _ in range(500):
        instant = start + timedelta(days=rng.randrange(73049), seconds=rng.randrange(86400))
        expected = equation_of_time_minutes(instant)
        assert equation_of_time_minutes(instant.astimezone(rng.choice(zones))) == expected
