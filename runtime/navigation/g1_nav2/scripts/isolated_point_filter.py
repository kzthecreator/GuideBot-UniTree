"""Optional filtering of transient isolated obstacle returns, never map cells.

Raw scans must remain available. Nearby returns and persistent sparse returns
are preserved; this is not proof that an unobserved area is free.
"""
from collections import deque
import math
import numpy as np
from scipy.spatial import cKDTree


class IsolatedPointFilter:
    def __init__(self, radius=.08, min_points=3, protect_near=.8):
        self.radius = radius
        self.min_points = min_points
        self.protect_near = protect_near
        self.history = deque(maxlen=4)
        self.last_time = None
        self.stats = {}

    def reset(self):
        self.history.clear()
        self.last_time = None

    def filter(self, points, pose, stamp):
        points = np.asarray(points, dtype=float)
        if (points.ndim!=2 or points.shape[1]!=3 or not np.isfinite(points).all()
                or len(pose)!=3 or not all(math.isfinite(v) for v in (*pose, stamp))):
            raise ValueError('invalid point cloud, pose or source timestamp')
        if self.last_time is not None and (stamp<=self.last_time or stamp-self.last_time>.5):
            self.history.clear()
        self.last_time = stamp
        while self.history and stamp-self.history[0][0]>.35:
            self.history.popleft()
        if not len(points):
            self.stats = dict(input=0, kept=0, removed=0)
            return points.copy()
        near = np.hypot(points[:,0], points[:,1])<=self.protect_near
        counts = cKDTree(points).query_ball_point(points, self.radius, return_length=True)
        supported = counts>=self.min_points
        x,y,yaw = pose
        world = points.copy()
        world[:,0] = x+math.cos(yaw)*points[:,0]-math.sin(yaw)*points[:,1]
        world[:,1] = y+math.sin(yaw)*points[:,0]+math.cos(yaw)*points[:,1]
        votes = np.zeros(len(points), dtype=int)
        for previous_stamp, tree in self.history:
            if stamp-previous_stamp<.05:
                continue
            distance,_ = tree.query(world, k=1, distance_upper_bound=.1)
            votes += np.isfinite(distance)
        persistent = votes>=2
        keep = near|supported|persistent
        self.stats = dict(input=len(points), kept=int(keep.sum()), removed=int((~keep).sum()),
            nearby_protected=int(near.sum()), spatial_supported=int(supported.sum()),
            persistent_supported=int(persistent.sum()))
        self.history.append((stamp, cKDTree(world)))
        return points[keep]


def project_ranges(points):
    """Same 720-beam projection for raw and optional filtered inputs."""
    points = np.asarray(points)
    ranges = np.full(720, np.inf, dtype=np.float32)
    if not len(points):
        return ranges
    distance = np.hypot(points[:,0], points[:,1])
    valid = np.isfinite(distance)&(distance>.5)&(distance<10.)
    angle = np.arctan2(points[valid,1], points[valid,0])
    index = np.clip(np.floor((angle+math.pi)/(2*math.pi/720)).astype(int),0,719)
    np.minimum.at(ranges,index,distance[valid])
    return ranges
