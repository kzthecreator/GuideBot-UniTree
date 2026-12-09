#!/usr/bin/env python3
"""Reversible NoMachine headless trial. Default prints plan; --apply needs root."""
import argparse
from datetime import datetime
import json
import os
import pwd
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

CONFIG = Path('/usr/NX/etc/server.cfg')
NX = '/usr/NX/bin/nxserver'
SETTINGS = {'CreateDisplay':'1', 'DisplayOwner':'fk', 'DisplayGeometry':'1920x1080'}


def update_config(text, owner='fk'):
    if owner not in {'fk'}:
        raise ValueError('NoMachine桌面仅保留给fk')
    settings=dict(SETTINGS,DisplayOwner=owner)
    keys='|'.join(re.escape(key) for key in settings)
    pattern=re.compile(r'^[ \t]*#?[ \t]*(?:'+keys+r')[ \t]+')
    lines=[line for line in text.splitlines() if not pattern.match(line)]
    retained='\n'.join(lines).rstrip()
    return retained+'\n'+'\n'.join(key+' '+value for key,value in settings.items())+'\n'



def run(argv):
    return subprocess.run(argv,check=True,timeout=90)


def restore(backup):
    state=json.loads((backup/'state.json').read_text())
    shutil.copy2(backup/'server.cfg',CONFIG)
    if state['gdm_active']:
        run(['systemctl','start','gdm'])
    run([NX,'--restart'])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--rollback',type=Path,help='Restore the backup directory printed by --apply')
    args=parser.parse_args(argv)
    if not args.apply and args.rollback is None:
        print('计划：备份NoMachine配置；临时停止GDM；启用CreateDisplay=1、DisplayOwner=fk、1920x1080；重启NoMachine。')
        print('会断开全部NoMachine/图形连接，SSH保留。此次不禁用GDM开机启动，不修改Xorg/NVIDIA配置。')
        print('应用：sudo /usr/bin/python3 '+str(Path(__file__).resolve())+' --apply')
        return 0
    if os.geteuid()!=0:
        parser.error('应用/回滚需要sudo：要写入NoMachine配置并停止/启动图形服务。')
    if args.rollback is not None:
        restore(args.rollback.resolve())
        return 0
    if not CONFIG.is_file():
        raise RuntimeError('找不到当前NoMachine配置，不修改系统。')
    owner=os.environ.get('SUDO_USER') or 'fk'
    if owner not in {'fk'}:
        raise RuntimeError('仅允许fk发起桌面恢复；kwx/lxy使用Windows X11')
    pwd.getpwnam(owner)
    before=CONFIG.read_text()
    after=update_config(before,owner)
    active=subprocess.run(['systemctl','is-active','--quiet','gdm']).returncode==0
    backup=Path(tempfile.mkdtemp(prefix='guidebot-nomachine-headless-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-',dir='/var/backups'))
    backup.chmod(0o700)
    shutil.copy2(CONFIG,backup/'server.cfg')
    (backup/'state.json').write_text(json.dumps(dict(gdm_active=active)))
    print('备份：'+str(backup),flush=True)
    print('开始无显示器模式试验，现有NoMachine连接将断开；SSH保留。',flush=True)
    try:
        if active:
            run(['systemctl','stop','gdm'])
        CONFIG.write_text(after)
        run([NX,'--restart'])
    except BaseException:
        print('应用失败，尝试恢复原配置。',flush=True)
        restore(backup)
        raise
    print('请从Mac用'+owner+'重新连接NoMachine；若仍黑屏，请保留SSH并重新采集诊断。',flush=True)
    print('回滚：sudo /usr/bin/python3 '+str(Path(__file__).resolve())+' --rollback '+str(backup),flush=True)
    print('这是本次开机内的试验；尚未修改GDM的开机启动方式。',flush=True)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
