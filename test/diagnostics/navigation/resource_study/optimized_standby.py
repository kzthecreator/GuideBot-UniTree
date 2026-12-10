"""Validate retained active localization with gated data and stopped stateless helpers."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);a=p.parse_args();root=Path(__file__).parent;state=Path(a.state)
for name in ['ready.json','status.json','command.json','result.json']:(state/name).unlink(missing_ok=True)
subprocess.run(['docker','start','guidebot-resource-study'],check=True)
deadline=time.monotonic()+40
while not (state/'ready.json').exists():
 if time.monotonic()>deadline:raise RuntimeError('study not ready')
 time.sleep(.1)
def command(op):subprocess.run([sys.executable,str(root/'nav_command.py'),'--state',a.state,op],check=True)
def probe(label,seconds,no_aec=False):
 args=[sys.executable,str(root/'run_audio_matrix.py'),'--state',a.state,'--label',label,'--audio',a.audio,'--seconds',str(seconds),'--asr']
 if no_aec:args.append('--no-aec')
 subprocess.run(args,check=True)
command('pause_nav');command('stop_sensors');command('stop_helpers')
probe('retained-sleep-normal-asr',30,True)
probe('retained-sleep-asr',45)
command('resume_inputs_with_localization');command('resume_nav')
(state/'retained-sleep-finished.json').write_text(json.dumps(dict(finished_at=time.monotonic())))
