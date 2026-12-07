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
CONFIG = Path(__file__).resolve().parents[2] / 'developer/config/doubao'


def connection_ssl_context():
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def park_knowledge():
    directory = Path(USER_CONFIG_DIRECTORY) / 'conversation' / 'knowledge'
    documents = [path.read_text(encoding='utf-8').strip() for path in sorted(directory.glob('*.md'))]
    if not any(documents):
        # Operator may keep the facts inside the editable prompt instead of
        # maintaining a second knowledge directory. Never restore deleted data.
        prompt = read_conversation_prompt(Path(USER_CONFIG_DIRECTORY))
        _, marker, inline = prompt.partition('## 知识库\n')
        inline = inline.split('\n## ', 1)[0].strip()
        return inline if marker else ''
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
                voice=os.getenv('SEEDUPLEX_VOICE', 'zh_female_vv_uranus_bigtts'),
                instructions=read_conversation_prompt() + '\n\n' + knowledge, vector_store_id=None)


def audio_settings():
    values = json.loads((CONFIG/'audio.json').read_text(encoding='utf-8'))
    if type(values.get('aec_threads')) is not int or not 1 <= values['aec_threads'] <= 32:
        raise ValueError('aec_threads must be an integer in 1..32')
    # Listening is always raw PCM, including when old config/env switches remain.
    values.update(listen_denoise=False, listen_agc=False)
    deps = Path.home()/'.local/share/guidebot/deps'
    values['asr_model'] = os.getenv('GUIDEBOT_DOUBAO_ASR_MODEL', str(deps/'SeACo'))
    values['denoise_model'] = os.getenv('GUIDEBOT_DOUBAO_DENOISE_MODEL', str(deps/'DPDFNet/dpdfnet2_48khz_hr.onnx'))
    labels = (CONFIG/'wake_words.txt').read_text(encoding='utf-8-sig').splitlines()
    values['wake_words'] = [line.strip() for line in labels if line.strip() and not line.lstrip().startswith('#')]
    if not values['wake_words'] or any('@' in word for word in values['wake_words']):
        raise ValueError('wake_words.txt must contain ASR text keywords, not KWS phonemes')
    values['serial'] = os.getenv('GUIDEBOT_M260C_SERIAL')
    values['data_serial'] = os.getenv('GUIDEBOT_M260C_DATA_SERIAL')
    for path in [Path(values['asr_model'])/'model.pt', Path(values['denoise_model'])]:
        if not path.is_file():
            raise ValueError('Voice frontend resource missing: ' + str(path))
    return values


class WakeWord:
    """SeACo fixed windows; no KWS or VAD gate."""
    def __init__(self, options):
        from GuideBot.conversation.processing.wake import ASRWakeDetector
        self.detector = ASRWakeDetector(Path(options['asr_model']), keywords=options.get('wake_words', ['小创']))

    def reset(self):
        self.detector.reset()

    def discontinuity(self, missing_samples):
        self.detector.discontinuity(missing_samples)

    def detect(self, pcm):
        import numpy as np
        return self.detector.detect(np.frombuffer(pcm, '<i2'))

    def close(self):
        self.detector.close()


class DoubaoSession(ServiceRealtimeSession):
    input_rate = 16000
    voice_interrupt_enabled = False
    diagnostic_tracks = ('microphone-denoise', 'microphone-aec', 'microphone-agc',
                         'aec-reference', 'wake-input', 'microphone-uploaded')
    connect_attempts = 3
    handshake_timeout_s = 12
    dialog_timeout_s = 8
    # 3*(12s handshake + 8s session) + 1s/2s backoff, plus audio startup.
    startup_timeout_s = 75
    tcp_maxseg = 1200

    def __init__(self, *args, doubao, force_submit=False, **kwargs):
        self.force_submit = force_submit
        self.endpoint = None
        if force_submit:
            from GuideBot.conversation.processing.endpoint import SpeechEndpoint
            self.endpoint = SpeechEndpoint()
        kwargs.pop('voice_interrupt_enabled', None)
        # Do not construct the inherited all-time StepFun AEC/AGC chain.
        kwargs.update(aec=False, agc=False, mic_gate_dbfs=None)
        self.frontend = None
        self.audio_mode = 'off'
        self.audio_options = doubao.get('audio') or audio_settings()
        # Torch must load before the other native frontend libraries on Jetson.
        self.wake = WakeWord(self.audio_options)
        try:
            super().__init__(*args, **kwargs)
        except BaseException:
            self.wake.close()
            raise
        self.doubao = doubao
        self.speaker.on_reference = self._speaker_reference
        if self.gesture_enabled:
            self.speaker.initial_delay_s = doubao['lead_ms']/1000
        self.dialog_id = None
        self.microphone_suspended = threading.Event()
        self.terminal_wake = threading.Event()
        self.loop = self.transport_task = None
        from GuideBot.conversation.speech_marks import SpeechMarks
        self.speech_marks = SpeechMarks(self._speech_mark_event)

    def _speech_mark_event(self, kind, **fields):
        for key in ('marked_at', 'start_at'):
            if key in fields:
                fields[key.replace('_at', '_elapsed')] = fields.pop(key)-self.started_at
        with self.log_lock:
            self._write_log('speech_marker.'+kind, **fields)

    def mark_speech(self, pressed_at=None):
        if self.stopping.is_set():
            return dict(handled=False, status='inactive')
        return self.speech_marks.toggle(self.audio_mode == 'listen', pressed_at)

    def _finish_speech_marks(self, reason):
        marks = getattr(self, 'speech_marks', None)
        if marks is not None:
            marks.finish(reason)

    def _request_initial_base_pose(self):
        if not (not self.idle_after_reply and self.gesture_enabled and self.doubao['greeting']):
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
            asyncio.run(self._dialogue())
        except asyncio.CancelledError:
            pass
        except Exception as error:
            if not self.stopping.is_set():
                self.fail(error)

    def _close_socket(self):
        if self.loop is not None and not self.loop.is_closed():
            # fail() can run on either the audio capture thread or the transport thread.
            self.loop.call_soon_threadsafe(self.transport_task.cancel)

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

    def _ready_message(self):
        if self.idle_after_reply:
            return '豆包已就绪，导览播放中可说“小创”或按回车打断提问。'
        return '豆包已就绪，请说“小创”唤醒；普通对话不打断；聆听时空回车标记发言起止，stop停止会话。'

    def _initial_dialog_state(self):
        return 'wake'

    def _set_audio_mode(self, mode):
        self.audio_mode = mode
        frontend = getattr(self, 'frontend', None)
        if frontend is not None:
            frontend.set_mode(mode)

    def _audio_trace(self, event, at=None, **details):
        with self.log_lock:
            self._write_log(event, observed_at=at, **details)

    def _record_frontend(self, track, pcm):
        if self.audio_diagnostic is not None:
            self.audio_diagnostic.write(track, pcm, time.monotonic(), mode=self.audio_mode)

    def _start_audio(self, upload=None):
        from GuideBot.conversation.processing.frontend import Frontend
        if self.frontend is None:
            self.wake.detector.trace = self._audio_trace
            self.frontend = Frontend(self.audio_options, tour=self.idle_after_reply,
                                     wake=self.wake, trace=self._audio_trace,
                                     record=self._record_frontend)
            self.frontend.set_mode(self.audio_mode)
            self.stats['frontend_options'] = {k: self.audio_options[k]
                                             for k in ('listen_denoise', 'listen_agc', 'aec_threads')}
            self.report('frontend.ready', 'M260C语音前端就绪；聆听'+('DPDFNet降噪' if self.audio_options['listen_denoise'] else '不降噪')+' → '+('AGC开启' if self.audio_options['listen_agc'] else 'AGC关闭')+'。',
                        options=self.stats['frontend_options'])
            if self.idle_after_reply:
                self.report('frontend.tour_wake', '导览打断：LocalVQE v1.4（200K、delay=0、无自动校准）→ SeACo（2秒窗/1秒步长）。',
                            adapter='PlaybackEcho', calibration_enabled=False, delay_ms=0,
                            keywords=self.audio_options['wake_words'], window_s=2, hop_s=1)
        return super()._start_audio(upload)

    def _speaker_reference(self, pcm, started_at, **details):
        if self.frontend is not None:
            self.frontend.add_reference(pcm, started_at, **details)
        return super()._speaker_reference(pcm, started_at, **details)

    def _capture(self):
        from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES, microphone_packets
        from GuideBot.robot.audio.m260c.array import mix_microphones
        from GuideBot.conversation.processing.frontend import SMALL_GAP_SAMPLES
        expected = 0
        try:
            for seq, block, received_at in microphone_packets(
                    self.stopping, self.stats, control=self.audio_options.get('serial'),
                    data=self.audio_options.get('data_serial'), trace=self._audio_trace):
                missing_samples = max(0, seq-expected) * CAPTURE_FRAMES
                if seq != expected:
                    if seq < expected:
                        self.frontend.reset_capture()
                    policy = ('reset_clock' if seq < expected else
                              'silence' if missing_samples <= SMALL_GAP_SAMPLES else 'reset_window')
                    self._audio_trace('capture.gap', expected_seq=expected, actual_seq=seq,
                                      missing_samples=missing_samples, policy=policy)
                expected = seq + 1
                pcm = mix_microphones(block).tobytes()
                self.stats['microphone_packets'] += 1
                self.stats['nonzero_packets'] += int(any(pcm))
                if self.audio_diagnostic is not None:
                    self.audio_diagnostic.write('microphone', pcm, received_at, seq=seq)
                token = self.speaker.processing_token()
                for frame in self.frontend.process(pcm, received_at, token, gap_samples=missing_samples):
                    if not self.frontend.current(frame, self.speaker.processing_token()):
                        continue
                    frame.capture_seq = seq
                    frame.capture_received_at = received_at
                    self._queue_microphone(frame)
        except Exception as error:
            if not self.stopping.is_set():
                self.fail(error)

    def _detect_wake(self, pcm):
        frontend = getattr(self, 'frontend', None)
        if frontend is not None:
            return frontend.detect(pcm, self.speaker.processing_token())
        return self.wake.detect(pcm)  # Transport-only adapters used in protocol tests.

    def stop(self):
        self.stopping.set()
        self._finish_speech_marks('session_stopped')
        self._close_socket()
        # Serial shutdown can require a read timeout and the firmware's final
        # disable acknowledgement. Join capture before releasing native DSP.
        for worker in self.workers:
            if worker is not threading.current_thread():
                worker.join(timeout=12)
        try:
            result = super().stop()
        finally:
            frontend = getattr(self, 'frontend', None)
            if frontend is not None:
                frontend.close()
            else:
                self.wake.close()
        result.update(model='seeduplex-1.2.6.1', cloud_rate=16000,
                      microphone_backend='m260c', frontend=(frontend.stats if frontend else None),
                      aec=self.idle_after_reply, aec_scope='tour_interrupt_playback_only',
                      aec_stats=frontend.stats.get('aec') if frontend else None,
                      agc2_enabled=self.audio_options.get("listen_agc", False),
                      agc2_stats=frontend.stats.get('agc') if frontend else None)
        return result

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

    def _decode(self, message):
        event = json.loads(message)
        if event['type'] == 'error':
            detail = event.get('error') or event
            code = str(detail.get('code', detail.get('status_code', 'unknown')))
            description = str(detail.get('message') or detail.get('msg') or '')
            # Do not dump the event: it can include request/authentication data.
            for value in getattr(self, 'doubao', {}).get('headers', {}).values():
                if value:
                    description = description.replace(str(value), '[redacted]')
            secret = getattr(self, 'secret', None)
            if secret:
                description = description.replace(secret, '[redacted]')
            description = ' '.join(description.split())[:1500]
            reason = 'SeedDuplex 服务错误 ' + code
            if description:
                reason += ': ' + description
            raise RuntimeError(reason)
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
        endpoint = getattr(self, 'endpoint', None)
        if endpoint is not None:
            endpoint.reset()
        marks = getattr(self, 'speech_marks', None)
        if marks is not None:
            marks.new_listen()
        self._set_audio_mode('listen')
        self._discard_microphone()
        self.wake.reset()
        await self._send_event(ws, 'input_audio_unmute.commit')
        self.report('doubao.listen', '正在听，请说问题；空回车仅标记发言开始/结束。')
        if endpoint is not None:
            self.report('doubao.local_vad_ready', '本地VAD判停后显式提交；回车仅记日志。',
                        silence_ms=500, min_speech_ms=250, max_speech_s=30,
                        response_create=bool(getattr(self, 'input_commit_events', False)))

    question_timeout_s = None
    idle_after_reply = False

    def request_wake(self):
        """Queue a terminal wake; transport owns cancellation and question setup."""
        if not self.idle_after_reply:
            raise ValueError('普通对话不支持打断；stop停止会话')
        if self.stopping.is_set() or not self.ready.is_set() or self.loop is None:
            raise ValueError('豆包尚未就绪，不能开始提问')
        self.terminal_wake.set()

    async def _wake_tour(self, ws, state, rid, source):
        self._set_audio_mode('off')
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
        self._finish_speech_marks('question_finished_without_reply')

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
        if state != 'listen':
            self._set_audio_mode('tour_playback' if self.idle_after_reply else 'wake')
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
                        if event.get('pending_search'):
                            deadline = self.loop.time() + 60
                    if state == 'listen' and kind in {
                            'conversation.item.input_audio_transcription.started',
                            'conversation.item.input_audio_transcription.delta'}:
                        if self.idle_after_reply:
                            deadline = self.loop.time() + 30
                    if (state == 'listen' and kind == 'input_audio_buffer.committed'
                            and getattr(self, 'input_commit_events', False)):
                        item = event.get('item_id')
                        if item and item not in self.user_turns:
                            self.current_turn += 1
                            self.user_turns[item] = self.current_turn
                            self.committed_turn = self.current_turn
                            awaiting_reply = True
                            self._set_audio_mode('off')
                            deadline = self.loop.time() + 12
                        self.on_event(event)
                    elif (kind == 'conversation.item.input_audio_transcription.completed'
                          and event.get('item_id') in self.user_turns):
                        # StepFun may deliver final ASR after response audio. Log
                        # it without closing a newer listen period or counting twice.
                        if state == 'listen' and awaiting_reply:
                            marks = getattr(self, 'speech_marks', None)
                            if marks is not None:
                                marks.transcript(event.get('transcript') or event.get('text', ''),
                                                 self.user_turns[event['item_id']])
                        self.on_event(event)
                    elif (state == 'listen' and kind == 'conversation.item.input_audio_transcription.completed'
                          and not getattr(self, 'final_asr_is_endpoint', True)):
                        # Final ASR and semantic endpoint arrive independently in Qwen.
                        self.on_event(event)
                        marks = getattr(self, 'speech_marks', None)
                        if marks is not None:
                            marks.transcript(event.get('transcript') or event.get('text', ''), self.current_turn + 1)
                    elif (state == 'listen' and kind == 'response.created'
                          and not getattr(self, 'final_asr_is_endpoint', True)):
                        awaiting_reply = True
                        self._set_audio_mode('off')
                        deadline = self.loop.time() + 25
                    elif state == 'listen' and kind == 'conversation.item.input_audio_transcription.completed':
                        transcript = (event.get('transcript') or event.get('text') or '').strip()
                        if not transcript:
                            self.report('doubao.asr_empty', '豆包返回空识别，重新开放收听。', response_id=rid)
                            await self._finish_question()
                            return 'wake' if self.idle_after_reply else 'listen'
                        awaiting_reply = True
                        self._set_audio_mode('off')
                        self.current_turn += 1
                        marks = getattr(self, 'speech_marks', None)
                        if marks is not None:
                            marks.transcript(transcript, self.current_turn)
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
                                self._set_audio_mode('tour_playback' if self.idle_after_reply else 'off')
                                rid = event.get('response_id') or uuid.uuid4().hex
                                self.on_event(dict(type='response.created', response={'id': rid}))
                            marks = getattr(self, 'speech_marks', None)
                            if marks is not None and not (greeting or transition) and (
                                    event.get('delta') or event.get('text')):
                                marks.reply(rid)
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
                    elif kind == 'response.output_audio.done' and rid is not None and (heard_audio or heard_text):
                        if not heard_text:
                            self.report('doubao.no_reply_text', '本轮播报结束时未收到回复文本。', response_id=rid,
                                        source='transition' if transition else 'greeting' if greeting else 'answer')
                        self.on_event(dict(type='response.done', response={'id': rid,
                                           'status': event.get('status', 'completed')}))
                        state, deadline = 'drain', None
                    elif (kind in {'response.output_audio.done', 'response.done'}
                          and state == 'listen' and awaiting_reply
                          and getattr(self, 'force_submit', False)):
                        self.report('doubao.no_reply', '云端结束本轮但未返回可见回复，重新开放收听。')
                        await self._finish_question()
                        return 'wake' if self.idle_after_reply else 'listen'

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
                        resume_at = self.loop.time() + getattr(self, 'resume_pause_s', 1.0)
                    else:
                        reply_parts.clear()
                        awaiting_reply = False
                        next_upload = 0.0
                        state = 'listen'
                        await self._listen(ws)
                if state == 'narration_pause' and self.loop.time() >= resume_at:
                    await self._finish_question()
                    state, transition = 'wake', False
                    self._set_audio_mode('tour_playback')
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
                frontend = getattr(self, 'frontend', None)
                if frontend is not None and not frontend.current(pcm, self.speaker.processing_token()):
                    continue
                if state == 'listen' and not awaiting_reply:
                    await self._send_event(ws, 'input_audio_buffer.append', audio=base64.b64encode(pcm).decode('ascii'))
                    self.stats['uploaded_bytes'] += len(pcm)
                    if getattr(self, 'audio_diagnostic', None) is not None:
                        self.audio_diagnostic.write('microphone-uploaded', pcm, time.monotonic(),
                            capture_seq=getattr(pcm, 'capture_seq', None),
                            capture_received_at=getattr(pcm, 'capture_received_at', None),
                            frontend_epoch=getattr(pcm, 'epoch', None))
                    next_upload = max(next_upload + .02, self.loop.time() + .01)
                    if not uploaded:
                        uploaded = True
                        self.report('doubao.first_uplink', '已发送本轮首帧麦克风音频。',
                                    turn=self.current_turn + 1)
                    endpoint = getattr(self, 'endpoint', None)
                    if endpoint is not None:
                        was_started = endpoint.started
                        ended = endpoint.accept(pcm)
                        if endpoint.started and not was_started:
                            self.report('doubao.local_vad_start', '本地VAD检测到人声。',
                                        input_samples=endpoint.samples)
                        if ended:
                            # The triggering frame (including silence tail) has
                            # already been sent. Queue backlog is never a clock:
                            # decide only on the same ordered PCM sent upstream.
                            awaiting_reply = True
                            self._set_audio_mode('off')
                            await self._send_event(ws, 'input_audio_buffer.commit')
                            await self._send_event(ws, 'input_audio_mute.commit')
                            deadline = self.loop.time() + 12
                            self.report('doubao.explicit_submit', '本地VAD判停，已显式提交输入。',
                                        input_samples=endpoint.samples,
                                        response_create=bool(getattr(self, 'input_commit_events', False)))
                elif (state == 'wake' or (self.idle_after_reply and self.voice_interrupt_enabled
                                          and state in {'reply', 'drain'})) and self._detect_wake(pcm):
                    if self.idle_after_reply:
                        await self._wake_tour(ws, state, rid, 'wake_word')
                        return 'listen'
                    if state == 'wake':
                        if self.doubao['greeting']:
                            state, greeting = 'reply', True
                            self._set_audio_mode('off')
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
            self._set_audio_mode('off')
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)

    def _interrupt(self, rid, reason):
        self._finish_speech_marks('interrupted:'+reason)
        if rid is not None:
            if reason=='terminal_command' and self.gesture_enabled and self.gestures is not None:self.gestures.submit('cancel',rid,reason='conversation_answer_interrupted')
            self.discarded.add(rid)
            self.speaker.cancel(rid, reason)
            self.on_event(dict(type='response.done', response={'id': rid, 'status': 'cancelled'}))
        self._discard_microphone()
        self.wake.reset()
        self.report('doubao.interrupt', '已停止本轮回复。', reason=reason)
