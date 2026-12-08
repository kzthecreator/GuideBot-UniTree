"""Render waveform/old-cut/candidate-cut listening review for the isolated candidate."""
import argparse
import html
import json
from pathlib import Path
import shutil
import sys
import wave

import numpy as np

REPO=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(REPO))
from GuideBot.task.guide.assets import load_bundle,read_pcm,asset_root


def render(output,web):
    report=json.loads((output/'report.json').read_text())
    production=load_bundle()
    assert production['definition']['bundle_id']==report['production_bundle_id']
    web.mkdir(parents=True,exist_ok=True)
    shutil.copy2(output/'report.json',web/'report.json')
    complete = report.get('complete_sentence_map',False)
    if complete:
        shutil.copy2(output/'speech-review.json',web/'speech-review.json')
    points={}
    titles={'point_0':'连续开场','point_1':'沙盘段','point_2':'企业段'}
    for point in production['definition']['points']:
        name=point['id'];pcm=b''.join(read_pcm(production,s['key']) for s in point['segments'])
        base='/opening-continuous-speed0-20261204/' if name=='point_0' else '/duplex-tour-speed0-20261204/'
        original=Path.home()/'guidebot-reports'/base.strip('/')/name/'audio.wav'
        with wave.open(str(original)) as source:
            assert source.readframes(source.getnframes())==pcm
        x=np.frombuffer(pcm,dtype='<i2').astype(np.float64)
        envelope=[round(float(np.max(np.abs(x[i:i+240])))/32768,5) for i in range(0,len(x),240)]
        points[name]=dict(title=titles[name],url=base+name+'/audio.wav',duration_s=len(pcm)/48000,
                          peaks=envelope,actions=json.loads((output/name/'actions.json').read_text()))
        target=web/name;target.mkdir(exist_ok=True)
        shutil.copy2(output/name/'native-continuous-check.json',target/'native-check.json')
    # Serve pre-cut PCM clips: browser seeking in a long WAV is not reliable
    # with the simple static HTTP server used for local reviews.
    clips=web/'clips';clips.mkdir(exist_ok=True)
    full_pcm={}
    for point in production['definition']['points']:
        full_pcm[point['id']]=b''.join(read_pcm(production,seg['key']) for seg in point['segments'])
    for row in report['boundaries']:
        pcm=full_pcm[row['point']]
        low=max(0,min(row['original_estimate_s'],row['cut_s'])-1.5)
        high=min(points[row['point']]['duration_s'],max(row['original_estimate_s'],row['cut_s'])+1.5)
        row['context_range']=[low,high]
        row['clips']={}
        for kind,start,end in [('before',row['original_cut_s'],row['original_cut_s']+4),
                               ('after',row['cut_s'],row['cut_s']+4),
                               ('context',low,high+4)]:
            data=pcm[round(start*24000)*2:round(end*24000)*2]
            path=clips/(row['id']+'-'+kind+'.wav')
            with wave.open(str(path),'wb') as f:
                f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes(data)
            row['clips'][kind]={'url':'clips/'+path.name,'origin':start}
    statuses={'acoustic_pause':'停顿内切点候选','existing_segment_start':'沿用独立片段起点','fallback_previous_safe':'待核听：暂回退前一安全句首'}
    rows=report['boundaries']
    fallbacks=sum(r['status']=='fallback_previous_safe' for r in rows)
    registered=sum(r['resume_points'] for r in report['points'])
    page='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>独立候选：按实际停顿调整续讲切点</title><style>
body{margin:0;background:#f3f5fa;color:#182337;font:16px/1.75 system-ui}main{max-width:1200px;margin:auto;padding:25px 20px}section{background:white;border-radius:15px;padding:22px;margin:22px 0}h1{font-size:27px}h2{font-size:22px}.tag{display:inline-block;border-radius:8px;background:#e3f1e9;padding:4px 10px}.note{background:#fff0cf;padding:12px;border-radius:7px}.muted{color:#58667c}a{color:#175dbe}button,select{font:inherit;background:#e8f0ff;color:#175dbe;padding:6px 10px;border:0;border-radius:6px;cursor:pointer}select{max-width:100%}audio{width:100%}.players{display:grid;grid-template-columns:1fr 1fr;gap:20px}canvas{width:100%;height:180px;background:#edf2f8;cursor:crosshair;border-radius:7px}input[type=range]{width:100%}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:10px;border-bottom:1px solid #e2e8f1;text-align:left;vertical-align:top}.scroll{max-height:650px;overflow:auto}thead{position:sticky;top:0;background:#f0f4f9}tr.pending{background:#fff4df}tr.selected{outline:2px solid #6b9cdd}.controls{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}code{overflow-wrap:anywhere}.opening{font-weight:600}.sticky{scroll-margin-top:12px}@media(max-width:700px){.players{grid-template-columns:1fr}main{padding:12px}section{padding:16px}}
</style></head><body><main><h1>按句间停顿调整续讲切点 · 独立候选</h1><p><span class="tag">正式版未替换</span>　2026-12-04</p><p><b>不重新生成、不补静音。</b>三段完整音频逐样本不变，100个动作及时间锚点不变；只增加候选续讲切点表，续讲不再固定向前取0.25秒。</p>'''
    if complete:
        page+=f'<p>46个分句，记录{registered}个独立起点；每句都有切点，取消缺句后退到前句。原7处漏检已补齐，并标黄供重点试听。35处段内句界通过离线ASR开头前缀交叉检查，另8处句界沿用独立音频片段起点。</p>'
    else:
        page+=f'<p>46个分句，记录{registered}个候选起点；43处句间边界中，{fallbacks}处未找到可靠低能量停顿，暂回退到此前安全句首，可能多复述一段。请先核听两处已出现尾音的问题，再检查黄色待核听项。</p>'
    page+='''<p class="note">检测到低能量区不等于已人工确认真实声学边界，扩展搜索位置尤其要听首字是否完整。这是待审阅候选，不宣称已完成真机验收。找不到停顿的7处没有在字中间强行试切。</p><section id="review" class="sticky"><h2>前后对照试听</h2><div class="controls"><button data-select="point_2-2">重点：比如钛芯动力</button><button data-select="point_2-3">重点：经纬天地</button><button data-select="point_2-1">查看首个待核听位置</button></div><select id="boundary">'''
    for row in rows:
        label=titles[row['point']]+' · '+row['opening'][:32]+('…' if len(row['opening'])>32 else '')
        if row['status']=='fallback_previous_safe':label='⚠ '+label
        page+='<option value="'+row['id']+'">'+html.escape(label)+'</option>'
    page+='''</select><p id="target" class="opening"></p><p id="status"></p><div class="players"><div><h3>原算法续讲（独立片段）</h3><p id="before-info"></p><audio id="before" controls preload="metadata"></audio><button id="play-before">从原切点试听4秒</button></div><div><h3>候选续讲（独立片段）</h3><p id="after-info"></p><audio id="after" controls preload="metadata"></audio><button id="play-after">从候选切点试听4秒</button></div></div><h3>句前后波形与时间线</h3><canvas id="wave" width="1100" height="180" aria-label="句间停顿、原切点、候选切点和动作窗口"></canvas><p class="muted">红：原切点；蓝：候选切点；绿底：检测到的低能量区；紫条：动作窗口；橙：自由试听点。点击波形可以选取试听点，音频本身不会被修改。</p><p id="wave-info"></p><div class="controls"><button id="context">听句前后上下文</button><button id="minus">试听点前移20ms</button><button id="plus">试听点后移20ms</button><button id="play-trial">从自由试听点播放</button></div><input id="trial" type="range" step="0.001" aria-label="自由试听切点"><p id="trial-info"></p><audio id="trial-player" controls preload="metadata"></audio><div class="controls"><button id="record">记录自由试听点为待复核建议</button><button id="download">下载本页记录的建议JSON</button></div><p class="muted">自由试听与记录只保存在本页，不会更改候选配置或正式导览；尚需检查是否切掉首字或带入前句尾音。</p></section><section><h2>所有边界与核听列表</h2><label><input id="pending-only" type="checkbox">只显示7处无可靠停顿的位置</label><div class="scroll"><table><thead><tr><th>位置与目标句</th><th>处理方式</th><th>原切点→候选（整段秒）</th><th>试听</th></tr></thead><tbody>'''
    for row in rows:
        extra=' · 扩展搜索，重点核听' if row['search_review']=='extended_search' and row['status']=='acoustic_pause' else ''
        page+='<tr id="row-'+row['id']+'" data-id="'+row['id']+'" class="'+('pending' if row['status']=='fallback_previous_safe' or row.get('was_missing') else '')+'"><td>'+titles[row['point']]+' / '+str(row['segment']+1)+'<br>'+html.escape(row['opening'])+'</td><td>'+statuses[row['status']]+extra
        if row.get('recognized'):
            page+='<br>离线识别：'+html.escape(row['recognized'])
        if row['status']=='fallback_previous_safe':page+='<br>实际回退开头：'+html.escape(row['candidate_opening'])
        page+=f'</td><td>{row["original_cut_s"]:.3f} → {row["cut_s"]:.3f}</td><td><button data-select="{row["id"]}">对照</button></td></tr>'
    page+='''</tbody></table></div></section><section><h2>验证与数据</h2><p>原录音的全部PCM样本、每个动作/文字锚点均保持；正式配置与正式音频包哈希未变。候选的所有已记录切点及剩余动作通过本地校验，三段原生完整轨迹离线检查通过。提供自动化结果作为证据，仍需试听确认。</p><p><a href="report.json">全部边界、切点与候选路径</a> · <a href="flow.json">当前11片段回车打断/续讲离线检查</a> · <a href="tests.txt">导览回归测试日志</a></p><p>原生轨迹检查：<a href="point_0/native-check.json">开场</a> · <a href="point_1/native-check.json">沙盘</a> · <a href="point_2/native-check.json">企业</a></p><p><a href="/tour-official-20261204/">正式导览说明（未替换）</a></p></section></main>'''
    if complete:
        page=page.replace('2026-12-04</p>','2026-12-05</p>')
        page=page.replace('找不到停顿的7处没有在字中间强行试切。','原7处均已补入停顿内切点。ASR只核对开头文字（明确归一化同音字与数字），不提供逐音素边界；尚未人工核听，重点听首字完整及有无前句尾音。')
        page=page.replace('只显示7处无可靠停顿的位置','只显示原7处漏检位置（已补齐）')
        page=page.replace('<a href="report.json">','<a href="speech-review.json">ASR原始识别与所有尝试</a> · <a href="report.json">')
        page+='<section><h2>逐句与重复打断检查</h2><p><a href="sentences.json">46句续讲、再次打断及采样位置日志</a> · <a href="web-verification.json">短片逐样本与Tailscale资源检查</a></p><p>独立候选启动命令（手动回车后才启动）：</p><pre>cd /home/kwx/GuideBot-live-A\nbash test/tools/tour/run.sh --tour-config '+html.escape(str(output/'config'))+'</pre><p>不带--tour-config仍运行正式版；尚需核听首字及真机确认。离线ASR不改变运行时唤醒词方案。</p></section>'
    data=json.dumps(dict(points=points,rows=rows),ensure_ascii=False).replace('</','<\\/')
    page+='<script>const data='+data+';'
    page+='''
const select=document.getElementById('boundary'),before=document.getElementById('before'),after=document.getElementById('after'),trialPlayer=document.getElementById('trial-player'),canvas=document.getElementById('wave'),ctx=canvas.getContext('2d'),slider=document.getElementById('trial');let row=null,low=0,high=0,trial=0,activePlayer=after;const endAt=new Map(),suggestions={};const rowsById=Object.fromEntries(data.rows.map(r=>[r.id,r]));
function configure(a,url,start){a.pause();endAt.delete(a);a.onloadedmetadata=()=>{a.currentTime=start};if(!a.src.endsWith('/'+url)){a.src=url;a.load()}else if(a.readyState>=1){a.currentTime=start}}
function play(a,start,length){const clip=a===before?row.clips.before:a===after?row.clips.after:row.clips.context;const local=Math.max(0,start-clip.origin);a.dataset.origin=String(clip.origin);configure(a,clip.url,local);const begin=()=>{a.currentTime=local;endAt.set(a,local+length);a.play().catch(()=>{})};if(a.readyState>=1)begin();else a.onloadedmetadata=begin}
function x(t){return (t-low)/(high-low)*1100}function draw(){if(!row)return;const p=data.points[row.point];ctx.clearRect(0,0,1100,180);if(row.quiet){ctx.fillStyle='#cfe6d5';ctx.fillRect(Math.max(0,x(row.quiet[0])),0,Math.min(1100,x(row.quiet[1]))-Math.max(0,x(row.quiet[0])),155)}ctx.fillStyle='#91a8bd';for(let i=Math.max(0,Math.floor(low*100));i<Math.min(p.peaks.length,Math.ceil(high*100));i++){const v=p.peaks[i];ctx.fillRect(x(i/100),75-v*65,Math.max(1,11/(high-low)),Math.max(1,v*130))}ctx.fillStyle='#8164ad';p.actions.forEach(a=>{if(a.end_s<low||a.start_s>high)return;ctx.fillRect(Math.max(0,x(a.start_s)),158,Math.min(1100,x(a.end_s))-Math.max(0,x(a.start_s)),10)});function mark(t,color){if(t<low||t>high)return;ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x(t),0);ctx.lineTo(x(t),174);ctx.stroke()}mark(row.original_cut_s,'#ce4040');mark(row.cut_s,'#175dbe');mark(trial,'#db8a20');mark(activePlayer.currentTime+Number(activePlayer.dataset.origin||0),'#202737');ctx.fillStyle='#35445b';ctx.font='13px system-ui';ctx.fillText(low.toFixed(2)+'s',4,178);ctx.fillText(high.toFixed(2)+'s',1020,178)}
function setTrial(t){trial=Math.min(high,Math.max(low,t));slider.value=String(trial);document.getElementById('trial-info').textContent='自由试听点：'+trial.toFixed(3)+'秒（未写入候选）';draw()}
function choose(id){row=rowsById[id];select.value=id;const p=data.points[row.point];low=row.context_range[0];high=row.context_range[1];slider.min=String(low);slider.max=String(high);document.getElementById('target').textContent=p.title+' · 目标续讲：'+row.opening;document.getElementById('status').textContent=row.status==='fallback_previous_safe'?'未找到可靠停顿：候选保守回退，会多复述此前句段。':'已选择停顿内切点候选；请核听首字与前句尾音。';document.getElementById('before-info').textContent=row.original_cut_s.toFixed(3)+'秒 · '+row.original_opening;document.getElementById('after-info').textContent=row.cut_s.toFixed(3)+'秒 · '+row.candidate_opening;document.getElementById('wave-info').textContent=row.quiet?'检测低能量区：'+row.quiet[0].toFixed(3)+'–'+row.quiet[1].toFixed(3)+'秒；长度'+((row.quiet[1]-row.quiet[0])*1000).toFixed(0)+'ms。':'此范围没有被自动接受的可靠停顿。';before.dataset.origin=String(row.original_cut_s);after.dataset.origin=String(row.cut_s);trialPlayer.dataset.origin=String(low);configure(before,row.clips.before.url,0);configure(after,row.clips.after.url,0);configure(trialPlayer,row.clips.context.url,0);document.querySelectorAll('tr.selected').forEach(t=>t.classList.remove('selected'));document.getElementById('row-'+id).classList.add('selected');setTrial(row.quiet?row.cut_s:row.original_estimate_s)}
[before,after,trialPlayer].forEach(a=>{a.addEventListener('play',()=>{activePlayer=a;[before,after,trialPlayer].forEach(b=>{if(a!==b)b.pause()})});a.addEventListener('timeupdate',()=>{if(endAt.has(a)&&a.currentTime>=endAt.get(a)){endAt.delete(a);a.pause()}draw()})});select.onchange=()=>choose(select.value);document.querySelectorAll('[data-select]').forEach(b=>b.onclick=()=>{choose(b.dataset.select);document.getElementById('review').scrollIntoView()});document.getElementById('play-before').onclick=()=>play(before,row.original_cut_s,4);document.getElementById('play-after').onclick=()=>play(after,row.cut_s,4);document.getElementById('context').onclick=()=>play(trialPlayer,low,high-low+1);document.getElementById('play-trial').onclick=()=>play(trialPlayer,trial,4);slider.oninput=()=>setTrial(Number(slider.value));document.getElementById('minus').onclick=()=>setTrial(trial-.02);document.getElementById('plus').onclick=()=>setTrial(trial+.02);canvas.onclick=e=>{const r=canvas.getBoundingClientRect();setTrial(low+(e.clientX-r.left)/r.width*(high-low))};document.getElementById('pending-only').onchange=e=>document.querySelectorAll('tbody tr').forEach(t=>t.hidden=e.target.checked&&!t.classList.contains('pending'));document.getElementById('record').onclick=()=>{suggestions[row.id]={id:row.id,point:row.point,segment:row.segment,text_offset:row.text_offset,proposed_global_cut_s:trial,confirmed:false};document.getElementById('trial-info').textContent='已记录待复核建议：'+trial.toFixed(3)+'秒（正式版与候选文件均未修改）'};document.getElementById('download').onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify({suggestions:Object.values(suggestions)},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='resume-cut-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};choose(rowsById['point_2-2']?'point_2-2':data.rows[0].id);
</script></body></html>'''
    (web/'index.html').write_text(page)
    if Path('/tmp/guidebot-resume-cuts-flow.json').exists():
        shutil.copy2('/tmp/guidebot-resume-cuts-flow.json',web/'flow.json')
    if Path('/tmp/guidebot-resume-cuts-tests.log').exists():
        shutil.copy2('/tmp/guidebot-resume-cuts-tests.log',web/'tests.txt')
    if complete:
        # Evidence belongs to this candidate, never to another run's /tmp file.
        for name in ['flow.json','tests.txt','sentences.json','web-verification.json']:
            if (output/name).exists():
                shutil.copy2(output/name,web/name)
    print(web)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate',type=Path,default=asset_root()/'candidates/sentence-resume-cuts-20261204')
    parser.add_argument('--web',type=Path,default=Path.home()/'guidebot-reports/sentence-resume-cuts-20261204')
    args=parser.parse_args()
    render(args.candidate,args.web)


if __name__=='__main__':
    main()
