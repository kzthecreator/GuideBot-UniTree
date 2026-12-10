"""Pure stationary-pose checks shared by the low-cost watcher and unit tests."""
import math


def motion_check(reference, current, distance=.08, angle=math.radians(8)):
    for pose in (reference,current):
        if not all(type(pose.get(k)) in (float,int) and math.isfinite(pose[k]) for k in ('x','y','yaw')):
            raise ValueError('Invalid raw odometry pose')
    translation=math.hypot(current['x']-reference['x'],current['y']-reference['y'])
    rotation=abs(math.atan2(math.sin(current['yaw']-reference['yaw']),math.cos(current['yaw']-reference['yaw'])))
    return dict(moved=translation>distance or rotation>angle,distance_m=translation,angle_rad=rotation)
