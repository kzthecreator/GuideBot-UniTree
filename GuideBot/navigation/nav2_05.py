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

from GuideBot.task.guide.registration import atomic_json

REPO = Path(__file__).resolve().parents[2]
NAV = REPO/'runtime/navigation/g1_nav2'


def runner_name(config):
    name = config.get('runner', 'tour_integrated_05.py')
    if name not in {'tour_integrated_05.py'}:
        raise ValueError('Unknown integrated navigation runner')
    return name


def read_json(path):
    try:
        value = json.loads(Path(path).read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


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
        self.last_logged_status = None
        self.departure_wait_reported = False
        self.rviz_reported = False
        self.prepare_file = self.nav_root/'runtime'/('prepare-'+self.run+'.json')
        self.bootstrap_file = self.nav_root/'runtime'/('bootstrap-'+self.run+'.json')
        self.handoff_file = self.nav_root/'runtime'/('handoff-'+self.run+'.json')
        self.handoff_event = threading.Event()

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
                '--route',self.config['route'],'--crowd','off',
                '--prealign','off','--relocalize','apply']
        argv += ['--handoff-file', str(self.handoff_file)]
        if self.config.get('nav2_arrival'):
            argv.append('--nav2-arrival')
        if self.config.get('turn_only_degrees') is not None:
            argv += ['--turn-only-degrees',str(self.config['turn_only_degrees']),
                     '--turn-health-mode',self.config.get('turn_health_mode','independent'),
                     '--turn-timeout',str(self.config.get('turn_timeout',30)),
                     '--crowd','off','--relocalize','off']
        if self.config.get('deferred_departure'):
            argv += ['--prepare-file', str(self.prepare_file),'--bootstrap-file',str(self.bootstrap_file)]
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
            index = next(i for i,b in enumerate(self.bindings) if b['point_id'] == point_id)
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

    def wait_preparation_boot(self, timeout=15):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline and not self.stop_event.is_set():
            if self.process.poll() is not None:raise RuntimeError('Prepared navigation bootstrap failed')
            if read_json(self.bootstrap_file).get('run')==self.run:return
            self.stop_event.wait(.02)
        raise RuntimeError('Prepared navigation bootstrap timed out or cancelled')

    def commit_departure(self):
        """Only called after recording drain, gesture quiescence and arm release."""
        with self.mutex:
            if self.cancelled or self.finishing or self.process is None or self.process.poll() is not None:
                raise RuntimeError('Prepared navigation is no longer available')
            atomic_json(self.prepare_file, dict(run=self.run, expires=time.time()+120.))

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

    def finish_and_wait(self, timeout=30):
        """Wait for worker done and bridge silence; teardown continues in monitor."""
        self.finish()
        if not self.handoff_event.wait(timeout) or self.cancelled:
            self.cancel()
            raise RuntimeError('导航控制未正常交接；不允许进入站定任务')

    def wait_cleanup(self, timeout=30):
        if self.thread is not None:self.thread.join(timeout)
        if (self.thread is not None and self.thread.is_alive()) or self.cancelled or self.process.poll()!=0:
            self.cancel()
            raise RuntimeError('Navigation background cleanup failed')

    def cancel_and_wait(self):
        self.cancel()
        if self.process is not None:
            try:self.process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                raise RuntimeError('导航速度桥尚未退出，保留导航传感器并停止任务') from None

    def poll(self):
        """One protocol step, kept independent of ROS/audio for deterministic tests."""
        state = read_json(self.status)
        if state.get('run') != self.run:
            if time.monotonic()-self.started > 30:
                raise RuntimeError('Navigation did not publish this session within 30 seconds')
            return
        diagnostic = {key: state.get(key) for key in (
            'stage', 'point', 'index', 'recovery', 'departure_action',
            'travel_speed_limit_mps', 'error', 'speed_limit05_restore_error',
            'arrival_policy', 'blocked_arrival_reason', 'arrival_turn_status',
            'arrival_pose', 'arrival_yaw_error_rad',
        )}
        if diagnostic != self.last_logged_status:
            with (self.directory / 'navigation-status.jsonl').open('a') as output:
                output.write(json.dumps(dict(time=time.time(), monotonic=time.monotonic(),
                                             run=self.run, **diagnostic)) + '\n')
            self.last_logged_status = diagnostic
        if state.get('error'):
            raise RuntimeError(str(state['error']))
        if state.get('speed_limit05_restore_error'):
            raise RuntimeError('Navigation speed limit cleanup failed')
        departure_reason = (state.get('departure_quality') or {}).get('reason')
        static_overlap = (state.get('stage') in {'checking_departure', 'recovering', 'localization_wait'}
                          and departure_reason == 'pose_footprint_intersects_map')
        departure_wait = static_overlap or (
            state.get('stage') == 'localization_wait'
            and state.get('recovery') == 'awaiting_valid_stationary_localization'
            and state.get('departure_action') == 'persistent_mismatch_relocalization'
        )
        if departure_wait and not self.departure_wait_reported:
            self.emit('departure_blocked', point=state.get('point'),
                      reason=departure_reason
                      or 'stationary_localization_unverified',
                      retries=state.get('geometry_retry_n'))
        self.departure_wait_reported = departure_wait
        if state.get('stage') in {'finishing','done'} and not self.finishing:
            raise RuntimeError('Navigation ended before narration completed')
        if self.finishing and state.get('stage') == 'done':
            receipt = read_json(self.handoff_file)
            if (not self.handoff_event.is_set() and receipt.get('run') == self.run
                    and receipt.get('quiesced') is True and receipt.get('worker_done') is True):
                self.handoff_event.set()
                self.emit('navigation_control_released')
            if self.process is not None:
                code = self.process.poll()
                if code is None: return
                if code != 0: raise RuntimeError('Navigation cleanup failed')
            self.emit('navigation_finished')
            self.handoff_event.set()  # Completed-process fallback for older bridges.
            self.stop_event.set()
            return
        if self.pending and state.get('stage') == 'navigating' and self.config.get('rviz'):
            index, point, task = self.pending
            if (state.get('point') == self.bindings[index]['navigation_id']
                    and state.get('index') == index+1 and not self.rviz_reported):
                self.rviz_reported = True
                self.emit('rviz_ready', point_id=point, task_id=task)
        if self.pending and state.get('stage') == 'arrived':
            index, point, task = self.pending
            if (state.get('point') != self.bindings[index]['navigation_id']
                    or state.get('index') != index+1):
                return  # Previous station may still be waiting for next to be consumed.
            if time.time()-state.get('updated', 0) > 5:
                raise RuntimeError('Navigation station status expired')
            if self.config.get('nav2_arrival'):
                with (self.directory / 'arrivals.jsonl').open('a') as output:
                    output.write(json.dumps(state) + '\n')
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
                self.stop_event.wait(.02 if self.finishing else .2)
        except Exception as error:
            self.emit('fault', reason='Navigation: '+str(error))
            self.cancel()
        finally:
            if self.stop_event.is_set() and self.process and self.process.poll() is not None:
                self._release()

    def _release(self):
        self.prepare_file.unlink(missing_ok=True)
        self.bootstrap_file.unlink(missing_ok=True)
        self.handoff_file.unlink(missing_ok=True)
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
            self.handoff_event.set()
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
