"""Short-lived proof of a stopped, geometrically checked presentation pose."""
import math


def evidence(qualities, pose, odom, now, verified=False):
    return dict(qualities=[dict(q) for q in qualities], pose=tuple(pose[:3]),
                odom=tuple(odom[:3]), at=now, verified=bool(verified))


def usable(proof, pose, odom, now):
    if not proof or not 0 <= now-proof['at'] <= .5:
        return False
    for old,new in ((proof['pose'],pose),(proof['odom'],odom)):
        if len(new)<3 or not all(math.isfinite(v) for v in (*old,*new[:3])):
            return False
        if math.hypot(old[0]-new[0],old[1]-new[1]) >= .02:
            return False
        angle=math.atan2(math.sin(old[2]-new[2]),math.cos(old[2]-new[2]))
        if abs(angle) >= .03:
            return False
    return True
