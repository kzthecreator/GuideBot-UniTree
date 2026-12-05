"""Read-only speech pace evidence from an actual completed conversation."""
import argparse,collections,html,json,re,wave
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--session',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();source=args.session;out=args.output;out.mkdir(parents=True,exist_ok=True)
 result=json.loads((source/'result.json').read_text());events=[json.loads(s) for s in (source/'events.jsonl').read_text().splitlines()];index=[json.loads(s) for s in (source/'audio-index.jsonl').read_text().splitlines()]
 with wave.open(str(source/'speaker-16k.wav'),'rb') as w:params=w.getparams();pcm=w.readframes(w.getnframes())
 rows=[]
 for i,rid in enumerate(dict.fromkeys(e.get('response_id') for e in events if e.get('type')=='client.reply-text'),1):
  es=[e for e in events if e.get('response_id')==rid];text=next(e['message'].split('：',1)[1] for e in es if e['type']=='client.reply-text');chunks=[e for e in es if e['type']=='playback.chunk_submitted'];start=next(e['elapsed'] for e in es if e['type']=='client.playback.started');end=next(e['elapsed'] for e in es if e['type']=='client.playback.drained_estimated')
  parts=[e for e in index if e.get('track')=='speaker' and e.get('response_id')==rid];size=params.sampwidth*params.nchannels;audio=b''.join(pcm[e['sample_offset']*size:(e['sample_offset']+e['samples'])*size] for e in parts);duration=len(audio)/(params.framerate*size)
  cloud=sum(e['audio_bytes'] for e in es if e['type']=='response.audio.delta')/(result['cloud_rate']*2)
  assert abs(duration-cloud)<.001
  clip='response-%d.wav'%i
  with wave.open(str(out/clip),'wb') as w:w.setparams(params);w.writeframes(audio)
  rows.append(dict(response_id=rid,text=text,text_chars=len(text),chinese_chars=len(re.findall(r'[\u4e00-\u9fff]',text)),audio_seconds=duration,cloud_audio_seconds=cloud,estimated_playback_seconds=end-start,scheduling_gap_max_ms=max(e['scheduling_gap_ms'] for e in chunks),rpc_max_ms=max(e['rpc_ms'] for e in chunks),clip=clip,chunks=[dict(time_s=e['elapsed']-start,submitted_ms=e['submitted_ms'],gap_ms=e['scheduling_gap_ms']) for e in chunks]))
 evidence=dict(session_directory=str(source),model=result['model'],voice=result['session'].get('voice'),requested_speed=1.0,server_returned_speed=result['session'].get('speed'),rows=rows,note='Playback duration is software-estimated, not independent hardware measurement. Different texts are not a controlled voice-speed comparison.')
 (out/'evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2))
 body='<meta charset="utf-8"><title>实时对话语速诊断</title><style>body{max-width:1050px;margin:30px auto;padding:15px;font:17px/1.8 sans-serif}section{border:1px solid #ccd;padding:18px;margin:20px 0}audio{width:100%}pre{white-space:pre-wrap}.track{height:32px;background:#edf3ff;position:relative}.mark{position:absolute;border-left:1px solid #4677b1;height:32px}</style><h1>最近一次正式conversation：语速诊断</h1><p>实际模型：'+html.escape(evidence['model'])+'；音色：'+html.escape(evidence['voice'])+'。程序发送speed=1.0，服务端session回执未返回speed，不能据此确认语速参数生效。</p><p>两轮均无软件供音调度空隙；长回答源音频本身约63.54秒，未看到播放器主动拉长或等待动作的证据。播放时长为软件估计，不能代替实际机器人扬声器录音测量。</p><p><a href="evidence.json">统计与时间线数据</a> · <a href="https://platform.stepfun.com/docs/zh/api-reference/realtime/chat">官方Realtime参数文档</a></p>'
 for i,r in enumerate(rows,1):
  body+='<section><h2>第%d轮 · %.2f秒</h2><pre>%s</pre><audio controls preload="metadata" src="%s"></audio><p>%d个文本字符，其中%d个汉字；汉字/音频秒≈%.2f（未把数字、英文展开为音节）。软件估计播放%.3f秒；最大调度空隙%.3f毫秒，最大提交RPC耗时%.2f毫秒。</p><div class="track">'%(i,r['audio_seconds'],html.escape(r['text']),r['clip'],r['text_chars'],r['chinese_chars'],r['chinese_chars']/r['audio_seconds'],r['estimated_playback_seconds'],r['scheduling_gap_max_ms'],r['rpc_max_ms'])
  body+=''.join('<span class="mark" style="left:%.2f%%" title="%.3f秒：调度空隙%.3f毫秒"></span>'%(max(0,c['time_s'])/r['audio_seconds']*100,c['time_s'],c['gap_ms']) for c in r['chunks'])+'</div><p>时间线竖线为各次音频提交，播放器保留原回复。</p></section>'
 (out/'index.html').write_text(body)
 print('Report generated:',out)
if __name__=='__main__':main()
