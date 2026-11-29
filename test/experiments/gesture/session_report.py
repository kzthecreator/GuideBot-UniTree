"""Build the answer-me-with-html draft from captured session timeline evidence."""
import argparse
import json
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fixture',type=Path,default=Path.home()/'.local/state/guidebot/experiments/wo5jq702-stream')
root=parser.parse_args().fixture
fixture=json.loads((root/'fixture.json').read_text())
timeline=json.loads((root/'timeline/timeline-data.json').read_text())
events=[json.loads(l) for l in (Path(fixture['source'])/'events.jsonl').read_text().splitlines()]
lines=['---','title: 实机四轮对话的流式回放与动作时间轴','template: doc','lang: zh','---',
'四轮原始回复已保存，后续实验可复用，不必调用StepFun。',
'默认离线回放复现5个下发、7个跳过。',
'## A 数据与时间基准',
'137条文本增量保留原文与顺序；300个音频分片保留到达节奏。',
'录音是经过增益处理的16kHz扬声器参考，非原始24kHz网络包。',
'四轮GPU标点窗重算均完整，未出现告警。',
'每轮以首次播放事件为0秒；负数表示播放前。',
'蓝条表示DeepSeek请求，黑菱形表示完整动作对象可用。',
'绿条是已下发动作的计划轨迹，红虚线是未执行计划。',
'黑竖线为入口结束，紫点为关键帧目标，橙色为冲突。',
'播放行显示估计语音范围及对齐后的句段。',
'下发成功与预计播完不代表实测关节或DAC反馈。']
reasons={'executed':'已下发','intent_outside_playback_window':'负起点拒绝','semantic_plan_late_or_busy':'迟到拒绝','semantic_window_conflict':'冲突拒绝'}
for letter,r,source in zip('BCDE',timeline['responses'],fixture['responses']):
 lines += ['## %s 第%d轮时间轴'%(letter,r['number']),r['text'].replace('\n',' '),'',
           '![第%d轮：文本、DeepSeek请求、动作与冲突时间轴](%s)'%(r['number'],r['image'])]
 es=[e for e in events if e.get('response_id')==source['response_id']]
 for kind,label in [('response.audio_transcript.delta','文本增量'),('response.audio.delta','音频分片')]:
  times=[e['elapsed']-source['playback_elapsed'] for e in es if e['type']==kind]
  lines+=['%s到达范围：%.3f～%.3f秒。'%(label,min(times),max(times))]
 lines+=['语音长度：%.3f秒。'%r['duration'],'',
         '| 请求 | 开始 | 首个动作可用 | 整批收到 | 原文输入 |','|---|---:|---:|---:|---|']
 for request in r['requests']:
  first='空动作' if request['first_action'] is None else '%.3f'%request['first_action']
  lines+=['| Q%d | %.3f | %s | %.3f | %s |'%(request['id'],request['start'],first,request['end'],request['text'].replace('\n',' '))]
 lines+=['','| 动作 | 对象可用 | 计划起止 | 关键帧目标 | 实际下发 | 结果 |',
         '|---|---:|---|---|---:|---|']
 for action in r['actions']:
  t=action['timing'];target=' / '.join('f%d@%.3f'%(k['frame'],k['time']) for k in action['targets'])
  submit='—' if action['submitted'] is None else '%.3f'%action['submitted']
  lines+=['| %s | %.3f | %.3f～%.3f | %s | %s | %s |'%(action['action'],action['returned'],t['start_s'],t['end_s'],target,submit,reasons[action['status']])]
 if r['overlaps']:
  lines+=['','冲突包含0.1秒截止余量：']
  for overlap in r['overlaps']:
   lines+=['- %s 与 %s：%.3f～%.3f秒。'%(overlap['action'],overlap['with_action'],overlap['start'],overlap['end'])]
 if r['number']==1:lines+=['','尾句“有什么可以帮你的吗？”仅9个有效字，未送模型。']
 if r['number']==4:lines+=['','Q11～Q13返回空动作，解释了后半段静止。']
lines+=['## F 为什么actions目录有四个Prompt',
'当前两份正式模板，另两份只供来源协议对照。',
'它们不会在同一请求中全部拼接。','',
'| 文件 | 实际用途 | 是否正式运行 |',
'|---|---|---|',
'| prompt.md | 在线conversation与插话回复；纯原文引用，每批最多3条 | 是 |',
'| preplan_prompt.md | 导览播放前完整片段规划；最多100条 | 是，显式prepare --gestures时 |',
'| reference_stream_prompt.md | feature原来的units/时间锚点在线协议对照 | 否，实验工具调用 |',
'| reference_preplan_prompt.md | feature原来的全文结构化输入协议对照 | 否，实验工具调用 |','',
'两份正式Prompt都包含完整协议及示例，后台只追加动作库。',
'正式在线选择位于GuideBot/gesture/semantic_planner.py。',
'两份reference由Catalog.messages提供给来源实验规划器。',
'把对照模板放在用户编辑目录，确实容易混淆。',
'建议后续移入实验目录；本次只说明，未移动文件。',
'## G 复用这些回复做实验',
'所有命令均在仓库目录与GuideBot环境下执行。',
'默认命令不读取密钥、不联网、不出声、不连接机器人。',
'```bash',
'conda activate GuideBot',
'# 从保存的会话生成实验输入，录音与输出留在Git外',
'python test/experiments/gesture/replay_session.py prepare',
'# 快速虚拟时钟回放：复用动作候选和锚点',
'python test/experiments/gesture/replay_session.py replay',
'# 保留真实到达间隔；仍然不会播放声音',
'python test/experiments/gesture/replay_session.py replay --wall-clock',
'# 实际GPU标点窗：按原始节奏喂文本与PCM',
'python test/experiments/gesture/replay_session.py align',
'```',
'若要测试新Prompt，可显式调用动作模型：',
'```bash',
'# 仅调用DeepSeek动作API，StepFun仍为录制流',
'python test/experiments/gesture/replay_session.py plan',
'```',
'plan使用新规划结果和录制锚点，动作仅模拟执行。',
'本轮没有运行plan，也没有产生新的云模型请求。',
'固定输入源为stream_inputs，可供后续策略实验直接消费。',
'## H 证据边界',
'文本增量是历史原文，不是从最终文本均匀伪造。',
'音频按原始包长换算分片；不是原始base64网络包。',
'默认replay复用已解析动作，不复现DeepSeek原始SSE字节。',
'修改Prompt后须显式运行plan，才会得到新的动作选择。',
'已提交轨迹使用最后一次提交前的调度时间。',
'没有调度记录的拒绝候选，按最终锚点和资产重建。',
'这些重建窗口只用于解释，不冒充曾经执行。',
'冲突区间按完整轨迹与截止余量求交。',
'请求开始和收到都是客户端观测点，非服务端推理计时。',
'统一两种日志时钟的拟合偏差跨度为%.3f毫秒。'%timeline['clock_mapping_spread_ms'],
'6项回放与规划器接线测试已通过。',
'生产音频、动作策略和Prompt文件均未修改。']
# Keep prose paragraphs within the skill's six-sentence limit.
spaced=[];count=0;code=False;front=False
for line in lines:
    if line=='---':front=not front
    if line.startswith('```'):code=not code
    plain=(line and not line.startswith(('#','|','```','![','- ')) and not code and not front)
    count=count+1 if plain else 0
    spaced.append(line)
    if count>=3:spaced.append('');count=0
(root/'timeline/report.md').write_text('\n'.join(spaced)+'\n')
print(root/'timeline/report.md')
