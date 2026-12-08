"""Half-duplex visitor questions during an existing prepared tour."""
import asyncio
import json
import re
import threading

from GuideBot.conversation.doubao import DoubaoSession
from GuideBot.conversation.stepfun import RealtimeSession
from GuideBot.tour.session import TourSession
from GuideBot.tour.assets import read_pcm
from GuideBot.tour.resume import remaining_gestures, sentence_start, transition_text


class DoubaoTourSession(TourSession, DoubaoSession):
    idle_after_reply = True
    voice_interrupt_enabled = False
    question_timeout_s = 10
    wake_options = {"threshold": 0.005, "gain": 1.8, "score": 3.0, "max_active_paths": 8}
    opening_wake_options = {"threshold": 0.005, "gain": 1.8, "score": 5.0, "max_active_paths": 16}

    def __init__(self, *args, **kwargs):
        # Keep a programmatic opt-in while the tour defaults to Enter only.
        self.voice_interrupt_enabled = kwargs.pop('voice_interrupt_enabled', False)
        if type(self.voice_interrupt_enabled) is not bool:
            raise ValueError('voice_interrupt_enabled must be boolean')
        super().__init__(*args, **kwargs)
        from GuideBot.conversation.doubao import WakeWord
        self.opening_wake = WakeWord(self.doubao['wake_files'], **self.opening_wake_options) if self.voice_interrupt_enabled else None
        self.opening_wake_active = False
        self.resume_point = None
        self.resume_catalog = None
        self.resume_segments = (self.prepared_gestures or {}).get('segments', {})

    def _detect_wake(self, pcm):
        if getattr(self, 'opening_wake', None) is None:
            return self.wake.detect(pcm)
        snapshot = self.last_snapshot
        opening = (getattr(self, 'opening_wake', None) is not None
                   and snapshot['phase'] == 'NARRATING'
                   and snapshot['interaction'] == 'LISTENING'
                   and snapshot['point_id'] == self.tour.points[0]['id'])
        if opening != getattr(self, 'opening_wake_active', False):
            self.wake.reset()
            if getattr(self, 'opening_wake', None) is not None:
                self.opening_wake.reset()
        self.opening_wake_active = opening
        return (self.opening_wake if opening else self.wake).detect(pcm)

    def _ready_message(self):
        if getattr(getattr(self, 'tour', None), 'integrated', False):
            return '语音服务已就绪，接下来前往第一讲解点；到点转向后开始讲解。'
        return super()._ready_message()

    def _can_begin_question(self):
        return not getattr(getattr(self, 'tour', None), 'integrated', False) or self.last_snapshot['phase'] in {'NARRATING','PAUSED'}

    def on_event(self, event):
        # The transport owns the cloud turn. The tour thread owns narration and controls.
        RealtimeSession.on_event(self, event)

    def _send(self, kind, **fields):
        # Context is read at the next connection. The transport cancels the old reply.
        if kind not in {'session.update', 'response.cancel'}:
            raise ValueError(f'Unsupported tour event for SeedDuplex: {kind}')

    def _request_initial_base_pose(self):
        if self.prepared_gestures is None:
            RealtimeSession._request_initial_base_pose(self)

    def _dialog_instructions(self):
        return '\n\n'.join((
            self.last_context,
            self.doubao['knowledge'],
            '本轮播放器确定的续讲开头：' + (self._tour_state()['续讲开头'] or '无'),
            '每轮回答前调用 get_tour_state 一次，重复提问也一样。以本轮工具结果为准。'
            '用一两句口语简短回答。园区事实无法确认时，请引导游客咨询人工服务台。'
            '避免复述续讲开头、猜测下一个点位或解释工具和播放流程。'
            '如果有续讲开头，回答末尾加一句以“我们接着”开头的简短过渡语。'
            '点出续讲首句的具体对象或主题，讲稿内容留给录音。没有续讲开头时只回答问题。',
        ))

    def _dialog_tools(self):
        return [{
            'type': 'function', 'name': 'get_tour_state',
            'description': '读取当前讲解点、已完成片段和播放器确定的续讲开头。每次回答前调用一次。',
            'parameters': {'type': 'object', 'properties': {}, 'required': []},
        }]

    def _tour_state(self):
        snapshot = self.last_snapshot
        point = next(point for point in self.tour.points if point['id'] == snapshot['point_id'])
        index = snapshot['segment_index']
        segments = point['segments']
        current = segments[index]['text'] if index < len(segments) else ''
        resume = current if snapshot['phase'] == 'NARRATING' else ''
        cue = self.resume_point
        if resume and cue and cue['key'] == segments[index]['key']:
            offset_s, opening = cue['offset_s'], cue['opening']
        else:
            offset_s, opening = sentence_start(resume, [], 0.0) if resume else (0.0, '')
        return {
            '当前点位': point['name'],
            '导览阶段': snapshot['phase'],
            '当前段号': index + 1 if current else None,
            '已完成片段': ''.join(segment['text'] for segment in segments[:index]),
            '被打断片段': current if resume else '',
            '片段内播放进度': '未确认' if resume else None,
            '续讲开头': opening,
            '续讲音频偏移秒': offset_s if resume else None,
            '当前点位讲稿': point['script'],
        }

    async def _handle_tool_calls(self, ws, items):
        results = []
        for item in items:
            if item.get('name') == 'get_tour_state' and item.get('call_id'):
                results.append({
                    'role': 'tool', 'call_id': item['call_id'],
                    'content': [{'type': 'input_text',
                                 'text': json.dumps(self._tour_state(), ensure_ascii=False)}],
                })
        if results:
            await self._send_event(ws, 'conversation.item.create', items=results)
            self.report('doubao.tour_state', '已向豆包返回当前导览和续讲状态。')

    async def _tour_event(self, kind):
        acknowledged = threading.Event()
        self._enqueue('transport', (kind, acknowledged))
        while not acknowledged.is_set() and not self.stopping.is_set():
            await asyncio.sleep(.01)

    async def _transport_ready(self):
        await self._tour_event('start')

    async def _begin_question(self, source='wake_word'):
        if source == 'terminal_enter':
            self.report('doubao.terminal_wake', '已收到终端回车，正在准备收音。', source=source)
        else:
            self.report('doubao.wake_detected', '已识别唤醒词，正在准备收音。', source=source,
                        wake_options=dict(self.opening_wake_options if getattr(self, 'opening_wake_active', False) else self.wake_options))
        await self._tour_event('question_begin')
        # Each question carries a newly captured cue. Reusing a dialog can retain the old topic.
        self.dialog_id = None

    def _resume_transition(self, reply_text):
        if self._question_cancelled() or self.last_snapshot['phase'] != 'NARRATING':
            return None
        state = self._tour_state()
        text = reply_text.rstrip('。！？!?；”’」』）】" \t\r\n')
        last_sentence = re.split(r'[。！？!?；]+', text)[-1].lstrip('”’」』）】" \t\r\n')
        if last_sentence.startswith('我们接着'):
            self.report('doubao.model_transition', last_sentence)
            return None
        return transition_text(state['当前点位'], state['续讲开头'])

    async def _finish_question(self):
        await self._tour_event('question_finish')

    def _interrupt(self, rid, reason):
        if rid is not None and reason in {'wake_word', 'terminal_enter'} and self.gesture_enabled and self.gestures is not None:
            # A reply may have drained just before the wake word was detected.
            self.gestures.submit('cancel', rid, reason='tour_answer_interrupted')
        super()._interrupt(rid, reason)

    def _question_cancelled(self):
        return self.last_snapshot['interaction'] != 'INTERRUPT_PENDING'

    def _capture_resume_point(self):
        rid = self.tour.output_id
        if self.tour.phase != 'NARRATING' or rid is None:
            return
        segment = self.tour.point['segments'][self.tour.segment_index]
        key = segment['key']
        previous = self.resume_point
        base = previous['offset_s'] if previous and previous['key'] == key else 0.0
        played = base + self.speaker.estimated_played_seconds(rid)
        cached = self.resume_segments.get(key) or segment.get('manual', {}).get('prepared', {})
        anchors = cached.get('anchors', ())
        pcm = read_pcm(self.bundle, key) if anchors else None
        offset_s, opening = sentence_start(segment['text'], anchors, played, pcm,
                                         resume_points=cached.get('resume_points'))
        clamped = False
        if cached.get('resume_points') is not None and previous and previous['key'] == key and offset_s < base:
            # A second interrupt during cached preroll silence must not go backwards.
            offset_s, opening = base, previous['opening']
            clamped = True
        self.resume_point = dict(key=key, offset_s=offset_s, opening=opening)
        diagnostic = {}
        markers = cached.get('resume_points') or []
        if markers and markers[0].get('map_version') == 2:
            marker = next(m for m in markers if m['offset_samples'] == round(offset_s*24000))
            self.resume_point['sentence_id'] = marker['sentence_id']
            diagnostic = dict(sentence_id=marker['sentence_id'],
                source_pcm_sha256=marker['source_pcm_sha256'], offset_samples=marker['offset_samples'],
                sentence_start_s=marker['start_s'], selection_reason=marker['selection_reason'],
                kept_current_sentence=bool(previous and offset_s == base),
                prevented_backward_selection=clamped,
                playhead_method='submitted_audio_minus_estimated_queue',
                previous_offset_s=base)
        self.report('tour.resume_point', opening, point_id=self.tour.point['id'],
                    segment_index=self.tour.segment_index, estimated_played_s=played,
                    offset_s=offset_s, **diagnostic)

    def _narration(self, key):
        _, prepared = super()._narration(key)
        cue = self.resume_point
        if cue is None or cue['key'] != key:
            return 0.0, prepared
        offset_s = cue['offset_s']
        if offset_s and prepared is not None:
            if self.resume_catalog is None:
                from GuideBot.gesture.catalog import Catalog
                self.resume_catalog = Catalog()
            prepared = remaining_gestures(prepared, offset_s, self.resume_catalog)
        return offset_s, prepared

    def _dispatch(self, kind, **fields):
        if (kind == 'playback_drained' and self.last_snapshot['phase'] == 'NARRATING'
                and fields['response_id'] in self.response_numbers):
            # This answer hands control back to narration when the speaker drains.
            if self.gestures is not None:
                self.gestures.submit('cancel', fields['response_id'], reason='tour_segment_handoff')
            return
        if kind == 'question_begin':
            self._capture_resume_point()
        elif kind == 'playback_drained' and fields['response_id'] == self.tour.output_id:
            self.resume_point = None
        elif kind == 'play_point' and type(fields['index']) is int and 0 <= fields['index'] < len(self.tour.points):
            self.resume_point = None
        super()._dispatch(kind, **fields)
        if (kind == 'question_begin' and self.gesture_enabled and self.gestures is not None
                and self.last_snapshot['interaction'] == 'INTERRUPT_PENDING'):
            # A wake can arrive after playback drains, when no discard callback requests rest.
            self.gestures.request_base_pose('tour_question_begin')
