"""Stationary lifecycle matrix. Uses only the already isolated study container."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);p.add_argument('--seconds',type=float,default=35);a=p.parse_args()
root=Path(__file__).parent

def command(op):
 subprocess.run([sys.executable,str(root/'nav_command.py'),'--state',a.state,op],check=True)

def probe(label):
 status=json.loads((Path(a.state)/'status.json').read_text())
 if any(v['exit'] is not None for v in status['processes'].values()):raise RuntimeError('Dead component before '+label)
 subprocess.run([sys.executable,str(root/'run_audio_matrix.py'),'--state',a.state,'--label',label,'--audio',a.audio,'--seconds',str(a.seconds)],check=True)

probe('full')
command('pause_nav');probe('nav-paused')
command('pause_localization');command('stop_sensors');probe('all-paused')
command('start_sensors');command('resume_localization');probe('localization-only')
command('resume_nav');probe('full-3')
command('reset_nav');probe('nav-cleaned')
command('startup_nav');probe('full-after-cleanup')
