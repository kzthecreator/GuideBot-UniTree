"""Bounded full-map/full-yaw search. Candidates never authorize motion or reseeding."""
import math
import time
import numpy as np
from drift_recovery0704 import RecoverySearch, recovery_quality_ok


def angle_distance(a, b):
    return np.abs(np.arctan2(np.sin(a-b), np.cos(a-b)))


class GlobalSearch(RecoverySearch):
    def search(self, points, center, path=None, deadline=None, checkpoint=lambda:None):
        started = time.monotonic()
        deadline = started+25. if deadline is None else deadline
        points = np.asarray(points,dtype=float).reshape(-1,2)
        if len(points)<120 or not np.isfinite(points).all() or not np.isfinite(center).all():
            return dict(ok=False,reason='invalid_global_inputs')
        def check():
            checkpoint()
            if time.monotonic() >= deadline:
                raise TimeoutError('global_search_budget_exhausted')
        def free(poses):
            chunks=[]
            for i in range(0,len(poses),128):
                check();batch=poses[i:i+128]
                chunks.append(batch[self.footprint_clear(batch)])
            return np.concatenate(chunks) if chunks else np.empty((0,3))
        def scores(sample,poses):
            chunks=[]
            for i in range(0,len(poses),128):
                check();chunks.append(self.scores(sample,poses[i:i+128]))
            return np.concatenate(chunks) if chunks else np.array([])
        def seeds(poses,values,count):
            selected=[]
            for i in np.argsort(values):
                check();p=poses[i]
                if all(np.linalg.norm(p[:2]-q[:2])>=.4 or
                       angle_distance(p[2],q[2])>=math.radians(15) for q in selected):
                    selected.append(p)
                    if len(selected)==count:break
            return selected
        def refine(selected,xy,angles):
            return free(np.array([(p[0]+x,p[1]+y,p[2]+a)
                for p in selected for a in angles for x in xy for y in xy]))
        height,width=self.field.occupancy.shape
        # Entire map, including all headings; unlike local recovery, not confined
        # to a corridor generated from an already incorrect pose.
        step=max(1,int(round(.4/self.field.resolution)))
        rows,cols=np.mgrid[0:height:step,0:width:step]
        rows,cols=rows.ravel(),cols.ravel()
        known=(self.field.occupancy[rows,cols]>=0)&(self.field.occupancy[rows,cols]<50)
        rows,cols=rows[known],cols[known]
        if len(rows)*24>200000:
            return dict(ok=False,reason='global_map_exceeds_search_budget')
        x=(cols+.5)*self.field.resolution;y=(rows+.5)*self.field.resolution
        c,s=math.cos(self.field.yaw),math.sin(self.field.yaw)
        xs=self.field.origin[0]+c*x-s*y;ys=self.field.origin[1]+s*x+c*y
        poses=free(np.array([(px,py,a) for a in np.arange(-math.pi,math.pi,math.pi/12)
                            for px,py in zip(xs,ys)]).reshape(-1,3))
        if not len(poses):return dict(ok=False,reason='no_global_free_pose')
        sparse=points[::max(1,len(points)//160)]
        coarse=scores(sparse,poses);selected=seeds(poses,coarse,32)
        mid=refine(selected,np.arange(-.3,.301,.1),np.deg2rad(np.arange(-10,10.1,2.5)))
        if not len(mid):return dict(ok=False,reason='no_global_refined_pose')
        mid_scores=scores(points,mid);selected=seeds(mid,mid_scores,12)
        fine=refine(selected,np.arange(-.1,.101,.02),np.deg2rad([-2.,-1.,0.,1.,2.]))
        if not len(fine):return dict(ok=False,reason='no_global_fine_pose')
        fine_scores=scores(points,fine);best=fine[int(np.argmin(fine_scores))]
        quality=self.field.evaluate(points,best);baseline=self.field.evaluate(points,center)
        # Alternatives include different headings at the SAME position.
        pool=np.concatenate((mid,fine));values=np.concatenate((mid_scores,fine_scores))
        alternative=(np.linalg.norm(pool[:,:2]-best[:2],axis=1)>=.6)|(
            angle_distance(pool[:,2],best[2])>=math.radians(15))
        alt=float(values[alternative].min()) if alternative.any() else None
        margin=None if alt is None else alt-quality['score']
        result=dict(ok=False,reason='',pose=best.tolist(),delta=(best-center).tolist(),
            score_before=baseline['score'],score_after=quality['score'],inliers=quality['inliers'],
            unknown=quality['unknown'],alternative_score=alt,uniqueness_margin=margin,
            candidates=len(poses)+len(mid)+len(fine),search_seconds=time.monotonic()-started,
            scope='full_map_full_yaw')
        check()
        if not recovery_quality_ok(quality):return dict(result,reason='global_match_not_strong')
        if margin is None or margin<max(.25,quality['score']*.35):
            return dict(result,reason='global_match_ambiguous')
        return dict(result,ok=True,reason='global_candidate_requires_multiscan_verification')
