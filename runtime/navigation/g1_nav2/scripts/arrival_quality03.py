"""Offline scan/map checks and arrival-facing policy for candidate 03."""
import math
import numpy as np


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def stationary_history(history, now):
    if not history or not 0 <= now-history[-1][0] <= .5:
        return False
    latest, x, y, angle = history[-1]
    window = [row for row in history if row[0] >= latest-3.25]
    if latest-window[0][0] < 3.2:
        return False
    return all(math.hypot(px-x, py-y) < .02 and abs(wrap(yaw-angle)) < .03
               for _, px, py, yaw in window)


class MatchField:
    def __init__(self, grid):
        info = grid.info
        self.resolution = info.resolution
        self.origin = (info.origin.position.x, info.origin.position.y)
        quaternion = info.origin.orientation
        self.yaw = math.atan2(2*(quaternion.w*quaternion.z+quaternion.x*quaternion.y),
                              1-2*(quaternion.y**2+quaternion.z**2))
        raw = np.asarray(grid.data, dtype=np.int16).reshape(info.height, info.width)
        ring = np.full(raw.shape, 99, dtype=np.int16)
        occupied = raw >= 50
        ring[occupied] = 0
        current = occupied.copy()
        for step in range(1, 13):
            grown = current.copy()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    target_y = slice(max(0, dy), min(raw.shape[0], raw.shape[0]+dy))
                    target_x = slice(max(0, dx), min(raw.shape[1], raw.shape[1]+dx))
                    source_y = slice(max(0, -dy), min(raw.shape[0], raw.shape[0]-dy))
                    source_x = slice(max(0, -dx), min(raw.shape[1], raw.shape[1]-dx))
                    grown[target_y, target_x] |= current[source_y, source_x]
            current = grown
            ring[current & (ring == 99)] = step
        ring[raw < 0] = 99
        self.ring = ring

    def evaluate(self, points, pose):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        if len(points) < 120 or not np.isfinite(points).all() or not np.isfinite(pose).all():
            return dict(ok=False, reason='insufficient_geometry', points=len(points))
        x, y, angle = pose
        cosine, sine = math.cos(angle), math.sin(angle)
        xs = cosine*points[:, 0]-sine*points[:, 1]+x-self.origin[0]
        ys = sine*points[:, 0]+cosine*points[:, 1]+y-self.origin[1]
        cosine, sine = math.cos(self.yaw), math.sin(self.yaw)
        columns = np.floor((cosine*xs+sine*ys)/self.resolution).astype(int)
        rows = np.floor((-sine*xs+cosine*ys)/self.resolution).astype(int)
        inside = ((columns >= 0) & (columns < self.ring.shape[1])
                  & (rows >= 0) & (rows < self.ring.shape[0]))
        distances = np.full(len(points), 99)
        distances[inside] = self.ring[rows[inside], columns[inside]]
        score = float(np.minimum(distances, 9).mean())
        inliers = float(np.mean(distances <= 3))
        unknown = float(np.mean(distances == 99))
        accepted = score <= 1.5 and inliers >= .85 and unknown <= .05
        return dict(ok=bool(accepted), reason='ok' if accepted else 'scan_map_mismatch',
                    score=score, inliers=inliers, unknown=unknown, points=len(points))


def cache_usable(result, age, transform_before, transform_after):
    if not result.get('ok') or not 0 <= age <= 4.:
        return False
    heading = result.get('heading')
    if not isinstance(heading, (float, int)) or not math.isfinite(heading):
        return False
    if result.get('confidence', 0.) < .75 or result.get('support', 0) < 8:
        return False
    if transform_before is None or transform_after is None:
        return False
    distance = math.hypot(transform_after[0]-transform_before[0],
                          transform_after[1]-transform_before[1])
    rotation = abs(wrap(transform_after[2]-transform_before[2]))
    return distance <= .10 and rotation <= math.radians(3.)


def confirmed_heading(previous, current):
    if not previous.get('ok') or not current.get('ok'):
        return False
    first, second = previous.get('heading'), current.get('heading')
    if not all(isinstance(value, (int, float)) and math.isfinite(value)
               for value in (first, second)):
        return False
    return abs(wrap(first-second)) <= math.radians(20.)
