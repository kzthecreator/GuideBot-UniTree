"""Provider-independent narration context and punctuation-boundary resume policy."""
import json
import re
import threading

from GuideBot.actions.catalog import Catalog
from GuideBot.configuration import REPO

from GuideBot.task.guide.resume_planner import ResumePlanner
from GuideBot.task.guide.skills import resume_tool
from GuideBot.task.guide.resume import remaining_gestures


class FunctionResumeMixin:
    resume_pause_s = 0.0
    recording_interrupt_only = True

    def __init__(self, *args, scene_assets, resume_mode='legacy', **kwargs):
        self.scene_assets = scene_assets
        self.planners = {
            key: ResumePlanner(asset['path'] / 'timestamps.json',
                               cuts_file=asset['path'] / 'resume_cuts.json' if resume_mode == 'hybrid' else None)
            for key, asset in scene_assets.items()
        }
        from GuideBot.task.guide.departure import tail_start
        self.departure_markers = {key:tail_start(planner.data) for key,planner in self.planners.items()}
        self.playback_offset = 0.0
        self.departure_prepare = None
        self.departure_release = None
        self.departure_release_thread = None
        self.departure_release_error = None
        self.departure_action_end = 0.
        self.departure_prepared = False
        self.answer_audio_since_context = False
        self.question_content_seen = False
        self.task_completed = threading.Event()
        super().__init__(*args, **kwargs)
        self.voice_interrupt_enabled = False
        self.prepared_gestures = dict(segments={key: asset['actions'] for key, asset in scene_assets.items()}) if self.gesture_enabled else None
        if self.prepared_gestures is not None and 'point_1' in scene_assets:
            from GuideBot.task.guide.gestures import validate_segment
            timings = []
            validate_segment(scene_assets['point_1']['actions'], Catalog(), timings=timings)
            self.departure_action_end = max((row['deadline_s'] for row in timings), default=0.)
        self.resume_segments = (self.prepared_gestures or {}).get('segments', {})

    @property
    def planner(self):
        return self.planners[self.tour.point['id']]

    def _wake_allowed(self):
        self._departure_tick()
        return (not (self.departure_prepared and self.tour.point['id'] == 'point_1') and self.tour.phase == 'NARRATING' and self.tour.interaction == 'LISTENING'
                and self.tour.output_id is not None)

    def _departure_tick(self):
        if (not self.departure_prepare or self.departure_prepared or self.tour.phase != 'NARRATING'
                or self.tour.point['id'] != 'point_1' or self.tour.output_id is None):return
        threshold = self.departure_markers.get(self.tour.point['id'])
        if threshold is None:return
        played = self.playback_offset + self.speaker.estimated_played_seconds(self.tour.output_id)
        if played < threshold:return
        self.departure_prepared = True
        self.report('tour.departure_tail', '进入固定收尾，不再接受唤醒词打断；后台准备下一段导航。',
                    estimated_played_s=played, marker_s=threshold)
        self._set_audio_mode('off')
        self.departure_prepare()

    def _release_tick(self):
        if (not self.departure_prepared or self.departure_release is None
                or self.departure_release_thread is not None or self.tour.point['id'] != 'point_1'
                or self.tour.phase != 'NARRATING' or self.tour.output_id is None):
            return
        rid = self.tour.output_id
        played = self.playback_offset + self.speaker.estimated_played_seconds(rid)
        if played < self.departure_action_end:
            return

        def release():
            try:
                if self.gestures is not None:
                    self.gestures.quiesce_for_navigation(rid)
                self.departure_release()
            except Exception as error:
                self.departure_release_error = error

        self.departure_release_thread = threading.Thread(target=release, daemon=True,
                                                         name='narration-upper-body-release')
        self.departure_release_thread.start()

    def _set_audio_mode(self, mode):
        if mode == 'tour_playback' and not self._wake_allowed():
            mode = 'off'
        return super()._set_audio_mode(mode)

    def request_wake(self):
        if self._wake_allowed():
            return super().request_wake()
        self.report('tour.interrupt_ignored', '仅在讲稿播放期间接受打断。')

    def mark_speech(self, pressed_at=None):
        if self._wake_allowed():
            return dict(handled=False, status='not_listening')
        result = super().mark_speech(pressed_at)
        if self.audio_mode != 'listen':
            result['handled'] = True
        return result

    def _capture_resume_point(self):
        if self.tour.phase != 'NARRATING':
            return
        self.question_content_seen = False
        self.answer_audio_since_context = False
        played = self.playback_offset
        if self.tour.output_id:
            played += self.speaker.estimated_played_seconds(self.tour.output_id)
        token = self.planner.interrupt(played, resume_from=self.playback_offset)
        self.report('tour.planner.interrupted', '已冻结打断位置。', interruption_id=token, estimated_played_s=played)

    def _dialog_instructions(self):
        return '\n\n'.join((self.base_prompt,
            json.dumps(dict(point_id=self.tour.point['id'], interruption_id=self.planner.interruption_id), ensure_ascii=False)))

    def _qwen_tools(self):
        return [resume_tool('qwen')]

    def _qwen_tool_handler(self):
        return self._tool

    def _stepfun_tools(self):
        tool = resume_tool('stepfun')
        return [dict(type='function', function={k:v for k,v in tool.items() if k != 'type'})]

    def _stepfun_tool_handler(self):
        return self._tool

    def _dialog_tools(self):
        return [resume_tool('doubao')]

    async def _handle_tool_calls(self, ws, items):
        results = []
        for item in items:
            try:
                args = item.get('arguments') or {}
                args = json.loads(args) if isinstance(args, str) else args
                result = self._tool(item.get('name'), args)
            except (ValueError, TypeError):
                result = dict(ok=False, error='invalid_arguments')
            result.pop('_finish_response', None)
            if item.get('call_id'):
                results.append(dict(role='tool', call_id=item['call_id'], content=[dict(type='input_text',text=json.dumps(result,ensure_ascii=False))]))
        if results:
            await self._send_event(ws, 'conversation.item.create', items=results)

    def _tool(self, name, args):
        if name != 'tour_resume':
            return dict(ok=False, error='unknown_tool')
        if not isinstance(args, dict) or set(args) - {'action','interruption_id','boundary_id','resume_text'} or not {'action','interruption_id'} <= set(args):
            return dict(ok=False, error='invalid_arguments')
        if any(not isinstance(value, str) for value in args.values()):
            return dict(ok=False, error='invalid_arguments')
        from GuideBot.conversation.providers.qwen.session import QwenM260CSession
        is_qwen = isinstance(self, QwenM260CSession)
        if is_qwen and 'boundary_id' in args:
            return dict(ok=False, error='use_resume_text')
        result = self.planner.call(**args)
        if args['action'] == 'context' and result.get('ok') and not is_qwen:
            # Retain the other providers' existing boundary-ID protocol.
            result['boundaries'] = self.planner.available_boundaries()
            self.answer_audio_since_context = False
        self.report('tour.planner.function', '处理续播函数。', action=args['action'], result=result)
        if args['action'] == 'plan' and result.get('ok'):
            if is_qwen:
                task = ('仅说一句过渡，不要重复已经播出的答案。' if self.answer_audio_since_context
                        else '先简短回答访客问题，再说一句过渡。')
                offset = result['text_offset']
                preceding = self.planner.text[:offset].rstrip('。！？!?；;，,、”」 \n')
                previous_sentence = re.split(r'[。！？!?\n]+', preceding)[-1].strip()
                result = dict(result, _response_instructions=(
                    '续播计划已确认。' + task + '过渡约15–20字，前半句必须具体回扣刚才的答案或切点前一句，'
                    '后半句点出续播开头即将讲到的第一个具体信息。'
                    '不要朗读原文，不要再调用续播工具。\n'
                    '切点前一句：' + (previous_sentence or '无，请回扣刚才的答案') + '\n'
                    '续播开头：' + result['next_text'] + '\n'
                    '切点起的讲稿（最多150字）：' + self.planner.text[offset:offset + 150]))
            elif self.answer_audio_since_context:
                result = dict(result, _finish_response=True)
        return result

    def on_event(self, event):
        kind = event.get('type', '')
        if (kind.startswith('conversation.item.input_audio_transcription.')
                and (event.get('transcript') or event.get('text'))):
            self.question_content_seen = True
        if kind == 'response.created' or kind.startswith('response.audio.'):
            self.question_content_seen = True
        if event.get('type') == 'response.audio.delta':
            self.answer_audio_since_context = True
        return super().on_event(event)

    def _resume_transition(self, reply_text):
        return None

    async def _play_resume_fallback(self, spoken_reply):
        from GuideBot.conversation.providers.qwen.session import QwenM260CSession
        if (not isinstance(self, QwenM260CSession) or self._question_cancelled()
                or self.tour.phase != 'NARRATING'
                or not (self.planner.selected or (self.planner.hybrid and self.planner.interruption_id))):
            return
        sentences = re.split(r'[。！？!?；;\n]+', spoken_reply.strip('。！？!?；; ”」\n'))
        last_sentence = sentences[-1].lstrip(' “「，,')
        if re.search(r'(?:^|[，,、])\s*(?:我们\s*)?(?:接下来|接着|下面|随后|现在)\s*[，,]?\s*'
                     r'(?:我们|看|来看|一起|请看|再看|了解|聊|介绍|继续|回到)', last_sentence):
            self.report('tour.qwen_model_transition', last_sentence)
            return
        cut = self.planner.selected or self.planner.previous_boundary()
        topic = cut.get('topic_id')
        if topic and (REPO / 'assets/audio/guide_resume_transition' / f'{topic}.wav').is_file():
            self.report('tour.qwen_local_transition', cut['bridge_hint'], topic_id=topic,
                        offset_s=cut['audio_offset_s'])
            await self._play_local_prompt('guide_resume_transition', filename=f'{topic}.wav',
                                          cancelled=self._question_cancelled)
        else:
            self.report('tour.qwen_local_transition', '好，我们接着往下讲。')
            await self._play_local_prompt('guide_resume_transition', cancelled=self._question_cancelled)

    async def _finish_question(self):
        if self.tour.phase == 'NARRATING' and self.planner.selected is None:
            if self.planner.hybrid and self.planner.interruption_id:
                self.planner.selected = self.planner.previous_boundary()
                self.report('tour.approved_resume', '从最近已验收切点恢复讲稿。',
                            interruption_id=self.planner.interruption_id, **self.planner.selected)
            elif not self.question_content_seen and self.planner.interruption_id:
                # No recognized question and no cloud answer: cancel the empty
                # interruption locally, replaying the interrupted clause.
                boundary = self.planner.previous_boundary()
                self.planner.selected = dict(boundary)
                self.report('tour.empty_question_resume',
                            '未识别到提问，从打断前的标点位置恢复讲稿。',
                            interruption_id=self.planner.interruption_id, **boundary)
            else:
                await self._tour_event('planner_pause')
                self.report('tour.planner.no_plan', '缺少有效标点续播计划，讲稿保持暂停。')
        return await super()._finish_question()

    def _narration(self, key):
        planner = self.planners[key]
        self.playback_offset = planner.selected['audio_offset_s'] if planner.selected else 0.0
        prepared = self.scene_assets[key]['actions'] if self.gesture_enabled else None
        if prepared is not None and self.playback_offset:
            prepared = remaining_gestures(prepared, self.playback_offset, Catalog())
        return self.playback_offset, prepared

    def _dispatch(self, kind, **fields):
        if kind == 'playback_drained' and self.departure_release_thread is not None:
            if self.tour.point['id'] == 'point_1' and fields['response_id'] == self.tour.output_id:
                self.departure_release_thread.join()
                if self.departure_release_error is not None:
                    raise self.departure_release_error
                self.navigation_quiesced_response_id = fields['response_id']
        if kind == 'planner_pause':
            kind = 'pause'
        if kind in {'play_point','stop'}:
            for planner in self.planners.values():
                planner.cancel()
        super()._dispatch(kind, **fields)
        if self.tour.phase == 'COMPLETED':
            self.task_completed.set()
