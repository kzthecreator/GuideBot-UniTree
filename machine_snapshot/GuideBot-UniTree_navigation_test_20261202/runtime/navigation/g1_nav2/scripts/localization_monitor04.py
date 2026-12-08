"""Debounce severe geometric mismatch on distinct scans, independent of ROS."""
import math

class SevereMonitor:
    def __init__(self): self.reset()
    def reset(self): self.stamp=None;self.since=None;self.count=0;self.last=None
    def observe(self,stamp,now,q):
        if stamp is None or stamp==self.stamp:return False
        self.stamp=stamp
        values=[q.get(k) for k in ('score','inliers','unknown')]
        valid=q.get('points',0)>=120 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in values)
        if self.last is not None and (now<self.last or now-self.last>.5):
            self.since=None;self.count=0
        self.last=now
        if not valid or not (values[0]>=3. or values[1]<=.65 or values[2]>=.25):
            self.since=None;self.count=0;return False
        self.since=now if self.since is None else self.since
        self.count+=1
        return self.count>=6 and now-self.since>=1.5
