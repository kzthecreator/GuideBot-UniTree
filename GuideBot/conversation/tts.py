"""Exact configured voice/speed synthesis; never substitutes another voice."""
import asyncio
import base64
import io
import json
import wave
from GuideBot.configuration import REPO


def wav(pcm):
    result = io.BytesIO()
    with wave.open(result, 'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(24000)
        stream.writeframes(pcm)
    return result.getvalue()


def settings(provider):
    if provider == 'stepfun':
        from GuideBot.speech import settings as speech_settings
        return speech_settings()
    if provider == 'qwen':
        return json.loads((REPO/'GuideBot/conversation/providers/qwen/config/realtime.json').read_text())
    from GuideBot.conversation.providers.doubao.session import settings as doubao_settings
    value = doubao_settings()
    return dict(voice=value['voice'],speed=value.get('speed',0))


async def realtime_synthesize(provider, text):
    if provider == 'qwen':
        from websockets.asyncio.client import connect
        from GuideBot.conversation.providers.qwen.protocol import QwenDialogue, settings as credentials
        cfg, auth = settings(provider), credentials()
        socket = await connect(auth['url'],additional_headers={'Authorization':'Bearer '+auth['secret']},
                               open_timeout=12,close_timeout=1,max_size=2**24)
        dialogue = QwenDialogue(socket,secret=auth['secret'],turn_mode=None,
                               speech_rate=cfg['speech_rate'],enable_search=False)
        try:
            event = await dialogue.initialize('严格原样朗读给定文本，不回答、不添加内容。',cfg['voice'])
            confirmed = event.get('session',{}).get('voice')
            if confirmed is not None and confirmed != cfg['voice']:
                raise RuntimeError('Qwen did not confirm the configured voice')
            await dialogue.send(json.dumps(dict(type='speech_text_buffer.commit',text=text)))
            return await collect(dialogue.recv)
        finally:
            await dialogue.close()
    if provider == 'doubao':
        import threading
        from GuideBot.conversation.providers.doubao.session import DoubaoSession, settings as credentials
        session = DoubaoSession.__new__(DoubaoSession)
        session.provider_options = credentials()
        session.secret = session.provider_options['secret']
        session.stopping = threading.Event();session.dialog_id = None
        session.report = lambda *args, **kw: None
        session._dialog_instructions = lambda: '严格原样朗读给定文本，不回答、不添加内容。'
        async with session._connected_dialog() as socket:
            await session._send_event(socket,'speech_text_buffer.commit',text=text)
            return await collect(socket.recv)
    raise ValueError('Unsupported realtime TTS provider')


async def collect(receive):
    pcm = bytearray()
    while True:
        event = json.loads(await asyncio.wait_for(receive(),60))
        kind = event['type']
        if kind == 'error':
            raise RuntimeError('TTS provider rejected synthesis; verify configured voice/resource')
        if kind in {'response.audio.delta','response.output_audio.delta'}:
            pcm.extend(base64.b64decode(event['delta'],validate=True))
            if len(pcm)>24000*2*120:
                raise RuntimeError('TTS exceeded 120 seconds per text chunk')
        if kind in {'response.output_audio.done','response.done'}:
            status=(event.get('response') or {}).get('status',event.get('status','completed'))
            if status != 'completed':
                raise RuntimeError('TTS response did not complete; recording was not published')
            if not pcm:
                raise RuntimeError('TTS returned no audio for the configured voice')
            if len(pcm)%2:
                raise RuntimeError('TTS returned invalid PCM16')
            return wav(pcm)


def synthesize(provider, text):
    if provider == 'stepfun':
        from GuideBot.conversation.providers.stepfun.tts import StepFunTTS
        from GuideBot.conversation.knowledge import load_secret
        cfg = dict(settings(provider));cfg.pop('max_segment_chars',None)
        client = StepFunTTS(load_secret())
        try:
            return client.synthesize(text,cfg)
        finally:
            client.close()
    return asyncio.run(asyncio.wait_for(realtime_synthesize(provider,text),240))
