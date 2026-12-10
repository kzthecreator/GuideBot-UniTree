"""Fair 16/20ms software blocks, preserving observed 32ms native serial bursts."""
import argparse,json,os
from pathlib import Path
import subprocess,sys,time
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);a=p.parse_args();root=Path(__file__).parent;state=Path(a.state)
results=[]
for name,seconds,tour in [('normal',32,False),('stress',40,True)]:
 for packet in [16,20]:
  label='{}-packet{}'.format(name,packet);output=state/(label+'.json')
  args=[sys.executable,str(root/'audio_probe.py'),'--audio',a.audio,'--output',str(output),'--seconds',str(seconds),'--packet-ms',str(packet),'--transport-ms','32','--asr']
  if tour:args.append('--tour')
  with (state/(label+'.log')).open('w') as log:subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',OMP_WAIT_POLICY='PASSIVE',GOMP_SPINCOUNT='0'),check=True)
  data=json.loads(output.read_text());summary={k:v for k,v in data.items() if k not in ['rows','outputs','asr_ms']};results.append(dict(label=label,**summary));print(json.dumps(results[-1]),flush=True)
(state/'packet-comparison.json').write_text(json.dumps(results,indent=2))
