"""Reference binding and best-effort keyframes: no model, audio or hardware I/O."""
import json
import tempfile
import unittest
from pathlib import Path

from GuideBot.actions.catalog import Catalog, units_for
from GuideBot.actions.semantic import Chunk, bind_keyframes, validate_output
from GuideBot.actions.scheduler import Scheduler
from GuideBot.actions.service import GestureService, PlanningReply
from GuideBot.actions.timing import compile_intent, phases, ALIGNMENT_OPTIONS
from runtime.app.workers.motion_executor import MotionExecutor, MotionTimingRejected
from GuideBot.task.guide.gestures import compile_segment


class KeyframeRefsTests(unittest.TestCase):
    def setUp(self):
        self.catalog=Catalog()
        self.text='最后介绍这台机器人，也就是我啦。'
        self.row=dict(action='R_Draw_In_Hold',keyframes=[dict(frame=1,quote=dict(text='我啦',occurrence=1))],hold_s=0)
        self.plan,self.units=bind_keyframes(self.catalog,self.row,Chunk(self.text,0,self.text))
        self.anchors=[dict(index=i,text=u['text'],text_offset=u['text_offset'],start=i*.6)
                      for i,u in enumerate(units_for(self.text))]

    def test_quotes_bind_without_model_unit_ids(self):
        unit=self.plan.parameters['keyframes'][0]['unit']
        self.assertEqual(self.units[unit]['text'],'我')
        self.assertEqual(self.plan.parameters['keyframes'][0]['frame'],1)
        for bad in [dict(self.row,keyframes=[dict(frame=True,quote=dict(text='我啦',occurrence=1))]),
                    dict(self.row,keyframes=[dict(frame=99,quote=dict(text='我啦',occurrence=1))]),
                    dict(self.row,keyframes=[dict(frame=1,quote=dict(text='不存在',occurrence=1))])]:
            with self.assertRaises(ValueError):bind_keyframes(self.catalog,bad,Chunk(self.text,0,self.text))

    def test_repeated_quotes_use_global_offsets(self):
        text='我啦，又是我啦。'
        row=dict(self.row,keyframes=[dict(frame=1,quote=dict(text='我啦',occurrence=2))])
        plan,source=bind_keyframes(self.catalog,row,Chunk(text,3,'前文。'+text))
        self.assertEqual(source[plan.arrival_unit]['text_offset'],8)

    def scheduler(self):
        now=[100.];events=[]
        scheduler=Scheduler(self.catalog,lambda kind,**kw:events.append((kind,kw)),clock=lambda:now[0])
        scheduler.text('r',self.text);scheduler.add('r',self.plan,self.units)
        scheduler.playback('r',100.)
        return scheduler,now,events

    def test_waits_for_alignment_then_executes_complete_trajectory(self):
        scheduler,now,events=self.scheduler();scheduler.tick()
        self.assertFalse(any(k=='gesture.command' for k,_ in events))
        scheduler.alignment('r',dict(version=1,anchors=self.anchors));scheduler.tick()
        job=scheduler.replies['r'].jobs[0];now[0]=100+job.timing['start_s'];scheduler.tick()
        command=next(v for k,v in events if k=='gesture.command')
        self.assertEqual(command['timing_mode'],'semantic_keyframes')
        self.assertAlmostEqual(command['arrival_monotonic']+command['core_s'],100+self.anchors[self.plan.arrival_unit]['start'])
        sequence=MotionExecutor(self.catalog,clock=lambda:now[0]).sequence(command)
        self.assertTrue(sequence['序列']['preserve_transition'])
        self.assertEqual(sequence['序列']['steps'][0]['transition_ms'],700)

    def test_late_action_is_skipped_not_rebased(self):
        scheduler,now,events=self.scheduler()
        scheduler.alignment('r',dict(version=1,anchors=self.anchors));now[0]=150.;scheduler.tick()
        self.assertFalse(any(k=='gesture.command' for k,_ in events))
        self.assertEqual(scheduler.replies['r'].jobs[0].status,'skipped')

    def test_pending_alignment_revision_recompiles_but_cancel_does_not_revive(self):
        scheduler,now,events=self.scheduler()
        scheduler.alignment('r',dict(version=1,anchors=self.anchors));scheduler.tick()
        job=scheduler.replies['r'].jobs[0];old=job.timing['start_s']
        anchors=[dict(a,start=a['start']+1) for a in self.anchors]
        scheduler.alignment('r',dict(version=2,anchors=anchors));scheduler.tick()
        self.assertAlmostEqual(job.timing['start_s'],old+1)
        scheduler.cancel('r','interrupt');now[0]=150.;scheduler.tick()
        self.assertFalse(any(k=='gesture.command' for k,_ in events))
        self.assertIsNone(scheduler.reply('r'))

    def test_late_executor_rejects_without_shortening_core(self):
        scheduler,now,events=self.scheduler()
        scheduler.alignment('r',dict(version=1,anchors=self.anchors));scheduler.tick()
        now[0]=100+scheduler.replies['r'].jobs[0].timing['start_s'];scheduler.tick()
        command=next(v for k,v in events if k=='gesture.command');now[0]+=.2
        with self.assertRaises(MotionTimingRejected):MotionExecutor(self.catalog,clock=lambda:now[0]).sequence(command)

    def test_more_than_three_actions_per_long_response_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            service=GestureService(d,planner=type('Fake',(),{'semantic':True})())
            service.semantic_attempts['r']={'a','b','c'}
            self.assertGreater(service._semantic_capacity('r'),0)

    def test_prepared_segment_skips_network_and_uses_same_scheduler(self):
        timestamps=[dict(start=a['start'],end=a['start']+.4) for a in self.anchors]
        segment=compile_segment(self.text,[self.row],timestamps,self.catalog)
        with tempfile.TemporaryDirectory() as d:
            service=GestureService(d,planner=type('Fake',(),{'semantic':True})())
            service._prepared('r',json.dumps(segment))
            self.assertTrue(service.replies['r'].prepared)
            self.assertEqual(len(service.scheduler.replies['r'].jobs),1)
            service._cancel('r','interrupt');service._prepared('r',json.dumps(segment))
            self.assertNotIn('r',service.replies)

    def test_punctuation_policy_and_no_startup_buffer(self):
        self.assertTrue(ALIGNMENT_OPTIONS['punctuation_window'])
        self.assertFalse(ALIGNMENT_OPTIONS['final_repair'])
        # Existing speaker API has no planner-controlled initial waiting knob.
        import inspect
        from GuideBot.conversation.playback import StreamingSpeaker
        self.assertNotIn('startup_buffer_s',inspect.signature(StreamingSpeaker).parameters)
