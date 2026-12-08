"""Task navigation facade over the frozen 05 file protocol and explicit itinerary."""
import json
import math
from pathlib import Path
import queue
import threading
import uuid

from GuideBot.configuration import REPO


def itinerary(task=None):
    return {None: ['point1', 'point2', 'point3'],
            1: ['point1'], 2: ['point2'], 3: ['point3']}[task]


def validate_waypoints(config, task=None):
    if config.get('map_id') in (None, '', 'please_configure'):
        raise ValueError('请配置导航地图：GuideBot/navigation/config/competition.json')
    for ident in itinerary(task):
        point = config.get('waypoints', {}).get(ident)
        if not isinstance(point, dict) or any(type(point.get(k)) not in (int, float) or
                not math.isfinite(point[k]) for k in ('x', 'y', 'yaw', 'audience_yaw')):
            raise ValueError('请配置独立导航点：' + ident)


class Navigator:
    def __init__(self, config, directory, stopping, task=None, release=None, acquire=None,
                 point_ids=None):
        if point_ids is None:
            validate_waypoints(config, task)
        else:
            if not point_ids or len(point_ids) != len(set(point_ids)):
                raise ValueError('Navigation test needs unique ordered points')
            for ident in point_ids:
                point = config.get('waypoints', {}).get(ident, {})
                if any(type(point.get(k)) not in (int,float) or not math.isfinite(point[k])
                       for k in ('x','y','yaw','audience_yaw')):
                    raise ValueError('请先录入点位：'+ident)
        from GuideBot.navigation.nav2_05 import IntegratedNavigator, NAV
        self.events = queue.Queue()
        self.stopping = stopping
        self.release, self.acquire = release, acquire
        self.mutex = threading.Lock()
        route = NAV / 'routes/generated' / (uuid.uuid4().hex + '.json')
        route.parent.mkdir(parents=True, exist_ok=True)
        ids = itinerary(task) if point_ids is None else list(point_ids)
        route.write_text(json.dumps(dict(map_id=config['map_id'],points=[dict(config['waypoints'][i],id=i) for i in ids])))
        options = dict(route=str(route), stations=[dict(navigation_id=i,point_id=i) for i in ids],
                       runner='tour_integrated_05.py')
        self.driver = IntegratedNavigator(options, lambda kind, **fields: self.events.put((kind, fields)), directory)
        self.route = route

    def navigate(self, point_id):
        with self.mutex:
            if self.stopping.is_set():
                raise InterruptedError('Navigation cancelled')
            if self.release:
                self.release()
            token = uuid.uuid4().hex
            self.driver.go_to(point_id, token)
            while not self.stopping.is_set():
                try:
                    kind, fields = self.events.get(timeout=.1)
                except queue.Empty:
                    continue
                if kind == 'fault':
                    raise RuntimeError(fields['reason'])
                if kind == 'arrived' and fields.get('task_id') == token and fields.get('point_id') == point_id:
                    if self.acquire:
                        self.acquire()
                    return
            self.driver.cancel()
            raise InterruptedError('Navigation cancelled')

    def close(self):
        try:
            self.driver.cancel()
        finally:
            self.route.unlink(missing_ok=True)
