"""StepFun cloud protocol over the shared M260C wake/listen/marker policy."""
import asyncio
import audioop
from datetime import datetime, timedelta, timezone
import base64
from contextlib import asynccontextmanager
import json
import os
import re
import time
import threading
import wave

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake

from GuideBot.conversation.m260c import M260CSession, audio_settings, park_knowledge
from GuideBot.conversation.knowledge import load_secret, read_conversation_prompt
from GuideBot.conversation.core import MODEL
from GuideBot.speech import voice

URL = 'wss://api.stepfun.com/v1/realtime?model=' + MODEL


def settings(options):
    knowledge = park_knowledge()
    lead_ms = int(os.getenv('GUIDEBOT_STEPFUN_PLAYBACK_LEAD_MS',
                            os.getenv('GUIDEBOT_DOUBAO_PLAYBACK_LEAD_MS', '0')))
    if not 0 <= lead_ms <= 2000:
        raise ValueError('StepFun playback lead must be 0..2000 ms')
    result = dict(secret=load_secret(), instructions=read_conversation_prompt()+'\n\n'+knowledge,
                  vector_store_id=None, audio=audio_settings(), voice=voice(options.get('voice')),
                  greeting=os.getenv('GUIDEBOT_VOICE_GREETING', os.getenv('GUIDEBOT_DOUBAO_GREETING', '1')) != '0',
                  knowledge=knowledge, hotwords=[], lead_ms=lead_ms)
    result['audio'].update(listen_denoise=True, listen_agc=True)
    result['web_search'] = os.getenv('STEP_WEBSEARCH', '1') != '0'
    if options.get('sync_knowledge_before_start'):
        from GuideBot.configuration import USER_CONFIG_DIRECTORY
        from GuideBot.conversation.knowledge import sync_knowledge
        result['vector_store_id'] = sync_knowledge(
            USER_CONFIG_DIRECTORY/'conversation'/'knowledge', secret=result['secret']).vector_store_id
    return result


class StepFunDialogue:
    """Translate cloud messages only; microphone policy remains in Frontend."""
    def __init__(self, ws, *, trace=None, wire=None, force_submit=False, search=None, tools=None, tool_handler=None):
        self.ws, self.trace, self.wire = ws, trace, wire
        self.rate_state = None
        self.muted = True
        self.response_id = None
        self.phase = 0
        self.force_submit = force_submit
        self.submitted = False
        self.search = search
        self.tools, self.tool_handler = tools, tool_handler
        self.tool_calls = {}
        self.finished_calls = set()
        self.search_count = 0
        self.tool_count = 0
        self.search_date = None
        self.search_limit = int(os.getenv("STEP_SEARCH_MAX_CALLS", "3"))
        if not 1 <= self.search_limit <= 6:raise ValueError("STEP_SEARCH_MAX_CALLS must be 1..6")

    def _observe(self, event):
        if self.trace is not None:
            fields = {key: event[key] for key in ('item_id', 'transcript', 'audio_start_ms', 'audio_end_ms')
                      if key in event}
            if event['type'] == 'session.updated':
                session = event.get('session') or {}
                fields.update(turn_detection_present='turn_detection' in session,
                              turn_detection=session.get('turn_detection'))
            rid = event.get('response_id') or (event.get('response') or {}).get('id')
            if rid:
                fields['provider_response_id'] = rid
            if (event.get('response') or {}).get('status'):
                fields['provider_status'] = event['response']['status']
            self.trace('stepfun.cloud.'+event['type'], **fields)

    async def initialize(self, instructions, selected_voice, vad_energy, vector_store_id=None):
        if self.search is not None:
            from GuideBot.conversation.stepfun.search import VOICE_SEARCH_POLICY
            date=re.search(r'当前北京时间日期为(20\d{2})年(\d{1,2})月(\d{1,2})日',instructions)
            if date:self.search_date='{}-{:02d}-{:02d}'.format(date[1],int(date[2]),int(date[3]))
            else:
                now=datetime.now(timezone(timedelta(hours=8)))
                self.search_date=now.date().isoformat()
                instructions+='\n当前北京时间日期为{}年{}月{}日。'.format(now.year,now.month,now.day)
            instructions+='\n\n'+VOICE_SEARCH_POLICY
        while True:
            event = json.loads(await self.ws.recv())
            self._observe(event)
            if event['type'] == 'error':
                return event
            if event['type'] == 'session.created':
                session = dict(modalities=['text', 'audio'], instructions=instructions,
                               input_audio_format='pcm16', output_audio_format='pcm16', voice=selected_voice,
                               turn_detection=dict(type='server_vad', prefix_padding_ms=500,
                                                   silence_duration_ms=300,
                                                   energy_awakeness_threshold=vad_energy))
                if vector_store_id:
                    session['tools'] = [dict(type='retrieval', function=dict(
                        name='guidebot_knowledge', description='检索园区资料',
                        options=dict(vector_store_id=vector_store_id,
                                     prompt_template='参考资料：{{knowledge}}。用户问题：{{query}}。仅据资料回答。')))]
                if self.force_submit:
                    session['turn_detection'] = None
                if self.search is not None:
                    from GuideBot.conversation.stepfun.search import TOOL
                    session.setdefault('tools', []).append(TOOL)
                if self.tools:
                    session.setdefault('tools', []).extend(self.tools)
                await self.ws.send(json.dumps(dict(type='session.update', session=session), ensure_ascii=False))
            elif event['type'] == 'session.updated':
                session = event['session']
                if session.get('model', MODEL) != MODEL:
                    raise RuntimeError('StepFun returned an unexpected model')
                detection = session.get('turn_detection')
                # StepFun echoes a disabled detector as {"type": ""}, not
                # necessarily JSON null. Still reject missing/unknown modes.
                disabled = ('turn_detection' in session and (detection is None or
                            isinstance(detection, dict) and detection.get('type') == ''))
                if self.force_submit and not disabled:
                    raise RuntimeError('StepFun did not disable server_vad for explicit submission')
                if not self.force_submit and (session.get('turn_detection') or {}).get('type') != 'server_vad':
                    raise RuntimeError('StepFun did not enable server_vad')
                if vector_store_id and not any(
                        tool.get('type') == 'retrieval' and
                        tool.get('function', {}).get('options', {}).get('vector_store_id') == vector_store_id
                        for tool in (session.get('tools') or [])):
                    raise RuntimeError('StepFun did not confirm the requested knowledge store')
                if self.search is not None and not any(t.get('type') == 'function' and
                        t.get('function', {}).get('name') == 'web_search' for t in session.get('tools', [])):
                    raise RuntimeError('StepFun did not confirm the web search tool')
                return event

    async def send(self, message):
        event = json.loads(message)
        kind = event['type']
        if kind == 'input_audio_unmute.commit':
            self.muted = False
            self.submitted = False
            self.search_count = 0
            self.tool_count = 0
            self.rate_state = None
            self.phase += 1
            await self.ws.send(json.dumps(dict(type='input_audio_buffer.clear')))
        elif kind == 'input_audio_mute.commit':
            self.muted = True
        elif kind == 'input_audio_buffer.append':
            if self.muted or self.submitted:
                raise RuntimeError('StepFun upload attempted outside listening')
            source = base64.b64decode(event['audio'])
            converted, self.rate_state = audioop.ratecv(source, 2, 1, 16000, 24000, self.rate_state)
            await self.ws.send(json.dumps(dict(type=kind, audio=base64.b64encode(converted).decode('ascii'))))
            if self.wire is not None:
                self.wire(converted, len(source)//2, self.phase)
        elif kind == 'input_audio_buffer.commit':
            if not self.force_submit or self.muted or self.submitted:
                raise RuntimeError('StepFun explicit commit outside an active forced input')
            self.submitted = True
            await self.ws.send(json.dumps(dict(type='input_audio_buffer.commit')))
            await self.ws.send(json.dumps(dict(type='response.create')))
        elif kind == 'speech_text_buffer.commit':
            # Greeting/transition text is a request; no microphone commit is used.
            await self.ws.send(json.dumps(dict(type='conversation.item.create', item=dict(
                type='message', role='user', content=[dict(type='input_text', text='请原样说：'+event['text'])])), ensure_ascii=False))
            await self.ws.send(json.dumps(dict(type='response.create', response=dict(
                modalities=['text', 'audio'], instructions='只原样说出用户要求的句子，不加其他内容。'))))
        elif kind == 'response.cancel':
            await self.ws.send(message)
        else:
            raise ValueError('Unsupported shared voice event: '+kind)

    async def recv(self):
        while True:
            event = json.loads(await self.ws.recv())
            self._observe(event)
            kind = event['type']
            if (self.search is not None or self.tool_handler is not None) and kind == 'response.function_call_arguments.done':
                self._remember_tool(event)
                return json.dumps(dict(type=kind, items=[], pending_search=True))
            if (self.search is not None or self.tool_handler is not None) and kind == 'response.output_item.done':
                if (event.get('item') or {}).get('type') == 'function_call':
                    self._remember_tool(event['item'])
                continue
            if kind == 'response.created':
                self.response_id = event['response']['id']
                continue
            if kind == 'response.audio.delta':
                return json.dumps(dict(type='response.output_audio.delta', delta=event['delta'],
                                       response_id=event.get('response_id', self.response_id)))
            if kind in {'response.audio_transcript.delta', 'response.text.delta'}:
                return json.dumps(dict(type='response.output_text.delta', delta=event.get('delta', ''),
                                       response_id=event.get('response_id', self.response_id)))
            if kind in {'response.audio_transcript.done', 'response.text.done'}:
                return json.dumps(dict(type='response.output_text.done',
                                       text=event.get('transcript') or event.get('text', ''),
                                       response_id=event.get('response_id', self.response_id)))
            if kind == 'response.done':
                response = event['response']
                if response.get('status') not in {'completed', 'incomplete'}:
                    raise RuntimeError('StepFun response ended: '+str(response.get('status')))
                if self.tool_calls:
                    if await self._search_results():
                        return json.dumps(dict(type='response.output_audio.done', response_id=response.get('id'), status='completed'))
                    continue  # A tool preamble is not the end of the answer.
                return json.dumps(dict(type='response.output_audio.done', response_id=response.get('id'),
                                       status=response.get('status', 'completed')))
            if kind == 'input_audio_buffer.committed':
                return json.dumps(event)
            if kind == 'input_audio_buffer.speech_started':
                return json.dumps(dict(type='conversation.item.input_audio_transcription.started',
                                       item_id=event.get('item_id')))
            if kind.startswith('conversation.item.input_audio_transcription.') or kind == 'error':
                return json.dumps(event, ensure_ascii=False)

    def _remember_tool(self, item):
        call_id = item.get('call_id')
        if call_id and call_id not in self.finished_calls:
            self.tool_calls[call_id] = item

    async def _search_results(self):
        finish = False
        custom = False
        for call_id, item in list(self.tool_calls.items()):
            self.tool_count += 1
            if self.tool_count > 12:
                raise RuntimeError('StepFun exceeded tool call retry limit')
            if item.get('name') == 'web_search':
                self.search_count += 1
            if self.search_count > 6:
                raise RuntimeError('StepFun exceeded web search retry limit')
            try:
                args = json.loads(item.get('arguments') or '{}')
            except (ValueError, TypeError):
                args = {}
            query = args.get('query') if isinstance(args, dict) else None
            if item.get('name') != 'web_search' and self.tool_handler is not None and isinstance(args, dict):
                custom = True
                result = dict(self.tool_handler(item.get('name'), args))
                finish = bool(result.pop('_finish_response', False)) or finish
            elif item.get('name') != 'web_search' or not isinstance(query, str) or self.search is None:
                result = dict(ok=False, error='invalid_tool_call')
            elif self.search_count > self.search_limit:
                result = dict(ok=False, error='search_limit_reached')
            else:
                if self.trace:self.trace('stepfun.search.started',call_id=call_id,query=query)
                result = await self.search(query)
            if self.trace:
                self.trace('stepfun.search.completed', call_id=call_id, result=result)
            await self.ws.send(json.dumps(dict(type='conversation.item.create', item=dict(
                type='function_call_output', call_id=call_id,
                output=json.dumps(result, ensure_ascii=False))), ensure_ascii=False))
            self.finished_calls.add(call_id)
            del self.tool_calls[call_id]
        from GuideBot.conversation.stepfun.search import VOICE_SEARCH_POLICY
        if not finish:
            await self.ws.send(json.dumps(dict(type='response.create', response={} if custom else dict(instructions=VOICE_SEARCH_POLICY))))
        return finish

    async def close(self):
        await self.ws.close()


class StepFunM260CSession(M260CSession):
    """Reuse M260C and half-duplex policy, replacing only the cloud adapter."""
    input_commit_events = True

    def _start_transport(self):
        self.thread = threading.Thread(target=self._run_doubao, name='stepfun-m260c', daemon=True)
        self.thread.start()

    def __init__(self, *args, stepfun, **kwargs):
        self.web_search_enabled = stepfun.get('web_search', False)
        self.wire_wave = self.wire_index = None
        self.wire_samples = self.wire_input_samples = 0
        super().__init__(*args, provider_options=stepfun, **kwargs)

    def report(self, stage, message, *args, **kwargs):
        return super().report(stage.replace('doubao.', 'stepfun.'), message.replace('豆包', 'StepFun'),
                              *args, **kwargs)

    def _ready_message(self):
        return super()._ready_message().replace('豆包', 'StepFun')

    def _decode(self, message):
        event = json.loads(message)
        if event['type'] == 'error':
            error = event.get('error') or event
            detail = str(error.get('message', error.get('code', 'unknown'))).replace(self.secret, '<REDACTED>')
            raise RuntimeError('StepFun: '+' '.join(detail.split())[:1500])
        return event

    def _wire_audio(self, pcm, input_samples, phase):
        output_offset, input_offset = self.wire_samples, self.wire_input_samples
        self.wire_samples += len(pcm)//2
        self.wire_input_samples += input_samples
        if not self.diagnose_audio:
            return
        if self.wire_wave is None:
            self.wire_wave = wave.open(str(self.directory/'microphone-uploaded-24k.wav'), 'wb')
            self.wire_wave.setparams((1, 2, 24000, 0, 'NONE', ''))
            self.wire_index = (self.directory/'stepfun-uplink-index.jsonl').open('w')
        self.wire_wave.writeframesraw(pcm)
        self.wire_index.write(json.dumps(dict(elapsed=time.monotonic()-self.started_at,
            sample_offset=output_offset, samples=len(pcm)//2,
            input_sample_offset_16k=input_offset, input_samples_16k=input_samples,
            listen_phase=phase))+'\n')
        self.wire_index.flush()

    @asynccontextmanager
    async def _connected_dialog(self):
        dialogue = None
        for attempt in range(1, self.connect_attempts+1):
            self.report('stepfun.connecting', f'正在连接StepFun（{attempt}/{self.connect_attempts}）。')
            try:
                ws = await connect(URL, additional_headers={'Authorization': 'Bearer '+self.secret},
                                   open_timeout=self.handshake_timeout_s, close_timeout=1, max_size=2**24)
                dialogue = StepFunDialogue(ws, trace=self._audio_trace, wire=self._wire_audio,
                                          force_submit=getattr(self, 'force_submit', False),
                                          search=self._search_web if getattr(self, 'web_search_enabled', False) else None,
                                          tools=self._stepfun_tools(), tool_handler=self._stepfun_tool_handler())
                self.report('stepfun.handshake_ready', 'StepFun加密连接已建立。')
                event = await asyncio.wait_for(dialogue.initialize(self._dialog_instructions(), self.voice,
                    self.vad_energy, self.vector_store_id), self.dialog_timeout_s)
                self._decode(json.dumps(event))
                self.session = event['session']
                self.report('stepfun.dialog_ready', 'StepFun云端会话已就绪。',
                            model=MODEL, turn_detection=event.get('session', {}).get('turn_detection'),
                            web_search=getattr(self, 'web_search_enabled', False))
                break
            except (asyncio.TimeoutError, OSError, ConnectionClosed, InvalidHandshake):
                if dialogue is not None:
                    await dialogue.close()
                    dialogue = None
                if attempt == self.connect_attempts:
                    raise
                await asyncio.sleep(attempt)
            except BaseException:
                if dialogue is not None:
                    await dialogue.close()
                raise
        try:
            yield dialogue
        finally:
            if dialogue is not None:
                await dialogue.close()

    def _stepfun_tools(self):
        return None

    def _stepfun_tool_handler(self):
        return None

    async def _search_web(self, query):
        from GuideBot.conversation.stepfun.search import search
        return await asyncio.get_running_loop().run_in_executor(None, search, self.secret, query)

    def stop(self):
        try:
            result = super().stop()
            result.update(model=MODEL, cloud_rate=24000, frontend_rate=16000,
                          voice_provider='stepfun', uploaded_wire_samples=self.wire_samples,
                          uploaded_frontend_bytes=result.get('uploaded_bytes', 0),
                          uploaded_bytes=self.wire_samples*2)
            return result
        finally:
            if self.wire_wave is not None:
                self.wire_wave.close()
                self.wire_wave = None
            if self.wire_index is not None:
                self.wire_index.close()
                self.wire_index = None
