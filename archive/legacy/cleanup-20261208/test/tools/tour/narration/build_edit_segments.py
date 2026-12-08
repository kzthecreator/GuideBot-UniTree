"""Build review-only text sections and audio clips from current motion plans."""
import json, html, wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
WEB=Path('/home/kwx/guidebot-reports/action-segments-20261205'); WEB.mkdir(parents=True,exist_ok=True)
starts=[['各位领导','香洲创港中心坐落','同时，项目位于','项目总占地面积','针对初创型','针对高速成长型','除了完善的产业载体','第二，','第三，','第五，','香洲创港中心自','以上是香洲创港中心'],['各位领导','比如钛芯动力','华音（珠海）','这些企业能够安心发展','“一中心”党群服务中心','服务范围覆盖','“一站点”人大代表联络站','围绕“三个常态化”','“三平台”行政','人才服务上']]
titles=[['项目定位','区位优势','产业背景与联络站','规模与五类载体总述','孵化器与研发产业楼','办公楼、总部与生物医药','配套总述与人才公寓','产业邻里中心','酒店与会展中心','运动休闲设施','运营成果','总结与转场'],['企业墙与产业方向','三家企业展示','华音数字科技','服务体系总述','党群服务中心','服务范围与会议区','人大代表联络站','履职成果','三平台与行政服务','人才、金融服务与致谢']]
page=['<meta charset="utf-8"><title>导览动作分段审阅</title><style>body{max-width:1050px;margin:30px auto;font:17px/1.8 sans-serif}section{border:1px solid #ccc;padding:20px;margin:20px 0}audio{width:100%}nav a{margin:8px}pre{white-space:pre-wrap}</style><h1>导览动作分段审阅</h1><p>沙盘12段，企业墙10段。仅编辑审阅切分；原文、正式音频与动作计划保持。播放器为现有正式音频摘录，非机器人动作仿真。时间线显示动作文字锚点。</p><p>过渡标准：上一段末动作的实际姿态 → 本段首动作；本段末动作 → 下一段首动作。保留跨界动作准备和保持，不因切分自动归位。修改任一段后必须复核前后两处连接，并连播相邻三段；点位间以正式停驻/导航状态为准，不跨导航强行接续。</p>']
result={'purpose':'review_only','transition_policy':'修改段落必须以上一动作末姿态和下一动作起姿态为边界条件；复核准备时间、速度、保持与跨界轨迹，不在切点自动归位。','points':[]}
for pi in range(2):
 pid='point_'+str(pi+1); plan=json.loads((ROOT/'GuideBot/task/guide/config/motion_plans'/ (pid+'.json')).read_text()); text=plan['text']; offsets=[text.index(x) for x in starts[pi]]+[len(text)]
 anchors=[]; actions=[]; base=0
 for seg in plan['segments']:
  prep=seg['prepared']; aa=prep['anchors']
  for a in aa: anchors.append((base+a['text_offset'],seg['start_s']+a['start']))
  for a in prep['plans']:
   k=a['keyframes'][0]; an=next(x for x in aa if x['index']==k['unit']); actions.append({'action':a['action'],'offset':base+an['text_offset'],'time_s':seg['start_s']+an['start'],'keyframes':a['keyframes']})
  base+=len(prep['text'])
 assert base==len(text)
 actions.sort(key=lambda x:x['time_s'])
 with wave.open(plan['source_audio'],'rb') as w: params=w.getparams(); pcm=w.readframes(w.getnframes()); duration=params.nframes/params.framerate
 rows=[]; page.append('<h2>'+['沙盘前','企业墙前'][pi]+'</h2><nav>'+''.join('<a href="#%s_%02d">%02d %s</a>'%(pid,i+1,i+1,t) for i,t in enumerate(titles[pi]))+'</nav>')
 for i,(lo,hi) in enumerate(zip(offsets,offsets[1:])):
  sid='%s_%02d'%(pid,i+1); begin=0 if lo==0 else next(t for o,t in anchors if o>=lo); end=duration if hi==len(text) else next(t for o,t in anchors if o>=hi)
  own=[a for a in actions if lo<=a['offset']<hi]; prev=[a for a in actions if a['offset']<lo]; nxt=[a for a in actions if a['offset']>=hi]
  row=dict(id=sid,title=titles[pi][i],text_start=lo,text_end=hi,text=text[lo:hi],start_s=begin,end_s=end,actions=own,previous_action=prev[-1] if prev else None,next_action=nxt[0] if nxt else None,status='待修改',transition_review='待修改后核对前后动作实际姿态与完整轨迹')
  rows.append(row)
  with wave.open(str(WEB/(sid+'.wav')),'wb') as w: w.setparams(params); w.writeframes(pcm[round(begin*params.framerate)*params.sampwidth*params.nchannels:round(end*params.framerate)*params.sampwidth*params.nchannels])
  ctx=lambda a: (a['action']+' @ '+str(round(a['time_s'],2))+'秒') if a else '点位边界：按正式停驻/导航状态核对'
  page.append('<section id="%s"><h3>%02d · %s（%.1f秒）</h3><p>%s</p><audio controls preload="none" src="%s.wav"></audio><p>原音频时间：%.2f–%.2f秒</p><p>前动作：%s<br>后动作：%s</p><details open><summary>本段动作时间线（原音频秒数）</summary><ol>%s</ol></details><p>修改状态：待修改；过渡验收：待核对。审阅摘录边界按字级锚点，需试听确认首尾。</p></section>'%(sid,i+1,html.escape(row['title']),end-begin,html.escape(row['text']),sid,begin,end,ctx(row['previous_action']),ctx(row['next_action']),''.join('<li>%.2f秒 · %s · “%s”</li>'%(a['time_s'],a['action'],html.escape(text[a['offset']:a['offset']+12])) for a in own)))
 assert ''.join(r['text'] for r in rows)==text
 result['points'].append(dict(point_id=pid,segments=rows))
path=ROOT/'GuideBot/task/guide/config/review/edit_segments.json'; path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); (WEB/'segments.json').write_text(path.read_text()); (WEB/'index.html').write_text(''.join(page)+'<p><a href="segments.json">下载完整分段与动作上下文</a></p>')
print('Verified full text coverage; generated 22 sections and audio clips:',WEB)
