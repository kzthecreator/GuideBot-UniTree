"""05-only departure tolerance and slow travel policy; no ROS or hardware I/O."""
import math

TRAVEL_SPEED_MPS=.4


def departure_quality(q):
    result=dict(q)
    numeric=[q.get(k) for k in ('score','inliers','unknown','points')]
    accepted=(all(isinstance(v,(int,float)) and math.isfinite(v) for v in numeric)
              and q.get('footprint_clear') is True and q['points']>=120
              and 0<=q['score']<=1.5 and .85<=q['inliers']<=1.
              and 0<=q['unknown']<=.08)
    result.update(ok=bool(accepted),departure_unknown_limit=.08)
    if accepted and not q.get('ok'):
        result.update(reason='departure_unknown_within_05_limit',raw_geometry_ok=False)
    return result


def travel_velocity(x,y,yaw,limit=TRAVEL_SPEED_MPS):
    if not all(math.isfinite(v) for v in (x,y,yaw,limit)) or limit<=0:
        raise ValueError('invalid slow-travel velocity')
    speed=math.hypot(x,y)
    factor=min(1.,limit/speed) if speed else 1.
    return x*factor,y*factor,yaw


def should_refresh(stalled,blocked_for,blocked,clears,last_clear,now):
    return (clears<2 and now-last_clear>10.
            and (blocked_for>8. or (stalled>2. and not blocked)))
