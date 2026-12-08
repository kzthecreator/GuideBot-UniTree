"""Local operator-tool helpers. Importing this module never starts a process."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
from GuideBot.configuration import REPO

NAV=REPO/'runtime/navigation/g1_nav2'
CONTAINER='guidebot-nav-guard'
STATE=Path.home()/'.local/state/guidebot/navigation/tools'


def run(argv, **kwargs):
    return subprocess.run([str(a) for a in argv],check=True,text=True,**kwargs)


def container_running(name):
    result=subprocess.run(['docker','inspect','--format','{{.State.Running}}',name],
        text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    return result.returncode==0 and result.stdout.strip()=='true'


@contextmanager
def tool_lock():
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'operator.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('另一个导航工具正在运行') from None
        yield


def nav_environment():
    env=dict(os.environ)
    for key in list(env):
        if key.startswith(('ROS_','RMW_','AMENT_','COLCON_','CYCLONEDDS','CONDA')) or key in (
                'PYTHONPATH','PYTHONHOME','LD_LIBRARY_PATH','CMAKE_PREFIX_PATH'):
            env.pop(key,None)
    env['PATH']='/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
    return env


def ensure_navigation(map_id):
    """Start localization only; this command does not enable the velocity bridge."""
    if container_running(CONTAINER):
        # Inspect the running map server, rather than assume an existing stack
        # belongs to the newly selected map.
        result=run(['docker','exec',CONTAINER,'bash','-c',
            'source /opt/ros/humble/setup.bash; ros2 param get /map_server yaml_filename'],
            capture_output=True,timeout=15)
        if '/work/maps/'+map_id+'.yaml' not in result.stdout:
            raise RuntimeError('导航正在使用另一地图；请先停止旧导航栈再运行本工具')
        return
    STATE.mkdir(parents=True,exist_ok=True)
    log=STATE/'navigation-stack.log'
    with log.open('a') as out:
        process=subprocess.Popen(['bash',str(NAV/'run_guard_055_squeeze_07_turn.sh'),'start',map_id],
            cwd=str(REPO),env=nav_environment(),stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
    for _ in range(120):
        if process.poll() is not None:raise RuntimeError('导航启动失败；查看 '+str(log))
        if container_running(CONTAINER):
            print('导航容器已启动；定位初始化可能仍需几秒。',flush=True)
            return
        time.sleep(.25)
    process.terminate()
    raise RuntimeError('导航容器启动超时；查看 '+str(log))


def read_pose():
    try:
        result=run(['docker','exec',CONTAINER,'bash','-c',
            'source /opt/ros/humble/setup.bash; exec python3 /work/scripts/read_current_pose.py'],
            capture_output=True,timeout=12)
    except subprocess.SubprocessError:
        raise RuntimeError('读取当前定位失败；请确认导航已启动并在RViz校正定位') from None
    for line in reversed(result.stdout.splitlines()):
        try:return json.loads(line)
        except ValueError:continue
    raise RuntimeError('无法读取当前map→base_link位置；请在RViz确认定位后重试')


def rviz_command():
    return 'bash '+str(NAV/'run_guard_055_squeeze_07_turn.sh')+' rviz'
