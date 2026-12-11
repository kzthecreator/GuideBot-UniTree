"""Qwen visitor answers with the same M260C and prepared-tour controller."""
import asyncio
import base64
import json
from contextlib import asynccontextmanager
import os
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from GuideBot.conversation.providers.qwen.protocol import QwenDialogue
from GuideBot.conversation.providers.qwen.session import QwenM260CSession
from GuideBot.conversation.providers.qwen.voiceprint import ConversationHistory
from GuideBot.task.guide.doubao import TourQuestionSession
from GuideBot.task.guide.qwen_connection import NarrationConnection


async def seed_first_smart_turn(dialogue):
    history = ConversationHistory(1)
    history.pairs.append(('greeting', '你好', '你好，我是香洲创港中心的导览机器人。'))
    await history.sync(dialogue, set())


class QwenTourSession(TourQuestionSession, QwenM260CSession):
    """Keep wake/Enter interruption, resume cues, playback and actions local."""

    buffer_tour_question = True
    question_after_stop = True
    preview_during_narration = False
    separate_listen_dsp = True
    recover_ambient_question = True
    repeat_unanswered_question = True
    retry_audio_asset = 'guide_retry'

    def __init__(self, *args, **kwargs):
        self.resume_pause_s = resume_gap_ms() / 1000
        super().__init__(*args, **kwargs)

    def _transition_cut(self):
        planner = getattr(self, 'planner', None)
        if (planner is None or self._question_cancelled() or self.tour.phase != 'NARRATING'
                or not (planner.selected or (planner.hybrid and planner.interruption_id))):
            return None
        return planner.selected or planner.previous_boundary()

    async def _prepare_tour_transition(self, reply_text):
        cut = self._transition_cut()
        if not cut or not reply_text.strip():
            return None
        instructions = (
            '你是展厅导览员。根据刚才的回答和下一段讲稿，生成并朗读一句简短自然的过渡语。'
            '用一句约十五到二十个字的过渡语引出续讲开头。只预告下一段确实会讲到的主题。'
            '如果问答与下一段主题不同，用简短转场，避免承诺继续解释刚才的问题。'
            '输入是上下文资料，只输出一句过渡语。'
        )
        offset = cut.get('text_offset')
        continuation = self.planner.text[offset:offset + 150] if isinstance(offset, int) else cut['next_text']
        context = json.dumps({'刚才的回答': reply_text[-1600:],
                              '续讲开头': cut['next_text'],
                              '续讲段落': continuation}, ensure_ascii=False)
        pcm = bytearray()
        transcript = ''
        try:
            async with connect(
                self.provider_options['url'], additional_headers={'Authorization': 'Bearer ' + self.secret},
                open_timeout=self.handshake_timeout_s, close_timeout=1,
            ) as ws:
                dialogue = QwenDialogue(ws, turn_mode=None, enable_search=False,
                                        speech_rate=self.speech_speed, secret=self.secret)
                await asyncio.wait_for(dialogue.initialize(instructions, self.voice), self.dialog_timeout_s)
                await dialogue.emit('conversation.item.create', item=dict(
                    type='message', role='user', content=[dict(type='input_text', text=context)]))
                await dialogue.emit('response.create')
                while True:
                    event = json.loads(await dialogue.recv())
                    kind = event['type']
                    if kind == 'response.output_audio.delta':
                        pcm.extend(base64.b64decode(event['delta'], validate=True))
                        if len(pcm) > 48000 * 7:
                            self._audio_trace('tour.transition_generation_failed', reason='audio_too_long')
                            return None
                    elif kind == 'response.output_text.done':
                        transcript = event['text']
                    elif kind == 'response.output_audio.done':
                        if event.get('status') == 'completed' and transcript.strip() and pcm and len(pcm) % 2 == 0:
                            return cut['audio_offset_s'], transcript, bytes(pcm)
                        return None
                    elif kind == 'error':
                        self._audio_trace('tour.transition_generation_failed', reason='provider_error')
                        return None
        except (OSError, asyncio.TimeoutError, RuntimeError, ValueError, ConnectionClosed) as error:
            self._audio_trace('tour.transition_generation_failed', error_type=type(error).__name__)
            return None

    async def _play_tour_transition(self, preparation):
        cut = self._transition_cut()
        if cut is None:
            if preparation is not None:
                preparation.cancel()
            return
        await asyncio.sleep(.5)
        if self.stopping.is_set() or self._question_cancelled():
            if preparation is not None:
                preparation.cancel()
            return
        if preparation is not None:
            if not preparation.done():
                self._audio_trace('tour.transition_generation_failed', reason='playback_deadline')
                preparation.cancel()
            elif not preparation.cancelled() and preparation.exception() is None:
                generated = preparation.result()
                if generated and generated[0] == cut['audio_offset_s']:
                    _, transcript, pcm = generated
                    self.report('tour.resume_transition', transcript, source='qwen',
                                offset_s=cut['audio_offset_s'])
                    await self._play_prompt_pcm(pcm)
                    return
        topic = cut.get('topic_id', '')
        hint = cut.get('bridge_hint', '我们接着刚才的内容继续讲解。')
        self.report('tour.resume_transition', hint, source='local', topic_id=topic, offset_s=cut['audio_offset_s'])
        filename = f'{topic}.wav' if topic else 'audio.wav'
        await self._play_local_prompt('guide_resume_transition', filename=filename)

    @asynccontextmanager
    async def _connected_dialog(self):
        open_dialog = super()._connected_dialog
        connection = None

        @asynccontextmanager
        async def factory():
            async with open_dialog() as dialogue:
                if (getattr(dialogue, 'turn_mode', None) == 'smart_turn_v2'
                        and (connection is None or not connection.question_started)):
                    try:
                        await asyncio.wait_for(seed_first_smart_turn(dialogue), 2)
                    except (RuntimeError, asyncio.TimeoutError, OSError, ConnectionClosed) as error:
                        self._audio_trace('tour.qwen_greeting_failed', error_type=type(error).__name__)
                    else:
                        self._audio_trace('tour.qwen_greeting_ready')
                yield dialogue

        context = factory()
        dialogue = await context.__aenter__()
        connection = NarrationConnection((context, dialogue), factory, self._audio_trace)
        try:
            yield connection
        finally:
            await connection.close()

    async def _tour_waiting_for_wake(self, ws, receiver=None):
        if isinstance(ws, NarrationConnection):
            if receiver is not None:
                receiver.cancel()
                await asyncio.gather(receiver, return_exceptions=True)
            ws.wait_for_wake()
            self.tour_dialog_reusable = True
            if receiver is not None:
                return asyncio.create_task(ws.recv())
        return receiver

    async def _reuse_question_dialog(self, ws):
        if isinstance(ws, NarrationConnection):
            return await ws.update_question_context(self._dialog_instructions())
        update_context = getattr(ws, 'update_question_context', None)
        if update_context is None:
            return False
        try:
            reusable = await asyncio.wait_for(update_context(self._dialog_instructions()), .35)
        except (asyncio.TimeoutError, OSError, ConnectionClosed):
            reusable = False
        self._audio_trace('tour.question_dialog', reused=reusable)
        return reusable

    def _ready_message(self):
        return 'Qwen导览已就绪；播放期间说“{}”或按Enter打断提问，回答后由本地恢复讲解。'.format(' / '.join(self.audio_options['wake_words']))


def resume_gap_ms():
    value = int(os.getenv('GUIDEBOT_TOUR_RESUME_GAP_MS', '250'))
    if not 200 <= value <= 300:
        raise ValueError('GUIDEBOT_TOUR_RESUME_GAP_MS 必须为 200 至 300 的整数')
    return value
