"""Shared calendar inputs for the free annual contact card."""
from concurrent.futures import Future
from functools import lru_cache
import logging
from threading import Lock

from hermes_ext.harujido.bazi_bridge import BaziInput, calculate_bazi
from hermes_ext.harujido.natal_pillars import is_valid_pillar
from hermes_ext.harujido.new_year_monthly import day_branch_contacts, localize_seun
from hermes_ext.harujido.seun_report import build_seun_report


YEAR = 2027
_LOGGER = logging.getLogger(__name__)
_CALENDAR_LOCK = Lock()
_calendar_pending = None


@lru_cache(maxsize=1)
def _calendar():
    # Use the bridge with a fixed synthetic input. Its calendar is independent
    # of the natal chart. Retain only the immutable calendar data after validation.
    result = calculate_bazi(BaziInput("2000-01-01"), reference_date=f"{YEAR}-02-06")
    raw = result.seun
    if not result.ok or not isinstance(raw, dict) or raw.get("year") != YEAR:
        raise ValueError("Annual calendar unavailable")
    localized = localize_seun(raw)
    report = build_seun_report(result.eight_char, localized, localized["start_date"])
    if report["status"] != "ready":
        raise ValueError("Annual calendar unavailable")
    annual = report["seun"]
    months = tuple((int(row["start_date"][5:7]), row["branch"]) for row in report["months"])
    return annual["pillar"], annual["pillar_korean"], months


def _shared_calendar():
    global _calendar_pending
    with _CALENDAR_LOCK:
        pending = _calendar_pending
        initialize = pending is None
        if initialize:
            pending = _calendar_pending = Future()
    if not initialize:
        return pending.result()

    calendar = None
    try:
        calendar = _calendar()
    except Exception as exc:
        _LOGGER.warning("Annual calendar unavailable (%s)", type(exc).__name__)
    finally:
        # Release all callers sharing this attempt. Only the successful result
        # is kept by _calendar, so the next independent call can retry a failure.
        with _CALENDAR_LOCK:
            _calendar_pending = None
            pending.set_result(calendar)
    return calendar


def annual_contacts(day_pillar):
    calendar = _shared_calendar()
    if calendar is None:
        return None
    pillar, pillar_korean, months = calendar
    clashes, harmonies = None, None
    if is_valid_pillar(day_pillar):
        clashes, harmonies = [], []
        for month, branch in months:
            clash, harmony = day_branch_contacts(day_pillar[1], branch)
            if clash:
                clashes.append(month)
            if harmony:
                harmonies.append(month)
    return {"year": YEAR, "pillar": pillar, "pillar_korean": pillar_korean,
            "clash_months": clashes, "harmony_months": harmonies}
