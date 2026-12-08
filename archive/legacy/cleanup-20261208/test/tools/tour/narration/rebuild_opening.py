"""Re-synthesize five opening sentences and refit existing authored gestures."""
import sys,json,io,wave,hashlib,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
import numpy as np
from scipy.signal import resample_poly
from GuideBot.conversation.knowledge import load_secret
from GuideBot.conversation.providers.stepfun.tts import StepFunTTS
from GuideBot.conversation.alignment.timestamps import MonotonicBackend,text_units
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.task.guide.gestures import validate_segment
from GuideBot.speech import settings
R=Path(__file__).resolve().parents[4]
def dump(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def main():
 path=R/'GuideBot/task/guide/config/motion_plans/point_0.json';old=json.loads(path.read_text());out=Path.home()/'.local/share/guidebot/tours/sources/opening-unified-female-v1';out.mkdir(parents=True,exist_ok=True)
 if not (out/'previous-plan.json').exists():dump(out/'previous-plan.json',old)
 else:old=json.loads((out/'previous-plan.json').read_text())
 cfg={k:v for k,v in settings().items() if k!='max_segment_chars'};client=StepFunTTS(load_secret());backend=MonotonicBackend(threads=2);catalog=Catalog();result=copy.deepcopy(old);result['segments']=[];pieces=[];offset=0;globalstamps=[]
 try:
  for i,seg in enumerate(old['segments']):
   text=seg['prepared']['text'];raw=out/f'sentence-{i+1}.wav'; stamp=out/f'sentence-{i+1}.timestamps.json'
   if not raw.exists():raw.write_bytes(client.synthesize(text,cfg))
   with wave.open(str(raw),'rb') as w:assert w.getframerate()==24000 and w.getnchannels()==1 and w.getsampwidth()==2;pcm=w.readframes(w.getnframes())
   if stamp.exists():rows=json.loads(stamp.read_text())
   else:
    x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768;x=resample_poly(x,2,3);p16=np.rint(np.clip(x,-1,32767/32768)*32768).astype('<i2').tobytes();rows,_=backend.align(p16,text_units(text),True);dump(stamp,rows)
   prepared=copy.deepcopy(seg['prepared']);anchors=prepared['anchors']
   assert len(rows)==len(anchors)
   for a,t in zip(anchors,rows):assert a['text']==t['text'];a['start']=t['start']
   # Shift the whole sentence; never insert silence within its spoken PCM.
   initial=[compile_intent(catalog.assets[p['action']],p['keyframes'],{a['index']:a for a in anchors},p['hold_s'],allow_negative_start=True) for p in prepared['plans']]
   needed=max([0.]+[-t['start_s'] for t in initial])
   samples=int(np.ceil((needed+.02)*24000)) if needed>0 else 0
   shift=samples/24000
   pcm=bytes(samples*2)+pcm
   for a in anchors:a['start']+=shift
   for t in rows:t['start']+=shift;t['end']+=shift
   insertions=[dict(at_s=0.,duration_s=shift)] if shift else []
   end=0.
   for plan in prepared['plans']:
    timing=compile_intent(catalog.assets[plan['action']],plan['keyframes'],{a['index']:a for a in anchors},plan['hold_s'])
    if timing['start_s']<end-1e-6:raise ValueError('Sentence gestures overlap; cannot repair by interrupting speech')
    end=timing['deadline_s']
   duration=len(pcm)/48000;suffix=max(.1,end-duration+.02);pcm+=bytes(round(suffix*24000)*2);duration=len(pcm)/48000;validate_segment(prepared,catalog,duration)
   result['segments'].append(dict(start_s=offset,end_s=offset+duration,prefix_s=0.,suffix_s=0.,prepared=prepared));pieces.append(pcm)
   for t in rows:z=dict(t);z['start']+=offset;z['end']+=offset;z['text_offset']+=sum(len(s['prepared']['text']) for s in old['segments'][:i]);globalstamps.append(z)
   print('READY',i+1,round(duration,3),'silence',insertions,flush=True);offset+=duration
 finally:client.close()
 audio=out/'audio.wav'
 with wave.open(str(audio),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b''.join(pieces))
 result['source_audio']=str(audio);result['source_sha256']=hashlib.sha256(audio.read_bytes()).hexdigest();result['speech_settings']=cfg;result['motion_snapshot']={n:{k:catalog.assets[n]['metadata'][k] for k in ('sha256','version')} for n in {p['action'] for s in result['segments'] for p in s['prepared']['plans']}};result['notes']=['统一jingdiannvsheng女声、speed=1.0；五句原文和六次动作保持，重新合成及时间对齐。','静音仅用于动作准备与完整轨迹占用，音频内容不变。','字级时间戳为本地FunASR估计，尚需试听及实机验收。'];dump(out/'timestamps.json',dict(text=old['text'],duration_seconds=offset,timestamps=globalstamps));dump(out/'manifest.json',dict(status='complete',speech=cfg,duration_seconds=offset,source_sha256=result['source_sha256']));dump(path,result);print('COMPLETE',offset,flush=True)
if __name__=='__main__':main()
