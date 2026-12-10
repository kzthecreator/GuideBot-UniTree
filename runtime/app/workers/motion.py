"""Own the local motion server for one conversation session."""
import signal
import subprocess
import threading
from pathlib import Path
import time

from GuideBot.robot.motion.paths import ASSETS as MOTION_ROOT, BUILD, server_arguments
from GuideBot.robot.motion.client import request as socket_request, SOCKET_NAME


class MotionRuntime:
    def __init__(self, *, request=None, popen=subprocess.Popen, clock=time.monotonic,
                 sleep=time.sleep):
        self.control_pid=None
        self.inspect_lock=request is None
        if request is None:
            request = lambda payload: socket_request(SOCKET_NAME, payload,expected_pid=self.control_pid)
        self.request = request
        self.popen = popen
        self.clock = clock
        self.sleep = sleep
        self.process = None
        self.log_directory = None
        self.output_thread = None

    def _status(self):
        try:
            return self.request({'状态': True})['status']
        except OSError as error:
            if self.process is not None and self.process.poll() is not None:
                raise RuntimeError('Motion server exited: {}; inspect motion-native.log [CONTROL-EXIT]'.format(
                    self.process.returncode)) from error
            raise

    def _wait(self, ownership, timeout):
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f'Motion server exited: {self.process.returncode}')
            status = self._status()
            if status['ownership'] == ownership:
                return status
            if ownership == 'owned' and status['ownership'] == 'released':
                raise RuntimeError('Motion server rejected upper-body acquire')
            self.sleep(.1)
        raise TimeoutError(f'Motion server did not reach {ownership}')

    def start(self):
        binary = BUILD / 'motion_library_server'
        if not binary.is_file():
            raise FileNotFoundError(f'{binary}; build the motion library first')
        from GuideBot.robot.motion.takeover import retire_existing
        retire_existing(self.request,clock=self.clock,sleep=self.sleep,inspect_lock=self.inspect_lock)
        output_options = {}
        if self.log_directory is not None:
            Path(self.log_directory).mkdir(parents=True, exist_ok=True)
            output_options = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            # Defer Ctrl+C until we have the child handle needed for cleanup.
            interrupted = False

            def defer_interrupt(signum, frame):
                nonlocal interrupted
                interrupted = True

            previous_handler = None
            if threading.current_thread() is threading.main_thread():
                previous_handler = signal.signal(signal.SIGINT, defer_interrupt)
            try:
                self.process = self.popen(
                    [str(binary), '--start-released', *server_arguments()],
                    cwd=MOTION_ROOT, stdin=subprocess.PIPE, text=True, **output_options)
                self.control_pid=getattr(self.process,'pid',None)
            finally:
                if previous_handler is not None:
                    signal.signal(signal.SIGINT, previous_handler)
            if self.log_directory is not None:
                self.output_thread = threading.Thread(target=self._capture_output,
                    args=(self.process,), daemon=True, name='motion-native-log')
                self.output_thread.start()
            if interrupted:
                raise KeyboardInterrupt
            self.process.stdin.write('RUN\n')
            self.process.stdin.flush()
            self.process.stdin.close()
            deadline = self.clock() + 15
            while True:
                if self.process.poll() is not None:
                    raise RuntimeError(f'Motion server exited: {self.process.returncode}')
                try:
                    status = self._status()
                    break
                except OSError:
                    if self.clock() >= deadline:
                        raise TimeoutError('Motion server startup timed out')
                    self.sleep(.1)
            if status['ownership'] != 'released':
                raise RuntimeError('Motion server did not start released')
            self.sleep(1.5)
            self.request({'接管': True})
            self._wait('owned', 15)
        except BaseException:
            self.stop()
            raise

    def acquire(self):
        status = self._status()
        if status['ownership'] == 'owned':
            return False
        if status['ownership'] != 'released':
            raise RuntimeError('Upper-body ownership transition in progress')
        self.request({'接管': True})
        self._wait('owned', 15)
        return True

    def release(self):
        status = self._status()
        if status['ownership'] == 'released':
            return False
        if status['ownership'] != 'owned':
            raise RuntimeError('Upper-body ownership is not ready for release')
        self.request({'停止': True})
        self.request({'释放': True})
        self._wait('released', 30)
        return True

    def _capture_output(self, process):
        with (Path(self.log_directory)/'motion-native.log').open('w', encoding='utf-8') as log:
            for line in process.stdout:
                log.write(line)
                log.flush()
                try:
                    print(line, end='', flush=True)
                except (BrokenPipeError, OSError):
                    pass

    def stop(self):
        try:
            self._stop_process()
        finally:
            self.control_pid=None
            if self.output_thread is not None:
                self.output_thread.join(timeout=3)

    def _stop_process(self):
        process = self.process
        self.process = None
        if process is None or process.poll() is not None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
            status = self._status()
            if status['ownership'] == 'owned':
                self.request({'停止': True})
                self.request({'释放': True})
            if status['ownership'] != 'released':
                deadline = self.clock() + 30
                while self.clock() < deadline:
                    if self._status()['ownership'] == 'released':
                        break
                    self.sleep(.1)
                else:
                    raise TimeoutError('Upper-body release timed out')
            self.request({'退出': True})
            process.wait(timeout=10)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, TimeoutError):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
