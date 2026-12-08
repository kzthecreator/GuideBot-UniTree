"""SeedDuplex transport for the shared G1 audio and gesture pipeline."""
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import queue
import socket
import ssl
import threading
import time
import uuid
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake

from GuideBot.conversation.knowledge import load_environment, read_conversation_prompt
from GuideBot.configuration import USER_CONFIG_DIRECTORY
from GuideBot.conversation.realtime import ServiceRealtimeSession

URL = 'wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue'
GREETING = '您好，请问有什么可以帮您？'
CONFIG = Path(__file__).resolve().parents[2] / 'GuideBot/conversation/config/frontend'



from GuideBot.conversation.m260c import M260CSession, audio_settings, park_knowledge
from GuideBot.configuration import REPO
CONFIG = REPO / 'GuideBot/conversation/config/frontend'

def connection_ssl_context():
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def settings():
    load_environment()
    voice_config = json.loads((REPO/'GuideBot/conversation/doubao/config/realtime.json').read_text())
    if not isinstance(voice_config.get('voice'),str) or not voice_config['voice'].strip():
        raise ValueError('Doubao voice must be configured')
    if type(voice_config.get('speed')) not in (int,float) or not -50 <= voice_config['speed'] <= 100:
        raise ValueError('Doubao speed must be -50..100')
    key = os.getenv('SEEDUPLEX_API_KEY')
    app = os.getenv('SEEDUPLEX_APP_ID')
    token = os.getenv('SEEDUPLEX_ACCESS_TOKEN')
    if key:
        headers = {'X-Api-Key': key}
    elif app and token:
        key = token
        headers = {'X-Api-App-Id': app, 'X-Api-Access-Key': token,
                   'X-Api-Resource-Id': 'volc.speech.dialog', 'X-Api-App-Key': 'PlgvMymc7f3tQnJ6'}
    else:
        raise ValueError('Configure SEEDUPLEX_API_KEY or SEEDUPLEX_APP_ID and SEEDUPLEX_ACCESS_TOKEN')
    audio = audio_settings()
    wake_hint = '“小创”'
    hotwords = Path(os.getenv('GUIDEBOT_DOUBAO_HOTWORDS', str(CONFIG/'hotwords.txt')))
    words = list(dict.fromkeys(line.strip() for line in hotwords.read_text(encoding='utf-8-sig').splitlines()
                              if line.strip() and not line.lstrip().startswith('#')))
    lead_ms = int(os.getenv('GUIDEBOT_DOUBAO_PLAYBACK_LEAD_MS', '0'))
    if not 0 <= lead_ms <= 2000:
        raise ValueError('GUIDEBOT_DOUBAO_PLAYBACK_LEAD_MS must be 0..2000')
    search_key = os.getenv('SEEDUPLEX_WEBSEARCH_API_KEY', '').strip()
    search = {}
    if search_key and os.getenv('SEEDUPLEX_WEBSEARCH', '1') != '0':
        search = {'extra': {'enable_volc_websearch': True,
                            'volc_websearch_type': 'web_custom_api',
                            'volc_websearch_api_key': search_key}}
        location = os.getenv('SEEDUPLEX_WEBSEARCH_LOCATION')
        if location:
            search['location'] = json.loads(location)
    knowledge = park_knowledge()
    return dict(knowledge=knowledge, search=search, lead_ms=lead_ms, greeting=os.getenv('GUIDEBOT_DOUBAO_GREETING', '1') != '0',
                secret=key, headers=headers, audio=audio, wake_hint=wake_hint, hotwords=words,
                voice=os.getenv('SEEDUPLEX_VOICE', voice_config['voice']), speed=voice_config['speed'],
                instructions=read_conversation_prompt() + '\n\n' + knowledge, vector_store_id=None)


class DoubaoSession(M260CSession):
    def _speech_configuration(self, requested_voice):
        return self.provider_options['voice'], self.provider_options.get('speed', 0)

    def __init__(self, *args, doubao, **kwargs):
        super().__init__(*args, provider_options=doubao, **kwargs)

    async def _connection_socket(self):
        """Limit this connection's MSS for paths that drop full-size TCP packets.

        Affects neither system routes/MTU nor TLS certificate verification.
        The caller bounds DNS and all TCP attempts with the handshake deadline.
        """
        endpoint = urlsplit(URL)
        loop = asyncio.get_running_loop()
        addresses = await loop.getaddrinfo(endpoint.hostname, endpoint.port or 443,
                                          type=socket.SOCK_STREAM)
        last_error = OSError('No SeedDuplex address resolved')
        for family, kind, proto, _, address in addresses:
            raw = socket.socket(family, kind, proto)
            try:
                raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, self.tcp_maxseg)
                raw.setblocking(False)
                await loop.sock_connect(raw, address)
                return raw
            except OSError as error:
                raw.close()
                last_error = error
            except BaseException:
                raw.close()
                raise
        raise last_error


    @asynccontextmanager
    async def _connected_dialog(self):
        """Retry transient setup failures only; never replay an active turn."""
        ws = None
        for attempt in range(1, self.connect_attempts + 1):
            raw = None
            if self.stopping.is_set():
                raise asyncio.CancelledError()
            headers = dict(self.provider_options['headers'])
            if 'X-Api-App-Id' in headers:
                headers['X-Api-Request-Id'] = str(uuid.uuid4())
            self.report('doubao.connecting', f'正在连接豆包（{attempt}/{self.connect_attempts}）。',
                        attempt=attempt, handshake_timeout_s=self.handshake_timeout_s)
            try:
                started = time.monotonic()
                raw = await asyncio.wait_for(self._connection_socket(), self.handshake_timeout_s)
                remaining = max(.001, self.handshake_timeout_s-(time.monotonic()-started))
                ws = await connect(URL, additional_headers=headers,
                                   sock=raw, open_timeout=remaining, close_timeout=.5,
                                   ssl=connection_ssl_context())
                self.report('doubao.handshake_ready', '豆包加密连接已建立。',
                            duration_s=time.monotonic()-started, attempt=attempt)
                started = time.monotonic()
                await asyncio.wait_for(self._open_dialog(ws), self.dialog_timeout_s)
                self.report('doubao.dialog_ready', '豆包云端会话已就绪。',
                            duration_s=time.monotonic()-started, attempt=attempt)
                break
            except (asyncio.TimeoutError, OSError, ConnectionClosed, InvalidHandshake) as error:
                if ws is not None:
                    await ws.close()
                    ws = None
                elif raw is not None:
                    raw.close()
                status = getattr(getattr(error, 'response', None), 'status_code',
                                 getattr(error, 'status_code', None))
                if status is not None and 400 <= status < 500 and status not in (408, 429):
                    raise  # Auth/configuration errors need correction, not retries.
                if attempt == self.connect_attempts:
                    raise ConnectionError(f'豆包连续{attempt}次建连失败；请检查网络后重试。') from error
                self.report('doubao.connect_retry', '豆包建连暂时失败，正在重试。',
                            attempt=attempt, error_type=type(error).__name__, http_status=status)
                await asyncio.sleep(attempt)
            except BaseException:
                if ws is not None:
                    await ws.close()
                elif raw is not None:
                    raw.close()
                raise
        try:
            yield ws
        finally:
            await ws.close()


    async def _open_dialog(self, ws):
        session = dict(model='1.2.6.1', instructions=self._dialog_instructions(), audio={
            'input': {'format': {'type': 'pcm', 'rate': 16000}},
            'output': {'format': {'type': 'pcm_s16le', 'rate': 24000}, 'voice': self.provider_options['voice']}})
        if 'speed' in self.provider_options:
            session['audio']['output']['speed'] = self.provider_options['speed']
        tools = self._dialog_tools()
        if tools:
            session['tools'] = tools
        if self.dialog_id:
            session['id'] = self.dialog_id
        extension = {'dialog': self.provider_options.get('search', {})}
        if self.provider_options['hotwords']:
            extension['asr'] = {'extra': {'enable_asr_twopass': True, 'context': {
                'hotwords': [{'word': word} for word in self.provider_options['hotwords']]}}}
        await self._send_event(ws, 'session.create', session=session, extension=extension)
        while True:
            event = self._decode(await asyncio.wait_for(ws.recv(), 8))
            if event['type'] == 'session.created':
                self.dialog_id = event['session']['id']
                break
        await self._send_event(ws, 'input_audio_mute.commit')
