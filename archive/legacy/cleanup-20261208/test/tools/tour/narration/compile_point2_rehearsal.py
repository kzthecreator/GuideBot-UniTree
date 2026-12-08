"""Compile the reviewed point_2 into a standalone Enter-authorized rehearsal."""
import sys,json,re,hashlib,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
sys.path[:0]=[str(ROOT),str(ROOT/'test/experiments/gesture_from_audio')]
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from complete_plan import native_validate

def main():
 source=Path.home()/'.local/share/guidebot/tours/sources/point-2-review-v1'
 out=Path.home()/'.local/share/guidebot/tours/rehearsals/point-2-review-v1';out.mkdir(parents=True,exist_ok=True)
 proposal=json.loads((ROOT/'GuideBot/task/guide/config/review/point_2.review.json').read_text());stamp=json.loads((source/'timestamps.json').read_text());manifest=json.loads((source/'manifest.json').read_text());catalog=Catalog();rows=stamp['timestamps'];actions=[];excluded=[];previous=0.
 assert proposal['text_sha256']==manifest['text_sha256'] and proposal['text']==stamp['text']
 for segment in proposal['segments']:
  for batch in segment['batches']:
   assert len(batch)<=3
   for action in batch:
    name=action['action_id'];meta=catalog.assets[name]['metadata'];action['motion_sha256']=meta['sha256'];action['motion_version']=meta['version']
    unit=next(i for i,t in enumerate(rows) if t['text_offset']<=action['text_offset']<t['text_offset']+len(t['text']))
    timing=compile_intent(catalog.assets[name],[dict(frame=action['frame'],unit=unit)],{i:t for i,t in enumerate(rows)},0.)

    if timing['start_s']<previous or timing['deadline_s']>stamp['duration_seconds']:
     excluded.append(dict(action=name,quote=action['quote'],reason='完整动作窗口冲突'));continue
    previous=timing['deadline_s'];actions.append(dict(action=name,start_s=timing['start_s'],dispatch_s=timing['start_s'],arrival_s=timing['arrival_s'],end_s=timing['end_s'],transition_s=timing['transition_s'],core_s=timing['core_s'],hold_s=timing['hold_s'],start_unit=unit,arrival_unit=unit,quote=action['quote'],frame=action['frame'],review_segment=segment['id']))
 assert actions[0]['start_s']>.3
 steps=[dict(type=catalog.assets['B_Neutral_Rest']['entry']['type'],name='B_Neutral_Rest',transition_ms=1,hold_ms=round(actions[0]['start_s']*1000)-1)]
 for i,action in enumerate(actions):
  nxt=actions[i+1]['start_s'] if i+1<len(actions) else action['end_s'];hold=round((nxt-action['start_s']-action['transition_s']-action['core_s'])*1000);assert hold>=0
  step=dict(type=catalog.assets[action['action']]['entry']['type'],name=action['action'],transition_ms=round(action['transition_s']*1000),hold_ms=hold)
  if action['core_s']:step['duration_ms']=round(action['core_s']*1000)
  steps.append(step)
 sequence=dict(sequence_name='point_2_review_continuous',preserve_transition=True,steps=steps);check=native_validate(sequence,out);duration=float(re.search(r'([0-9.]+) s from first entry pose',check).group(1));assert abs(duration-actions[-1]['end_s'])<.004
 shutil.copy2(source/'audio.wav',out/'audio.wav')
 summary=dict(excluded_actions=excluded,mode='complete',replay_ready=True,action_limit=None,initial_pose='B_Neutral_Rest',audio_file='audio.wav',text=proposal['text'],timestamps=rows,actions=actions,sequence=sequence,trajectory_seconds=duration,validation=dict(audio_sha256=hashlib.sha256((out/'audio.wav').read_bytes()).hexdigest(),duration_seconds=stamp['duration_seconds']),speech=manifest['speech'],native_offline_checks=dict(status='passed',note=check),physical_execution_verified=False)
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');(out/'motion-snapshot.json').write_text(json.dumps({n:{k:catalog.assets[n]['metadata'][k] for k in ('sha256','version')} for n in {'B_Neutral_Rest',*(a['action'] for a in actions)}},indent=2)+'\n');print('READY',out,len(actions),stamp['duration_seconds'])
if __name__=='__main__':main()
