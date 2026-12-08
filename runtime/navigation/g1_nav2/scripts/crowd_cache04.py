"""Rolling crowd targets in local odometry; no ROS or motion interfaces."""
from collections import deque
import math
import statistics


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


class CrowdCache:
    def __init__(self, window=1.2):
        self.window = window
        self.frames = deque()
        self.transform = None

    def add(self, stamp, frame, odom_pose, map_odom):
        if self.transform is not None and map_odom is not None:
            moved = math.hypot(map_odom[0]-self.transform[0], map_odom[1]-self.transform[1])
            turned = abs(wrap(map_odom[2]-self.transform[2]))
            if moved > .10 or turned > math.radians(3.):
                self.frames.clear()
        self.transform = map_odom
        target = None
        if frame and frame.get('ok') and odom_pose is not None and map_odom is not None:
            heading, radius = frame.get('heading'), frame.get('range_m')
            pose = frame.get('pose')
            if (isinstance(heading, (int, float)) and isinstance(radius, (int, float))
                    and math.isfinite(heading) and math.isfinite(radius) and radius > 0
                    and pose is not None and all(math.isfinite(value) for value in odom_pose)):
                angle = odom_pose[2]+wrap(heading-pose[2])
                target = (odom_pose[0]+radius*math.cos(angle),
                          odom_pose[1]+radius*math.sin(angle))
        self.frames.append((stamp, frame or {}, target))
        self._expire(stamp)

    def _expire(self, now):
        while self.frames and self.frames[0][0] < now-self.window:
            self.frames.popleft()

    def snapshot(self, now, odom_pose):
        self._expire(now)
        result = dict(ok=False, reason='no_stable_approach_target', detector='04',
                      frames=0, processed_frames=len(self.frames), stamp=now)
        if odom_pose is None or not self.frames or now-self.frames[-1][0] > .35:
            return dict(result, reason='approach_data_stale')
        candidates = [(stamp, frame, target) for stamp, frame, target in self.frames
                      if target is not None and 0 <= now-stamp <= self.window]
        if len(candidates) < 6 or now-candidates[-1][0] > .35:
            return result
        headings = [math.atan2(target[1]-odom_pose[1], target[0]-odom_pose[0])
                    for _, _, target in candidates]
        supports = [[index for index, heading in enumerate(headings)
                     if abs(wrap(heading-center)) <= math.radians(12.)] for center in headings]
        support = max(supports, key=lambda indices: sum(candidates[index][1]['points'] for index in indices))
        weight = sum(candidates[index][1]['points'] for index in support)
        total = sum(frame['points'] for _, frame, _ in candidates)
        confidence = weight/total if total else 0.
        coverage = len(support)/len(self.frames)
        result.update(frames=len(candidates), support=len(support), confidence=confidence,
                      temporal_coverage=coverage)
        if len(support) < 6 or confidence < .75 or coverage < .5:
            return result
        target = [sum(candidates[index][2][axis]*candidates[index][1]['points']
                      for index in support)/weight for axis in (0, 1)]
        radius = math.hypot(target[0]-odom_pose[0], target[1]-odom_pose[1])
        if not .6 <= radius <= 5.:
            return dict(result, reason='approach_target_range_invalid')
        return dict(result, ok=True, reason='ok', target_odom=target,
                    relative_heading=wrap(math.atan2(target[1]-odom_pose[1],
                                                    target[0]-odom_pose[0])-odom_pose[2]),
                    range_m=radius, points=int(statistics.median(candidates[index][1]['points'] for index in support)),
                    pose_odom=list(odom_pose), sample_stamp=candidates[-1][0])


def arrival_heading(result, now, odom_pose, map_yaw):
    if not result.get('ok') or not 0 <= now-result.get('sample_stamp', -1e30) <= .5:
        return None
    target = result.get('target_odom')
    if not isinstance(target, (list, tuple)) or len(target) != 2:
        return None
    values = list(target)+list(odom_pose)+[map_yaw]
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
        return None
    radius = math.hypot(target[0]-odom_pose[0], target[1]-odom_pose[1])
    if not .6 <= radius <= 5.:
        return None
    relative = wrap(math.atan2(target[1]-odom_pose[1], target[0]-odom_pose[0])-odom_pose[2])
    return wrap(map_yaw+relative)
