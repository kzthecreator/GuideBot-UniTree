"""Generate point_2 review audio and estimated timestamps; never starts hardware."""
import json,sys,io,wave,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.conversation.knowledge import load_secret
from GuideBot.conversation.providers.stepfun.tts import StepFunTTS
from GuideBot.conversation.alignment.timestamps import MonotonicBackend,text_units
import numpy as np
from scipy.signal import resample_poly
import math
REPO=Path(__file__).resolve().parents[4]
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def main():
 plan=json.loads((REPO/'GuideBot/task/guide/config/review/point_2.review.json').read_text());out=Path.home()/'.local/share/guidebot/tours/sources/point-2-review-v1';out.mkdir(parents=True,exist_ok=True)
 settings={k:v for k,v in plan['speech_settings'].items() if k!='max_segment_chars'};tts=StepFunTTS(load_secret());backend=None;pcm_all=[];all_rows=[];offset=0.;segments=[]
 try:
  for seg in plan['segments']:
   stem=out/seg['id'];audio=stem.with_suffix('.wav');stamp=stem.with_suffix('.timestamps.json');cachekey=hashlib.sha256(json.dumps([seg['text'],settings],sort_keys=True,ensure_ascii=False).encode()).hexdigest();keyfile=stem.with_suffix('.key')
   if not audio.exists() or not keyfile.exists() or keyfile.read_text()!=cachekey:
    data=tts.synthesize(seg['text'],settings)
    with wave.open(io.BytesIO(data),'rb') as w:assert w.getnchannels()==1 and w.getsampwidth()==2 and w.getframerate()==24000
    audio.write_bytes(data);keyfile.write_text(cachekey)
   with wave.open(str(audio),'rb') as w:pcm=w.readframes(w.getnframes());rate=w.getframerate()
   duration=len(pcm)/(rate*2);pcm_all.append(pcm)
   if stamp.exists() and json.loads(stamp.read_text()).get('cache_key')==cachekey:rows=json.loads(stamp.read_text())['timestamps']
   else:
    if backend is None:backend=MonotonicBackend(threads=2)
    x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768;g=math.gcd(rate,16000);x=resample_poly(x,16000//g,rate//g);p16=np.rint(np.clip(x,-1,32767/32768)*32768).astype('<i2').tobytes();rows,_=backend.align(p16,text_units(seg['text']),final=True);dump(stamp,dict(cache_key=cachekey,text=seg['text'],duration_seconds=duration,timestamps=rows))
   for row in rows:
    z=dict(row);z['start']+=offset;z['end']+=offset;z['text_offset']+=seg['text_start'];z['segment_id']=seg['id'];all_rows.append(z)
   segments.append(dict(id=seg['id'],start_s=offset,end_s=offset+duration,duration_s=duration,audio=audio.name,timestamps=stamp.name));offset+=duration;print('READY',seg['id'],round(duration,2),'seconds',flush=True)
 finally:tts.close()
 with wave.open(str(out/'audio.wav'),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b''.join(pcm_all))
 dump(out/'timestamps.json',dict(text=plan['text'],duration_seconds=offset,timestamps=all_rows,segments=segments,note='FunASR boundaries estimated from supplied text; not transcript verification.'))
 dump(out/'manifest.json',dict(status='complete',speech=settings,text_sha256=plan['text_sha256'],duration_seconds=offset,segments=segments,physical_execution_verified=False))
 print('COMPLETE',out,round(offset,2),flush=True)
if __name__=='__main__':main()
