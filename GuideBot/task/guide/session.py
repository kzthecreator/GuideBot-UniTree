"""Managed tour session: single event consumer, shared listening/AEC/speaker."""
from pathlib import Path
import queue
import threading
import time

from GuideBot.conversation.realtime import ServiceRealtimeSession
from GuideBot.conversation.output import play_segment
from GuideBot.task.guide.context import render, spoken_command
from GuideBot.task.guide.controller import TourController
from GuideBot.task.guide.navigation import ManualNavigator
from GuideBot.task.guide.registration import atomic_json


class TourSession(ServiceRealtimeSession):
    def __init__(self, secret, directory, bundle, prompt, context_template, navigator_factory=None, start_point=0, **kwargs):
        self.events = queue.Queue(maxsize=512)
        self.tour_thread = None
        self.bundle = bundle
        self.prepared_gestures = None
        self.preloaded_response_id = None
        self.navigation_quiesced_response_id = None
        self.gesture_cache_status = None
        self.tour = TourController(bundle['definition']['points'], bundle['definition']['bundle_id'])
        if type(start_point) is not int or not 0 <= start_point < len(self.tour.points):
            raise ValueError('起播点位超出范围')
        self.tour.point_index = start_point
        if kwargs.get('gestures'):
            from GuideBot.task.guide.gestures import load_gestures
            try:
                self.prepared_gestures = load_gestures(bundle)
                if self.prepared_gestures is None:
                    self.gesture_cache_status = '未准备离线动作；本次讲解仅播放语音。运行 prepare.py --gestures 生成。'
            except (ValueError, OSError, KeyError, TypeError):
                # Stale plans disable gestures, never force a cloud replan or delay audio.
                self.prepared_gestures = None
                self.gesture_cache_status = '离线动作缓存无效或已过期；本次讲解仅播放语音。请重新 prepare.py --gestures。'
        self.context_template = context_template
        self.base_prompt = prompt
        self.navigator = (navigator_factory(lambda kind, **fields: self._enqueue(
            'navigation', dict(kind=kind, fields=fields))) if navigator_factory else ManualNavigator())
        self.candidate_deadline = self.answer_deadline = None
        self.last_context = None
        self.transcribed_items = set()
        self.last_snapshot = self.tour.snapshot()
        self.tour_log = None
        self.control_ready = threading.Event()
        # Verify editable context before opening any device.
        render(context_template, self.tour)
        initial = prompt+'\n\n'+render(context_template, self.tour)
        self.last_context = initial
        super().__init__(secret, Path(directory), instructions=initial, vector_store_id=None, **kwargs)

    def start(self):
        if self.gesture_cache_status:
            print(self.gesture_cache_status, flush=True)
        if self.tour_thread is not None:
            raise RuntimeError('Create a new TourSession for each activation')
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.tour_log = (self.directory/'tour-events.jsonl').open('w', encoding='utf-8')
        self.tour_thread = threading.Thread(target=self._tour_loop, name='tour-controller', daemon=True)
        self.tour_thread.start()
        super().start()

    def on_event(self, event):
        self._enqueue('cloud', event)

    def _enqueue(self, kind, value):
        if self.stopping.is_set(): return
        try:
            self.events.put_nowait((kind, value))
        except queue.Full:
            self.fail(RuntimeError('Tour event queue exceeded limit'))

    def _request_initial_base_pose(self):
        if self.prepared_gestures is None:
            super()._request_initial_base_pose()

    def _cancel_drained_gestures(self, rid):
        # The controller decides whether the next segment starts immediately.
        pass

    def _is_narration_audio(self, response_id):
        return bool(response_id and response_id.startswith(f'tour-{self.tour.session_id}-'))

    def _playback_event(self, kind, **details):
        super()._playback_event(kind, **details)
        if kind == 'playback.drained_estimated':
            self._enqueue('drained', details)

    def control(self, command, **fields):
        if not self.control_ready.is_set() or self.stopping.is_set():
            raise RuntimeError('Tour is not active')
        reply = queue.Queue(maxsize=1)
        self._enqueue('control', dict(command=command, fields=fields, reply=reply))
        try:
            success, result = reply.get(timeout=3)
        except queue.Empty:
            raise RuntimeError('Tour control timed out') from None
        if not success: raise ValueError(result)
        return result

    def _narration(self, key):
        prepared = self.prepared_gestures['segments'][key] if self.prepared_gestures is not None else None
        return 0.0, prepared

    def preload_next_narration(self):
        if self.gestures is None or self.prepared_gestures is None:
            return
        key = self.tour.points[self.tour.point_index+1]['segments'][0]['key']
        segment = self.prepared_gestures['segments'][key]
        rid = self.tour.next_output_id
        self.gestures.load_prepared(rid, segment)
        self.preloaded_response_id = rid

    def _dispatch(self, kind, **fields):
        before = self.tour.snapshot()
        effects = self.tour.dispatch(kind, **fields)
        if kind == 'playback_drained' and self.gestures is not None:
            rid = fields['response_id']
            if any(e['kind'] in {'navigate', 'completed'} for e in effects):
                if rid != self.navigation_quiesced_response_id:
                    self.gestures.quiesce_for_navigation(rid)
                self.navigation_quiesced_response_id = None
            elif self.prepared_gestures is not None and any(e['kind'] == 'narrate' for e in effects):
                self.gestures.submit('cancel', rid, reason='tour_segment_handoff')
            else:
                super()._cancel_drained_gestures(rid)
        for effect in effects:
            action = effect['kind']
            if action == 'interrupt':
                active = self.active-self.discarded
                self.discarded.update(self.active)
                self.speaker.interrupt(reason="tour_"+kind)
                if active:
                    self._send('response.cancel')
            elif action == 'context':
                context = self.base_prompt+'\n\n'+render(self.context_template, self.tour)
                if context != self.last_context:
                    self._send('session.update', session={'instructions': context})
                    self.last_context = context
            elif action == 'narrate':
                offset_s, segment = self._narration(effect['key'])
                if self.gestures is not None and segment is not None:
                    rid = effect['response_id']
                    if rid == self.preloaded_response_id:
                        self.preloaded_response_id = None
                    else:
                        loader = getattr(type(self.gestures), 'load_prepared', None)
                        if callable(loader):
                            loader(self.gestures, rid, segment)
                        else:
                            import json
                            self.gestures.submit('prepared', rid, text=json.dumps(segment, ensure_ascii=False))
                play_segment(self.speaker, self.bundle, effect['key'], effect['response_id'], offset_s=offset_s)
                self.report('tour.narrating', self.tour.point['name'],
                            point_id=self.tour.point['id'], segment_index=self.tour.segment_index,
                            offset_s=offset_s)
            elif action == 'navigate':
                if getattr(self.navigator, 'preload_narration', None) is not None:
                    self.tour.next_output_id = self.tour.token('tour')
                self.navigator.go_to(effect['point_id'], effect['task_id'])
                message = ('请移动到下一讲解点；到达后输入 arrived '+effect['point_id']
                           if isinstance(self.navigator, ManualNavigator) else
                           '已请求自动导航到 '+effect['point_id']+'；等待定位检查和导航到达确认。')
                self.report('tour.awaiting_arrival',
                            message,
                            point_id=effect['point_id'], task_id=effect['task_id'])
            elif action == 'cancel_navigation':
                self.navigator.cancel()
            elif action == 'discard_answer':
                self.discarded.add(effect['response_id'])
            elif action == 'completed':
                self.report('tour.completed', '全部讲解点已完成；仍可提问，输入 stop 并回车退出。')
        if kind == 'play_point':
            self.candidate_deadline = None
        after = self.tour.snapshot()
        self.last_snapshot = after
        if not self.tour.answer_id:
            self.answer_deadline = None
        if before != after and self.tour_log is not None:
            import json
            self.tour_log.write(json.dumps(dict(event=kind, elapsed=time.monotonic()-self.started_at,
                                               **after), ensure_ascii=False)+'\n')
            self.tour_log.flush()
            atomic_json(self.directory/'tour-checkpoint.json', after)
        if after['phase'] == 'PAUSED' and before['phase'] != 'PAUSED':
            self.report('tour.paused', '导览已暂停；输入 resume 继续。', reason=after['reason'])

    def _cloud_event(self, event):
        kind = event['type']
        if (kind == 'input_audio_buffer.speech_started' and event.get('item_id')
                and event['item_id'] in self.user_turns):
            return
        if kind == 'response.created' and event['response']['id'] in self.response_numbers:
            return
        if (kind in {'input_audio_buffer.speech_stopped', 'input_audio_buffer.committed',
                     'input_audio_buffer.speech_backchannel',
                     'conversation.item.input_audio_transcription.completed'}
                and event.get('item_id') and event['item_id'] not in self.user_turns):
            return
        if kind == 'input_audio_buffer.speech_interrupted':
            item = event.get('item_id')
            turn = self.user_turns.get(item)
            if turn != self.tour.turn or item in self.confirmed_interruptions:
                return
            self.confirmed_interruptions.add(item)
            self.report('VAD-interrupt', '云端确认打断，停止输出；麦克风继续上传', turn=turn)
            self._dispatch('speech_interrupted', turn=turn)
            self.answer_deadline = None
            return
        if kind == 'response.created':
            rid = event['response']['id']
            super().on_event(event)
            turn = self.response_turns.get(rid, 0)
            self._dispatch('answer_started', response_id=rid, turn=turn)
            if self.tour.answer_id == rid:
                self.candidate_deadline = None
                self.answer_deadline = time.monotonic()+120
            return
        if kind.startswith('response.audio'):
            rid = event.get('response_id')
            if rid != self.tour.answer_id: return
            if kind == 'response.audio.delta':
                self._dispatch('answer_audio', response_id=rid)
                self.answer_deadline = time.monotonic()+120
        if kind == 'response.done':
            rid = event['response']['id']
            current = rid == self.tour.answer_id
            super().on_event(event)
            if current:
                self._dispatch('answer_done', response_id=rid, status=event['response'].get('status'))
            return
        if kind == 'error':
            code = event.get('error', {}).get('code')
            if code in {'response_cancel_not_active', 'response_cancel_not_found'}:
                self.report('tour.cancel_already_done', '旧回答已结束，无需再次取消。')
                return
        super().on_event(event)
        if self.stopping.is_set(): return
        if kind == 'session.updated' and self.ready.is_set() and not self.control_ready.is_set():
            self.control_ready.set()
            self._dispatch('start')
        elif kind == 'input_audio_buffer.speech_started':
            self._dispatch('speech_started', turn=self.current_turn)
            self.candidate_deadline = time.monotonic()+120
        elif kind in {'input_audio_buffer.speech_stopped', 'input_audio_buffer.committed'}:
            turn = self.user_turns.get(event.get('item_id'), self.current_turn)
            self._dispatch('speech_stopped' if kind.endswith('speech_stopped') else 'committed', turn=turn)
            if turn == self.tour.turn and self.tour.interaction == 'INTERRUPT_PENDING':
                self.candidate_deadline = time.monotonic()+(45 if self.tour.committed else 6)
        elif kind == 'input_audio_buffer.speech_backchannel':
            turn = self.user_turns.get(event.get('item_id'), self.current_turn)
            self._dispatch('backchannel', turn=turn)
        elif kind == 'conversation.item.input_audio_transcription.completed':
            turn = self.user_turns.get(event.get('item_id'), self.current_turn)
            item = event.get('item_id')
            if item in self.transcribed_items: return
            if item: self.transcribed_items.add(item)
            if turn == self.tour.turn:
                command = spoken_command(event.get('transcript', ''))
                if command: self._dispatch(command)

    def _handle_control(self, value):
        try:
            command, fields = value['command'], value['fields']
            if command == 'arrived':
                self._dispatch('arrived', **self.navigator.arrived(fields['point_id'], fields.get('task_id')))
            elif command == 'play_point':
                self._dispatch(command, index=fields['index'])
            elif command in {'pause','resume'}:
                self._dispatch(command)
            elif command == 'wake':
                request = getattr(self, 'request_wake', None)
                if request is None:
                    raise ValueError('当前语音服务不支持终端唤醒')
                request()
            elif command != 'status':
                raise ValueError('Unknown tour command')
            value['reply'].put((True, self.tour.snapshot()))
        except (ValueError, KeyError) as error:
            value['reply'].put((False, str(error)))

    def _tour_loop(self):
        try:
            while not self.stopping.is_set():
                try:
                    kind, value = self.events.get(timeout=.1)
                except queue.Empty:
                    kind, value = None, None
                if kind == 'cloud': self._cloud_event(value)
                elif kind == 'drained': self._dispatch('playback_drained', **{
                    'response_id': value['response_id']})
                elif kind == 'control': self._handle_control(value)
                elif kind == 'navigation': self._dispatch(value['kind'], **value['fields'])
                elif kind == 'transport':
                    command, acknowledgement = value
                    self._dispatch(command)
                    if command == 'start':
                        self.control_ready.set()
                    acknowledgement.set()
                release_tick = getattr(self, '_release_tick', None)
                if release_tick is not None:
                    release_tick()
                tick = getattr(self, '_departure_tick', None)
                if tick is not None:tick()
                now = time.monotonic()
                if self.candidate_deadline and now >= self.candidate_deadline:
                    self.candidate_deadline = None
                    self._dispatch('candidate_timeout', turn=self.tour.turn)
                if self.answer_deadline and now >= self.answer_deadline:
                    self.answer_deadline = None
                    self._dispatch('answer_timeout', response_id=self.tour.answer_id)
        except Exception as error:
            self.fail(error)
        finally:
            self._dispatch('stop')

    def stop(self):
        self.control_ready.clear()
        self.stopping.set()
        if self.tour_thread and self.tour_thread is not threading.current_thread():
            self.tour_thread.join(timeout=5)
        result = super().stop()
        if self.tour_thread and self.tour_thread.is_alive():
            self.errors.append('Tour controller did not stop within 5s')
            result['errors'] = list(self.errors)
        elif self.tour_log:
            self.tour_log.close()
            self.tour_log = None
        result['service'] = 'tour'
        result['tour'] = self.last_snapshot
        return result
