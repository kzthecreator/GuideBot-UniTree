"""Explicit offline cloud smoke: same live protocol/DSP, no audio devices or motion.
Uses one previously recorded question (corrected first Enter ends question1),
then recorded room background. Saves replies to disk, never plays them.
"""
import argparse,asyncio,base64,json,sys,time,wave
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue,settings as credentials
from GuideBot.conversation.tts import settings as voice_settings,wav
from GuideBot.conversation.knowledge import read_conversation_prompt
from GuideBot.conversation.processing.frontend import Frontend
from GuideBot.conversation.processing.denoise import DEFAULT_MODEL
from websockets.asyncio.client import connect
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--readiness-only',action='store_true');a=p.parse_args();root=Path(a.state)
source=Path('/home/fk/.local/state/guidebot/experiments/questions-20261206-212353-bd8662')
info=json.loads((source/'session.json').read_text());end=info['annotations'][0]['start_sample']
with wave.open(str(source/'microphone-16k.wav')) as stream:
 pcm=stream.readframes(end);stream.setpos(max(0,stream.getnframes()-8000));background=stream.readframes(8000)
raw=pcm+background*30
frontend=Frontend(dict(denoise_model=str(DEFAULT_MODEL),listen_denoise=True,listen_agc=True),tour=False,wake=type('Wake',(),{'close':lambda s:None})())
frontend.set_mode('listen');prepared=[]
for offset in range(0,len(raw),640):prepared.extend(frontend.process(raw[offset:offset+640],time.monotonic()))
frontend.close()
async def run():
 cfg=voice_settings('qwen');auth=credentials();started=time.monotonic();events=[];audio=bytearray();first_input=None;first_reply=None
 socket=await connect(auth['url'],additional_headers={'Authorization':'Bearer '+auth['secret']},open_timeout=12,close_timeout=1,max_size=2**24)
 dialog=QwenDialogue(socket,secret=auth['secret'],turn_mode=cfg['turn_mode'],speech_rate=cfg['speech_rate'],enable_search=cfg['enable_search'])
 try:
  await dialog.initialize(read_conversation_prompt(provider='qwen',task='consultant'),cfg['voice'])
  cloud_ready=time.monotonic()-started
  # Simulated 2.8s announcement gate; never upload its speaker signal.
  await asyncio.sleep(max(0,2.8-(time.monotonic()-started)))
  await dialog.send(json.dumps({'type':'input_audio_unmute.commit'}))
  async def receive():
   nonlocal first_reply
   while True:
    e=json.loads(await dialog.recv());kind=e['type']
    if kind=='error':raise RuntimeError('Qwen returned an error (see sanitized protocol trace)')
    if kind in {'response.audio.delta','response.output_audio.delta'}:
     if first_reply is None:first_reply=time.monotonic()-started
     audio.extend(base64.b64decode(e['delta']))
    else:events.append(dict(seconds=time.monotonic()-started,event=dialog.redact(e)))
    if kind in {'response.done','response.output_audio.done'}:return
  receiving=asyncio.create_task(receive())
  upload_started=time.monotonic();sent=0
  for frame in prepared:
   if first_reply is not None or receiving.done():break
   await asyncio.sleep(max(0,upload_started+sent/32000-time.monotonic()))
   await dialog.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(frame).decode())))
   sent+=len(frame)
   if first_input is None:first_input=time.monotonic()-started
   if a.readiness_only:break
  error=None
  if a.readiness_only:
   receiving.cancel();await asyncio.gather(receiving,return_exceptions=True)
  else:
   try:await asyncio.wait_for(receiving,30)
   except asyncio.TimeoutError:error='response_timeout'
   except Exception as exc:error=dialog.redact(type(exc).__name__+': '+str(exc))

  result=dict(readiness_only=a.readiness_only,error=error,cloud_ready_s=cloud_ready,announcement_s=2.8,first_uplink_s=first_input,first_reply_audio_s=first_reply,
              uploaded_bytes=sent,reply_bytes=len(audio),events=events,source=str(source),slice_samples=[0,end],no_physical_audio=True)
  (root/('qwen-arrival-readiness.json' if a.readiness_only else 'qwen-arrival-smoke.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
  (root/'qwen-arrival-reply.wav').write_bytes(wav(audio))
  print(json.dumps({k:v for k,v in result.items() if k!='events'},ensure_ascii=False))
  if not a.readiness_only and (error or not audio):raise RuntimeError('Cloud reply smoke failed; sanitized evidence saved')
 finally:await dialog.close()
asyncio.run(run())
