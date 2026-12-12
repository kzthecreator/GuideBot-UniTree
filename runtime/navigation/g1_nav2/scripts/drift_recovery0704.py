"""Bounded scan/map recovery search and debounced geometry monitoring; no ROS."""
import math
import numpy as np
from arrival_quality03 import MatchField


class RecoveryField(MatchField):
    def __init__(self, grid):
        super().__init__(grid)
        self.occupancy = np.asarray(grid.data, dtype=np.int16).reshape(
            grid.info.height, grid.info.width).copy()

    def evaluate(self, points, pose):
        quality = super().evaluate(points, pose)
        if len(pose) == 3 and np.isfinite(pose).all():
            clear = bool(RecoverySearch(self).footprint_clear(np.asarray([pose]))[0])
            quality['footprint_clear'] = clear
            if not clear:
                quality.update(ok=False, reason='pose_footprint_intersects_map')
        return quality


def recovery_quality_ok(quality):
    """Keep strong geometric support while aligning the score limit with arrival."""
    return (quality.get('footprint_clear', True)
            and quality.get('score', float('inf')) <= 1.5
            and quality.get('inliers', 0.) >= .90
            and quality.get('unknown', 1.) <= .03)


def geometry_bad(quality):
    values = [quality.get(key) for key in ('score', 'inliers', 'unknown')]
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
        return quality.get('reason') in ('scan_time_tf_missing', 'map_or_scan_frame_invalid', 'scan_missing_or_stale')
    return values[0] > 1.5 or values[1] < .85 or values[2] > .15


class GeometryMonitor:
    def __init__(self, hold=.8, minimum=5):
        self.hold, self.minimum = hold, minimum
        self.reset()

    def reset(self):
        self.last_stamp = None
        self.since = None
        self.count = 0

    def observe(self, stamp, now, quality):
        if stamp is None or stamp == self.last_stamp:
            return False
        self.last_stamp = stamp
        score, inliers, unknown = (quality.get(key) for key in ('score', 'inliers', 'unknown'))
        bad = geometry_bad(quality)
        if not bad:
            self.since, self.count = None, 0
            return False
        self.since = now if self.since is None else self.since
        self.count += 1
        return self.count >= self.minimum and now-self.since >= self.hold


def compose(first, second):
    cosine, sine = math.cos(first[2]), math.sin(first[2])
    return (first[0]+cosine*second[0]-sine*second[1],
            first[1]+sine*second[0]+cosine*second[1], first[2]+second[2])


def inverse(pose):
    cosine, sine = math.cos(pose[2]), math.sin(pose[2])
    return (-cosine*pose[0]-sine*pose[1], sine*pose[0]-cosine*pose[1], -pose[2])


class RecoverySearch:
    def __init__(self, field):
        self.field = field

    def distances(self, points, poses):
        poses = np.asarray(poses, dtype=float).reshape(-1, 3)
        cosine, sine = np.cos(poses[:, 2, None]), np.sin(poses[:, 2, None])
        map_x = cosine*points[:, 0]-sine*points[:, 1]+poses[:, 0, None]-self.field.origin[0]
        map_y = sine*points[:, 0]+cosine*points[:, 1]+poses[:, 1, None]-self.field.origin[1]
        cosine, sine = math.cos(self.field.yaw), math.sin(self.field.yaw)
        columns = np.floor((cosine*map_x+sine*map_y)/self.field.resolution).astype(int)
        rows = np.floor((-sine*map_x+cosine*map_y)/self.field.resolution).astype(int)
        inside = ((columns >= 0) & (columns < self.field.ring.shape[1])
                  & (rows >= 0) & (rows < self.field.ring.shape[0]))
        distances = np.full(columns.shape, 99, dtype=np.int16)
        distances[inside] = self.field.ring[rows[inside], columns[inside]]
        return distances

    def scores(self, points, poses):
        batches = []
        for begin in range(0, len(poses), 128):
            batches.append(np.minimum(self.distances(points, poses[begin:begin+128]), 9).mean(axis=1))
        return np.concatenate(batches) if batches else np.array([])

    def allowed(self, poses, path):
        path = np.asarray(path, dtype=float).reshape(-1, 2)
        offsets = poses[:, :2, None]-path.T[None, :, :]
        near_path = np.sqrt((offsets**2).sum(axis=1)).min(axis=1) <= .85
        # Use the configured Nav2 rectangle (0.35 x 0.30 half extents,
        # padding 0.03) rather than a centre-distance proxy. Unknown and
        # outside-map cells also block a candidate. No footprint relaxation.
        return near_path & self.footprint_clear(poses)

    def footprint_clear(self, poses):
        result = np.ones(len(poses), dtype=bool)
        resolution = self.field.resolution
        front, rear, half_width = .28, .23, .33  # Body dimensions plus 3 cm padding.
        half_length = (front + rear) / 2
        center_offset = (front - rear) / 2
        extent = int(math.ceil(math.hypot(half_length, half_width)/resolution))+2
        offsets = np.array([(x, y) for y in range(-extent, extent+1)
                            for x in range(-extent, extent+1)])
        cosine, sine = math.cos(self.field.yaw), math.sin(self.field.yaw)
        for start in range(0, len(poses), 128):
            batch = poses[start:start+128]
            dx, dy = batch[:, 0]-self.field.origin[0], batch[:, 1]-self.field.origin[1]
            angle = batch[:, 2]-self.field.yaw
            cx = (cosine*dx+sine*dy+center_offset*np.cos(angle))/resolution
            cy = (-sine*dx+cosine*dy+center_offset*np.sin(angle))/resolution
            columns = np.floor(cx).astype(int)[:, None]+offsets[None, :, 0]
            rows = np.floor(cy).astype(int)[:, None]+offsets[None, :, 1]
            relative_x = (columns+.5-cx[:, None])*resolution
            relative_y = (rows+.5-cy[:, None])*resolution
            c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
            half_cell = resolution/2
            # Separating-axis test for the padded body rectangle and each cell.
            overlap = ((np.abs(c*relative_x+s*relative_y) <= half_length+half_cell*(np.abs(c)+np.abs(s)))
                       & (np.abs(-s*relative_x+c*relative_y) <= half_width+half_cell*(np.abs(c)+np.abs(s)))
                       & (np.abs(relative_x) <= half_length*np.abs(c)+half_width*np.abs(s)+half_cell)
                       & (np.abs(relative_y) <= half_length*np.abs(s)+half_width*np.abs(c)+half_cell))
            inside = ((columns >= 0) & (columns < self.field.ring.shape[1])
                      & (rows >= 0) & (rows < self.field.ring.shape[0]))
            blocked = np.ones(columns.shape, dtype=bool)
            values = self.field.occupancy[rows[inside], columns[inside]]
            blocked[inside] = (values >= 50) | (values < 0)
            result[start:start+len(batch)] = ~np.any(overlap & blocked, axis=1)
        return result

    def search(self, points, center, path, radius=2.4, yaw_degrees=6.):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        path = np.asarray(path, dtype=float).reshape(-1, 2)
        rejected = dict(ok=False, reason='invalid_recovery_inputs')
        if (len(points) < 120 or len(path) < 2 or not np.isfinite(points).all()
                or not np.isfinite(path).all() or not np.isfinite(center).all()):
            return rejected
        if not 0 < yaw_degrees <= 16.:
            return dict(rejected, reason='invalid_yaw_search_bound')
        offsets = np.arange(-radius, radius+1e-6, .2)
        poses = np.array([(center[0]+shift_x, center[1]+shift_y, center[2]+rotation)
                          for rotation in np.deg2rad(np.arange(-yaw_degrees, yaw_degrees+.1, 2.))
                          for shift_x in offsets for shift_y in offsets])
        poses = poses[self.allowed(poses, path)]
        if not len(poses):
            return dict(rejected, reason='no_pose_in_route_corridor')
        scores = self.scores(points, poses)
        order = np.argsort(scores)
        seeds = []
        for index in order:
            pose = poses[index]
            if all(np.linalg.norm(pose[:2]-previous[:2]) > .25 for previous in seeds):
                seeds.append(pose)
                if len(seeds) == 8:
                    break
        refined = np.array([(seed[0]+shift_x, seed[1]+shift_y, seed[2]+rotation)
                            for seed in seeds for rotation in np.deg2rad([-1., 0., 1.])
                            for shift_x in np.arange(-.2, .201, .02)
                            for shift_y in np.arange(-.2, .201, .02)])
        refined = refined[self.allowed(refined, path)]
        if not len(refined):
            return dict(rejected, reason='no_refined_pose')
        refined_scores = self.scores(points, refined)
        best = refined[int(np.argmin(refined_scores))]
        quality = self.field.evaluate(points, best)
        baseline = self.field.evaluate(points, center)
        gain = (baseline['score']-quality['score'])/max(baseline['score'], 1e-9)
        alternative = np.linalg.norm(poses[:, :2]-best[:2], axis=1) >= .6
        alternative_score = float(scores[alternative].min()) if alternative.any() else None
        margin = alternative_score-quality['score'] if alternative_score is not None else None
        delta = best-np.asarray(center)
        result = dict(ok=False, reason='', pose=best.tolist(), delta=delta.tolist(),
                      score_before=baseline['score'], score_after=quality['score'], gain=gain,
                      inliers=quality['inliers'], unknown=quality['unknown'],
                      alternative_score=alternative_score, uniqueness_margin=margin,
                      candidates=len(poses)+len(refined))
        if max(abs(delta[0]), abs(delta[1])) >= radius-.12 or abs(delta[2]) >= math.radians(yaw_degrees):
            return dict(result, reason='recovery_search_boundary')
        if math.hypot(delta[0], delta[1]) > 2.5:
            return dict(result, reason='recovery_correction_too_large')
        if gain < .30 or not recovery_quality_ok(quality):
            return dict(result, reason='recovery_match_not_strong')
        if margin is None or margin < max(.25, quality['score']*.35):
            return dict(result, reason='recovery_match_ambiguous')
        return dict(result, ok=True, reason='candidate_requires_stationary_verification')
