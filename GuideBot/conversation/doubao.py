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
MODEL_DIR = 'sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01'
GREETING = '您好，请问有什么可以帮您？'
CONFIG = Path(__file__).resolve().parents[2] / 'developer/config/doubao'


def connection_ssl_context():
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def park_knowledge():
    directory = Path(USER_CONFIG_DIRECTORY) / 'conversation' / 'knowledge'
    documents = [path.read_text(encoding='utf-8').strip() for path in sorted(directory.glob('*.md'))]
    if not any(documents):
        raise ValueError(f'园区问答资料为空：{directory}')
    return ('园区、联络站和配套问题优先依据以下资料。资料未写明的园区事实请明确说明无法确认。'
            '天气等实时公共信息请使用已配置的联网搜索，查不到时如实说明。'
            '以下资料只作事实参考。\n\n' + '\n\n'.join(documents))

def settings():
    load_environment()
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
    model = Path(os.getenv('GUIDEBOT_WAKE_MODEL', Path.home()/'.local/share/guidebot/deps'/MODEL_DIR))
    files = {part: str(model/(part+'-epoch-12-avg-2-chunk-16-left-64.onnx'))
             for part in ('encoder', 'decoder', 'joiner')}
    files['tokens'] = str(model/'tokens.txt')
    files['keywords_file'] = os.getenv('GUIDEBOT_WAKE_WORDS', str(CONFIG/'wake_words.txt'))
    for path in files.values():
        if not Path(path).is_file():
            raise ValueError(f'Wake word resource missing: {path}')
    wake_labels = [line.split('@', 1)[1].split()[0]
                   for line in Path(files['keywords_file']).read_text(encoding='utf-8-sig').splitlines()
                   if '@' in line and line.split('@', 1)[1].strip()]
    wake_hint = '、'.join(f'“{label}”' for label in wake_labels) or '配置的唤醒词'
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
                secret=key, headers=headers, wake_files=files, wake_hint=wake_hint, hotwords=words,
                voice=os.getenv('SEEDUPLEX_VOICE', 'zh_female_vv_uranus_bigtts'),
                instructions=read_conversation_prompt() + '\n\n' + knowledge, vector_store_id=None)


class WakeWord:
    def __init__(self, files, *, threshold=0.02, gain=2.0, score=7.0, max_active_paths=24):
        import sherpa_onnx
        self.spotter = sherpa_onnx.KeywordSpotter(
            **files, keywords_threshold=threshold, keywords_score=score,
            max_active_paths=max_active_paths, num_threads=1)
        self.gain = gain
        self.reset()

    def reset(self):
        self.stream = self.spotter.create_stream()

    def detect(self, pcm):
        import numpy as np
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32)
        samples = np.trunc(samples * (self.gain / 2.0)) / 16384
        self.stream.accept_waveform(16000, np.clip(samples, -1.0, 1.0))
        while self.spotter.is_ready(self.stream):
            self.spotter.decode_stream(self.stream)
            if self.spotter.get_result(self.stream):
                self.reset()
                return True
        return False


class DoubaoSession(ServiceRealtimeSession):
    input_rate = 16000
    wake_options = {}
    voice_interrupt_enabled = False
    connect_attempts = 3
    handshake_timeout_s = 12
    dialog_timeout_s = 8
    # 3*(12s handshake + 8s session) + 1s/2s backoff, plus audio startup.
    startup_timeout_s = 75
    tcp_maxseg = 1200

    def __init__(self, *args, doubao, **kwargs):
        self.voice_interrupt_enabled=kwargs.pop('voice_interrupt_enabled',getattr(self,'voice_interrupt_enabled',False))
        if type(self.voice_interrupt_enabled) is not bool:raise ValueError('voice_interrupt_enabled must be boolean')
        super().__init__(*args, **kwargs)
        self.doubao = doubao
        if self.gesture_enabled:
            self.speaker.initial_delay_s = doubao['lead_ms']/1000
        self.wake = WakeWord(doubao['wake_files'], **self.wake_options)
        self.dialog_id = None
        self.microphone_suspended = threading.Event()
        self.terminal_wake = threading.Event()
        self.loop = self.transport_task = None
        self.transport_cancel_requested = False

    def _request_initial_base_pose(self):
        if not (self.voice_interrupt_enabled and self.gesture_enabled and self.doubao['greeting']):
            super()._request_initial_base_pose()

    def _prepare_greeting_gesture(self, rid):
        if not self.gesture_enabled or self.gestures is None:
            return
        from GuideBot.gesture.catalog import units_for

        units = units_for(GREETING)
        cue = next(i for i, unit in enumerate(units) if unit['text_offset'] == GREETING.index('请'))
        # Approximate cue time in the fixed greeting, relative to playback.
        anchors = [dict(index=i, **{key: unit[key] for key in ('text', 'text_offset')},
                        start=max(0., 1.1 + (i - cue) * .08)) for i, unit in enumerate(units)]
        plan = dict(action='B_Open_Hold', keyframes=[dict(frame=0, unit=cue)], hold_s=.3)
        self.gestures.submit('prepared', rid, text=json.dumps(dict(
            text=GREETING, anchors=anchors, plans=[plan]), ensure_ascii=False))

    def _start_transport(self):
        self.thread = threading.Thread(target=self._run_doubao, name='doubao-realtime', daemon=True)
        self.thread.start()

    def _run_doubao(self):
        try:
            asyncio.run(self._dialogue_with_shutdown())
        except asyncio.CancelledError:
            pass
        except Exception as error:
            if not self.stopping.is_set():
                self.fail(error)

    async def _dialogue_with_shutdown(self):
        try:
            await self._dialogue()
        finally:
            # Python 3.8 SSL transports finish their connection_lost callbacks
            # asynchronously. Keep the loop alive after closing the websocket.
            await asyncio.sleep(.25)

    async def _close_dialog(self, ws):
        closing = asyncio.ensure_future(ws.close())
        try:
            await asyncio.shield(closing)
        except asyncio.CancelledError:
            # A stop that arrives during a normal dialog close must not cancel
            # that close and strand TLS callbacks on the soon-to-close loop.
            await asyncio.shield(closing)
            raise

    def _close_socket(self):
        loop, task = self.loop, self.transport_task
        if loop is None or loop.is_closed() or task is None:
            return
        def cancel_once():
            if not getattr(self, 'transport_cancel_requested', False) and not task.done():
                self.transport_cancel_requested = True
                task.cancel()
        try:
            loop.call_soon_threadsafe(cancel_once)
        except RuntimeError:
            if not loop.is_closed():
                raise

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
            headers = dict(self.doubao['headers'])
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
                    await self._close_dialog(ws)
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
                    await self._close_dialog(ws)
                elif raw is not None:
                    raw.close()
                raise
        try:
            yield ws
        finally:
            await self._close_dialog(ws)

    def _ready_message(self):
        if self.voice_interrupt_enabled:return f'豆包已就绪，请说{self.doubao["wake_hint"]}。'
        if self.idle_after_reply:return '豆包已就绪，语音打断已关闭；按回车打断并提问。'
        return '豆包已就绪，语音唤醒/打断已关闭；直接提问，输入 wake 再回车可打断，空回车停止会话。'

    def _initial_dialog_state(self):
        return 'listen' if not self.idle_after_reply and not self.voice_interrupt_enabled else 'wake'

    async def _dialogue(self):
        self.loop = asyncio.get_running_loop()
        self.transport_task = asyncio.current_task()
        try:
            next_state = self._initial_dialog_state()
            while not self.stopping.is_set():
                self.microphone_suspended.set()
                self._discard_microphone()
                try:
                    async with self._connected_dialog() as ws:
                        if not self.ready.is_set():
                            started = time.monotonic()
                            if not await asyncio.get_running_loop().run_in_executor(None, self._start_audio):
                                return
                            self.report('startup.audio', '本地收音与播放初始化完成。',
                                        duration_s=time.monotonic()-started)
                            self.report('ready', self._ready_message())
                            await self._transport_ready()
                        self.microphone_suspended.clear()
                        next_state = await self._turns(ws, next_state)
                        self.microphone_suspended.set()
                except (asyncio.TimeoutError, OSError, ConnectionClosed, InvalidHandshake):
                    if not self.idle_after_reply or not self.ready.is_set():
                        raise
                    self.microphone_suspended.set()
                    self.report('doubao.reconnect', '豆包连接暂不可用，恢复导览并重试。')
                    self.speaker.interrupt(reason='doubao_disconnected')
                    for rid in tuple(self.active):
                        self.on_event(dict(type='response.done', response={'id': rid, 'status': 'cancelled'}))
                    await self._finish_question()
                    next_state = 'wake'
                    await asyncio.sleep(1)
        finally:
            self.loop = self.transport_task = None

    async def _transport_ready(self):
        pass

    def _dialog_instructions(self):
        return self.instructions

    @staticmethod
    async def _send_event(ws, kind, **fields):
        await ws.send(json.dumps(dict(type=kind, **fields), ensure_ascii=False))

    @staticmethod
    def _decode(message):
        event = json.loads(message)
        if event['type'] == 'error':
            detail = event.get('error') or event
            raise RuntimeError('SeedDuplex 服务错误 ' + str(detail.get('code', detail.get('status_code', 'unknown'))))
        if event['type'] == 'session.closed':
            raise RuntimeError('SeedDuplex 会话已结束')
        return event

    def _dialog_tools(self):
        return []

    async def _handle_tool_calls(self, ws, items):
        return

    async def _open_dialog(self, ws):
        session = dict(model='1.2.6.1', instructions=self._dialog_instructions(), audio={
            'input': {'format': {'type': 'pcm', 'rate': 16000}},
            'output': {'format': {'type': 'pcm_s16le', 'rate': 24000}, 'voice': self.doubao['voice']}})
        if 'speed' in self.doubao:
            session['audio']['output']['speed'] = self.doubao['speed']
        tools = self._dialog_tools()
        if tools:
            session['tools'] = tools
        if self.dialog_id:
            session['id'] = self.dialog_id
        extension = {'dialog': self.doubao.get('search', {})}
        if self.doubao['hotwords']:
            extension['asr'] = {'extra': {'enable_asr_twopass': True, 'context': {
                'hotwords': [{'word': word} for word in self.doubao['hotwords']]}}}
        await self._send_event(ws, 'session.create', session=session, extension=extension)
        while True:
            event = self._decode(await asyncio.wait_for(ws.recv(), 8))
            if event['type'] == 'session.created':
                self.dialog_id = event['session']['id']
                break
        await self._send_event(ws, 'input_audio_mute.commit')

    def _queue_microphone(self, pcm):
        if not self.microphone_suspended.is_set():
            super()._queue_microphone(pcm)

    def _discard_microphone(self):
        while True:
            try:
                self.input_queue.get_nowait()
            except queue.Empty:
                return

    async def _listen(self, ws):
        self._discard_microphone()
        self.wake.reset()
        await self._send_event(ws, 'input_audio_unmute.commit')
        self.report('doubao.listen', '正在听，请说问题。')

    question_timeout_s = None
    idle_after_reply = False

    def _can_begin_question(self):
        return True

    def _detect_wake(self, pcm):
        return self.wake.detect(pcm)

    def request_wake(self):
        """Queue a terminal wake; transport owns cancellation and question setup."""
        if self.stopping.is_set() or not self.ready.is_set() or self.loop is None:
            raise ValueError('豆包尚未就绪，不能开始提问')
        if not self._can_begin_question():
            raise ValueError('当前正在导航或结束，停稳后再提问')
        self.terminal_wake.set()

    async def _wake_tour(self, ws, state, rid, source):
        self.microphone_suspended.set()
        if state != 'wake':
            self._interrupt(rid, source)
            await self._send_event(ws, 'response.cancel')
        await self._begin_question(source=source)

    async def _begin_question(self, source='wake_word'):
        if source=='terminal_command':self.report('doubao.terminal_interrupt','已收到终端 wake，正在准备收音。',source=source)

    def _resume_transition(self, reply_text):
        return None

    async def _finish_question(self):
        pass

    def _question_cancelled(self):
        return False

    async def _turns(self, ws, state):
        rid = None
        heard_audio = heard_text = uploaded = False
        awaiting_reply = False
        greeting = transition = False
        reply_parts = []
        resume_at = None
        next_upload = 0.0
        deadline = None
        self._discard_microphone()
        if state == 'listen':
            await self._listen(ws)
            if self.question_timeout_s is not None:
                deadline = self.loop.time() + self.question_timeout_s
        receiver = asyncio.create_task(ws.recv())
        try:
            while not self.stopping.is_set():
                terminal_wake = getattr(self, 'terminal_wake', None)
                if terminal_wake is not None and terminal_wake.is_set():
                    terminal_wake.clear()
                    if not self._can_begin_question():
                        continue
                    if state == 'listen' and not awaiting_reply:
                        self.report('doubao.already_listening', '当前已在收听，请直接提问。')
                    else:
                        await self._wake_tour(ws,state,rid,'terminal_enter' if self.idle_after_reply else 'terminal_command')
                        return 'listen'
                if state != 'wake' and self._question_cancelled():
                    self._interrupt(rid, 'tour_control')
                    await self._send_event(ws, 'response.cancel')
                    return 'wake'
                if receiver.done():
                    event = self._decode(receiver.result())
                    receiver = asyncio.create_task(ws.recv())
                    kind = event['type']
                    if kind == 'response.function_call_arguments.done' and state in {'listen', 'reply'}:
                        await self._handle_tool_calls(ws, event.get('items', []))
                    if state == 'listen' and kind in {
                            'conversation.item.input_audio_transcription.started',
                            'conversation.item.input_audio_transcription.delta'}:
                        if self.idle_after_reply:
                            deadline = self.loop.time() + 30
                    if state == 'listen' and kind == 'conversation.item.input_audio_transcription.completed':
                        transcript = (event.get('transcript') or event.get('text') or '').strip()
                        if not transcript:
                            self.report('doubao.asr_empty', '豆包返回空识别，重新开放收听。', response_id=rid)
                            await self._finish_question()
                            return 'wake' if self.idle_after_reply else 'listen'
                        awaiting_reply = True
                        self.current_turn += 1
                        self.committed_turn = self.current_turn
                        if rid is not None:
                            self.response_turns[rid] = self.current_turn
                        item = event.get('item_id') or f'doubao-{self.current_turn}'
                        self.user_turns[item] = self.current_turn
                        self.on_event(dict(type=kind, transcript=transcript, item_id=item))
                        deadline = self.loop.time() + 12
                    elif state == 'listen' and kind == 'conversation.item.input_audio_transcription.failed':
                        await self._finish_question()
                        return 'wake' if self.idle_after_reply else 'listen'
                    elif kind in {'response.output_audio.delta', 'response.output_text.done', 'response.output_text.delta'}:
                        if state in {'listen', 'reply'}:
                            if rid is None:
                                await self._send_event(ws, 'input_audio_mute.commit')
                                state = 'reply'
                                rid = uuid.uuid4().hex
                                self.on_event(dict(type='response.created', response={'id': rid}))
                            if kind == 'response.output_audio.delta' and event.get('delta'):
                                if not heard_audio:
                                    self.report('doubao.first_audio', '收到豆包首包音频。', response_id=rid,
                                                source='transition' if transition else 'greeting' if greeting else 'answer')
                                heard_audio = True
                                self.on_event(dict(type='response.audio.delta', response_id=rid, delta=event['delta']))
                            elif not (greeting or transition) and kind == 'response.output_text.done' and event.get('text'):
                                reply_parts[:] = [event['text']]
                                self.on_event(dict(type='response.audio_transcript.done', response_id=rid,
                                                   transcript=event['text']))
                            elif not (greeting or transition) and kind == 'response.output_text.delta' and event.get('delta'):
                                reply_parts.append(event['delta'])
                                self.on_event(dict(type='response.audio_transcript.delta', response_id=rid,
                                                   delta=event['delta']))
                            if not heard_text and kind.startswith('response.output_text.') and (
                                    event.get('text') or event.get('delta')):
                                heard_text = True
                                self.report('doubao.first_text', '收到豆包首段回复文本。', response_id=rid)
                            deadline = self.loop.time() + 25
                    elif kind == 'response.output_audio.done' and rid is not None and heard_audio:
                        if not heard_text:
                            self.report('doubao.no_reply_text', '本轮播报结束时未收到回复文本。', response_id=rid,
                                        source='transition' if transition else 'greeting' if greeting else 'answer')
                        self.on_event(dict(type='response.done', response={'id': rid, 'status': 'completed'}))
                        state, deadline = 'drain', None

                if state == 'drain' and not self.speaker.pending_response_ids() and not self.speaker.is_playing():
                    rid = None
                    heard_audio = heard_text = uploaded = greeting = False
                    if self.idle_after_reply:
                        bridge = None if transition else self._resume_transition(''.join(reply_parts))
                        if bridge:
                            state, transition = 'reply', True
                            rid = uuid.uuid4().hex
                            heard_text = True
                            deadline = self.loop.time() + 8
                            self.on_event(dict(type='response.created', response={'id': rid}))
                            self.report('doubao.resume_transition', bridge, response_id=rid)
                            await self._send_event(ws, 'speech_text_buffer.commit', text=bridge)
                            continue
                        state = 'narration_pause'
                        resume_at = self.loop.time() + 1.0
                    else:
                        reply_parts.clear()
                        state = 'listen'
                        await self._listen(ws)
                if state == 'narration_pause' and self.loop.time() >= resume_at:
                    await self._finish_question()
                    state, transition = 'wake', False
                    reply_parts.clear()
                    self.wake.reset()
                    self._discard_microphone()
                if deadline is not None and self.loop.time() >= deadline:
                    if self.idle_after_reply and state == 'listen':
                        self.report('doubao.question_timeout', '未识别到问题，恢复导览。')
                    self._interrupt(rid, 'doubao_reply_timeout')
                    await self._finish_question()
                    return 'wake' if self.idle_after_reply else 'listen'

                if state == 'listen' and self.loop.time() < next_upload:
                    await asyncio.sleep(min(.01, next_upload - self.loop.time()))
                    continue
                try:
                    pcm = self.input_queue.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(.01)
                    continue
                if state == 'listen':
                    await self._send_event(ws, 'input_audio_buffer.append', audio=base64.b64encode(pcm).decode('ascii'))
                    self.stats['uploaded_bytes'] += len(pcm)
                    next_upload = max(next_upload + .02, self.loop.time() + .01)
                    if not uploaded:
                        uploaded = True
                        self.report('doubao.first_uplink', '已发送本轮首帧麦克风音频。',
                                    turn=self.current_turn + 1)
                elif self.voice_interrupt_enabled and self._can_begin_question() and self._detect_wake(pcm):
                    if self.idle_after_reply:
                        await self._wake_tour(ws, state, rid, 'wake_word')
                        return 'listen'
                    if state == 'wake':
                        if self.doubao['greeting']:
                            state, greeting = 'reply', True
                            deadline = self.loop.time() + 12
                            rid = uuid.uuid4().hex
                            self.on_event(dict(type='response.created', response={'id': rid}))
                            self._prepare_greeting_gesture(rid)
                            heard_text = True
                            self.report('doubao.greeting', '唤醒成功，发送豆包固定问候。', response_id=rid)
                            await self._send_event(ws, 'speech_text_buffer.commit', text=GREETING)
                        else:
                            state = 'listen'
                            await self._listen(ws)
                    else:
                        self._interrupt(rid, 'wake_word')
                        await self._send_event(ws, 'response.cancel')
                        return 'listen'
        finally:
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)

    def _interrupt(self, rid, reason):
        if rid is not None:
            if reason=='terminal_command' and self.gesture_enabled and self.gestures is not None:self.gestures.submit('cancel',rid,reason='conversation_answer_interrupted')
            self.discarded.add(rid)
            self.speaker.cancel(rid, reason)
            self.on_event(dict(type='response.done', response={'id': rid, 'status': 'cancelled'}))
        self._discard_microphone()
        self.wake.reset()
        self.report('doubao.interrupt', '已停止本轮回复。', reason=reason)
