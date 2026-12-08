"""Own the local motion server for one conversation session."""
import subprocess
import threading
from pathlib import Path
import time

from GuideBot.robot.motion.paths import ASSETS as MOTION_ROOT, BUILD, server_arguments
from GuideBot.robot.motion.client import request as socket_request, SOCKET_NAME


class MotionRuntime:
    def __init__(self, *, request=None, popen=subprocess.Popen, clock=time.monotonic,
                 sleep=time.sleep):
        if request is None:
            request = lambda payload: socket_request(SOCKET_NAME, payload)
        self.request = request
        self.popen = popen
        self.clock = clock
        self.sleep = sleep
        self.process = None
        self.log_directory = None
        self.output_thread = None

    def _request(self, payload):
        try:
            return self.request(payload)
        except OSError as error:
            code = self.process.poll() if self.process is not None else None
            raise OSError(error.errno,
                'Local upper-body socket failed: command='+next(iter(payload))+
                ', native_exit_code='+str(code)) from error

    def _status(self):
        return self._request({'状态': True})['status']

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

    def start(self, *, acquire=True):
        binary = BUILD / 'motion_library_server'
        if not binary.is_file():
            raise FileNotFoundError(f'{binary}; build the motion library first')
        # The fixed socket must be free; an existing controller is never taken over.
        try:
            self._status()
        except OSError:
            pass
        else:
            raise RuntimeError('A motion server is already running')
        output_options = {}
        if self.log_directory is not None:
            Path(self.log_directory).mkdir(parents=True, exist_ok=True)
            output_options = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.process = self.popen([str(binary), '--start-released', *server_arguments()], cwd=MOTION_ROOT,
                                  stdin=subprocess.PIPE, text=True, **output_options)
        if self.log_directory is not None:
            self.output_thread = threading.Thread(target=self._capture_output,
                args=(self.process,), daemon=True, name='motion-native-log')
            self.output_thread.start()
        try:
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
            if acquire:
                self.sleep(1.5)
                self.acquire()
        except BaseException:
            self.stop()
            raise

    def acquire(self):
        status = self._status()
        if status['ownership'] == 'owned':
            return False
        if status['ownership'] != 'released':
            raise RuntimeError('Upper-body ownership transition already in progress')
        self.request({'接管': True})
        self._wait('owned', 15)
        return True

    def release(self):
        status = self._status()
        if status['ownership'] == 'released':
            return False
        if status['ownership'] != 'owned':
            raise RuntimeError('Upper-body ownership is not ready for release')
        self._request({'停止': True})
        self._request({'释放': True})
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
            if self.output_thread is not None:
                self.output_thread.join(timeout=3)

    def _stop_process(self):
        process = self.process
        self.process = None
        if process is None or process.poll() is not None:
            return
        try:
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
        except (OSError, ValueError, subprocess.TimeoutExpired, TimeoutError):
            # A closed socket can mean the native guard already initiated its
            # two-second weight ramp-down. Let our child finish before signalling.
            try:
                process.wait(timeout=3)
                return
            except subprocess.TimeoutExpired:
                pass
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
