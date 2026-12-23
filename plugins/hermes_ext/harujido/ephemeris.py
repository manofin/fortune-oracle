"""Offline JPL DE440s / Skyfield ephemeris. No stub, downloads or geocoding.

Apparent geocentric tropical ecliptic of date; outer planets are system
barycenters (especially Pluto is not its body center). House intersections use
Skyfield's true equatorial/ecliptic frames and local apparent sidereal time.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone, timedelta
from functools import lru_cache
import hashlib
import math
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

KERNEL_SHA256 = 'c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2'
KERNEL_URL = 'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp'
TARGETS = {'Sun':10,'Moon':301,'Mercury':1,'Venus':2,'Mars':4,
           'Jupiter':5,'Saturn':6,'Uranus':7,'Neptune':8,'Pluto':9}

# Western and Vedic readings use the same tropical positions. Keep at most one
# successful result inside an explicitly bounded calculation, never between
# requests: even the UTC cache key is derived from private birth information.
_position_reuse = ContextVar('harujido_ephemeris_position_reuse', default=None)


@contextmanager
def reuse_positions():
    """Share one ephemeris sample within a synchronous multi-method reading."""
    cache = {}
    token = _position_reuse.set(cache)
    try:
        yield
    finally:
        cache.clear()
        _position_reuse.reset(token)


class EphemerisUnavailable(Exception):
    # Public, bounded reasons. Never interpolate paths or exception details.
    reasons = {
        'JPL DE440s is not provisioned': '천체력 미설치(DE440s)',
        'Skyfield is not installed': 'Skyfield 미설치',
        'JPL kernel integrity check failed': '천체력 파일 검증 실패',
        'JPL kernel could not be read': '천체력 파일 읽기 실패',
    }

    def public_blocker(self):
        return 'DEPENDENCY_MISSING: ' + self.reasons.get(str(self), '천체력 사용 불가')


def exclusion_reason(blockers):
    """Only known dependency reasons may pass from a card into public prose."""
    if not isinstance(blockers, (list, tuple)):
        return ''
    for reason in (*EphemerisUnavailable.reasons.values(), '천체력 사용 불가'):
        if f'DEPENDENCY_MISSING: {reason}' in blockers:
            return f'{reason} 때문에 제외했습니다.'
    return ''


def kernel_path():
    return Path(os.environ.get('HARUJIDO_EPHEMERIS_PATH') or Path(sys.prefix)/'ephemeris'/'de440s.bsp')


@lru_cache(maxsize=2)
def _load(path, file_identity):
    try:
        from skyfield.api import load, load_file
        # Resolve once per file identity. Hash and open the same symlink target.
        target = Path(path).resolve(strict=True)
        with target.open('rb') as file:
            digest = hashlib.file_digest(file,'sha256').hexdigest()
        if digest != KERNEL_SHA256:
            raise EphemerisUnavailable('JPL kernel integrity check failed')
        kernel = load_file(str(target))
        return kernel,load.timescale(builtin=True)
    except ImportError:
        raise EphemerisUnavailable('Skyfield is not installed') from None
    except OSError:
        raise EphemerisUnavailable('JPL kernel could not be read') from None


def resources():
    try:
        path = kernel_path().absolute()
        stat = path.stat()
        # stat follows symlinks. A replaced or modified target invalidates
        # the cache even if its replacement has the same size and mtime.
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        return _load(str(path), identity)
    except FileNotFoundError:
        raise EphemerisUnavailable('JPL DE440s is not provisioned') from None
    except OSError:
        raise EphemerisUnavailable('JPL kernel could not be read') from None


def backend_info():
    try:
        resources()
        return {'backend':'skyfield-jpl-de440s','status':'computed'}
    except EphemerisUnavailable:
        return {'backend':'skyfield-jpl-de440s','status':'unavailable'}


def birth_utc(birth_input):
    """Reject DST gaps/ambiguities rather than inventing an offset or a fold."""
    if birth_input.calendar_type != 'gregorian':
        raise ValueError('Only Gregorian dates are supported')
    if not birth_input.has_birth_time:
        raise ValueError('A birth time is required for ephemeris positions')
    values = birth_input.parse_birth_datetime()
    if values is None:
        raise ValueError('Invalid birth datetime')
    wall = datetime(**values)
    from .birth_clock import resolve_wall_time
    return resolve_wall_time(wall, birth_input.timezone)


def positions(utc):
    kernel,ts = resources()
    # Birth-chart callers resolve to this canonical UTC zone. A local datetime
    # retains the legacy wall-clock +/-1h sampling; folds can compare equal
    # while naming different instants, so neither local inputs nor normalized
    # keys may share those samples with a UTC calculation.
    cache = (_position_reuse.get()
             if isinstance(utc, datetime) and utc.tzinfo is timezone.utc else None)
    key = (utc, kernel, ts)
    if cache is not None and key in cache:
        rows, instant = cache[key]
        return [dict(row) for row in rows], instant
    result, instant = _calculate_positions(utc, kernel, ts)
    if cache is not None:
        cache.clear()
        # A consumer may mutate its rows. Store detached, immutable values and
        # return fresh dictionaries on reuse. Failed calculations are not kept.
        cache[key] = (tuple(tuple(row.items()) for row in result), instant)
    return result, instant


def _calculate_positions(utc, kernel, ts):
    from skyfield.framelib import ecliptic_frame
    times = ts.from_datetimes([utc-timedelta(hours=1),utc,utc+timedelta(hours=1)])
    earth = kernel['earth'].at(times)
    result = []
    for name,target in TARGETS.items():
        _,longitude,_ = earth.observe(kernel[target]).apparent().frame_latlon(ecliptic_frame)
        values = longitude.degrees
        speed = ((float(values[2])-float(values[0])+180)%360-180)*12  # deg/day
        result.append({'name':name,'longitude':float(values[1])%360,
                       'speed':speed,'retrograde':speed < 0,'target':target})
    return result,ts.from_datetime(utc)


def horizon_angles(t,latitude,longitude):
    """Ascending ecliptic/horizon intersection and upper meridian intersection."""
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (latitude, longitude)):
        raise ValueError('Coordinates must be numbers')
    if not math.isfinite(latitude) or not math.isfinite(longitude) or abs(longitude) > 180:
        raise ValueError('Coordinates are out of range')
    if abs(latitude) >= 89.99:
        raise ValueError('Horizon is undefined at the geographic poles')
    import numpy as np
    from skyfield.framelib import ecliptic_frame
    lst = math.radians((t.gast*15 + longitude)%360)
    lat = math.radians(latitude)
    up = np.array([math.cos(lat)*math.cos(lst),math.cos(lat)*math.sin(lst),math.sin(lat)])
    east = np.array([-math.sin(lst),math.cos(lst),0])
    frame = ecliptic_frame.rotation_at(t) @ t.M.T
    normal = frame[2]
    rising = np.cross(up,normal)
    if np.linalg.norm(rising) < 1e-12:
        raise ValueError('Degenerate horizon intersection')
    if np.dot(rising,east) < 0:
        rising = -rising
    meridian = np.cross(east,normal)
    if np.dot(meridian,[math.cos(lst),math.sin(lst),0]) < 0:
        meridian = -meridian
    def angle(vector):
        return math.degrees(math.atan2(float(np.dot(vector,frame[1])),float(np.dot(vector,frame[0]))))%360
    return angle(rising),angle(meridian)
