"""Host-side handoff to the installed ELEPRESS2 controller."""
from contextlib import contextmanager, ExitStack
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from GuideBot.navigation.stack import CONTAINER, container_running

VISION_URL = 'http://100.101.36.77:8765'


@contextmanager
def managed_vision(launcher):
    version = launcher.stem.split('_', 1)[1]
    env = dict(os.environ, **dict.fromkeys(
        ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'), '1'))
    with (launcher.parent / f'preview_{version}.log').open('ab') as log:
        process = subprocess.Popen(
            ['/usr/bin/python3', str(launcher.parent / f'panel_web_{version}.py'),
             '--host', '0.0.0.0', '--port', '8765', '--data-root',
             str(Path.home() / '.local/state/guidebot/hand_tracking_05/panel_ui')],
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, start_new_session=True)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()


def ensure_vision(entry, cleanup=None):
    opener = build_opener(ProxyHandler({}))

    def read_status(path):
        with opener.open(VISION_URL + path, timeout=0.5) as response:
            return json.load(response)

    vision_root = entry.parent.parent / 'GuideBot_vision_fast_20261213b'
    launcher = vision_root / 'start_v7.py'
    log = vision_root / launcher.name.replace('start_', 'preview_').replace('.py', '.log')
    process = None
    started = time.monotonic()
    try:
        camera = read_status('/api/status')
    except URLError as error:
        if not isinstance(error.reason, ConnectionRefusedError):
            raise RuntimeError('无法连接按梯视觉服务 ' + VISION_URL) from error
        if not launcher.is_file():
            raise RuntimeError('找不到视觉服务启动脚本 ' + str(launcher))
        if cleanup is not None:
            process = cleanup.enter_context(managed_vision(launcher))
        else:
            try:
                subprocess.run(['/usr/bin/python3', str(launcher)], check=True, timeout=5)
            except subprocess.SubprocessError as launch_error:
                raise RuntimeError('按梯视觉启动失败，请检查 ' + str(log)) from launch_error
        camera = {}

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError('按梯视觉启动失败，请检查 ' + str(log))
        try:
            if camera.get('ready'):
                wall = read_status('/api/wall/status')
                if wall.get('version') != 'wall_vision_continuous_01':
                    raise RuntimeError('按梯视觉接口版本不兼容')
                if wall.get('vision_variant') != 'wall_vision_v4prior_v2track_v7':
                    raise RuntimeError('8765 上的视觉服务不是 v7，请关闭该服务后重试')
                if wall.get('reference_saved'):
                    print(f'[ELEVATOR_TIMING] vision_ready_s={time.monotonic()-started:.3f}', flush=True)
                    return
                raise RuntimeError('相机已就绪，请先在 ' + VISION_URL + '/wall 保存上行按钮参考')
        except (URLError, TimeoutError):
            pass
        time.sleep(0.1)
        try:
            camera = read_status('/api/status')
        except (URLError, TimeoutError):
            camera = {}
    raise RuntimeError('等待按梯视觉相机就绪超时 ' + VISION_URL)


def resolve_entry(root=None):
    root = root if root is not None else Path.home() / 'ELEPRESS2-4f7e1cf'
    root = root.expanduser().resolve()
    entry = root / 'GuideBot_goal_press_11/run_forward_soft_r3z0608retest0605_soft5.py'
    required = (
        entry,
        root / 'GuideBot_arm_geometry_01/floor_reference.py',
        root / 'GuideBot_arm_geometry_01/model_body_bounds.json',
        entry.parent / 'press_contact_planner.py',
        entry.parent / 'press_contact_planner_wiggle9.py',
    )
    for path in required:
        if not path.is_file():
            raise RuntimeError('缺少 ELEPRESS2 文件 ' + str(path))
    for binary in (root / 'GuideBot_arm_geometry_01/build/read_state_pose_safe',
                   entry.parent / 'build/base_adjust_soft5',
                   entry.parent / 'arm_residual3/build/target_press_quick_deep9_retest05'):
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise RuntimeError('ELEPRESS2 控制程序缺失或不可执行 ' + str(binary))
    calibration = Path.home() / '.local/state/guidebot/camera_body_calibration_01/current.json'
    try:
        json.loads(calibration.read_text())
    except (OSError, ValueError) as error:
        raise RuntimeError('请先为当前运行账户配置本机相机标定 ' + str(calibration)) from error
    return entry


def press_elevator(entry, *, close_vision_on_exit=False, start_message='Point 3 已到达，导航已退出。自动启动 ELEPRESS2。'):
    if container_running(CONTAINER):
        raise RuntimeError('导航容器尚未退出，无法交接 ELEPRESS2')
    try:
        lock = Path('/tmp/g1_arm_motion_library.lock').open('rb')
    except FileNotFoundError:
        pass
    else:
        with lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError('运动控制器仍占用手臂，无法交接 ELEPRESS2') from error
    with ExitStack() as cleanup:
        ensure_vision(entry, cleanup if close_vision_on_exit else None)
        print(start_message, flush=True)
        child = subprocess.Popen(['/usr/bin/python3', str(entry), '--auto-run'],
                                 cwd=entry.parent, env=dict(os.environ, OPENBLAS_NUM_THREADS='1'))
        try:
            print(f'[ELEVATOR_TIMING] child_started={time.monotonic():.6f} pid={child.pid}', flush=True)
            status = child.wait()
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
                child.wait()
        return status if status >= 0 else 128 - status
