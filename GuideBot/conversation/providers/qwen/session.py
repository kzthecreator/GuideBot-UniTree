"""Qwen native realtime cloud over the shared M260C policy."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import math
import threading
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from GuideBot.configuration import USER_CONFIG_DIRECTORY
from GuideBot.conversation.m260c import M260CSession, CloudResponseIdleTimeout, audio_settings
from GuideBot.conversation.knowledge import read_conversation_prompt
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue, MODEL, settings as credentials

CONFIG = USER_CONFIG_DIRECTORY/'conversation/providers/qwen/config/realtime.json'


def settings(options):
    cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
    rate = cfg.get('speech_rate', 1.0)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or not .5 <= rate <= 2:
        raise ValueError('Qwen speech_rate must be a finite number in 0.5..2.0')
    if cfg.get('turn_mode', 'smart_turn_v2') not in ('smart_turn_v2', 'server_vad'):
        raise ValueError('Invalid Qwen turn_mode')
    if type(cfg.get('enable_search', True)) is not bool:
        raise ValueError('Qwen enable_search must be boolean')
    if not isinstance(cfg.get('voice'), str) or not cfg['voice'].strip():
        raise ValueError('Qwen voice must be nonempty')
    if options.get('sync_knowledge_before_start'):
        raise ValueError('Qwen uses local prompt knowledge, not StepFun retrieval sync')
    result = credentials()
    cfg.setdefault('speech_rate', 1.0)
    cfg.setdefault('turn_mode', 'smart_turn_v2')
    cfg.setdefault('enable_search', True)
    result.update(cfg, instructions=read_conversation_prompt(provider='qwen', task=options.get('prompt_task', 'consultant')),
                  knowledge='', vector_store_id=None, audio=audio_settings(),
                  greeting=True, hotwords=[], lead_ms=0)
    result['audio'].update(listen_denoise=True, listen_agc=True)
    return result


class QwenM260CSession(M260CSession):
    input_commit_events = True
    final_asr_is_endpoint = False

    def __init__(self, *args, qwen, **kwargs):
        self.qwen = qwen
        super().__init__(*args, provider_options=qwen, **kwargs)

    def _dialog_instructions(self):
        date = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        return super()._dialog_instructions().replace('{beijing_date}', date)

    def _speech_configuration(self, requested_voice):
        return self.qwen['voice'], self.qwen['speech_rate']

    def _start_transport(self):
        self.thread = threading.Thread(target=self._run_doubao, name='qwen-m260c', daemon=True)
        self.thread.start()

    def report(self, stage, message, *args, **kwargs):
        return super().report(stage.replace('doubao.', 'qwen.'), message.replace('豆包', 'Qwen'), *args, **kwargs)

    def _ready_message(self):
        return super()._ready_message().replace('豆包', 'Qwen').replace('小创', ' / '.join(self.audio_options['wake_words']))

    def _decode(self, message):
        event = json.loads(message)
        if event['type'] == 'error':
            if (event.get('error') or {}).get('code') == 'response_idle_timeout':
                raise CloudResponseIdleTimeout('Qwen response_idle_timeout')
            raise RuntimeError('Qwen: '+str(event.get('error', event)).replace(self.secret, '<REDACTED>'))
        return event

    def _qwen_tools(self):
        return None

    def _qwen_tool_handler(self):
        return None

    @asynccontextmanager
    async def _connected_dialog(self):
        dialogue = None
        for attempt in range(1, self.connect_attempts+1):
            self.report('qwen.connecting', f'正在连接Qwen（{attempt}/{self.connect_attempts}）。')
            try:
                ws = await connect(self.provider_options['url'], additional_headers={'Authorization': 'Bearer '+self.secret},
                                   open_timeout=self.handshake_timeout_s, close_timeout=1, max_size=2**24)
                dialogue = QwenDialogue(ws, trace=self._audio_trace, secret=self.secret,
                    turn_mode=None if self.force_submit else self.provider_options['turn_mode'],
                    speech_rate=self.speech_speed, enable_search=self.provider_options['enable_search'],
                    tools=self._qwen_tools(), tool_handler=self._qwen_tool_handler())
                self.report('qwen.handshake_ready', 'Qwen加密连接已建立。')
                event = await asyncio.wait_for(dialogue.initialize(self._dialog_instructions(), self.voice), self.dialog_timeout_s)
                self._decode(json.dumps(event))
                self.session = event['session']
                self.report('qwen.dialog_ready', 'Qwen云端会话已就绪。',
                            model=MODEL, turn_detection=event.get('session', {}).get('turn_detection'),
                            speech_rate=self.speech_speed, native_search=self.provider_options['enable_search'])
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


    def stop(self):
        result = super().stop()
        result.update(model=MODEL, voice_provider='qwen', cloud_rate=24000,
                      frontend_rate=16000, speech_rate=self.speech_speed)
        return result
