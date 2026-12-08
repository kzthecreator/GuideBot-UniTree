"""Scan-local wall rejection and candidate geometry for crowd detector 02."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class GeometrySettings:
    wall_min_length: float = 1.2
    wall_distance: float = .06
    wall_min_points: int = 12
    wall_max_gap: float = .30
    wall_trials: int = 64
    wall_max_lines: int = 6
    cluster_min_width: float = .08
    cluster_max_width: float = 1.20
    cluster_line_min_length: float = .65
    cluster_line_max_error: float = .035


def wall_mask(points, settings):
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    rejected = np.zeros(len(points), dtype=bool)
    finite = np.isfinite(points).all(axis=1)
    generator = np.random.default_rng(20261203)
    for _ in range(settings.wall_max_lines):
        indices = np.flatnonzero(finite & ~rejected)
        if len(indices) < settings.wall_min_points:
            break
        active = points[indices]
        pairs = generator.integers(0, len(active), size=(settings.wall_trials, 2))
        origins = active[pairs[:, 0]]
        directions = active[pairs[:, 1]] - origins
        lengths = np.linalg.norm(directions, axis=1)
        valid = lengths >= settings.wall_min_length*.6
        if not valid.any():
            break
        origins = origins[valid]
        directions = directions[valid]/lengths[valid, None]
        normals = np.column_stack((-directions[:, 1], directions[:, 0]))
        distances = np.abs(active @ normals.T - (origins*normals).sum(axis=1))
        supports = distances <= settings.wall_distance
        counts = supports.sum(axis=0)
        found = None
        for candidate in np.argsort(-counts)[:8]:
            if counts[candidate] < settings.wall_min_points:
                continue
            inliers = np.flatnonzero(supports[:, candidate])
            centered = active[inliers]-active[inliers].mean(axis=0)
            _, _, axes = np.linalg.svd(centered, full_matrices=False)
            direction = axes[0]
            normal = np.array([-direction[1], direction[0]])
            center = active[inliers].mean(axis=0)
            inliers = np.flatnonzero(np.abs((active-center) @ normal)
                                     <= settings.wall_distance)
            projections = (active[inliers]-center) @ direction
            order = np.argsort(projections)
            breaks = np.flatnonzero(np.diff(projections[order])
                                    > settings.wall_max_gap)+1
            for segment in np.split(order, breaks):
                if len(segment) < settings.wall_min_points:
                    continue
                span = float(np.ptp(projections[segment]))
                if span < settings.wall_min_length:
                    continue
                segment_points = inliers[segment]
                if found is None or len(segment_points) > len(found):
                    found = segment_points
            if found is not None:
                break
        if found is None:
            break
        rejected[indices[found]] = True
    return rejected


def candidate_geometry(points, settings):
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    if len(points) < 3 or not np.isfinite(points).all():
        return dict(ok=False, reason='invalid_geometry')
    centered = points-points.mean(axis=0)
    _, _, axes = np.linalg.svd(centered, full_matrices=False)
    projections = centered @ axes.T
    extent = float(np.ptp(projections[:, 0]))
    thickness = float(np.ptp(projections[:, 1]))
    error = float(np.sqrt(np.mean(projections[:, 1]**2)))
    details = dict(length_m=round(extent, 3), thickness_m=round(thickness, 3),
                   line_error_m=round(error, 4))
    if extent < settings.cluster_min_width:
        return dict(details, ok=False, reason='too_small')
    if extent > settings.cluster_max_width:
        return dict(details, ok=False, reason='too_large')
    if (extent >= settings.cluster_line_min_length
            and error <= settings.cluster_line_max_error):
        return dict(details, ok=False, reason='line_like')
    return dict(details, ok=True, reason='compact_candidate')
