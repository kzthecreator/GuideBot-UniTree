"""Run one offline audio probe while sampling only the disposable nav tree."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--label',required=True)
p.add_argument('--asr',action='store_true')
p.add_argument('--container',default='guidebot-resource-study')
p.add_argument('--audio-cpus',help='Comma-separated CPUs for the offline DSP probe only')
p.add_argument('--seconds',type=float,default=30);p.add_argument('--audio',required=True);p.add_argument('--no-aec',action='store_true')
a=p.parse_args();state=Path(a.state);out=state/(a.label+'.json')
result=subprocess.run(['docker','inspect','--format','{{.State.Pid}}',a.container],capture_output=True,text=True,check=True)
rootpid=int(result.stdout.strip());samples=[];known={}
def descendants(pid):
 parents={}
 for proc in Path('/proc').iterdir():
  if not proc.name.isdigit():continue
  try:parents[int(proc.name)]=int((proc/'stat').read_text().rsplit(') ',1)[1].split()[1])
  except (OSError,ValueError):pass
 selected={pid}
 while True:
  expanded=selected|{child for child,parent in parents.items() if parent in selected}
  if expanded==selected:return list(selected)
  selected=expanded

def sample():
 now=time.monotonic();row=dict(at=now,processes=[])
 for pid in descendants(rootpid) if rootpid else []:
  try:
   proc=Path('/proc')/str(pid);fields=(proc/'stat').read_text().rsplit(') ',1)[1].split()
   cpu=(int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK')
   previous=known.get(pid,(now,cpu));known[pid]=(now,cpu)
   row['processes'].append(dict(pid=pid,cpu=(cpu-previous[1])/max(now-previous[0],.001)*100,
    rss_mib=int(fields[21])*os.sysconf('SC_PAGE_SIZE')/2**20,threads=int(fields[17]),
    cmd=(proc/'cmdline').read_bytes().decode(errors='replace').split('\0')))
  except (OSError,ValueError):pass
 for field,path in [('freq','/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq'),('temp','/sys/class/thermal/thermal_zone0/temp')]:
  try:row[field]=int(Path(path).read_text())
  except OSError:pass
 samples.append(row)
command=[sys.executable,str(Path(__file__).with_name('audio_probe.py')),'--audio',a.audio,'--output',str(out),'--seconds',str(a.seconds)]
if not a.no_aec:command.append('--tour')
if a.asr:command.append('--asr')
env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',OMP_WAIT_POLICY='PASSIVE',GOMP_SPINCOUNT='0')
with (state/(a.label+'.log')).open('w') as log:
 sample()
 affinity=None if not a.audio_cpus else {int(v) for v in a.audio_cpus.split(',')}
 process=subprocess.Popen(command,env=env,stdout=log,stderr=subprocess.STDOUT,
  preexec_fn=None if affinity is None else lambda:os.sched_setaffinity(0,affinity))
 while process.poll() is None:time.sleep(.5);sample()
 if process.returncode:raise RuntimeError('Audio probe failed: '+a.label)
(state/(a.label+'-cpu.json')).write_text(json.dumps(samples))
r=json.loads(out.read_text());r.pop('rows');print(json.dumps(dict(label=a.label,**r)))
