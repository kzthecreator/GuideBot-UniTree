"""Provider-independent narration context and punctuation-boundary resume policy."""
import json
import threading

from GuideBot.configuration import REPO
from GuideBot.task.guide.resume_planner import ResumePlanner, TOOL
from GuideBot.task.guide.resume import remaining_gestures


class FunctionResumeMixin:
    resume_pause_s = 0.0
    recording_interrupt_only = True

    def __init__(self, *args, scene_assets, **kwargs):
        self.scene_assets = scene_assets
        self.planners = {key: ResumePlanner(asset['path'] / 'timestamps.json') for key, asset in scene_assets.items()}
        self.playback_offset = 0.0
        self.answer_audio_since_context = False
        self.task_completed = threading.Event()
        super().__init__(*args, **kwargs)
        self.voice_interrupt_enabled = False
        self.prepared_gestures = dict(segments={key: asset['actions'] for key, asset in scene_assets.items()}) if self.gesture_enabled else None
        self.resume_segments = (self.prepared_gestures or {}).get('segments', {})

    @property
    def planner(self):
        return self.planners[self.tour.point['id']]

    def _wake_allowed(self):
        return (self.tour.phase == 'NARRATING' and self.tour.interaction == 'LISTENING'
                and self.tour.output_id is not None)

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
        played = self.playback_offset
        if self.tour.output_id:
            played += self.speaker.estimated_played_seconds(self.tour.output_id)
        token = self.planner.interrupt(played)
        self.report('tour.planner.interrupted', '已冻结打断位置。', interruption_id=token, estimated_played_s=played)

    def _dialog_instructions(self):
        rules = (REPO / 'GuideBot/task/guide/config/resume_planner_prompt.md').read_text()
        return '\n\n'.join((self.base_prompt, self.provider_options['knowledge'], rules,
            json.dumps(dict(point_id=self.tour.point['id'], interruption_id=self.planner.interruption_id), ensure_ascii=False)))

    def _qwen_tools(self):
        return [TOOL]

    def _qwen_tool_handler(self):
        return self._tool

    def _stepfun_tools(self):
        return [dict(type='function', function={k:v for k,v in TOOL.items() if k != 'type'})]

    def _stepfun_tool_handler(self):
        return self._tool

    def _dialog_tools(self):
        return [TOOL]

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
        if not isinstance(args, dict) or set(args) - {'action','interruption_id','boundary_id'} or not {'action','interruption_id'} <= set(args):
            return dict(ok=False, error='invalid_arguments')
        if any(not isinstance(value, str) for value in args.values()):
            return dict(ok=False, error='invalid_arguments')
        result = self.planner.call(**args)
        if args['action'] == 'context' and result.get('ok'):
            self.answer_audio_since_context = False
        self.report('tour.planner.function', '处理续播函数。', action=args['action'], result=result)
        if args['action'] == 'plan' and result.get('ok') and self.answer_audio_since_context:
            result = dict(result, _finish_response=True)
        return result

    def on_event(self, event):
        if event.get('type') == 'response.audio.delta':
            self.answer_audio_since_context = True
        return super().on_event(event)

    def _resume_transition(self, reply_text):
        return None

    async def _finish_question(self):
        if self.tour.phase == 'NARRATING' and self.planner.selected is None:
            await self._tour_event('planner_pause')
            self.report('tour.planner.no_plan', '缺少有效标点续播计划，讲稿保持暂停。')
        return await super()._finish_question()

    def _narration(self, key):
        planner = self.planners[key]
        self.playback_offset = planner.selected['audio_offset_s'] if planner.selected else 0.0
        prepared = self.scene_assets[key]['actions'] if self.gesture_enabled else None
        if prepared is not None and self.playback_offset:
            from GuideBot.actions.catalog import Catalog
            prepared = remaining_gestures(prepared, self.playback_offset, Catalog())
        return self.playback_offset, prepared

    def _dispatch(self, kind, **fields):
        if kind == 'planner_pause':
            kind = 'pause'
        if kind in {'play_point','stop'}:
            for planner in self.planners.values():
                planner.cancel()
        super()._dispatch(kind, **fields)
        if self.tour.phase == 'COMPLETED':
            self.task_completed.set()
