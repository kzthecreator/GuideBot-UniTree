"""API-only real-time 20-question matrix. End labels never control submission."""
import argparse
import asyncio
import base64
from contextlib import asynccontextmanager
from datetime import datetime
import json
import hashlib
import os
from pathlib import Path
import sys
import threading
import time
import wave

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(REPO))
from GuideBot.conversation.providers.doubao.session import DoubaoSession, settings as doubao_settings
from GuideBot.conversation.providers.stepfun.session import StepFunDialogue, URL
from GuideBot.conversation.knowledge import load_secret, read_conversation_prompt
from GuideBot.conversation.processing.agc2 import AGC2
from GuideBot.conversation.processing.endpoint import SpeechEndpoint
from GuideBot.conversation.providers.stepfun.search import search
from websockets.asyncio.client import connect


class Pipeline:
    def __init__(self, mode, *, agc=True):
        self.mode=mode;self.denoise=None;self.agc=AGC2() if agc else None;self.pending=bytearray()
        self.compute_s=0.;self.input_samples=0;self.output_samples=0
        if mode=='dpdfnet':
            from GuideBot.conversation.processing.denoise import DPDFNet
            self.denoise=DPDFNet()
        elif mode=='gtcrn':
            import sherpa_onnx
            c=sherpa_onnx.OnlineSpeechDenoiserConfig()
            c.model.gtcrn.model=str(Path.home()/'.local/share/guidebot/deps/GTCRN/gtcrn_simple.onnx')
            c.model.num_threads=1;c.model.provider='cpu'
            self.denoise=sherpa_onnx.OnlineSpeechDenoiser(c)

    def process(self, raw):
        started=time.monotonic();self.input_samples+=len(raw)
        if self.mode=='gtcrn':
            result=self.denoise.run(raw.astype(np.float32)/32768,16000)
            pcm=np.clip(np.rint(np.asarray(result.samples)*32768),-32768,32767).astype('<i2').tobytes()
        elif self.mode=='dpdfnet':pcm=self.denoise.process(raw).tobytes()
        else:pcm=raw.astype('<i2',copy=False).tobytes()
        result=self.agc.process(pcm) if self.agc else pcm
        self.output_samples+=len(result)//2;self.compute_s+=time.monotonic()-started
        self.pending.extend(result);frames=[]
        while len(self.pending)>=640:
            frames.append(bytes(self.pending[:640]));del self.pending[:640]
        return frames

    def close(self):
        if self.agc:self.agc.close()
        return dict(mode=self.mode,input_samples=self.input_samples,output_samples=self.output_samples,
                    pending_samples=len(self.pending)//2,compute_s=self.compute_s,
                    agc_stats=self.agc.stats if self.agc else None,flush_used=False)


class CachedPipeline:
    """Replay causal per-input-frame emissions, never a future slice of output."""
    def __init__(self,path):
        self.meta=json.loads((path/'pipeline.json').read_text())
        self.ticks=json.loads((path/'ticks.json').read_text())
        self.pcm=(path/'emitted-pcm16.bin').read_bytes()
        self.tick=0;self.offset=0;self.last_compute_s=0.

    def check_source(self,track):
        if hashlib.sha256(track.astype('<i2').tobytes()).hexdigest()!=self.meta['input_sha256']:
            raise ValueError('Cached DSP input does not match the recording and background tail')

    def process(self,raw):
        row=self.ticks[self.tick];self.tick+=1
        if row['input_samples']!=len(raw):raise ValueError('Cached DSP input frame mismatch')
        self.last_compute_s=row['compute_s'];out=[]
        for _ in range(row['emitted_frames']):
            out.append(self.pcm[self.offset:self.offset+640]);self.offset+=640
        return out

    def close(self):
        return dict(self.meta,causal_cache=True,replayed_ticks=self.tick,
                    all_ticks_replayed=self.tick==len(self.ticks))


def endpoint():
    # Same classifier/model as live input; only the requested silence threshold differs.
    from GuideBot.conversation.processing.endpoint import SpeechEndpoint
    return SpeechEndpoint(silence_s=1., max_speech_s=600)


def wave_write(path,pcm,rate=24000):
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,rate,0,'NONE',''));f.writeframes(pcm)


@asynccontextmanager
async def cloud(provider,force,instructions,trace,wire):
    if provider=='qwen':
        from GuideBot.conversation.providers.qwen.protocol import QwenDialogue, settings as qwen_settings
        cfg=qwen_settings()
        async with connect(cfg['url'],additional_headers={'Authorization':'Bearer '+cfg['secret']},open_timeout=15,close_timeout=1,max_size=2**24) as ws:
            d=QwenDialogue(ws,trace=trace,wire=wire,secret=cfg['secret'],turn_mode=None if force else 'smart_turn_v2',speech_rate=1.,enable_search=True)
            await asyncio.wait_for(d.initialize(instructions,cfg['voice']),15)
            yield d,json.loads
    elif provider=='stepfun':
        key=load_secret()
        async def lookup(query):return await asyncio.get_running_loop().run_in_executor(None,search,key,query)
        async with connect(URL,additional_headers={'Authorization':'Bearer '+key},open_timeout=15,close_timeout=1,max_size=2**24) as ws:
            d=StepFunDialogue(ws,force_submit=force,search=lookup,trace=trace,wire=wire)
            await asyncio.wait_for(d.initialize(instructions,'jingdiannvsheng',4999),15)
            yield d,lambda x:json.loads(x)
    else:
        cfg=doubao_settings();cfg['instructions']=instructions
        s=DoubaoSession.__new__(DoubaoSession);s.secret=cfg['secret'];s.provider_options=cfg
        s.instructions=instructions;s.dialog_id=None;s.stopping=threading.Event()
        s.report=lambda stage,message,**fields:trace(stage,message=message,**fields)
        async with s._connected_dialog() as ws:yield ws,s._decode


class Replay:
    eof_wait_s = 30
    def __init__(self,source,out,provider,noise,force,cache=None,agc=True):
        self.source=source;self.out=out;out.mkdir(parents=True,exist_ok=False,mode=0o700)
        self.meta=json.loads((source/'session.json').read_text());self.questions=self.meta['annotations']
        self.provider,self.noise,self.force=provider,noise,force
        self.agc_enabled=agc
        if cache and not agc:raise ValueError("AGC-enabled caches cannot be used with --no-agc")
        self.started=time.monotonic();self.events=[];self.rounds=[];self.marker_walls={};self.timings=[]
        self.cursor=0;self.paused=False;self.current=None;self.error=None;self.stop=False
        self.round_start=0;self.pause_at=None;self.last_done=0.;self.pending=bytearray()
        self.vad=endpoint() if force else None
        self.pipe=CachedPipeline(cache) if cache else (Pipeline(noise) if agc else Pipeline(noise,agc=False))
        path=Path(self.meta.get('audio_path') or source/'microphone-16k.wav')
        with wave.open(str(path)) as f:self.raw=np.frombuffer(f.readframes(f.getnframes()),'<i2').copy()
        # First 2 seconds precede the first question (offline ASR checked); no end labels used.
        self.background=self.raw[:32000].copy()
        self.track=np.concatenate([self.raw,np.tile(self.background,8)[:240000]])
        if cache:self.pipe.check_source(self.track)
        self.upload=wave.open(str(out/'uploaded-16k.wav'),'wb');self.upload.setparams((1,2,16000,0,'NONE',''))
        self.wire=wave.open(str(out/'uploaded-wire.wav'),'wb');self.wire.setparams((1,2,24000 if provider=='stepfun' else 16000,0,'NONE',''))
        self.journal=(out/'events.jsonl').open('w')
        prompt=source/'prompt-snapshot.md'
        if not prompt.is_file():prompt=Path(self.meta.get('source_directory',source))/'prompt-snapshot.md'
        self.instructions=prompt.read_text() if prompt.is_file() else read_conversation_prompt()
        self.instructions+='\n当前北京时间日期为2026年12月6日。实时问题请先联网核对，不要编造来源、时间或内部审批信息。'

    def trace(self,kind,**fields):
        r=dict(type=kind,wall=time.monotonic()-self.started,source_sample=self.cursor,**fields)
        self.events.append(r);self.journal.write(json.dumps(r,ensure_ascii=False)+'\n');self.journal.flush()

    def wire_pcm(self,pcm,*args):self.wire.writeframes(pcm)

    async def send(self,kind,**fields):
        await self.ws.send(json.dumps(dict(type=kind,**fields),ensure_ascii=False))
        if kind!='input_audio_buffer.append':self.trace('client.'+kind)

    async def listen(self):
        self.current=None;self.round_start=self.cursor;self.pause_at=None
        if self.vad:self.vad.reset()
        await self.send('input_audio_unmute.commit')
        self.paused=False

    def ensure_round(self):
        if self.current is None:
            self.current=dict(id=len(self.rounds)+1,source_start=self.round_start,
                source_end=self.cursor,asr=[],text='',audio=bytearray(),first_audio_wall=None,
                first_text_wall=None,first_source_sample=self.cursor,response_ids=[],candidate_ids=[
                    q['id'] for q in self.questions if q['start_sample'] < self.cursor and q['end_sample'] > self.round_start])
            self.rounds.append(self.current)
        return self.current

    async def pause(self):
        if not self.paused:
            self.paused=True;self.pause_at=time.monotonic()
            await self.send('input_audio_mute.commit')

    def persist(self):
        rounds=[]
        for r in self.rounds:
            row={k:v for k,v in r.items() if k!='audio'}
            row['audio_samples']=len(r['audio'])//2;rounds.append(row)
        value=dict(provider=self.provider,denoise=self.noise,agc=self.agc_enabled,force_submit=self.force,
                   silence_s=1 if self.force else None,source=str(self.source),source_cursor=self.cursor,
                   tail_background_s=15,end_markers_used_for_submission=False,rounds=rounds,
                   marker_walls=self.marker_walls,error=self.error,complete=self.stop)
        (self.out/'results.json').write_text(json.dumps(value,ensure_ascii=False,indent=2))

    async def receive(self):
        while True:
            event=self.decode(await self.ws.recv());kind=event['type'];now=time.monotonic()-self.started
            if kind=='error':raise RuntimeError('Cloud error: '+str((event.get('error') or {}).get('code','unknown')))
            if kind!='response.output_audio.delta':
                self.trace('cloud.'+kind,**{k:event[k] for k in ['item_id','transcript','text','delta','response_id','pending_search'] if k in event})
            if kind=='conversation.item.input_audio_transcription.completed':
                item=event.get('item_id')
                # Late ASR belongs to its existing turn, never close newer input.
                known=next((r for r in self.rounds if item and item in r.get('item_ids',[])),None)
                r=known or self.ensure_round()
                r['asr'].append(event.get('transcript') or event.get('text',''))
                if known is None:
                    r.setdefault('item_ids',[]).append(item)
                    if self.provider!='qwen':await self.pause()
            if kind=='input_audio_buffer.committed':
                r=self.ensure_round();r.setdefault('item_ids',[]).append(event.get('item_id'))
                if self.provider in ('stepfun','qwen'):await self.pause()
            if kind=='response.created' and self.provider=='qwen':
                r=self.ensure_round()
                if event.get('response_id') not in r['response_ids']:r['response_ids'].append(event.get('response_id'))
                await self.pause()
            if kind=='response.function_call_arguments.done':
                self.ensure_round();self.pause_at=time.monotonic();await self.pause()
            if kind in ['response.output_audio.delta','response.output_text.delta','response.output_text.done']:
                data=event.get('delta') or event.get('text')
                if not data:continue
                r=self.ensure_round();await self.pause()
                rid=event.get('response_id')
                if rid and rid not in r['response_ids']:r['response_ids'].append(rid)
                if kind=='response.output_audio.delta':
                    r['audio'].extend(base64.b64decode(data))
                    if r['first_audio_wall'] is None:r['first_audio_wall']=now
                else:
                    if r['first_text_wall'] is None:r['first_text_wall']=now
                    if kind.endswith('.done'):r['text']=event.get('text') or r['text']
                    else:r['text']+=event.get('delta','')
            if kind in ['response.output_audio.done','response.done'] and self.current is not None:
                r=self.current;r['done_wall']=now;r['source_end']=self.cursor
                wave_write(self.out/('reply-%02d-24k.wav'%r['id']),r['audio'])
                self.persist();self.last_done=time.monotonic()
                await self.listen()

    async def play(self):
        tick=time.monotonic()
        while self.cursor<len(self.track):
            if self.receiver.done():self.receiver.result();raise RuntimeError('Cloud receiver ended early')
            if self.paused:
                if self.pause_at and time.monotonic()-self.pause_at>90:
                    self.trace('client.reply_timeout');self.ensure_round()['timeout']=True
                    await self.listen()
                await asyncio.sleep(.01);tick=time.monotonic();continue
            if len(self.pending)>=640:
                pcm=bytes(self.pending[:640]);del self.pending[:640]
                await self.upload_frame(pcm)
                await asyncio.sleep(.02);tick=time.monotonic()
                continue
            await asyncio.sleep(max(0,tick-time.monotonic()))
            if self.paused:continue
            start=self.cursor;raw=self.track[start:start+320];self.cursor+=len(raw)
            now=time.monotonic()-self.started
            # Labels measure latency only. They never enter a stop/commit branch.
            for q in self.questions:
                for field in ['start_sample','end_sample']:
                    key='{}_{}'.format(q['id'],field)
                    if start<=q[field]<self.cursor and key not in self.marker_walls:
                        self.marker_walls[key]=now+(q[field]-start)/16000
            frames=self.pipe.process(raw)
            if getattr(self.pipe,'last_compute_s',0):
                # Recorded single-pipeline compute duration, not free/zero-latency DSP.
                await asyncio.sleep(self.pipe.last_compute_s)
            for pcm in frames:
                if self.paused:
                    self.pending.extend(pcm);continue
                await self.upload_frame(pcm)
            tick+=len(raw)/16000
            self.timings.append(max(0,time.monotonic()-tick))
        self.trace('client.source_exhausted')
        deadline=time.monotonic()+self.eof_wait_s
        while time.monotonic()<deadline:
            if self.receiver.done():self.receiver.result()
            await asyncio.sleep(.05)
        self.stop=True

    async def upload_frame(self,pcm):
        await self.send('input_audio_buffer.append',audio=base64.b64encode(pcm).decode())
        self.upload.writeframes(pcm)
        if self.provider=='doubao':self.wire_pcm(pcm)
        if self.vad and self.vad.accept(pcm):
            r=self.ensure_round();r['commit_wall']=time.monotonic()-self.started
            await self.send('input_audio_buffer.commit');await self.pause()

    async def run(self):
        try:
            async with cloud(self.provider,self.force,self.instructions,self.trace,self.wire_pcm) as (self.ws,self.decode):
                await self.listen();self.receiver=asyncio.create_task(self.receive())
                try:await self.play()
                finally:
                    self.receiver.cancel();await asyncio.gather(self.receiver,return_exceptions=True)
        except Exception as e:
            self.error=type(e).__name__+': '+str(e)
            # Known secret values are never serialized in errors.
            from GuideBot.conversation.knowledge import load_environment
            load_environment()
            for name in ['STEP_SECRET','STEP_API_KEY','SEEDUPLEX_API_KEY','SEEDUPLEX_ACCESS_TOKEN','SEEDUPLEX_WEBSEARCH_API_KEY','QWEN_API_KEY']:
                value=os.getenv(name)
                if value:self.error=self.error.replace(value,'<REDACTED>')
        finally:
            stats=self.pipe.close();self.upload.close();self.wire.close()
            (self.out/'pipeline.json').write_text(json.dumps(dict(stats,lag_p95_s=float(np.percentile(self.timings,95)) if self.timings else None),ensure_ascii=False,indent=2))
            self.persist();self.journal.close()
        print(json.dumps(dict(condition=self.out.name,rounds=len(self.rounds),cursor_s=self.cursor/16000,error=self.error),ensure_ascii=False),flush=True)


async def main_async(args):
    gate=asyncio.Semaphore(args.parallel)
    async def one(provider,noise,force):
        name='{}-{}-{}-{}'.format(provider,noise,'noagc' if args.no_agc else 'agc','vad1s' if force else 'auto')
        if (args.output/name/'results.json').is_file():return
        async with gate:
            cache=args.cache_root/noise if args.cache_root else None
            r=Replay(args.source,args.output/name,provider,noise,force,cache=cache,agc=not args.no_agc)
            await r.run()
    jobs=[one(p,n,f) for n in args.noise for f in [False,True] for p in args.providers]
    await asyncio.gather(*jobs)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--providers',nargs='+',choices=['doubao','stepfun','qwen'],default=['doubao','stepfun'])
    p.add_argument('--noise',nargs='+',choices=['none','gtcrn','dpdfnet'],default=['none','gtcrn','dpdfnet'])
    p.add_argument('--no-agc',action='store_true',help='Bypass AGC; keep original PCM amplitude')
    p.add_argument('--parallel',type=int,default=4)
    p.add_argument('--cache-root',type=Path,help='Causal DSP cache with per-input-frame emission/compute timings')
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True,mode=0o700)
    asyncio.run(main_async(args))


if __name__=='__main__':main()
