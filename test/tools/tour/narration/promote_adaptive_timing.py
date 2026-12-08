"""Re-register unchanged tour audio under the global 500ms timing contract."""
import copy, hashlib, json, sys, shutil, wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4];sys.path[:0]=[str(ROOT),str(ROOT/'test/experiments/gesture_from_audio')]
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.actions.core_timing import adaptive_transition,transition_policy
from GuideBot.task.guide.registration import atomic_json,prepare
from GuideBot.task.guide.assets import load_bundle
from GuideBot.task.guide.gestures import load_gestures
from complete_plan import native_validate
BACKUP=Path.home()/'.local/share/guidebot/tours/backups/adaptive-transition-20261205'

def main():
 config=ROOT/'GuideBot/task/guide/config';stage=BACKUP/'staged-config'
 if stage.exists():shutil.rmtree(stage)
 shutil.copytree(config,stage);catalog=Catalog();old_manifest=json.loads((BACKUP/'bundle/manifest.json').read_text())
 for path in (stage/'motion_plans').glob('*.json'):
  d=json.loads(path.read_text());d['timing_contract']=dict(version=4,offline_transition='pose_distance',minimum_hold_s=0,**{k:v for k,v in transition_policy().items() if k!='version'})
  previous=catalog.assets['B_Neutral_Rest']['points'][-1][1]
  for seg in d['segments']:
   for a in seg['prepared']['plans']:
    asset=catalog.assets[a['action']];a['transition_s']=adaptive_transition(previous,asset);previous=asset['points'][-1][1]
  d['motion_snapshot']={n:{k:catalog.assets[n]['metadata'][k] for k in ('sha256','version')} for n in d['motion_snapshot']}
  atomic_json(path,d)
 result=prepare(stage);bundle=load_bundle(stage);gestures=load_gestures(bundle);reports=[]
 old_points=old_manifest['definition']['points']
 for point,old_point in zip(bundle['definition']['points'],old_points):
  assert point['script']==old_point['script'];assert len(point['segments'])==len(old_point['segments'])
  pos=0.;actions=[]
  for seg,old_seg in zip(point['segments'],old_point['segments']):
   newinfo=bundle['audio'][seg['key']];oldinfo=old_manifest['audio'][old_seg['key']]
   assert newinfo['sha256']==oldinfo['sha256'],('audio changed',point['id'])
   prepared=gestures['segments'][seg['key']];aa={a['index']:a for a in prepared['anchors']}
   for plan in prepared['plans']:
    t=compile_intent(catalog.assets[plan['action']],plan['keyframes'],aa,plan.get('hold_s',0),transition_s=plan['transition_s'])
    actions.append(dict(action=plan['action'],**{k:(v+pos if k in ('start_s','arrival_s','end_s','deadline_s') else v) for k,v in t.items()}))
   pos+=newinfo['duration_s']
  actions.sort(key=lambda a:a['start_s'])
  for a,b in zip(actions,actions[1:]):assert a['deadline_s']<=b['start_s']+.001
  assert actions[0]['start_s']>=.001 and actions[-1]['deadline_s']<=pos
  steps=[dict(type=catalog.assets['B_Neutral_Rest']['entry']['type'],name='B_Neutral_Rest',transition_ms=1,hold_ms=round(actions[0]['start_s']*1000)-1)]
  for i,a in enumerate(actions):
   nxt=actions[i+1]['start_s'] if i+1<len(actions) else a['end_s']
   hold=round((nxt-a['arrival_s']-a['core_s'])*1000);assert hold>=0
   step=dict(type=catalog.assets[a['action']]['entry']['type'],name=a['action'],transition_ms=round(a['transition_s']*1000),hold_ms=hold)
   if a['core_s']:step.update(duration_ms=round(a['core_s']*1000),core_weights=a['frame_durations_s'])
   steps.append(step)
  out=BACKUP/'checks'/point['id'];out.mkdir(parents=True,exist_ok=True)
  sequence=dict(sequence_name='adaptive_' +point['id'],preserve_transition=True,steps=steps)
  note=native_validate(sequence,out);atomic_json(out/'sequence.json',sequence)
  reports.append(dict(id=point['id'],segments=len(point['segments']),actions=len(actions),duration_s=pos,native_check=note,all_audio_unchanged=True))
 # Only promote after staged registration, signature, audio and native checks all pass.
 for path in (stage/'motion_plans').glob('*.json'):atomic_json(config/'motion_plans'/path.name,json.loads(path.read_text()))
 current=load_bundle(config);assert current['definition']['bundle_id']==bundle['definition']['bundle_id'];load_gestures(current)
 release=json.loads((config/'release.json').read_text());release.update(bundle_id=current['definition']['bundle_id'],timing_contract=dict(version=4,offline_transition='pose_distance',minimum_hold_s=0,**{k:v for k,v in transition_policy().items() if k!='version'}),points=[{k:p[k] for k in ('id','segments','actions','duration_s')} for p in reports]);atomic_json(config/'release.json',release)
 report=dict(before_bundle=old_manifest['definition']['bundle_id'],after_bundle=release['bundle_id'],points=reports,backup=str(BACKUP),hardware_started=False)
 atomic_json(BACKUP/'promotion.json',report);print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
