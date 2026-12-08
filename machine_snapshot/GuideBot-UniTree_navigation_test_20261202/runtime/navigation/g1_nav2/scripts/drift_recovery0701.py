"""Bounded scan/map recovery search and debounced geometry monitoring; no ROS."""
import math
import numpy as np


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
        cosine, sine = math.cos(self.field.yaw), math.sin(self.field.yaw)
        map_x, map_y = poses[:, 0]-self.field.origin[0], poses[:, 1]-self.field.origin[1]
        columns = np.floor((cosine*map_x+sine*map_y)/self.field.resolution).astype(int)
        rows = np.floor((-sine*map_x+cosine*map_y)/self.field.resolution).astype(int)
        inside = ((columns >= 0) & (columns < self.field.ring.shape[1])
                  & (rows >= 0) & (rows < self.field.ring.shape[0]))
        clearance = np.zeros(len(poses), dtype=bool)
        values = self.field.ring[rows[inside], columns[inside]]
        clearance[inside] = (values*self.field.resolution >= .30) & (values < 99)
        return near_path & clearance

    def search(self, points, center, path, radius=2.4):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        path = np.asarray(path, dtype=float).reshape(-1, 2)
        rejected = dict(ok=False, reason='invalid_recovery_inputs')
        if (len(points) < 120 or len(path) < 2 or not np.isfinite(points).all()
                or not np.isfinite(path).all() or not np.isfinite(center).all()):
            return rejected
        offsets = np.arange(-radius, radius+1e-6, .2)
        poses = np.array([(center[0]+shift_x, center[1]+shift_y, center[2]+rotation)
                          for rotation in np.deg2rad(np.arange(-6., 6.1, 2.))
                          for shift_x in offsets for shift_y in offsets])
        poses = poses[self.allowed(poses, path)]
        if not len(poses):
            return dict(rejected, reason='no_pose_in_route_corridor')
        scores = self.scores(points, poses)
        order = np.argsort(scores)
        seeds = []
        for index in order:
            pose = poses[index]
            if all(np.linalg.norm(pose[:2]-previous[:2]) > .4 for previous in seeds):
                seeds.append(pose)
                if len(seeds) == 3:
                    break
        refined = np.array([(seed[0]+shift_x, seed[1]+shift_y, seed[2]+rotation)
                            for seed in seeds for rotation in np.deg2rad([-1., 0., 1.])
                            for shift_x in np.arange(-.2, .201, .04)
                            for shift_y in np.arange(-.2, .201, .04)])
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
        if max(abs(delta[0]), abs(delta[1])) >= radius-.12 or abs(delta[2]) >= math.radians(6.):
            return dict(result, reason='recovery_search_boundary')
        if math.hypot(delta[0], delta[1]) > 2.5:
            return dict(result, reason='recovery_correction_too_large')
        if gain < .28 or quality['score'] > 1.45 or quality['inliers'] < .88 or quality['unknown'] > .04:
            return dict(result, reason='recovery_match_not_strong')
        if margin is None or margin < max(.25, quality['score']*.35):
            return dict(result, reason='recovery_match_ambiguous')
        return dict(result, ok=True, reason='candidate_requires_stationary_verification')
