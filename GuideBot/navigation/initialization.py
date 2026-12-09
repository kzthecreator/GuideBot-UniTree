"""Interactive task initialization: stack, desktop RViz, then initial map pose."""
import os
from pathlib import Path
import subprocess
import time

from GuideBot.navigation.assets import LABELS, valid_pose
from GuideBot.navigation.stack import (CONTAINER, NAV, STATE, ensure_navigation,
    nav_environment, read_pose, run, wait_navigation_ready)


def desktop_environment():
    """Use the caller's X display or discover this user's existing NX desktop."""
    candidates = []
    def add(env):
        if env.get('DISPLAY'):
            candidates.append({key: env[key] for key in ('DISPLAY','XAUTHORITY','XDG_RUNTIME_DIR') if env.get(key)})
    add(os.environ)
    for process in Path('/proc').glob('[0-9]*'):
        try:
            if process.stat().st_uid != os.getuid():
                continue
            env = dict(item.split('=',1) for item in (process/'environ').read_bytes().decode(errors='replace').split('\0') if '=' in item)
            add(env)
        except (OSError, ValueError):
            continue
    # Some physical desktops share the user's normal Xauthority file.
    if (Path.home()/'.Xauthority').exists():
        for socket in sorted(Path('/tmp/.X11-unix').glob('X[0-9]*')):
            add(dict(DISPLAY=':'+socket.name[1:], XAUTHORITY=str(Path.home()/'.Xauthority')))
    seen = set()
    for fields in candidates:
        key = (fields['DISPLAY'],fields.get('XAUTHORITY'))
        if key in seen:
            continue
        seen.add(key)
        env = dict(nav_environment(), **fields)
        try:
            result = subprocess.run(['xdpyinfo'], env=env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return env
    raise RuntimeError('未找到当前用户可访问的图形桌面；请先连接NoMachine桌面，再重新运行main.py。')


def ensure_rviz():
    env = desktop_environment()
    # Verify the display too: an RViz on an old/disconnected desktop is not enough.
    check = subprocess.run(['docker','exec',CONTAINER,'bash','-c',
        'for pid in $(pgrep -x rviz2); do tr "\\0" "\\n" < /proc/$pid/environ | grep -Fx -- "DISPLAY=$1" && exit 0; done; exit 1',
        'bash',env['DISPLAY']], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,timeout=5)
    if check.returncode == 0:
        print('RViz已在当前桌面打开，复用现有窗口。',flush=True)
        return
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'rviz.log').open('a') as output:
        process = subprocess.Popen(['bash',str(NAV/'run_guard_055_squeeze_07_turn.sh'),'rviz'],
            env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError('RViz启动失败；查看 '+str(STATE/'rviz.log'))
    print('已在桌面打开RViz，请核对地图和激光。',flush=True)


def select_initial_point(task, prompt=None):
    prompt = prompt or input
    default = {None:0,1:0,2:1,3:2}[task]
    while True:
        try:
            answer = prompt('初始位置：0接待位 / 1沙盘前 / 2企业展示墙 / 3电梯；'
                            'y=已在RViz手动设置；Enter默认point{}：'.format(default)).strip().lower()
        except EOFError:
            raise RuntimeError('需要交互确认初始位置；尚未启动任务运动。') from None
        if answer == 'y':
            return None
        if answer == '':
            return 'point'+str(default)
        if answer in {'0','1','2','3'}:
            return 'point'+answer
        print('请输入0、1、2、3、y或直接Enter。',flush=True)


def initialize_navigation(config, task=None):
    print('正在初始化导航定位栈（不启动底盘运动）……',flush=True)
    ensure_navigation(config['map_id'])
    ensure_rviz()
    print('请选择机器人实际所在点：此操作只设置地图中的位置估计，不会将机器人移动到该点。请保持机器人静止。',flush=True)
    while True:
        point = select_initial_point(task)
        try:
            if point is None:
                pose = read_pose()
                print('已确认手动定位具有新鲜map→base_link反馈；请在RViz核对物理位置。',flush=True)
            else:
                source = config.get('reference_start_point0') if point=='point0' else config.get('waypoints',{}).get(point)
                if not source:
                    raise ValueError('尚未录入'+point+'，请先录点或使用y手动定位')
                pose = valid_pose(source)
                argv = ['docker','exec',CONTAINER,'bash','-c',
                    'source /opt/ros/humble/setup.bash; exec python3 /work/scripts/initialize_task_pose.py "$@"',
                    'bash','--x',str(pose['x']),'--y',str(pose['y']),'--yaw',str(pose['yaw'])]
                run(argv,capture_output=True,timeout=35)
                print('已将{}（{}）的位置和朝向设为初始估计，并收到AMCL反馈。'.format(point,LABELS[point]),flush=True)
            wait_navigation_ready()
            return dict(point=point, pose=pose)
        except (ValueError,RuntimeError,subprocess.SubprocessError) as error:
            detail = getattr(error,'stderr',None) or str(error)
            print('初始定位未确认：'+detail+'；请修正后重新选择。',flush=True)
