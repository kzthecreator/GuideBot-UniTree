"""Stationary arrival timing. Geometry, footprint and correction bounds stay unchanged."""
import math


def stationary_window(history, now, seconds=1.2):
    if not history or not 0 <= now-history[-1][0] <= .5:
        return False
    latest, x, y, yaw = history[-1]
    window = [row for row in history if row[0] >= latest-seconds-.05]
    if latest-window[0][0] < seconds:
        return False
    return all(all(math.isfinite(v) for v in row)
               and math.hypot(row[1]-x, row[2]-y) < .02
               and abs(math.atan2(math.sin(row[3]-yaw), math.cos(row[3]-yaw))) < .03
               for row in window)


def verified_station(qualities, distance, radius):
    return (math.isfinite(distance) and 0 <= distance <= radius
            and len(qualities) == 3 and all(q.get('ok') for q in qualities))


def presentation_station(qualities, distance, radius):
    """Stationary speech only, using existing travelling monitor bounds.

    This does not authorize departure or a pose reset. The strict localization
    check is still mandatory before the next leg.
    """
    if not math.isfinite(distance) or not 0 <= distance <= radius or len(qualities) != 3:
        return False
    for q in qualities:
        values = [q.get(k) for k in ('score', 'inliers', 'unknown')]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            return False
        if not (q.get('footprint_clear') is True and q.get('points', 0) >= 120
                and values[0] <= 1.5 and values[1] >= .85 and values[2] <= .15):
            return False
    return True
