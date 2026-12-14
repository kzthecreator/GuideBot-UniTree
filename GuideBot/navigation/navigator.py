"""Task navigation facade over the frozen 05 file protocol and explicit itinerary."""
import json
import math
import os
from pathlib import Path
import queue
import signal
import subprocess
import threading
import uuid

from GuideBot.configuration import REPO
from GuideBot.navigation.stack import nav_environment


def itinerary(task=None):
    return {None: ['point1', 'point2', 'point3'],
            1: ['point1'], 2: ['point2'], 3: ['point3']}[task]


def validate_waypoints(config, task=None):
    if config.get('map_id') in (None, '', 'please_configure'):
        raise ValueError('请配置导航地图：GuideBot/navigation/config/competition.json')
    for ident in itinerary(task):
        point = config.get('waypoints', {}).get(ident)
        if not isinstance(point, dict) or any(type(point.get(k)) not in (int, float) or
                not math.isfinite(point[k]) for k in ('x', 'y', 'yaw')):
            raise ValueError('请配置独立导航点：' + ident)


def departure_blocked_message(reason):
    if reason == 'pose_footprint_intersects_map':
        return '拒绝出发。估计的 G1 轮廓与静态地图阻挡栅格重叠，底盘保持停用。请核对实际站位、朝向与地图。'
    return '出发定位复核未通过，底盘保持停用。请核对实际站位、朝向与地图。'


class Navigator:
    def __init__(self, config, directory, stopping, task=None, release=None, acquire=None,
                 point_ids=None, lifecycle=None, before_move=None, after_move=None, nav2_arrival=False):
        if point_ids is None:
            validate_waypoints(config, task)
        else:
            if not point_ids or len(point_ids) != len(set(point_ids)):
                raise ValueError('Navigation test needs unique ordered points')
            for ident in point_ids:
                point = config.get('waypoints', {}).get(ident, {})
                if any(type(point.get(k)) not in (int,float) or not math.isfinite(point[k])
                       for k in ('x','y','yaw')):
                    raise ValueError('请先录入点位：'+ident)
        from GuideBot.navigation.nav2_05 import IntegratedNavigator, NAV
        self.events = queue.Queue()
        self.stopping = stopping
        self.release, self.acquire = release, acquire
        self.mutex = threading.Lock()
        self.config,self.directory=config,Path(directory)
        self.lifecycle,self.before_move,self.after_move=lifecycle,before_move,after_move
        self.nav2_arrival = nav2_arrival
        self.ids=itinerary(task) if point_ids is None else list(point_ids)
        self.progress=0
        self.preparation=None
        self.release_lock = threading.Lock()
        self.retired=[]
        self.prepare_lock=threading.Lock()
        if lifecycle is not None:
            self.driver=None;self.route=None
            return
        route = NAV / 'routes/generated' / (uuid.uuid4().hex + '.json')
        route.parent.mkdir(parents=True, exist_ok=True)
        ids = itinerary(task) if point_ids is None else list(point_ids)
        route.write_text(json.dumps(dict(map_id=config['map_id'],points=[dict(config['waypoints'][i],id=i) for i in ids])))
        options = dict(route=str(route), stations=[dict(navigation_id=i,point_id=i) for i in ids],
                       runner='tour_integrated_05.py', nav2_arrival=nav2_arrival)
        self.driver = IntegratedNavigator(options, lambda kind, **fields: self.events.put((kind, fields)), directory)
        self.route = route

    def release_upper_body(self):
        if self.release:
            with self.release_lock:
                if self.stopping.is_set():
                    raise InterruptedError('Navigation cancelled')
                return self.release()

    def navigate(self, point_id, load_arrival=None):
        if self.stopping.is_set():raise InterruptedError('Navigation cancelled')
        if self.lifecycle is not None:self.lifecycle.emit('navigation.departure_requested',point=point_id)
        item=self.preparation
        ownership_released=False
        if item is not None:
            if item['point']!=point_id:raise ValueError('Prepared point mismatch')
            if self.before_move:self.before_move()
            # Do not hold mutex: the preparation thread owns it while resuming.
            self._parallel(release_upper_body=self.release_upper_body if self.release else None,
                           finish_preparation=lambda:self._wait_preparation(item))
            ownership_released=True
        with self.mutex:
            if self.lifecycle is not None:
                return self._navigate_leg(point_id, ownership_released=ownership_released,
                                          load_arrival=load_arrival)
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
                if kind == 'departure_blocked':
                    print('前往 {}。{}'.format(point_id, departure_blocked_message(fields['reason'])), flush=True)
                if kind == 'arrived' and fields.get('task_id') == token and fields.get('point_id') == point_id:
                    if self.acquire:
                        self.acquire()
                    if load_arrival:
                        load_arrival()
                    return
            self.driver.cancel()
            raise InterruptedError('Navigation cancelled')

    def _wait_preparation(self,item):
        while not item['done'].wait(.05):
            if self.stopping.is_set():raise InterruptedError('Navigation cancelled')
        if self.stopping.is_set():raise InterruptedError('Navigation cancelled')
        if item['error'] is not None:raise item['error']

    def _timed(self,phase,callback):
        import time
        started=time.monotonic()
        self.lifecycle.emit('navigation.phase_started',phase=phase)
        try:
            result=callback()
        except BaseException as error:
            self.lifecycle.emit('navigation.phase_failed',phase=phase,duration_s=round(time.monotonic()-started,3),error=type(error).__name__)
            raise
        self.lifecycle.emit('navigation.phase_finished',phase=phase,duration_s=round(time.monotonic()-started,3))
        return result

    def prepare(self, point_id, before_prepare=None):
        """Warm sensors, localization, 05 clients and path; never enable movement."""
        if self.lifecycle is None:return
        with self.prepare_lock:
            if self.stopping.is_set():raise InterruptedError('Navigation cancelled')
            if self.progress>=len(self.ids) or self.ids[self.progress]!=point_id:
                raise ValueError('Preparation must follow the task itinerary')
            if self.preparation is not None:
                if self.preparation['point']!=point_id:raise RuntimeError('Another departure is prepared')
                return
            item=dict(point=point_id,error=None,done=threading.Event())
            self.preparation=item
            def run():
                try:
                    if before_prepare:before_prepare()
                    with self.mutex:
                        self.lifecycle.emit('navigation.preparation_started',point=point_id)
                        self._create_leg(point_id, deferred=True)
                        # Cancellation RPC finishes before resume owns its RPC
                        # lock. 05 imports/DDS/health/refill then overlap resume.
                        self.driver.wait_preparation_boot()
                        self.lifecycle.resume()
                except BaseException as error:item['error']=error
                finally:item['done'].set()
            item['thread']=threading.Thread(target=run,name='departure-preparation',daemon=True)
            item['thread'].start()

    def _create_leg(self, point_id, deferred=False):
        from GuideBot.navigation.nav2_05 import IntegratedNavigator,NAV
        self._drain_retired()
        self.events=queue.Queue()
        route=NAV/'routes/generated'/(uuid.uuid4().hex+'.json');route.parent.mkdir(parents=True,exist_ok=True)
        route.write_text(json.dumps(dict(map_id=self.config['map_id'],points=[dict(self.config['waypoints'][point_id],id=point_id)])))
        self.route=route
        options=dict(route=str(route),stations=[dict(navigation_id=point_id,point_id=point_id)],
                     runner='tour_integrated_05.py', deferred_departure=deferred,
                     nav2_arrival=self.nav2_arrival, rviz=True)
        self.driver=IntegratedNavigator(options,lambda kind,**fields:self.events.put((kind,fields)),self.directory/('leg-'+str(self.progress+1)))
        self.leg_token=uuid.uuid4().hex
        self.driver.go_to(point_id,self.leg_token)

    def _parallel(self, **operations):
        """Join every operation before propagating an error or starting a task."""
        errors=[]
        def run(name, callback):
            try:self._timed(name,callback)
            except BaseException as error:errors.append(error)
        threads=[threading.Thread(target=run,args=(name,callback),name='navigation-'+name) for name,callback in operations.items() if callback]
        for thread in threads:thread.start()
        for thread in threads:thread.join()
        if errors:raise errors[0]

    def _retire(self, driver, route):
        """Reap a silent leg without delaying speech or upper-body ownership."""
        item=dict(error=None)
        def cleanup():
            try:
                self.lifecycle.emit('navigation.cleanup_started',run=driver.run)
                driver.wait_cleanup()
                self.lifecycle.emit('navigation.cleanup_finished',run=driver.run)
            except BaseException as error:
                item['error']=error
                self.lifecycle.emit('navigation.cleanup_failed',run=driver.run,error=str(error))
                self.stopping.set()
            finally:
                if route is not None:route.unlink(missing_ok=True)
        item['thread']=threading.Thread(target=cleanup,name='navigation-background-cleanup',daemon=True)
        self.retired.append(item)
        item['thread'].start()

    def _drain_retired(self):
        # The next run must not race old teardown on shared files or goals.
        for item in self.retired:
            item['thread'].join(35)
            if item['thread'].is_alive():raise RuntimeError('Navigation cleanup still running')
            if item['error'] is not None:raise item['error']
        self.retired=[]

    def _open_rviz(self, point_id, directory, name):
        from GuideBot.navigation.stack import NAV
        env = nav_environment()
        if not env.get('DISPLAY'):
            print(f'[RViz] 前往 {point_id}。如需查看，请在启用 X11 转发的终端运行 main.py。', flush=True)
            return None
        log = directory / 'rviz.log'
        try:
            with log.open('w') as output:
                process = subprocess.Popen(['bash', str(NAV/'scripts/run_rviz_viewer.sh')],
                    stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
                    env=dict(env, GUIDEBOT_RVIZ_CONTAINER=name))
        except OSError as error:
            print(f'[RViz] 启动失败 {error}', flush=True)
            return None
        print(f'[RViz] 前往 {point_id}，正在打开窗口。日志 {log}', flush=True)
        return process

    def _close_rviz(self, process, name):
        try:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1)
            result = subprocess.run(['docker', 'rm', '-f', name], capture_output=True,
                                    text=True, timeout=3)
            if result.returncode and 'No such container' not in result.stderr:
                raise RuntimeError(result.stderr.strip())
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
            print(f'[RViz] 关闭失败 {error}', flush=True)
            return
        print('[RViz] 本段查看窗口已关闭。', flush=True)

    def _navigate_leg(self, point_id, ownership_released=False, load_arrival=None):
        from GuideBot.navigation.nav2_05 import IntegratedNavigator,NAV
        if self.stopping.is_set():raise InterruptedError('Navigation cancelled')
        if self.progress>=len(self.ids) or self.ids[self.progress]!=point_id:
            raise ValueError('Navigation must follow the task itinerary')
        if self.before_move and not ownership_released:self.before_move()
        success=False
        viewer = None
        viewer_name = 'guidebot-rviz-' + str(os.getuid()) + '-' + uuid.uuid4().hex
        try:
            if self.preparation is None:
                self._parallel(release_upper_body=self.release_upper_body if self.release else None, resume_navigation=self.lifecycle.resume)
                self._create_leg(point_id)
            else:
                if self.release and not ownership_released:self._timed('release_upper_body',self.release)
                self.driver.commit_departure()
                self.lifecycle.emit('navigation.departure_committed',point=point_id)
            token=self.leg_token
            while not self.stopping.is_set():
                try:kind,fields=self.events.get(timeout=.1)
                except queue.Empty:continue
                if kind=='fault':raise RuntimeError(fields['reason'])
                if kind == 'rviz_ready' and fields.get('task_id') == token:
                    viewer = self._open_rviz(point_id, self.driver.directory, viewer_name)
                if kind == 'departure_blocked':
                    self.lifecycle.emit(
                        'navigation.departure_blocked', **fields,
                        message=departure_blocked_message(fields['reason']))
                if kind=='arrived' and fields.get('task_id')==token and fields.get('point_id')==point_id:
                    self.lifecycle.emit('navigation.arrived_confirmed',point=point_id)
                    self._timed('stop_navigation_bridge',self.driver.finish_and_wait)
                    if viewer is not None:
                        self._close_rviz(viewer, viewer_name)
                        viewer = None
                    self._parallel(park_navigation=lambda:self.lifecycle.suspend(point_id), acquire_upper_body=self.acquire,
                                   load_fixed_actions=load_arrival)
                    self.lifecycle.emit('navigation.arrival_handoff_ready',point=point_id)
                    self.progress+=1;success=True
                    return
            raise InterruptedError('Navigation cancelled')
        finally:
            if success and self.driver is not None and hasattr(self.driver,'wait_cleanup'):
                self._retire(self.driver,self.route)
                self.driver=None;self.route=None
            else:
                try:
                    if self.driver is not None:self.driver.cancel_and_wait()
                finally:
                    if viewer is not None:self._close_rviz(viewer, viewer_name)
                if self.route is not None:self.route.unlink(missing_ok=True)
            if not success:self.lifecycle.close()
            self.preparation=None
            if success and self.after_move:self._timed('resume_audio',self.after_move)

    def close(self):
        item=self.preparation
        if item is not None:
            # Stop is propagated to lifecycle RPC and the 05 lease before teardown.
            self.stopping.set()
            item['thread'].join(80)
            if item['thread'].is_alive():raise RuntimeError('Navigation preparation did not stop')
        try:
            if self.driver is not None:
                if self.lifecycle is not None:self.driver.cancel_and_wait()
                else:self.driver.cancel()
            self._drain_retired()
        finally:
            if self.lifecycle is not None:self.lifecycle.close()
            if self.route is not None:self.route.unlink(missing_ok=True)
