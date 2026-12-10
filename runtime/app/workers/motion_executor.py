"""Translate scheduled gestures to the existing motion library socket protocol."""
import json
import math
import os
from pathlib import Path
import time

from GuideBot.robot.motion.client import request as socket_request, SOCKET_NAME


class MotionTimingRejected(ValueError):
    """Only these fixed codes/numbers may cross IPC; no exception text."""
    def __init__(self, code, remaining_s, minimum_required_s):
        super().__init__('Insufficient remaining time before end deadline: '+code)
        self.diagnostic = dict(reason=code, remaining_s=remaining_s,
                               minimum_required_s=minimum_required_s)


class MotionExecutor:
    def __init__(self, catalog, *, mode=None, request=None, clock=time.monotonic):
        self.catalog = catalog
        self.mode = mode or os.getenv('GUIDEBOT_GESTURE_EXECUTION_MODE', 'simulation')
        if self.mode not in {'simulation', 'robot'}:
            raise ValueError('Invalid gesture execution mode')
        self.clock = clock
        if request is None:
            self.request = lambda payload: socket_request(SOCKET_NAME, payload)
        else:
            self.request = request
        self.active = None

    def sequence(self, event):
        action = event['action']
        item = self.catalog.definitions.get(action)
        scheduler_managed = event.get('scheduler_managed') is True
        if item is None or (not item.get('llm_selectable', True) and not scheduler_managed):
            raise ValueError('Unknown or disabled physical action')
        asset = self.catalog.assets[action]
        meta = asset['metadata']
        if meta['status'] != 'approved':
            raise ValueError('Motion is not approved')
        now = self.clock()
        start = event['start_monotonic']
        arrival = event['arrival_monotonic']
        end = event.get('end_monotonic', 0.)
        if event.get('timing_mode') == 'original_end_test':
            if os.getenv('GUIDEBOT_GESTURE_EXPERIMENT') != 'original-end':
                raise ValueError('Experimental cutoff mode not enabled')
            if action == 'B_Lateral_Beat' or not math.isfinite(end) or end <= max(now, start):
                raise MotionTimingRejected('original_end_expired_or_disabled', end-max(now,start), 0.)
            from GuideBot.actions.timing import phases
            entry, core, hold = phases(asset,realtime=True)
            step = dict(type=item['asset_type'], name=item['motion_name'],
                        transition_ms=round(entry*1000), hold_ms=round(hold*1000))
            if core:
                step['duration_ms'] = round(core*1000)
            # The motion node stops this unaccelerated sequence at the original end.
            return {'序列': dict(sequence_name='cutoff_test_'+action,
                                preserve_transition=True, steps=[step]), 'job_id': event['job_id']}
        if event.get('timing_mode') == 'semantic_keyframes':
            from GuideBot.actions.timing import phases
            expected_entry=arrival-start
            minimum_entry=.5
            if action=='B_Single_Emphasis' and expected_entry<.499:
                from GuideBot.actions.core_timing import repeat_transition_minimum
                minimum_entry=repeat_transition_minimum(asset)
            if (not all(type(v) in (int,float) and math.isfinite(v) for v in (start,arrival,end))
                    or not minimum_entry-.001<=expected_entry<=1.001 or end <= arrival):
                raise ValueError('Invalid semantic wall timing')
            from GuideBot.actions.timing import phases
            _, minimum, minimum_hold = phases(asset)
            entry=expected_entry
            core, hold = event['core_s'], event['hold_s']
            if (any(type(v) not in (int,float) or not math.isfinite(v) for v in (core,hold))
                    or core < minimum or hold < minimum_hold or core > 600 or hold > 300):
                raise ValueError('Invalid semantic phase timing')
            required = entry+core+hold
            if end-max(now,start) < required+.05:
                raise MotionTimingRejected('semantic_deadline_too_close', end-max(now,start), required+.05)
            step = dict(type=item['asset_type'], name=item['motion_name'],
                        transition_ms=round(entry*1000), hold_ms=round(hold*1000))
            if core:
                step['duration_ms'] = round(core*1000)
            intervals=event.get('frame_durations_s')
            if intervals is not None:
                if (len(intervals)!=asset['frames']-1 or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in intervals) or abs(sum(intervals)-core)>.002):
                    raise ValueError('Invalid independent keyframe durations')
                if intervals:step['core_weights']=intervals
            return {'序列': dict(sequence_name='guidebot_'+action, preserve_transition=True, steps=[step]),
                    'end_monotonic': end, 'job_id': event['job_id']}
        if end:
            if not math.isfinite(end) or not math.isfinite(start):
                raise ValueError('Action end deadline passed or invalid')
            timing = self.catalog.execution_timing(action)
            remaining = end-max(now, start)
            if remaining <= 0:
                raise MotionTimingRejected('end_deadline_passed', remaining, timing['minimum_execution_s'])
            from GuideBot.actions.core_timing import REALTIME_TRANSITION_S
            TRANSITION_MS=round(REALTIME_TRANSITION_S*1000)
            if remaining < timing['minimum_execution_s']:
                raise MotionTimingRejected('insufficient_remaining_time',remaining,timing['minimum_execution_s'])
            step=dict(type=item['asset_type'],name=item['motion_name'],transition_ms=TRANSITION_MS,hold_ms=0)
            if asset['frames']>1:
                step.update(duration_ms=round(timing['recorded_core_s']*1000),core_weights=[1.]*(asset['frames']-1))
            return {'序列':dict(sequence_name='guidebot_'+action,preserve_transition=True,steps=[step]),'end_monotonic':end,'job_id':event['job_id']}
        if now >= arrival:
            raise ValueError('Action arrival deadline passed')
        available_ms = round((arrival - max(now, start)) * 1000)
        if available_ms > 30000:
            raise ValueError('Transition exceeds Sequence limit')
        from GuideBot.actions.core_timing import REALTIME_TRANSITION_S, minimum_core_ms
        TRANSITION_MS=round(REALTIME_TRANSITION_S*1000)
        if available_ms < TRANSITION_MS:
            raise ValueError('Insufficient fixed transition time')
        step=dict(type=item['asset_type'],name=item['motion_name'],transition_ms=TRANSITION_MS)
        if asset['frames']>1:
            duration_ms=round(event['duration_s']*1000)
            if duration_ms<minimum_core_ms(meta,asset['frames']):raise ValueError('Core duration shorter than approved minimum')
            step.update(duration_ms=duration_ms,core_weights=[1.]*(asset['frames']-1))
        return {'序列':dict(sequence_name='guidebot_'+action,preserve_transition=True,steps=[step])}

    def handle(self, kind, event):
        if kind == 'gesture.command':
            if self.mode == 'robot' and self.clock() < event['start_monotonic']:
                time.sleep(event['start_monotonic'] - self.clock())
            if self.mode == 'simulation':
                return {'mode': 'simulation', 'sequence': self.sequence(event)}
            limits = json.loads((self.catalog.limits_path).read_text())
            if limits.get('verified') is not True or not limits.get('verified_by') or not limits.get('verified_at'):
                raise ValueError('Joint limits are not verified')
            status = self.request({'状态': True})['status']
            if status.get('ownership') != 'owned':
                raise ValueError('Motion service ownership is not owned')
            if status.get('state') != 'idle':
                raise ValueError('Motion service is busy')
            if (event.get('timing_mode')=='semantic_keyframes' and event['action']=='B_Single_Emphasis'
                    and event['arrival_monotonic']-event['start_monotonic']<.499):
                asset=self.catalog.assets[event['action']]
                actual=status.get('commanded_arm')
                target=asset['points'][0][1]
                limit=asset['metadata']['safety']['max_velocity_rad_s']*round(
                    event['arrival_monotonic']-event['start_monotonic'],3)
                if (not isinstance(actual,list) or len(actual)!=len(target) or
                        any(not math.isfinite(a) or abs(a-b)>limit+1e-6 for a,b in zip(actual,target))):
                    raise ValueError('Short emphasis transition requires the expected preceding arm pose')
            # Status IPC can consume the remaining window. Recompute last.
            payload = self.sequence(event)
            result = self.request(payload)
            self.active = event.get('job_id')
            return {'mode': 'robot', 'response': result}
        if kind == 'gesture.reset' and self.active is not None:
            if self.mode == 'robot':
                result = self.request({'停止': True})
            else:
                result = {'mode': 'simulation'}
            self.active = None
            return result
        return None
