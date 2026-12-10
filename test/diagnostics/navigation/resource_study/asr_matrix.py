"""Add real local wake ASR to the same fixed audio experiment; no APIs."""
import argparse
from pathlib import Path
import subprocess
import sys
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);a=p.parse_args();root=Path(__file__).parent

def command(op):subprocess.run([sys.executable,str(root/'nav_command.py'),'--state',a.state,op],check=True)
def probe(label,no_aec=False,pinned=False):
 argv=[sys.executable,str(root/'run_audio_matrix.py'),'--state',a.state,'--label',label,'--audio',a.audio,'--seconds','30','--asr']
 if no_aec:argv.append('--no-aec')
 if pinned:argv.extend(['--audio-cpus','0,1'])
 subprocess.run(argv,check=True)
command('pause_nav');command('pause_localization');command('stop_sensors')
probe('all-paused-asr')
probe('all-paused-normal-asr',no_aec=True)
command('start_sensors');command('resume_localization');command('resume_nav')
probe('full-normal-asr',no_aec=True)
subprocess.run([sys.executable,str(root/'pin_nav.py')],check=True)
probe('full-pinned-asr',pinned=True)
