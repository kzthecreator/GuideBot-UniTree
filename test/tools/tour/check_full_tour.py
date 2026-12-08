"""Validate integrated tour assets, native executables and cloud auth without hardware."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))


def local_checks():
    from GuideBot.tour.assets import load_bundle
    from GuideBot.tour.integrated_navigation import load_config
    from GuideBot.conversation.doubao import settings
    from GuideBot.gesture.provider import validate_configuration
    from GuideBot.robot.motion.paths import BUILD
    from runtime.app.environment import DEFAULT_INSTALL
    bundle=load_bundle()
    route=load_config('developer/tour/integrated.robot.json',bundle)
    if route.get('runner')=='tour_integrated_05.py':
        scripts=Path(route['navigation_root'])/'scripts'
        for name in ('tour_integrated_05.py','tour_motion05.py','speed_limit05.py'):
            expected=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'/name
            if not (scripts/name).is_file() or (scripts/name).read_bytes()!=expected.read_bytes():
                raise RuntimeError('05 shared runner/helper missing or stale: '+name)
    config=settings();validate_configuration()
    for path in (BUILD/'motion_library_server',DEFAULT_INSTALL/'local_setup.bash'):
        if not path.is_file():raise RuntimeError('Missing deployment file: '+str(path))
    image=subprocess.run(['docker','image','inspect','guidebot-nav2:humble'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if image.returncode:raise RuntimeError('Missing guidebot-nav2:humble image')
    return config,dict(bundle_id=bundle['definition']['bundle_id'],route=route['route'],
        points=len(bundle['definition']['points']),segments=sum(len(p['segments']) for p in bundle['definition']['points']))


async def cloud_check(config):
    from GuideBot.conversation.doubao import DoubaoSession
    session=object.__new__(DoubaoSession)
    session.doubao=config;session.dialog_id=None;session.instructions='连接检查，不生成回答。'
    session.stopping=threading.Event();session.report=lambda *a,**k:None
    async with session._connected_dialog():return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline',action='store_true',help='Skip cloud authentication; does not prove credentials valid')
    args=parser.parse_args()
    report=dict(ready=False,hardware=False,cloud_checked=not args.offline)
    try:
        config,details=local_checks();report.update(details)
        if not args.offline:
            asyncio.run(cloud_check(config));report['doubao']='authenticated'
            import requests
            response=requests.get('https://api.deepseek.com/models',headers={'Authorization':'Bearer '+os.environ['DEEPSEEK_API_KEY']},timeout=(5,10))
            report['deepseek_http_status']=response.status_code
            if response.status_code!=200:raise RuntimeError('DeepSeek authentication failed')
        report['ready']=True
    except Exception as error:
        status=getattr(getattr(error,'response',None),'status_code',getattr(error,'status_code',None))
        report['error_type']=type(error).__name__
        if status is not None:report['http_status']=status
        # Deliberately omit exception bodies, request headers and credential values.
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['ready'] else 2


if __name__=='__main__':sys.exit(main())
