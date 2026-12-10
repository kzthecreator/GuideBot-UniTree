"""Local-only browser desktop showing the existing Nav2 graph, no navigation startup."""
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from GuideBot.configuration import REPO
from GuideBot.navigation.stack import NAV, nav_environment

BASE=Path.home()/'.local/state/guidebot/navigation/rviz-monitor'
DEPS=Path.home()/'.local/share/guidebot/deps/browser-rviz/root'


def write_json(path,value):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2))
    temporary.chmod(0o600);temporary.replace(path)


def worker_alive(pid,directory):
    try:
        proc=Path('/proc')/str(pid)
        command=(proc/'cmdline').read_bytes().split(b'\0')
        return proc.stat().st_uid==os.getuid() and b'_worker' in command and str(directory).encode() in command
    except OSError:return False


def current():
    try:
        directory=(BASE/'current').resolve(strict=True)
        if directory.parent!=BASE.resolve() or directory.stat().st_uid!=os.getuid():return None
        state=json.loads((directory/'status.json').read_text())
        if state.get('state')=='running' and worker_alive(state['pid'],directory):
            return directory,state
    except (OSError,ValueError,KeyError):pass
    return None


def require_browser_if_running():
    result=current()
    if result is None:return None
    directory,state=result
    # Inspect actual process/window, not just a stale status file.
    check=subprocess.run(['docker','inspect','--format','{{.State.Running}}',state['viewer']],
        capture_output=True,text=True,timeout=5)
    if check.returncode!=0 or check.stdout.strip()!='true':
        raise RuntimeError('浏览器RViz进程已结束；查看 '+str(directory/'rviz.log'))
    print('已确认人工启动的浏览器RViz监控，继续point初始化。',flush=True)
    return state


def stop_process(process):
    if process.poll() is not None:return
    process.terminate()
    try:process.wait(timeout=6)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)


def worker(directory,port):
    processes=[];streams=[];stopping=False;error=None
    state=dict(pid=os.getpid(),state='starting',port=port,monitor_only=True,domain=42)
    write_json(directory/'status.json',state)
    def shutdown(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    def launch(name,command,env):
        stream=(directory/(name+'.log')).open('w');streams.append(stream)
        process=subprocess.Popen(command,env=env,stdout=stream,stderr=subprocess.STDOUT)
        processes.append((name,process));return process
    def check():
        for name,process in processes:
            if process.poll() is not None:raise RuntimeError(name+'退出；查看'+str(directory/(name+'.log')))
    viewer='guidebot-browser-rviz-'+str(os.getuid())+'-'+directory.name[-6:]
    try:
        env=nav_environment()
        for key in ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','LIBGL_ALWAYS_INDIRECT','LD_LIBRARY_PATH'):
            env.pop(key,None)
        env['LD_LIBRARY_PATH']=str(DEPS/'usr/lib/aarch64-linux-gnu')
        display=next(':'+str(i) for i in range(200,250)
                     if not Path('/tmp/.X11-unix/X'+str(i)).exists() and not Path('/tmp/.X'+str(i)+'-lock').exists())
        authority=directory/'Xauthority';authority.touch(mode=0o600)
        cookie=secrets.token_hex(16)
        subprocess.run(['xauth','-f',str(authority)],input='add '+display+' . '+cookie+'\n',
            text=True,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        env.update(DISPLAY=display,XAUTHORITY=str(authority),LIBGL_ALWAYS_SOFTWARE='1',
            __GLX_VENDOR_LIBRARY_NAME='mesa',OPENBLAS_NUM_THREADS='1',LP_NUM_THREADS='2')
        launch('xvfb',[str(DEPS/'usr/bin/Xvfb'),display,'-screen','0','1600x1000x24',
            '-nolisten','tcp','-auth',str(authority),'+extension','GLX','+render','-noreset'],env)
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            check()
            if subprocess.run(['xdpyinfo'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:break
            time.sleep(.2)
        else:raise RuntimeError('私有X显示启动超时')
        (directory/'fluxbox-init').write_text('session.screen0.toolbar.visible: false\nsession.screen0.workspaces: 1\n')
        launch('wm',[str(DEPS/'usr/bin/fluxbox'),'-rc',str(directory/'fluxbox-init')],env)
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1',0));vnc=reserve.getsockname()[1]
        launch('vnc',[str(DEPS/'usr/bin/x11vnc'),'-display',display,'-auth',str(authority),
            '-localhost','-rfbport',str(vnc),'-nopw','-forever','-shared','-noxdamage','-quiet'],env)
        web=dict(env,PYTHONPATH=str(DEPS/'usr/lib/python3/dist-packages'))
        launch('web',[sys.executable,'-m','websockify','--web',str(DEPS/'usr/share/novnc'),
            '127.0.0.1:'+str(port),'127.0.0.1:'+str(vnc)],web)
        url=directory/'url';url.write_text('http://127.0.0.1:'+str(port)+'/vnc.html?autoconnect=1&resize=scale\n');url.chmod(0o600)
        viewer_env=nav_environment()
        # Rendering stays entirely on the robot's local private X display.
        argv=['docker','run','--rm','--pull=never','--name',viewer,'--network','host',
            '--label','guidebot.rviz.port='+str(port),
            '--user',str(os.getuid())+':'+str(os.getgid()),'--entrypoint','/bin/bash',
            '-e','DISPLAY='+display,'-e','XAUTHORITY=/tmp/guidebot.xauth',
            '-e','HOME=/tmp/guidebot-home','-e','XDG_RUNTIME_DIR=/tmp/guidebot-runtime',
            '-e','ROS_DOMAIN_ID=42','-e','ROS_LOCALHOST_ONLY=0',
            '-e','CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml',
            '-e','LIBGL_ALWAYS_SOFTWARE=1','-e','__GLX_VENDOR_LIBRARY_NAME=mesa',
            '-e','QT_X11_NO_MITSHM=1','-e','LP_NUM_THREADS=2','-e','OPENBLAS_NUM_THREADS=1',
            '-v',str(authority)+':/tmp/guidebot.xauth:ro','-v','/tmp/.X11-unix:/tmp/.X11-unix:ro',
            '-v',str(NAV/'config')+':/work/config:ro','guidebot-nav2:humble','-c',
            'source /opt/ros/humble/setup.bash; mkdir -p "$HOME" "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"; exec rviz2 -d /work/config/navigation_preview.rviz']
        launch('rviz',argv,viewer_env)
        from GuideBot.navigation.initialization import rviz_window_visible
        ready_since=None;deadline=time.monotonic()+35
        while not stopping:
            check()
            if state['state']=='starting':
                if time.monotonic()>deadline:raise RuntimeError('RViz/浏览器启动超时')
                log=(directory/'rviz.log').read_text(errors='replace')
                if any(text in log for text in ('Failed to create an OpenGL context','OpenGL 1.5 is not supported','Unable to create a suitable GLXContext')):
                    raise RuntimeError('机器人本地RViz渲染失败；查看rviz.log')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:'+str(port)+'/vnc.html',timeout=1) as response:
                        http_ok=response.status==200
                except OSError:http_ok=False
                if http_ok and rviz_window_visible(env):
                    if ready_since is None:ready_since=time.monotonic()
                    if time.monotonic()-ready_since>=2:
                        state.update(state='running',display=display,viewer=viewer)
                        write_json(directory/'status.json',state)
            time.sleep(.2)
    except BaseException as failure:
        error=str(failure);print(type(failure).__name__+': '+error,flush=True)
    finally:
        subprocess.run(['docker','stop','-t','2',viewer],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        for _,process in reversed(processes):stop_process(process)
        for stream in streams:stream.close()
        state.update(state='stopped',error=error);write_json(directory/'status.json',state)
    return int(error is not None)


def start(port, map_id=None):
    from GuideBot.navigation.assets import load_navigation
    from GuideBot.navigation.stack import require_navigation
    require_navigation(map_id or load_navigation()['map_id'])
    if current():
        print('浏览器监控已在运行。私有连接地址：'+str(BASE/'current/url'));return 0
    for name in ('Xvfb','x11vnc','fluxbox'):
        if not (DEPS/'usr/bin'/name).is_file():raise RuntimeError('缺少已安装的浏览器组件：'+name+'；未自动安装或修改环境。')
    with socket.socket() as reserve:
        # Match the HTTP server's reuse policy after an existing monitor stops.
        reserve.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        reserve.bind(('127.0.0.1',port))
    BASE.mkdir(parents=True,exist_ok=True);BASE.chmod(0o700)
    directory=Path(tempfile.mkdtemp(prefix='desktop-',dir=str(BASE)));directory.chmod(0o700)
    script=REPO/'tools/navigation/browser_rviz.py'
    with (directory/'worker.log').open('w') as out:
        process=subprocess.Popen([sys.executable,str(script),'_worker','--directory',str(directory),'--port',str(port)],
            cwd=str(REPO),stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
    deadline=time.monotonic()+50
    while time.monotonic()<deadline:
        if process.poll() is not None:raise RuntimeError('浏览器启动失败，查看'+str(directory/'worker.log'))
        try:state=json.loads((directory/'status.json').read_text())
        except (OSError,ValueError):state={}
        if state.get('state')=='running':
            link=BASE/'current.tmp'
            if link.is_symlink():link.unlink()
            link.symlink_to(directory);link.replace(BASE/'current')
            print('浏览器RViz就绪，只监控当前导航栈。端口：'+str(port))
            print('私有连接地址保存在：'+str(BASE/'current/url'))
            return 0
        time.sleep(.2)
    process.terminate();process.wait(timeout=15)
    raise RuntimeError('浏览器启动超时，查看'+str(directory/'worker.log'))
