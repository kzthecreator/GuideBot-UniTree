"""Offline comparison of legacy timing and independent core-only candidate."""
import os,sys,json,html
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.actions import core_timing
WEB=Path('/home/kwx/guidebot-reports/core-timing-v2');WEB.mkdir(parents=True,exist_ok=True)
def main():
 cat=Catalog();rows=[]
 for pid in ('point_0','point_1','point_2'):
  p=json.loads((ROOT/'GuideBot/task/guide/config/motion_plans'/(pid+'.json')).read_text());offset=0
  for seg in p['segments']:
   a={x['index']:x for x in seg['prepared']['anchors']}
   for plan in seg['prepared']['plans']:
    core_timing.TRANSITION_S=1.;os.environ.pop('GUIDEBOT_MOTION_TIMING_POLICY',None);old=compile_intent(cat.assets[plan['action']],plan['keyframes'],a,plan.get('hold_s',0))
    core_timing.TRANSITION_S=.5;os.environ['GUIDEBOT_MOTION_TIMING_POLICY']='core_v2';new=compile_intent(cat.assets[plan['action']],plan['keyframes'],a,plan.get('hold_s',0))
    asset=cat.assets[plan['action']];weights=asset['metadata'].get('timing_profile',{}).get('frame_weights') or [b-a for a,b in zip(asset['metadata']['keyframe_times_ms'],asset['metadata']['keyframe_times_ms'][1:])]
    old_frames=[old['core_s']*w/sum(weights) for w in weights] if weights else []
    rows.append(dict(old_frame_durations_s=old_frames,point=pid,action=plan['action'],quote=' / '.join(a[k['unit']]['text'] for k in plan['keyframes']),old={k:round(old[k]+(seg['start_s'] if k in ('start_s','end_s') else 0),4) for k in ('start_s','core_s','hold_s','end_s')},new={k:round(new[k]+(seg['start_s'] if k in ('start_s','end_s') else 0),4) for k in ('start_s','core_s','hold_s','end_s')},frame_durations_s=new['frame_durations_s']))
 def differs(r):return r['old']!=r['new'] or [round(x,4) for x in r['old_frame_durations_s']]!=[round(x,4) for x in r['frame_durations_s']]
 changed=sum(differs(r) for r in rows)
 page='<meta charset="utf-8"><title>核心时长与独立帧锚点候选对照</title><style>body{font:16px/1.8 sans-serif;margin:30px}table{border-collapse:collapse}td,th{padding:9px;border:1px solid #ccc}tr.changed{background:#fff0cc}</style><h1>核心时长与独立帧锚点候选</h1><p>固定入口0.5秒；验收帧间等分；验收0.5秒回中性、不附加末帧保持；核心总时长不低于验收下限；多个帧可分别对齐关键词。正式导览配置、录音和库元数据未迁移，本页比较当前配置在两种算法下的结果。</p><p><a href="http://100.101.36.77:8781/">动作库验收网页</a> · <a href="http://100.101.36.77:8780/">导览编辑与真机演示</a> · <a href="comparison.json">下载对照JSON</a></p><p>共%d动作，%d个时间记录改变。22分段演示包通过原生离线及演示加载检查。未为本次验证启动真机；无浏览器点击自动化验收。</p><table><tr><th>点位</th><th>动作</th><th>锚点</th><th>旧开始/核心/保持/结束（秒）</th><th>新开始/核心/保持/结束（秒）</th><th>新帧间时长（秒）</th></tr>'%(len(rows),changed)
 for r in rows:page+='<tr class="%s">%s</tr>'%('changed' if differs(r) else '', ''.join('<td>'+html.escape(str(v))+'</td>' for v in [r['point'],r['action'],r['quote'],list(r['old'].values()),list(r['new'].values()),r['frame_durations_s']]))
 (WEB/'index.html').write_text(page+'</table>');(WEB/'comparison.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print(len(rows),'actions;',changed,'changed')
if __name__=='__main__':main()
