#!/usr/bin/env python3
"""Explicit one-click preparation: navigation + browser monitor, never main or motion."""
import argparse
from contextlib import redirect_stdout
import getpass
import json
from pathlib import Path
import subprocess
import sys
import time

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


def prepare(port=0):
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
        return dict(port=port,url=url)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=0,help='0 uses this account default or existing monitor')
    parser.add_argument('--connection-info',action='store_true',help='Private launcher protocol; do not share its output')
    args=parser.parse_args(argv)
    if args.port and not 1024<=args.port<=65535:parser.error('port must be 0 or 1024..65535')
    if args.connection_info:
        with redirect_stdout(sys.stderr):info=prepare(args.port)
        print('GUIDEBOT_PORT='+str(info['port']))
        print('GUIDEBOT_URL='+info['url'])
    else:
        info=prepare(args.port)
        print('导航监控已准备好，远端端口'+str(info['port'])+'；尚未运行main.py或启用运动。')
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        print('监控准备失败：'+str(error),file=sys.stderr);raise SystemExit(1)
