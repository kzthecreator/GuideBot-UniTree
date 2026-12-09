#!/usr/bin/env python3
"""Read-only NoMachine/GDM diagnostic; does not restart services or expose keys."""
import argparse
import json
import os
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report={'uid':os.getuid(),'logs':{},'commands':{}}
    for name,path in [('nx_server','/usr/NX/var/log/server.log'),
                      ('nx_daemon','/usr/NX/var/log/daemon.log'),('xorg','/var/log/Xorg.0.log')]:
        try:
            lines=Path(path).read_text(errors='replace').splitlines()[-1200:]
            terms=('error','warn','failed','display','desktop','screen','denied','session','connected','disconnect','limit')
            report['logs'][name]=[line for line in lines if any(t in line.lower() for t in terms)
                                   and not any(t in line.lower() for t in ('password','secret','token','cookie','subscription'))][-180:]
        except OSError as error:
            report['logs'][name]={'error':str(error)}
    for name,argv in [('gdm',['journalctl','-b','-u','gdm','--no-pager','-n','120']),
                      ('nx_sessions',['/usr/NX/bin/nxserver','--list']),
                      ('sessions',['loginctl','list-sessions','--no-legend'])]:
        try:
            result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,timeout=15)
            report['commands'][name]={'code':result.returncode,'stdout':result.stdout,'stderr':result.stderr}
        except (OSError,subprocess.TimeoutExpired) as error:
            report['commands'][name]={'error':str(error)}
    with args.output.open('x',encoding='utf-8') as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    print('诊断已保存：'+str(args.output))


if __name__=='__main__':main()
