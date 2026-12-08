"""Bridge one managed voice tour to the existing system-Python navigation runner."""
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

from GuideBot.tour.registration import atomic_json

REPO = Path(__file__).resolve().parents[2]
NAV = REPO/'runtime/navigation/g1_nav2'


def runner_name(config):
    name = config.get('runner', 'tour_integrated.py')
    if name not in {'tour_integrated.py', 'tour_integrated_01.py', 'tour_integrated_02.py', 'tour_integrated_05.py'}:
        raise ValueError('Unknown integrated navigation runner')
    return name


def read_json(path):
    try:
        value = json.loads(Path(path).read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def load_config(path, bundle):
    config = json.loads(Path(path).read_text())
    nav_root = Path(config.get('navigation_root', NAV)).resolve()
    if not (nav_root/'scripts'/runner_name(config)).is_file():
        raise ValueError('Integrated runner missing under navigation_root')
    route = (REPO/config['route']).resolve()
    route.relative_to((nav_root/'routes').resolve())
    points = json.loads(route.read_text())['points']
    speech = bundle['definition']['points']
    bindings = config['stations']
    if (len(bindings) != len(points) or len(speech) != len(points)
            or [b['navigation_id'] for b in bindings] != [p['id'] for p in points]
            or [b['speech_id'] for b in bindings] != [p['id'] for p in speech]
            or len({p['id'] for p in points}) != len(points)):
        raise ValueError('Route, speech bundle and station bindings must match completely in order')
    for point in points:
        for key in ('x','y','audience_yaw'):
            if type(point.get(key)) not in (int,float) or not math.isfinite(point[key]):
                raise ValueError('Missing or invalid '+key+' at '+point['id'])
    # Full-flow mode promises gestures: reject a voice-only or stale bundle.
    from GuideBot.tour.gestures import load_gestures
    if load_gestures(bundle) is None:
        raise ValueError('Prepare the current tour with prepare.py --gestures before full-tour activation')
    return dict(config, route=str(route), navigation_root=str(nav_root))


class IntegratedNavigator:
    def __init__(self, config, emit, directory):
        self.config, self.emit = config, emit
        self.directory = Path(directory)
        self.run = uuid.uuid4().hex
        self.nav_root = Path(config.get('navigation_root', NAV))
        self.status = self.nav_root/'logs/tour_status.json'
        self.command = self.nav_root/'logs/tour_command.json'
        self.lease = self.nav_root/'logs/full_tour_lease.json'
        self.bindings = config['stations']
        self.process = self.thread = self.stream = self.lockfile = None
        self.pending = None
        self.current_index = None
        self.finishing = self.cancelled = False
        self.sequence = 0
        self.mutex = threading.RLock()
        self.stop_event = threading.Event()
        self.started = 0.

    def _write(self, command, state):
        self.sequence += 1
        atomic_json(self.command, dict(run=self.run, seq=self.sequence, command=command,
                    written=time.time(), point=state.get('point'), index=state.get('index')))

    def _refresh_lease(self):
        atomic_json(self.lease, dict(run=self.run, expires=time.time()+5.))

    def _start(self):
        self.status.parent.mkdir(parents=True, exist_ok=True)
        (self.nav_root/'runtime').mkdir(parents=True, exist_ok=True)
        self.lockfile = (self.nav_root/'runtime/full_tour.lock').open('a')
        try:
            fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lockfile.close()
            self.lockfile = None
            raise RuntimeError('Another integrated navigation session owns the runner')
        self.directory.mkdir(parents=True, exist_ok=True)
        self.stream = (self.directory/'navigation.log').open('w')
        self._refresh_lease()
        env = dict(os.environ)
        for key in list(env):
            if key.startswith(('ROS_', 'RMW_', 'AMENT_', 'COLCON_', 'CYCLONEDDS', 'CONDA')) or key in {
                    'PYTHONPATH','PYTHONHOME','LD_LIBRARY_PATH','CMAKE_PREFIX_PATH'}:
                env.pop(key, None)
        env['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
        # Source only the navigation environment; never pass Conda Python to the bridge.
        argv = ['bash','--noprofile','--norc','-c',
                'source "$1" >/dev/null && shift && exec /usr/bin/python3 "$@"',
                'guidebot-navigation', str(REPO/'runtime/navigation/env.sh'),
                str(self.nav_root/'scripts'/runner_name(self.config)), '--live', '--run-tag', self.run,
                '--expected-fsm','801','--max-forward','.8','--turn-floor','.8',
                '--route',self.config['route'],'--crowd','apply','--crowd-fallback','audience',
                '--prealign','off','--relocalize','apply']
        try:
            self.process = subprocess.Popen(argv, cwd=str(REPO), env=env,
                                            stdout=self.stream, stderr=subprocess.STDOUT)
        except Exception:
            self._release()
            raise
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self._monitor, name='integrated-navigation', daemon=True)
        self.thread.start()

    def go_to(self, point_id, task_id):
        with self.mutex:
            if self.cancelled or self.finishing:
                raise RuntimeError('Navigation session ended; restart the tour')
            index = next(i for i,b in enumerate(self.bindings) if b['speech_id'] == point_id)
            if self.pending:
                raise RuntimeError('Navigation task already pending')
            if self.current_index is None:
                if index != 0: raise ValueError('First navigation task must be the first station')
                self.pending = (index, point_id, task_id)
                self._start()
            else:
                if index != self.current_index+1:
                    raise ValueError('Navigation must advance exactly one station')
                state = self._station()
                self.pending = (index, point_id, task_id)
                self._write('next', state)

    def _station(self):
        state = read_json(self.status)
        if (state.get('run') != self.run or state.get('stage') != 'arrived'
                or state.get('point') != self.bindings[self.current_index]['navigation_id']
                or time.time()-state.get('updated', 0) > 5):
            raise RuntimeError('Navigation is not ready at the expected station')
        return state

    def finish(self):
        with self.mutex:
            if self.current_index != len(self.bindings)-1 or self.pending:
                raise RuntimeError('Cannot finish before final station')
            state = self._station()
            self.finishing = True
            self._write('next', state)

    def poll(self):
        """One protocol step, kept independent of ROS/audio for deterministic tests."""
        state = read_json(self.status)
        if state.get('run') != self.run:
            if time.monotonic()-self.started > 30:
                raise RuntimeError('Navigation did not publish this session within 30 seconds')
            return
        if state.get('error'):
            raise RuntimeError(str(state['error']))
        if state.get('stage') in {'finishing','done'} and not self.finishing:
            raise RuntimeError('Navigation ended before narration completed')
        if self.finishing and state.get('stage') == 'done':
            if self.process is not None:
                code = self.process.poll()
                if code is None: return
                if code != 0: raise RuntimeError('Navigation cleanup failed')
            self.emit('navigation_finished')
            self.stop_event.set()
            return
        if self.pending and state.get('stage') == 'arrived':
            index, point, task = self.pending
            if (state.get('point') != self.bindings[index]['navigation_id']
                    or state.get('index') != index+1):
                return  # Previous station may still be waiting for next to be consumed.
            if time.time()-state.get('updated', 0) > 5:
                raise RuntimeError('Navigation station status expired')
            self.pending = None
            self.current_index = index
            self.emit('arrived', point_id=point, task_id=task)

    def _monitor(self):
        try:
            while not self.stop_event.is_set():
                with self.mutex:
                    self._refresh_lease()
                    self.poll()
                    if self.process.poll() is not None and not self.stop_event.is_set():
                        raise RuntimeError('Navigation process exited; see navigation.log')
                self.stop_event.wait(.2)
        except Exception as error:
            self.emit('fault', reason='Navigation: '+str(error))
            self.cancel()
        finally:
            if self.stop_event.is_set() and self.process and self.process.poll() is not None:
                self._release()

    def _release(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.lockfile:
            self.lockfile.close()
            self.lockfile = None

    def arrived(self, *args):
        raise ValueError('Integrated tour accepts only verified navigation arrivals')

    def cancel(self):
        with self.mutex:
            if self.cancelled: return
            self.cancelled = True
            self.stop_event.set()
            if self.process and self.process.poll() is None:
                state = read_json(self.status)
                if state.get('run') == self.run: self._write('stop', state)
                # Lease expiry also protects the worker if the parent is lost.
                atomic_json(self.lease, dict(run=self.run, expires=0))
                self.process.terminate()
        if self.process:
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                # Parent's normal cleanup may take longer; lease has already expired.
                return
        self._release()
