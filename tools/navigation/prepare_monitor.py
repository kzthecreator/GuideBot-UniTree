#!/usr/bin/env python3
"""Explicit one-click preparation: navigation + browser monitor, never main or motion."""
import argparse
from contextlib import redirect_stdout
import getpass
import json
import re
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

REPO=next(p for p in Path(__file__).resolve().parents if (p/'main.py').is_file() and (p/'GuideBot').is_dir())
sys.path.insert(0,str(REPO))
from GuideBot.navigation.assets import load_navigation
from GuideBot.navigation import browser_monitor as browser
from GuideBot.navigation.stack import NAV, STATE, CONTAINER, container_running, nav_environment, require_navigation, tool_lock


def assert_same_checkout():
    result=subprocess.run(['docker','inspect',CONTAINER],capture_output=True,text=True,check=True,timeout=5)
    mounts={row['Destination']:Path(row['Source']).resolve() for row in json.loads(result.stdout)[0]['Mounts']}
    for name in ('scripts','config','runtime','routes'):
        if mounts.get('/work/'+name)!=(NAV/name).resolve():
            raise RuntimeError('已有导航栈来自另一份仓库：'+str(mounts.get('/work/scripts'))+
                '；不会停止或替换它。请确认无人使用后手动停止旧栈，或使用该栈所属仓库运行任务。')


def shared_monitor():
    """Discover only running GuideBot viewers advertising a loopback HTTP port."""
    result=subprocess.run(['docker','ps','--filter','label=guidebot.rviz.port',
        '--format','{{.Label "guidebot.rviz.port"}}'],capture_output=True,text=True,check=True,timeout=5)
    for value in result.stdout.splitlines():
        if value.isdigit() and 1024<=int(value)<=65535:
            url='http://127.0.0.1:'+value+'/vnc.html?autoconnect=1&resize=scale'
            try:
                with urllib.request.urlopen(url,timeout=2) as response:
                    if response.status==200:return dict(port=int(value),url=url)
            except OSError:continue
    return None


def cleanup_viewers(keep_port):
    """Keep the selected browser viewer; stop only named GuideBot RViz containers.

    Their owning workers observe container exit and clean up X/VNC/web processes.
    Never signal arbitrary host processes or stop the navigation container.
    """
    result=subprocess.run(['docker','ps','--format','{{.Names}}'],
        capture_output=True,text=True,check=True,timeout=5)
    names=[name for name in result.stdout.splitlines() if re.fullmatch(
        r'guidebot-(?:browser-rviz-\d+-[A-Za-z0-9_-]+|rviz-\d+-[A-Za-z0-9_-]+)',name)]
    if not names:return
    result=subprocess.run(['docker','inspect']+names,capture_output=True,text=True,check=True,timeout=5)
    rows=json.loads(result.stdout)
    keep=[row for row in rows if (row.get('Config',{}).get('Labels') or {}).get('guidebot.rviz.port')==str(keep_port)]
    own=browser.current()
    if own and own[1]['port']==keep_port:
        keep += [row for row in rows if row['Name'].lstrip('/')==own[1]['viewer']]
    if not keep:
        raise RuntimeError('无法确认要保留的RViz实例，未清理任何监控。')
    keep_name=sorted(keep,key=lambda row:row.get('Created',''))[0]['Name'].lstrip('/')
    for row in rows:
        name=row['Name'].lstrip('/')
        if name==keep_name:continue
        # Require the expected RViz command in addition to the reserved name.
        command=' '.join(row.get('Config',{}).get('Cmd') or [])
        if 'rviz2' not in command:continue
        subprocess.run(['docker','stop','-t','3',name],check=True,capture_output=True,text=True,timeout=15)
        print('已清理重复/旧RViz：'+name+'；保留 '+keep_name)


def finish(info):
    cleanup_viewers(info['port'])
    return info


def watch_existing(port=0):
    # Read the running stack's map, never impose this checkout's map or mounts.
    result=subprocess.run(['docker','exec',CONTAINER,'bash','-c',
        'source /opt/ros/humble/setup.bash; ros2 param get /map_server yaml_filename'],
        capture_output=True,text=True,check=True,timeout=8)
    match=re.search(r'/work/maps/([A-Za-z0-9_-]+)\.yaml',result.stdout)
    if not match:raise RuntimeError('无法确认现有导航栈地图；不会停止或替换它。')
    map_id=match.group(1)
    require_navigation(map_id)
    existing=browser.current()
    if existing:
        browser.require_browser_if_running()
        directory,state=existing
        return dict(port=state['port'],url=(directory/'url').read_text().strip())
    shared=shared_monitor()
    if shared:
        print('复用已有共享浏览器监控；不启动或替换导航栈。')
        return shared
    selected=port or {'fk':6080,'kwx':6081,'lxy':6082}.get(getpass.getuser(),6080)
    browser.start(selected,map_id=map_id)
    result=browser.current()
    if result is None:raise RuntimeError('浏览器未进入就绪状态')
    directory,state=result
    return dict(port=state['port'],url=(directory/'url').read_text().strip())


def prepare(port=0, watch=False):
    from GuideBot.navigation.lifecycle import competition_active
    if competition_active():
        raise RuntimeError('正式任务运行中，RViz已按站定方案关闭；请先停止main.py再打开监控。')
    if watch and container_running(CONTAINER):
        return finish(watch_existing(port))
    config=load_navigation()
    existing=browser.current()
    # Per-account defaults avoid competing for one host-wide HTTP port.
    selected=existing[1]['port'] if existing else (port or {'fk':6080,'kwx':6081,'lxy':6082}.get(getpass.getuser(),6080))
    if not existing:
        for name in ('Xvfb','x11vnc','fluxbox'):
            if not (browser.DEPS/'usr/bin'/name).is_file():
                raise RuntimeError('本账户缺少浏览器组件'+name+'；请先按test/docs/browser-rviz-current.md完成一次性依赖准备，不会自动安装软件或启动导航。')
    with tool_lock():
        process=None
        if not container_running(CONTAINER):
            STATE.mkdir(parents=True,exist_ok=True)
            log=STATE/'navigation-stack.log'
            with log.open('a') as output:
                process=subprocess.Popen(['bash',str(NAV/'run_guard_055_squeeze_07_turn.sh'),'start',config['map_id']],
                    cwd=str(REPO),env=nav_environment(),stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
            deadline=time.monotonic()+35
            while not container_running(CONTAINER):
                if process.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError('导航启动失败；查看'+str(log))
                time.sleep(.25)
        assert_same_checkout()
        require_navigation(config['map_id'])
        browser.start(selected)
        result=browser.current()
        if result is None:raise RuntimeError('浏览器未进入就绪状态')
        directory,state=result
        port=state['port']
        url=(directory/'url').read_text().strip()
        if not url.startswith('http://127.0.0.1:'+str(port)+'/vnc.html?'):
            raise RuntimeError('浏览器返回了异常本地地址')
        return finish(dict(port=port,url=url))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=0,help='0 uses this account default or existing monitor')
    parser.add_argument('--connection-info',action='store_true',help='Private launcher protocol; do not share its output')
    parser.add_argument('--watch-existing',action='store_true',help='Observe any existing stack without replacing it, regardless of checkout')
    args=parser.parse_args(argv)
    if args.port and not 1024<=args.port<=65535:parser.error('port must be 0 or 1024..65535')
    if args.connection_info:
        with redirect_stdout(sys.stderr):info=prepare(args.port,watch=True) if args.watch_existing else prepare(args.port)
        print('GUIDEBOT_PORT='+str(info['port']))
        print('GUIDEBOT_URL='+info['url'])
    else:
        info=prepare(args.port,watch=True) if args.watch_existing else prepare(args.port)
        print('导航监控已准备好，远端端口'+str(info['port'])+'；尚未运行main.py或启用运动。')
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        print('监控准备失败：'+str(error),file=sys.stderr);raise SystemExit(1)
