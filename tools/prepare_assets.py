#!/usr/bin/env python3
"""Incrementally prepare scene recordings; --check never calls paid APIs."""
import argparse
import audioop
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from GuideBot.configuration import REPO


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic(path, data):
    temporary = path.with_name('.' + path.name + '.pending')
    temporary.write_bytes(data)
    temporary.replace(path)


def save(path, value):
    atomic(path,(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())


def prepare(path, provider, check=False, rebuild=False):
    from GuideBot.asset_store import AssetStore
    text_file, audio, timestamps, actions = [path/name for name in ('text.txt','audio.wav','timestamps.json','actions.json')]
    text = text_file.read_text(encoding='utf-8').strip()
    if not text or text == '请配置':
        raise ValueError('请配置文本：' + str(text_file))
    if check:
        AssetStore(path.parent).get(path.name)
        return 'ready (no API)'
    manifest_file = path/'asset.json'
    manifest = json.loads(manifest_file.read_text()) if manifest_file.exists() else dict(id=path.name)
    if audio.exists() and manifest.get('audio_sha256') and digest(audio) != manifest['audio_sha256'] and not rebuild:
        raise ValueError('Audio changed; use --rebuild-derived to rebuild dependencies')
    if manifest.get('text_sha256') not in (None,hashlib.sha256(text.encode()).hexdigest()) and not rebuild:
        raise ValueError('Text changed; use --rebuild-derived to rebuild dependencies')
    if not audio.exists():
        from GuideBot.conversation.tts import synthesize,settings
        blocks=[];block=''
        voice_settings=settings(provider)
        cache=Path(os.getenv('XDG_CACHE_HOME',str(Path.home()/'.cache')))/'guidebot/tts'
        cache.mkdir(parents=True,exist_ok=True)
        for sentence in re.findall(r'[^，,。！？!?；;：:\n]+[，,。！？!?；;：:\n]*',text):
            if len(sentence)>180:
                raise ValueError('TTS sentence exceeds 180 characters; split it at punctuation')
            if len(block)+len(sentence)>180:
                blocks.append(block);block=''
            block+=sentence
        if block:blocks.append(block)
        pcm=bytearray()
        for block in blocks:
            key=hashlib.sha256(json.dumps([provider,voice_settings,block],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            cached=cache/(key+'.wav')
            data=cached.read_bytes() if cached.is_file() else synthesize(provider,block)
            with wave.open(io.BytesIO(data)) as stream:
                if (stream.getnchannels(),stream.getsampwidth(),stream.getframerate())!=(1,2,24000):
                    raise ValueError('TTS output must be mono PCM16 at 24000 Hz')
                pcm.extend(stream.readframes(stream.getnframes()))
            if not cached.exists():atomic(cached,data)
        from GuideBot.conversation.tts import wav
        atomic(audio,wav(pcm))
        manifest.update(voice_source=dict(provider=provider,settings=voice_settings),status='preparing')
        manifest.update(audio_sha256=digest(audio),text_sha256=hashlib.sha256(text.encode()).hexdigest())
        save(manifest_file,manifest)
    with wave.open(str(audio)) as stream:
        if (stream.getnchannels(),stream.getsampwidth(),stream.getframerate())!=(1,2,24000):
            raise ValueError('Recording requires mono PCM16 at 24000 Hz')
        duration=stream.getnframes()/24000;pcm=stream.readframes(stream.getnframes())
    audio_hash=digest(audio)
    if timestamps.exists():
        old=json.loads(timestamps.read_text())
        stale=old.get('audio_sha256')!=audio_hash or old.get('text')!=text
        if manifest.get('timestamps_sha256') and digest(timestamps)!=manifest['timestamps_sha256']:
            stale=True
        if stale and not rebuild:raise ValueError('Stale timestamps; use --rebuild-derived')
    else:stale=True
    if stale:
        from GuideBot.conversation.alignment.timestamps import MonotonicBackend,text_units
        samples,_=audioop.ratecv(pcm,2,1,24000,16000,None)
        rows,_=MonotonicBackend(threads=1).align(samples,text_units(text),final=True)
        if len(rows)!=len(text_units(text)) or any(not math.isfinite(r['start']) for r in rows):
            raise ValueError('Offline alignment returned invalid timestamps; no fabricated replacement published')
        data=dict(version=1,point_id=manifest.get('point_id',path.name),audio='audio.wav',audio_sha256=audio_hash,
                  text=text,sample_rate=24000,duration_s=duration,units=[{k:r[k] for k in ('text','text_offset','start')} for r in rows],
                  alignment='Fresh local FunASR forced word-start alignment')
        save(timestamps,data)
    from GuideBot.task.guide.resume_planner import ResumePlanner
    aligned=ResumePlanner(timestamps)
    if aligned.text!=text:raise ValueError('Timestamp transcript differs')
    from GuideBot.actions.catalog import Catalog
    from GuideBot.task.guide.gestures import compile_segment,validate_segment
    catalog=Catalog()
    from GuideBot.asset_store import action_signature as current_action_signature
    action_signature=current_action_signature(catalog)
    stale_actions=stale
    if manifest.get('action_signature') not in (None,action_signature):stale_actions=True
    if actions.exists():
        existing=json.loads(actions.read_text())
        if existing['prepared']['text']!=text:stale_actions=True
        if manifest.get('actions_sha256') and digest(actions)!=manifest['actions_sha256']:stale_actions=True
        if stale_actions and not rebuild:raise ValueError('Stale actions; use --rebuild-derived')
    if not actions.exists() or stale_actions:
        from GuideBot.conversation.knowledge import load_environment
        from GuideBot.actions.semantic_planner import SemanticPlanner
        load_environment()
        planner=SemanticPlanner(catalog,mode='preplan')
        try:rows=planner.analyze(text)['actions']
        finally:planner.close()
        prepared=compile_segment(text,rows,aligned.data['units'],catalog)
        validate_segment(prepared,catalog,duration)
        save(actions,dict(version=1,prepared=prepared,reason='No suitable actions' if not prepared['plans'] else 'Offline preplanned actions'))
    validate_segment(json.loads(actions.read_text())['prepared'],catalog,duration)
    manifest.update(id=path.name,status='ready',audio='audio.wav',text='text.txt',timestamps='timestamps.json',actions='actions.json',
                    audio_sha256=audio_hash,text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                    timestamps_sha256=digest(timestamps),actions_sha256=digest(actions))
    manifest['action_signature']=action_signature
    save(manifest_file,manifest)
    return 'ready'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--rebuild-derived',action='store_true')
    parser.add_argument('--asset',action='append',help='Scene folder name; repeat to select more than one')
    args=parser.parse_args()
    from GuideBot.conversation.configuration import configuration
    provider=configuration()['provider']
    root=REPO/'assets/audio';failed=False
    paths=[root/name for name in args.asset] if args.asset else sorted(p for p in root.iterdir() if (p/'text.txt').is_file())
    for path in paths:
        if path.parent.resolve()!=root.resolve():raise ValueError('Asset must be directly inside assets/audio')
        try:result=prepare(path,provider,args.check,args.rebuild_derived)
        except Exception as error:result='not ready: '+str(error);failed=True
        print(path.name+': '+result,flush=True)
    return int(failed)


if __name__=='__main__':
    raise SystemExit(main())
