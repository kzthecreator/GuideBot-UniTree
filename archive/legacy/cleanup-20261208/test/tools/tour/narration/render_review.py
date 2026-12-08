"""Publish browser review pages, audio players and word/action timelines."""
import json,shutil,html,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
R=Path(__file__).resolve().parents[4];WEB=Path('/home/kwx/guidebot-reports');SRC=Path.home()/'.local/share/guidebot/tours/sources'
def dump(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
STYLE='<style>body{max-width:1100px;margin:30px auto;font-family:sans-serif;line-height:1.8;padding:15px}section{padding:20px;border:1px solid #ccc;margin:20px 0}audio{width:100%}button{cursor:pointer} .word{cursor:pointer}.active{background:#ffdc75}li{margin:8px 0} .warn{color:#953a08}nav a{margin-right:14px}input{width:100%}</style>'
JS='''<script>const a=document.getElementById('audio'),r=document.getElementById('timeline'),t=document.getElementById('clock');document.querySelectorAll('[data-time]').forEach(e=>e.onclick=()=>{a.currentTime=+e.dataset.time;a.play()});a.ontimeupdate=()=>{r.value=a.currentTime;t.textContent=a.currentTime.toFixed(2)+' / '+a.duration.toFixed(2)+' 秒';document.querySelectorAll('.word').forEach(e=>e.classList.toggle('active',a.currentTime>=+e.dataset.time&&a.currentTime<+e.dataset.end))};a.onloadedmetadata=()=>r.max=a.duration;r.oninput=()=>a.currentTime=+r.value;</script>'''
def base(title,duration,notes):return '<meta charset="utf-8"><title>'+title+'</title>'+STYLE+'<h1>'+title+'</h1><p>'+notes+'</p><audio id="audio" controls preload="metadata" src="audio.wav"></audio><input id="timeline" type="range" min="0" max="'+str(duration)+'" step="0.01" value="0"><div id="clock">点击文字或动作锚点跳转试听</div><p><a href="timestamps.json">下载字级时间戳 JSON</a> · <a href="audio.wav">下载连续语音 WAV</a></p>'
def words(text,rows):
 out='';last=0
 for t in rows:
  off=t['text_offset'];out+=html.escape(text[last:off]);token=t['text'];out+='<span class="word" data-time="'+str(t['start'])+'" data-end="'+str(t['end'])+'">'+html.escape(token)+'</span>';last=off+len(token)
 return out+html.escape(text[last:])
def main():
 catalog=Catalog()
 for which in ['opening','point1']:
  source=SRC/('opening-unified-female-v1' if which=='opening' else 'point-1-review-v1');target=WEB/('opening-unified' if which=='opening' else 'point1-review');target.mkdir(exist_ok=True)
  stamps=json.loads((source/'timestamps.json').read_text());manifest=json.loads((source/'manifest.json').read_text())
  for filename in ['audio.wav','timestamps.json','manifest.json']:shutil.copy2(source/filename,target/filename)
  title='开场：统一女声试听与动作时间线' if which=='opening' else '沙盘前：18段导览与动作规划审阅'
  page=base(title,manifest['duration_seconds'],'jingdiannvsheng · speed 1.0。字级边界为本地模型估计，需试听核对；未启动机器人。')
  if which=='opening':
   plan=json.loads((R/'GuideBot/task/guide/config/motion_plans/point_0.json').read_text());page+='<p>五句原文、六次动作调用保持；已重算语音时间戳和完整动作时序，正式导览包已重新发布。静音用于动作准备。</p>'
   for i,s in enumerate(plan['segments']):
    prep=s['prepared'];page+='<section><h2>第'+str(i+1)+'句</h2><p>'+html.escape(prep['text'])+'</p><button data-time="'+str(s['start_s'])+'">从本句试听</button><ul>'
    for a in prep['plans']:
     timing=compile_intent(catalog.assets[a['action']],a['keyframes'],{v['index']:v for v in prep['anchors']},a['hold_s']);page+='<li>'+a['action']+' · 动作窗口 '+str(round(s['start_s']+timing['start_s'],2))+'–'+str(round(s['start_s']+timing['deadline_s'],2))+'秒；'+ '，'.join('frame '+str(k['frame'])+' 对齐“'+prep['anchors'][k['unit']]['text']+'”' for k in a['keyframes'])+'</li>'
    page+='</ul></section>'
   page+='<h2>字级时间线</h2><p>'+words(stamps['text'],stamps['timestamps'])+'</p>'
  else:
   plan=json.loads((R/'GuideBot/task/guide/config/review/point_1.review.json').read_text());page+='<p>原文完整保留。当前43动作版本已接入正式point_1；正式导览合并为7个续讲片段，以保留连续音频和跨审阅边界的动作准备。此页仍按18段细分展示，每批至多3个动作。</p><h2>已调整</h2><ul>'+''.join('<li>'+html.escape(x)+'</li>' for x in plan['changes'])+'</ul><h2>核对规则</h2><ul>'+''.join('<li>'+html.escape(x)+'</li>' for x in plan['review_notes'])+'</ul><nav>'+''.join('<a href="#'+s['id']+'">'+str(i+1)+'.'+s['title']+'</a>' for i,s in enumerate(plan['segments']))+'</nav>'
   previous=0.;issues=[]
   for seg,audio in zip(plan['segments'],stamps['segments']):
    local=[dict(t,text_offset=t['text_offset']-seg['text_start']) for t in stamps['timestamps'] if t['segment_id']==seg['id']];page+='<section id="'+seg['id']+'"><h2>'+seg['id']+' '+seg['title']+'</h2><p>'+words(seg['text'],local)+'</p><button data-time="'+str(audio['start_s'])+'">连续音频跳到本段 '+str(round(audio['start_s'],2))+'秒</button><audio controls preload="none" src="'+audio['audio']+'"></audio>';shutil.copy2(source/audio['audio'],target/audio['audio']);page+='<p>'+seg['incoming_policy']+'</p>'
    for bi,batch in enumerate(seg['batches']):
     assert len(batch)<=3;page+='<h3>串行批次 '+str(bi+1)+'</h3><ol>'
     for action in batch:
      off=action['text_offset'];ts=next((t for t in stamps['timestamps'] if t['text_offset']<=off<t['text_offset']+len(t['text'])),None);assert ts is not None
      action['anchor_time_s']=ts['start'];frameanchors=action.get('anchors',[dict(frame=action['frame'],text_offset=off,quote=action['quote'])]);aa={};kf=[]
      for j,k in enumerate(frameanchors):
       row=next(t for t in stamps['timestamps'] if t['text_offset']<=k['text_offset']<t['text_offset']+len(t['text']));aa[j]=dict(start=row['start']);kf.append(dict(frame=k['frame'],unit=j))
      warning=''
      try:
       timing=compile_intent(catalog.assets[action['action_id']],kf,aa,0.,allow_negative_start=True);action['candidate_timing']=timing
       if timing['start_s']<previous:warning='完整轨迹与前动作冲突，需删减或调整锚点，不能直接执行。'
       if timing['start_s']<0:warning='开头动作准备不足，需要前置静音。'
       previous=max(previous,timing['deadline_s'])
      except ValueError as e:warning='时间约束未通过：'+str(e)
      if warning:issues.append(dict(action=action['action_id'],quote=action['quote'],issue=warning));action['timing_issue']=warning
      page+='<li><button data-time="'+str(ts['start'])+'">'+str(round(ts['start'],2))+'秒</button> <b>'+action['action_id']+'</b> · frame '+str(action['frame'])+' → “'+html.escape(action['quote'])+'”'+('；frame 1 → “全生命周期”' if action.get('anchors') else '')+'<div>'+html.escape(' '.join(action['notes']))+'</div>'+('<div class="warn">'+warning+'</div>' if warning else '')+'</li>'
     page+='</ol>'
    page+='<p>'+seg['outgoing_policy']+'</p></section>'
   dump(target/'review-plan.json',plan);dump(target/'timing-issues.json',issues);page+='<p>完整轨迹时间约束需核对 '+str(len(issues))+' 处。<a href="review-plan.json">下载含锚点时间的规划</a></p>'
  (target/'index.html').write_text(page+JS)
  print('published',target,manifest['duration_seconds'],flush=True)
if __name__=='__main__':main()
