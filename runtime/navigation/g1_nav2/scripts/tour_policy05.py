"""Facing policy: consume approach results or a separately configured audience yaw."""
import json
import math
from pathlib import Path


def finite_angle(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and -math.pi <= value <= math.pi)


def validate_audience_points(points):
    missing = [str(point.get('id', '?')) for point in points
               if not finite_angle(point.get('audience_yaw'))]
    if missing:
        raise ValueError('configure audience_yaw before starting: '+', '.join(missing))


def read_prefetch(path, sequence, now, before, after):
    if sequence is None:
        return dict(ok=False, reason='no_approach_request')
    try:
        result = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return dict(ok=False, reason='approach_result_not_ready')
    if not isinstance(result, dict) or result.get('seq') != sequence:
        return dict(ok=False, reason='approach_result_not_ready')
    stamp = result.get('stamp')
    if (not isinstance(stamp, (int, float)) or not math.isfinite(stamp)
            or not 0 <= now-stamp <= 6.):
        return dict(result, ok=False, reason='approach_result_stale')
    if not before or not after or not all(math.isfinite(value) for value in (*before, *after)):
        return dict(result, ok=False, reason='approach_reference_missing')
    angle = math.atan2(math.sin(after[2]-before[2]), math.cos(after[2]-before[2]))
    if math.hypot(after[0]-before[0], after[1]-before[1]) > .10 or abs(angle) > math.radians(3.):
        return dict(result, ok=False, reason='approach_reference_changed')
    return result


def choose_facing(point, result, fallback):
    if result.get('ok') and finite_angle(result.get('heading')):
        return float(result['heading']), 'crowd'
    if fallback == 'audience':
        validate_audience_points([point])
        return float(point['audience_yaw']), 'audience_default'
    return None, 'no_facing_target'
