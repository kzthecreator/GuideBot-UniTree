"""Interactive task initialization: stack, desktop RViz, then initial map pose."""
import os
import json
import pwd
import re
from pathlib import Path
import subprocess
import sys
import time

from GuideBot.navigation.assets import LABELS, valid_pose
from GuideBot.navigation.stack import (CONTAINER, NAV, STATE, ensure_navigation,
    nav_environment, read_pose, run, wait_navigation_ready)


class DesktopUnavailable(RuntimeError):
    pass


MONITOR_CONFIG = NAV.parents[2]/'GuideBot/navigation/config/monitoring.json'


def monitoring_mode(user=None):
    user = user or pwd.getpwuid(os.getuid()).pw_name
    config=json.loads(MONITOR_CONFIG.read_text())
    mode=config.get('users',{}).get(user,config['default'])
    if mode not in {'mac','windows'}:
        raise ValueError('无效RViz监控模式：'+str(mode))
    return mode


def ssh_forwarded_environments():
    """Only same-user SSH loopback displays; never use a NoMachine display."""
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


def windows_environment():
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
        '-o XAuthLocation=/opt/X11/bin/xauth '+user+'@<机器人IP>；Windows请从WSL/X Server或MobaXterm用ssh -X -C连接。不会操作NoMachine。')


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
    raise DesktopUnavailable('未找到当前用户可访问的图形桌面；请在NoMachine中登录Ubuntu当前用户的桌面，而不只是停留在登录界面。')


RECOVERY = Path('/usr/local/libexec/guidebot/nomachine_headless.py')


def recover_desktop():
    if pwd.getpwuid(os.getuid()).pw_name != 'fk':
        raise DesktopUnavailable('NoMachine恢复仅保留给fk；其他用户请使用Windows X11监控。')
    if not RECOVERY.is_file():
        raise DesktopUnavailable('尚未安装自动桌面恢复权限，请先执行：sudo /usr/bin/python3 '
            + str(NAV.parents[2]/'test/tools/deployment/install_nomachine_recovery.py'))
    for path in (RECOVERY, *RECOVERY.parents):
        st=path.lstat()
        if path.is_symlink() or st.st_uid!=0 or st.st_mode&0o022:
            raise DesktopUnavailable('恢复程序及其系统目录必须由root拥有且其他用户不可写：'+str(path))
    STATE.mkdir(parents=True,exist_ok=True)
    log=STATE/'nomachine-recovery.log'
    print('没有可用桌面，正在自动切换已验证的NoMachine无头模式；现有图形连接可能断开，SSH保留。',flush=True)
    with log.open('a') as output:
        result=subprocess.run(['sudo','-n','/usr/bin/python3','-I',str(RECOVERY),'--apply'],
            env=nav_environment(),stdout=output,stderr=subprocess.STDOUT,timeout=240)
    if result.returncode!=0:
        raise DesktopUnavailable('自动桌面恢复失败，请查看 '+str(log)+'；若权限未安装，请运行test/tools/deployment/install_nomachine_recovery.py的sudo安装命令。')


def wait_desktop(timeout=60):
    try:
        return desktop_environment()
    except DesktopUnavailable:
        recover_desktop()
    user=pwd.getpwuid(os.getuid()).pw_name
    print('请在{}秒内从Mac的NoMachine用{}连接桌面；桌面就绪后自动打开RViz并继续，Ctrl+C取消。'.format(timeout,user),flush=True)
    deadline=time.monotonic()+timeout
    while True:
        try:
            return desktop_environment()
        except DesktopUnavailable:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise DesktopUnavailable('等待NoMachine桌面超时（{}秒）；请连接{}桌面后重新运行main.py。'.format(timeout,user)) from None
            time.sleep(min(2,remaining))


def rviz_window_visible(env):
    result=subprocess.run(['xwininfo','-root','-tree'],env=env,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=5)
    return result.returncode==0 and bool(re.search(r'\("rviz2" "rviz2"\)| - RViz"',result.stdout,re.IGNORECASE))


def install_monitor_shortcut(env):
    home=Path.home()
    result=subprocess.run(['xdg-user-dir','DESKTOP'],env=env,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,text=True,timeout=3)
    desktop=Path(result.stdout.strip()) if result.returncode==0 and result.stdout.strip() else home/'Desktop'
    desktop.mkdir(parents=True,exist_ok=True)
    script=NAV.parents[2]/'tools/navigation/open_rviz.py'
    def quote(value):
        return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('%','%%')+'"'
    content='[Desktop Entry]\nType=Application\nName=GuideBot RViz监控\nComment=打开当前用户的导航监控窗口，不发送导航目标\nExec='+quote(sys.executable)+' '+quote(script)+'\nIcon=utilities-terminal\nTerminal=true\n'
    shortcut=desktop/'GuideBot-RViz.desktop'
    shortcut.write_text(content,encoding='utf-8');shortcut.chmod(0o755)
    applications=home/'.local/share/applications';applications.mkdir(parents=True,exist_ok=True)
    (applications/'guidebot-rviz.desktop').write_text(content,encoding='utf-8')
    trust_env=dict(env,DBUS_SESSION_BUS_ADDRESS='unix:path=/run/user/'+str(os.getuid())+'/bus')
    subprocess.run(['gio','set',str(shortcut),'metadata::trusted','true'],env=trust_env,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
    print('桌面监控入口：'+str(shortcut),flush=True)
    return shortcut


def rviz_render_error(env):
    display=re.sub(r'[^a-zA-Z0-9]','_',env['DISPLAY'])
    name='guidebot-rviz-'+str(os.getuid())+'-'+display
    result=subprocess.run(['docker','logs','--tail','60',name],stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,text=True,timeout=5)
    if result.returncode==0 and any(text in result.stdout for text in
            ('Failed to create an OpenGL context','Unable to create a suitable GLXContext')):
        return ('RViz窗口已创建，但OpenGL/GLX渲染失败。Mac请在本机终端执行 '
            'defaults write org.xquartz.X11 enable_iglx -bool true，完全退出并重新打开XQuartz后，'
            '重新ssh -Y连接；关闭失败的RViz窗口后重试。')
    return None


RVIZ_WINDOW_SETTLE_S=2


def ensure_rviz():
    mode=monitoring_mode()
    if mode=='windows':
        env=windows_environment()
        print('SSH X11监控：RViz通过SSH转发显示，不操作NoMachine。',flush=True)
    else:
        env=wait_desktop()
        try:
            install_monitor_shortcut(env)
        except (OSError,subprocess.SubprocessError) as error:
            print('桌面快捷方式未创建：'+str(error)+'；可直接运行tools/navigation/open_rviz.py。',flush=True)
    if rviz_window_visible(env):
        error=rviz_render_error(env)
        if error:raise RuntimeError(error)
        print('RViz窗口已在当前桌面打开，复用现有窗口。',flush=True)
        return
    STATE.mkdir(parents=True,exist_ok=True)
    log=STATE/'rviz.log'
    with log.open('a') as output:
        process = subprocess.Popen(['bash',str(NAV/'run_guard_055_squeeze_07_turn.sh'),'rviz'],
            env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    deadline=time.monotonic()+25
    window_since=None
    while time.monotonic()<deadline:
        error=rviz_render_error(env)
        if error:
            process.terminate()
            raise RuntimeError(error)
        if rviz_window_visible(env):
            if window_since is None:window_since=time.monotonic()
            if time.monotonic()-window_since>=RVIZ_WINDOW_SETTLE_S:
                print('已确认RViz窗口在桌面打开，请核对地图和激光。',flush=True)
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
