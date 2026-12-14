"""Manual SSH X11 monitoring followed by task point initialization."""
import os
import pwd
import re
from pathlib import Path
import subprocess
import time

from GuideBot.navigation.assets import LABELS, valid_pose
from GuideBot.navigation.stack import (CONTAINER, NAV, STATE, require_navigation,
    nav_environment, read_pose, run, wait_navigation_ready, wait_pose_confirmation)


class DesktopUnavailable(RuntimeError):
    pass


def ssh_forwarded_environments():
    """Discover only same-user SSH loopback display forwarding."""
    candidates={}
    for process in Path('/proc').glob('[0-9]*'):
        try:
            if process.stat().st_uid!=os.getuid():
                continue
            fields=dict(item.split('=',1) for item in (process/'environ').read_bytes().decode(errors='replace').split('\0') if '=' in item)
            display=fields.get('DISPLAY','')
            if not re.fullmatch(r'(?:localhost|127\.0\.0\.1):\d+(?:\.\d+)?',display):
                continue
            candidate={key:fields[key] for key in ('DISPLAY','XAUTHORITY') if fields.get(key)}
            candidates[(display,candidate.get('XAUTHORITY'))]=candidate
        except (OSError,ValueError):
            continue
    return list(candidates.values())


def x11_environment():
    base=nav_environment()
    failures=[]
    def accessible(env):
        try:
            result=subprocess.run(['xdpyinfo'],env=env,stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,text=True,timeout=5)
            if result.returncode==0:
                return True
            failures.append((env['DISPLAY'],(result.stderr or '').strip()))
        except (OSError,subprocess.TimeoutExpired) as error:
            failures.append((env['DISPLAY'],str(error)))
        return False
    if base.get('DISPLAY') and accessible(base):
        print('SSH X11连接正常：DISPLAY='+base['DISPLAY'],flush=True)
        return base
    usable={}
    for candidate in ssh_forwarded_environments():
        env=dict(base,**candidate)
        if 'XAUTHORITY' not in candidate:
            env.pop('XAUTHORITY',None)
        if accessible(env):
            usable.setdefault(candidate['DISPLAY'],env)
    if len(usable)==1:
        display,env=next(iter(usable.items()))
        print('当前终端未提供可用X11转发，已接用同一用户的SSH会话：DISPLAY='+display+'；请保持该SSH连接和XQuartz/X Server开启。',flush=True)
        return env
    if len(usable)>1:
        raise DesktopUnavailable('发现多个有效SSH X11会话：'+', '.join(sorted(usable))+
            '；请在目标会话的终端运行main.py，避免RViz显示到错误电脑。')
    user=pwd.getpwuid(os.getuid()).pw_name
    detail='当前进程DISPLAY='+base.get('DISPLAY','<未设置>')
    if failures:
        detail+='；探测失败：'+'；'.join(display+': '+reason[:200] for display,reason in failures[:3])
    raise DesktopUnavailable('SSH X11监控不可用。'+detail+'。Mac请打开XQuartz后ssh -Y -C '
        '-o XAuthLocation=/opt/X11/bin/xauth '+user+'@<机器人IP>；Windows请从WSL/X Server或MobaXterm用ssh -X -C连接。')


def rviz_window_visible(env):
    result=subprocess.run(['xwininfo','-root','-tree'],env=env,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=5)
    return result.returncode==0 and bool(re.search(r'\("rviz2" "rviz2"\)| - RViz"',result.stdout,re.IGNORECASE))


def rviz_render_error(env):
    display=re.sub(r'[^a-zA-Z0-9]','_',env['DISPLAY'])
    name='guidebot-rviz-'+str(os.getuid())+'-'+display
    result=subprocess.run(['docker','logs','--tail','60',name],stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,text=True,timeout=5)
    if result.returncode==0 and 'OpenGL 1.5 is not supported' in result.stdout:
        return '当前X11间接渲染的OpenGL版本不满足RViz/OGRE至少1.5要求；重复启动或开启iglx不能提高版本，需要可用的其他渲染方式。'
    if result.returncode==0 and any(text in result.stdout for text in
            ('Failed to create an OpenGL context','Unable to create a suitable GLXContext')):
        return ('RViz窗口已创建，但OpenGL/GLX渲染失败。Mac请在本机终端执行 '
            'defaults write org.xquartz.X11 enable_iglx -bool true，完全退出并重新打开XQuartz后，'
            '重新ssh -Y连接；关闭失败的RViz窗口后重试。')
    return None


RVIZ_WINDOW_SETTLE_S=2


def require_rviz():
    from GuideBot.navigation.browser_monitor import require_browser_if_running
    browser=require_browser_if_running()
    if browser is not None:
        return browser
    env=x11_environment()
    if not rviz_window_visible(env):
        raise RuntimeError('请先在SSH X11终端手动打开RViz：'+str(NAV/'run_guard_055_squeeze_07_turn.sh')+' rviz；确认窗口正常后再运行main.py。')
    error=rviz_render_error(env)
    if error:raise RuntimeError(error)
    print('已确认手动打开的RViz窗口；继续选择初始位置。',flush=True)
    return env


def ensure_rviz():
    """Explicit monitor tool only; main never calls this launcher."""
    env=x11_environment()
    if rviz_window_visible(env):
        error=rviz_render_error(env)
        if error:raise RuntimeError(error)
        print('RViz窗口已打开，复用现有窗口。',flush=True)
        return
    STATE.mkdir(parents=True,exist_ok=True)
    log=STATE/'rviz.log'
    with log.open('a') as output:
        process=subprocess.Popen(['bash',str(NAV/'run_guard_055_squeeze_07_turn.sh'),'rviz'],
            env=env,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    deadline=time.monotonic()+25
    window_since=None
    while time.monotonic()<deadline:
        error=rviz_render_error(env)
        if error:
            process.terminate();raise RuntimeError(error)
        if rviz_window_visible(env):
            if window_since is None:window_since=time.monotonic()
            if time.monotonic()-window_since>=RVIZ_WINDOW_SETTLE_S:
                print('已确认RViz窗口打开；可在另一终端运行main.py。',flush=True)
                return
        if process.poll() is not None:
            raise RuntimeError('RViz未成功打开；查看 '+str(log))
        time.sleep(.5)
    process.terminate()
    raise RuntimeError('25秒内未出现RViz窗口；查看 '+str(log))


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
    print('检查已手动启动的导航栈……',flush=True)
    require_navigation(config['map_id'])
    print('请选择机器人实际所在点：此操作只设置地图中的位置估计，不会将机器人移动到该点。请保持机器人静止。',flush=True)
    while True:
        point = select_initial_point(task)
        try:
            if point is None:
                require_rviz()
                wait_pose_confirmation()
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
