"""Private clock evidence for Ziwei. Civil birth records stay unchanged."""
from datetime import datetime
import math
from zoneinfo import ZoneInfo

from .birth_clock import resolve_wall_time, solar_time_correction


def _local(day, clock, zone):
    wall = datetime.fromisoformat(f"{day}T{clock}")
    return resolve_wall_time(wall, zone).astimezone(ZoneInfo(zone))


def historical_dst_notice(birth_date, birth_time, timezone_name="Asia/Seoul"):
    daylight = _local(birth_date, birth_time, timezone_name).dst()
    if daylight:
        return {"message": "당시 서머타임 적용 기간", "timezone": timezone_name,
                "daylight_saving_minutes": daylight.total_seconds() / 60}
    return None


def resolve_ziwei_birth_clock(birth_date, birth_time, *, timezone_name="Asia/Seoul",
                              longitude=None, use_true_solar_time=False, birth_time_precision="exact"):
    result = dict(effective_birth_date=birth_date, effective_birth_time=birth_time,
                  day_offset=0, applied=False, solar_correction=None, dst_notice=None)
    if not birth_time or birth_time_precision != "exact":
        return result
    enabled = use_true_solar_time is True and longitude is not None
    if enabled and not (isinstance(longitude, (int, float)) and not isinstance(longitude, bool)
                        and -180 <= longitude <= 180 and math.isfinite(longitude)):
        raise ValueError("Longitude must be a number between -180 and 180")
    try:
        result["dst_notice"] = historical_dst_notice(birth_date, birth_time, timezone_name)
    except (ValueError, KeyError):
        if enabled:
            raise
    if not enabled:
        return result
    local = _local(birth_date, birth_time, timezone_name)
    evidence = solar_time_correction(local, longitude, enabled=True, precision=birth_time_precision)
    solar = datetime.fromisoformat(evidence["true_solar_time"])
    result.update(applied=True, effective_birth_date=solar.date().isoformat(),
                  effective_birth_time=solar.strftime("%H:%M"), day_offset=(solar.date() - local.date()).days,
                  solar_correction=evidence)
    return result
