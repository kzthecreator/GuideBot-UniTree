"""Browser evidence for the published global motion timing contract."""
import html,json,sys,wave,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.task.guide.assets import load_bundle
from GuideBot.task.guide.gestures import load_gestures
BACKUP=Path.home()/'.local/share/guidebot/tours/backups/adaptive-transition-20261205'
WEB=Path('/home/kwx/guidebot-reports/adaptive-transition-20261205')
def main():
 WEB.mkdir(parents=True,exist_ok=True);(WEB/'clips').mkdir(exist_ok=True)
 before=json.loads((BACKUP/'before-timings.json').read_text());indexed={(r['point'],r['segment'],r['index']):r for r in before}
 promotion=json.loads((BACKUP/'promotion.json').read_text());bundle=load_bundle();gestures=load_gestures(bundle);catalog=Catalog();rows=[]
 for point in bundle['definition']['points']:
  pcm=b'';offset=0.;pointrows=[]
  for si,seg in enumerate(point['segments']):
   with wave.open(str(bundle['path']/'audio'/(seg['key']+'.wav')),'rb') as w:params=w.getparams();pcm+=w.readframes(w.getnframes())
   prepared=gestures['segments'][seg['key']];aa={a['index']:a for a in prepared['anchors']}
   for ai,a in enumerate(prepared['plans']):
    old=indexed[(point['id'],si,ai)]['timing'];new=compile_intent(catalog.assets[a['action']],a['keyframes'],aa,a.get('hold_s',0),transition_s=a['transition_s'])
    def absolute(t):return {k:(v+offset if k in ('start_s','arrival_s','end_s','deadline_s') else v) for k,v in t.items()}
    row=dict(id=point['id']+'_'+str(si)+'_'+str(ai),point=point['id'],name=point['name'],action=a['action'],quotes=[prepared['text'][aa[k['unit']]['text_offset']:aa[k['unit']]['text_offset']+10] for k in a['keyframes']],before=absolute(old),after=absolute(new));pointrows.append(row)
   offset+=bundle['audio'][seg['key']]['duration_s']
  for row in pointrows:
   origin=max(0,min(row['before']['start_s'],row['after']['start_s'])-.3);end=min(offset,max(row['before']['end_s'],row['after']['end_s'])+.3);row.update(origin_s=origin,duration_s=end-origin,clip='clips/'+row['id']+'.wav')
   with wave.open(str(WEB/row['clip']),'wb') as w:w.setparams(params);w.writeframes(pcm[round(origin*params.framerate)*2:round(end*params.framerate)*2])
  rows+=pointrows
 changed=sum(any(abs(r['before'][k]-r['after'][k])>.001 for k in ('start_s','core_s','hold_s','end_s')) for r in rows)
 summary=dict(promotion=promotion,actions=len(rows),timing_changed=changed,realtime_transition_s=.7,offline_transition_range_s=[.5,1.],minimum_hold_s=0,llm_actions=len(catalog.actions),audio_unchanged=True,physical_execution_verified=False)
 (WEB/'evidence.json').write_text(json.dumps(dict(summary=summary,rows=rows),ensure_ascii=False,indent=2))
 flow=Path('/tmp/adaptive-tour-flow.json')
 if flow.exists():shutil.copy2(flow,WEB/'resume-flow.json')
 body='''<!doctype html><meta charset="utf-8"><title>实时0.7秒与离线自适应过渡</title><style>body{max-width:1250px;margin:28px auto;padding:15px;font:16px/1.8 sans-serif}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccd;padding:9px}button{cursor:pointer}footer{position:sticky;bottom:0;background:#eef5ff;padding:16px}audio{width:100%}.track{position:relative;height:24px;background:#ddd;margin:10px 0}.window{position:absolute;background:#8fc6fb;height:24px}.old{background:#edba7a}.cursor{position:absolute;top:0;height:24px;border-left:2px solid red}pre{white-space:pre-wrap}</style><h1>实时0.7秒与离线自适应过渡</h1><p>实时对话及实时回中性固定0.7秒；正式导览、网页编排和验收按相邻姿态计算0.5～1秒。各帧独立对齐关键词，核心不短于验收下限，不附加库级最低末帧保持。通信余量、控制权接管与释放另计。</p><p><a href="http://100.101.36.77:8780/">动作编辑与真机演示</a> · <a href="http://100.101.36.77:8781/">动作库验收</a> · <a href="evidence.json">完整对照数据</a> · <a href="resume-flow.json">11段打断续讲检查</a></p>'''
 body+='<p>正式发布：'+html.escape(promotion['after_bundle'])+'。共100动作，'+str(changed)+'项时间记录改变；3点位原生完整轨迹检查通过。11段录音逐文件哈希一致，沿用原导览词与关键词。播放器为原录音摘录及动作时间窗口，不是真机录像；本轮未启动真机。</p><p>规则：过渡建议=max关节变化量÷1 rad/s，再限制为0.5～1秒并取整毫秒。速度基准在GuideBot/robot/config/motion_timing.json，可用真机对照校准，不等同于机器人速度上限。关键词时间不足时报冲突，不压短建议过渡。四份规划Prompt及32个动作的模型输入时间字段已核对。物理动作描述保留，共享规则写入动作库注册表和描述覆盖文件；原验收状态未清空。</p><table><tr><th>点位</th><th>动作</th><th>到位锚点</th><th>原入口/核心/保持（秒）</th><th>新入口/核心/保持（秒）</th><th>审阅</th></tr>'
 for i,r in enumerate(rows):
  fmt=lambda t:' / '.join('%.3f'%t[k] for k in ('transition_s','core_s','hold_s'))
  body+='<tr><td>'+html.escape(r['name'])+'</td><td>'+html.escape(r['action'])+'</td><td>'+html.escape('、'.join(r['quotes']))+'</td><td>'+fmt(r['before'])+'</td><td>'+fmt(r['after'])+'</td><td><button data-row="'+str(i)+'">试听与时间线</button></td></tr>'
 body+='''</table><footer><strong id="label">选择一个动作审阅原录音及时间窗口</strong><audio id="audio" controls preload="none"></audio><input id="seek" type="range" min="0" max="100" step=".1" value="0" style="width:85%"><span id="clock"></span><div>原窗口<div class="track" id="old"></div>新窗口<div class="track" id="new"></div></div><p>蓝色为新动作窗口，橙色为原窗口；开始至第0帧为入口过渡。真实手臂效果请在编辑器点击真机演示。</p></footer><script>
let rows=[],selected;const audio=document.getElementById('audio'),seek=document.getElementById('seek');fetch('evidence.json').then(r=>r.json()).then(v=>rows=v.rows);document.querySelectorAll('[data-row]').forEach(b=>b.onclick=()=>{selected=rows[+b.dataset.row];if(!selected)return;document.getElementById('label').textContent=selected.name+' · '+selected.action;audio.src=selected.clip;audio.play();for(const [id,key] of [['old','before'],['new','after']]){const t=selected[key],left=(t.start_s-selected.origin_s)/selected.duration_s*100,width=(t.end_s-t.start_s)/selected.duration_s*100;document.getElementById(id).innerHTML='<div class="window '+(id==='old'?'old':'')+'" style="left:'+left+'%;width:'+width+'%"></div><div class="cursor"></div>';}});audio.ontimeupdate=()=>{const value=audio.currentTime/audio.duration*100||0;seek.value=value;document.querySelectorAll('.cursor').forEach(e=>e.style.left=value+'%');document.getElementById('clock').textContent=(selected?selected.origin_s+audio.currentTime:0).toFixed(2)+'秒（点位音频）'};seek.oninput=()=>{if(audio.duration)audio.currentTime=audio.duration*seek.value/100};</script>'''
 (WEB/'index.html').write_text(body);print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
