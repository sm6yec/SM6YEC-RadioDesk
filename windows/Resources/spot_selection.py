"""Shared selection policy: report age and newest call/band/mode report."""
import math
import time

SPOT_AGES = (900, 1800, 2700, 3600)
DEFAULT_AGE = 1800


def select_spots(spots, max_age=DEFAULT_AGE, now=None):
    if type(max_age) is not int or max_age not in SPOT_AGES:
        raise ValueError('Invalid spot age.')
    now = time.time() if now is None else now
    latest = {}
    for spot in spots:
        stamp = spot.get('time')
        if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not math.isfinite(stamp):
            continue
        if not now-max_age <= stamp <= now+300:
            continue
        key = tuple(str(spot.get(field) or '').strip().upper() for field in ('call', 'band', 'mode'))
        previous = latest.get(key)
        if previous is None or stamp >= previous['time']:
            latest[key] = spot
    return list(latest.values())
