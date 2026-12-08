"""Reproject validated audience observations using local odometry."""
import json
import math
from pathlib import Path
from tour_policy05 import choose_facing, validate_audience_points


def read_observation(result, now, odom_pose, map_yaw):
    result = dict(result)
    result['detector_reason'] = result.get('reason')
    if not result.get('ok'):
        return result
    target = result.get('target_odom')
    stamp = result.get('observation_stamp')
    if not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or not 0 <= now-stamp <= 2.5:
        return dict(result, ok=False, reason='observation_stale')
    if (not isinstance(target, list) or len(target) != 2
            or not all(isinstance(value, (int, float)) and math.isfinite(value)
                       for value in [*target, *odom_pose, map_yaw])):
        return dict(result, ok=False, reason='observation_coordinates_missing')
    delta_x, delta_y = target[0]-odom_pose[0], target[1]-odom_pose[1]
    if not .6 <= math.hypot(delta_x, delta_y) <= 5.:
        return dict(result, ok=False, reason='observation_range_invalid')
    local_heading = math.atan2(delta_y, delta_x)
    heading = local_heading+map_yaw-odom_pose[2]
    return dict(result, heading=math.atan2(math.sin(heading), math.cos(heading)),
                local_heading=local_heading, reason='odom_target_reprojected')


def read_prefetch(path, sequence, now, before, after, odom_pose=None, map_yaw=None):
    try:
        result = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return dict(ok=False, reason='approach_result_not_ready')
    if sequence is None or result.get('seq') != sequence:
        return dict(ok=False, reason='approach_result_not_ready')
    result = read_observation(result, now, odom_pose or (), map_yaw)
    if before and after:
        result['reference_delta'] = [after[0]-before[0], after[1]-before[1],
            math.atan2(math.sin(after[2]-before[2]), math.cos(after[2]-before[2]))]
    return result
