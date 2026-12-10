"""Local operator-tool helpers. Importing this module never starts a process."""
from contextlib import contextmanager
import fcntl
import json
import os
import re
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


def ensure_navigation(map_id,stopping=None):
    """Validate localization manually started by the operator; never launch it."""
    STATE.mkdir(parents=True,exist_ok=True)
    log=STATE/'navigation-stack.log'
    if not container_running(CONTAINER):
        raise RuntimeError('导航栈尚未启动。请先手动运行：bash '+str(NAV/'run_guard_055_squeeze_07_turn.sh')+' start '+map_id)
    deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        if stopping is not None and stopping.is_set():raise InterruptedError('Navigation stopped')
        if container_running(CONTAINER):
            try:
                result=run(['docker','exec',CONTAINER,'bash','-c',
                    'source /opt/ros/humble/setup.bash; ros2 param get /map_server yaml_filename'],
                    capture_output=True,timeout=4)
                match=re.search(r'/work/maps/[^\s\"\']+\.yaml',result.stdout)
                value=match.group(0) if match else ''
                if value and value.startswith('/') and value!='/work/maps/'+map_id+'.yaml':
                    raise RuntimeError('导航正在使用另一地图：'+value+'；请先停止旧导航栈')
                if value=='/work/maps/'+map_id+'.yaml':
                    states=run(['docker','exec',CONTAINER,'bash','-c',
                        'source /opt/ros/humble/setup.bash; for node in map_server amcl; do ros2 lifecycle get /"$node" || exit 1; done'],
                        capture_output=True,timeout=8)
                    if states.stdout.count('active [3]')==2:
                        print('地图与AMCL已就绪，等待设置初始位置；尚未启用底盘运动。',flush=True)
                        return
            except (subprocess.SubprocessError, OSError):
                pass
        time.sleep(.5)
    raise RuntimeError('导航定位栈60秒内未就绪；查看 '+str(log))


def read_pose(snapshot=False, check_footprint=False):
    command = 'source /opt/ros/humble/setup.bash; exec python3 /work/scripts/read_current_pose.py'
    if snapshot:
        command += ' --snapshot'
    if check_footprint:
        command += ' --check-footprint'
    try:
        result=run(['docker','exec',CONTAINER,'bash','-c',command],capture_output=True,timeout=12)
    except subprocess.SubprocessError:
        raise RuntimeError('读取当前定位失败；请确认导航已启动并在RViz校正定位') from None
    for line in reversed(result.stdout.splitlines()):
        try:return json.loads(line)
        except ValueError:continue
    raise RuntimeError('无法读取当前map→base_link位置；请在RViz确认定位后重试')


def wait_pose_confirmation():
    """Keep the operator's RViz pose; request only fresh AMCL updates."""
    run(['docker','exec',CONTAINER,'bash','-c',
         'source /opt/ros/humble/setup.bash; exec python3 /work/scripts/wait_localization_confirmation.py'],
        capture_output=True,timeout=25)


def rviz_command():
    return 'bash '+str(NAV/'run_guard_055_squeeze_07_turn.sh')+' rviz'


def wait_navigation_ready(stopping=None):
    """Wait after initial pose, since global costmaps need map/odom TF."""
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        if stopping is not None and stopping.is_set():raise InterruptedError('Navigation stopped')
        try:
            result=run(['docker','exec',CONTAINER,'bash','-c',
                'source /opt/ros/humble/setup.bash; for node in planner_server controller_server bt_navigator; do ros2 lifecycle get /"$node" || exit 1; done'],
                capture_output=True,timeout=8)
            if result.stdout.count('active [3]')==3:
                print('导航规划与控制节点已就绪；底盘运动仍等待任务授权。',flush=True)
                return
        except (OSError,subprocess.SubprocessError):
            pass
        time.sleep(.5)
    raise RuntimeError('设置位置后导航节点仍未就绪；请查看导航栈日志')


def require_navigation(map_id,stopping=None):
    """Validate an operator-started stack; never launch or restart it."""
    return ensure_navigation(map_id) if stopping is None else ensure_navigation(map_id,stopping=stopping)
