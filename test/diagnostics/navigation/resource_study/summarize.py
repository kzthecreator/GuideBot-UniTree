"""Summarize samples. CPU100 means one logical core, not whole-machine usage."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('state');a=p.parse_args();root=Path(a.state)

def role(cmd):
 text=' '.join(cmd)
 if '/experiment/nav_worker.py' in text:return 'fixture_replayer'
 if 'mapping_inputs.py' in text or '/experiment/input_worker.py' in text:return 'pointcloud_to_scan'
 if 'maintain_motion_localization.py' in text:return 'amcl_update_maintainer'
 if 'velocity_guard_turn4.py' in text:return 'velocity_guard'
 if '/nav2_amcl/amcl' in text:return 'amcl'
 if '/nav2_map_server/map_server' in text:return 'map_server'
 if 'localization_preview' in text or 'nav2_localization.launch' in text:return 'localization_manager_launch'
 if 'lifecycle_manager_navigation_guard' in text:return 'nav2_manager'
 if '/nav2_' in text or 'nav2_speed04_guard' in text:return 'nav2_other'
 return text[:90]

results=[]
for path in sorted(root.glob('*-cpu.json')):
 label=path.name[:-9];audio=root/(label+'.json')
 if not audio.exists():continue
 measure=json.loads(audio.read_text())
 start=measure['rows'][0]['scheduled']+1;end=measure['rows'][-1]['finished']-.5
 samples=[r for r in json.loads(path.read_text()) if start<=r['at']<=end]
 by=defaultdict(list);threads=defaultdict(list);rss=defaultdict(list)
 for row in samples:
  sums=defaultdict(float);counts=defaultdict(int);memory=defaultdict(float)
  for r in row['processes']:
   key=role(r['cmd']);sums[key]+=r['cpu'];counts[key]+=r['threads'];memory[key]+=r['rss_mib']
  for k,v in sums.items():by[k].append(v);threads[k].append(counts[k]);rss[k].append(memory[k])
 cpu={k:round(sum(v)/len(v),3) for k,v in by.items()}
 results.append(dict(label=label,audio={k:v for k,v in measure.items() if k!='rows'},cpu=cpu,
 nav_cpu_excluding_replayer=sum(v for k,v in cpu.items() if k!='fixture_replayer'),threads={k:max(v) for k,v in threads.items()},rss_sum_mib={k:round(sum(v)/len(v),2) for k,v in rss.items()},freq_range=[min(r.get('freq',0) for r in samples),max(r.get('freq',0) for r in samples)] if samples else []))
(root/'summary.json').write_text(json.dumps(results,indent=2))
for r in results:
 m=r['audio'];print(r['label'],'navCPU',round(r['nav_cpu_excluding_replayer'],1),'audioCPU',round(m['cpu_percent'],1),'latencyP99',round(m['latency_ms']['p99'],1),'max',round(m['latency_ms']['max'],1),'queue',m['stats']['capture_dsp_queue_peak'])
