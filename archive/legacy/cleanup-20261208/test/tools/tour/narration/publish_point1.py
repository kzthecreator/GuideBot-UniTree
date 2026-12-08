"""Promote the accepted continuous rehearsal into interruption-safe manual segments."""
import sys,json,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[4];sys.path.insert(0,str(R))
from GuideBot.actions.catalog import Catalog,units_for
from GuideBot.task.guide.gestures import validate_segment

def main():
 root=Path.home()/'.local/share/guidebot/tours';src=root/'sources/point-1-review-v1';review=json.loads((R/'GuideBot/task/guide/config/review/point_1.review.json').read_text());summary=json.loads((root/'rehearsals/point-1-review-v1/summary.json').read_text());stamps=json.loads((src/'timestamps.json').read_text());actions=summary['actions'];catalog=Catalog();points=json.loads((R/'GuideBot/task/guide/config/points.json').read_text());assert review['text']==points['points'][1]['script']==summary['text'];assert hashlib.sha256((src/'audio.wav').read_bytes()).hexdigest()==summary['validation']['audio_sha256']
 snapshot=json.loads((root/'rehearsals/point-1-review-v1/motion-snapshot.json').read_text())
 for n,old in snapshot.items():assert all(catalog.assets[n]['metadata'][k]==v for k,v in old.items())
 groups=[];start=0
 for i in range(len(review['segments'])-1):
  cut=stamps['segments'][i]['end_s'];leftids={s['id'] for s in review['segments'][:i+1]};left=[a for a in actions if a['review_segment'] in leftids];right=[a for a in actions if a['review_segment'] not in leftids]
  if max([a['end_s']+.1 for a in left]+[0])<=cut and min([a['start_s'] for a in right]+[summary['validation']['duration_seconds']])>=cut:
   groups.append((start,i+1));start=i+1
 groups.append((start,len(review['segments'])));segments=[]
 for first,last in groups:
  ss=review['segments'][first:last];lo=ss[0]['text_start'];hi=ss[-1]['text_end'];begin=stamps['segments'][first]['start_s'];end=stamps['segments'][last-1]['end_s'];text=review['text'][lo:hi];rows=[t for t in stamps['timestamps'] if lo<=t['text_offset']<hi];units=units_for(text);assert len(units)==len(rows)
  anchors=[]
  for i,(unit,t) in enumerate(zip(units,rows)):
   assert unit['text']==t['text'] and unit['text_offset']==t['text_offset']-lo
   anchors.append(dict(index=i,**unit,start=t['start']-begin))
  ids={s['id'] for s in ss};plans=[]
  for action in actions:
   if action['review_segment'] not in ids:continue
   off=stamps['timestamps'][action['arrival_unit']]['text_offset']-lo;u=next(i for i,x in enumerate(units) if x['text_offset']==off)
   plans.append(dict(action=action['action'],keyframes=[dict(frame=action['frame'],unit=u)],hold_s=action['hold_s']))
  prepared=dict(text=text,anchors=anchors,plans=plans,excluded=[]);validate_segment(prepared,catalog,end-begin);segments.append(dict(start_s=begin,end_s=end,prefix_s=0.,suffix_s=0.,prepared=prepared,review_segments=[s['id'] for s in ss]))
 value=dict(version=1,text=review['text'],source_audio=str(src/'audio.wav'),source_sha256=summary['validation']['audio_sha256'],speech_settings=summary['speech'],motion_snapshot=snapshot,segments=segments,notes=['用户确认采用43动作、193.12秒版本，横扫动作版本6。','正式续讲片段仅在完整动作窗口允许的原审阅边界切分，不增加静音、不改变音频与动作锚点。','18个细分审阅片段保留在review稿；正式导览插话后从当前正式片段开头恢复。'])
 (R/'GuideBot/task/guide/config/motion_plans/point_1.json').write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');print('Formal segments',len(segments),'actions',sum(len(s['prepared']['plans']) for s in segments));print('Review groups',[s['review_segments'] for s in segments])
if __name__=='__main__':main()
