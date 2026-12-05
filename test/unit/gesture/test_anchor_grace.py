"""Bounded whole-trajectory grace with actual catalog and executor, no devices."""
import unittest

from GuideBot.gesture.catalog import Catalog, units_for
from GuideBot.gesture.semantic import Chunk, bind_keyframes, instructions
from GuideBot.gesture.scheduler import Scheduler
from GuideBot.gesture.timing import compile_intent, grace_timing, sentence_window_s, phases
from runtime.app.workers.motion_executor import MotionExecutor


class AnchorGraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def setup_reply(self, text='今天欢迎大家参观我们的机器人技术展示区。', quote='欢迎', action='R_Single_Arm_Beat'):
        now = [100.]
        events = []
        scheduler = Scheduler(self.catalog, lambda kind, **kw: events.append((kind, kw)), clock=lambda:now[0])
        units = units_for(text)
        row = dict(action=action, keyframes=[dict(frame=1, quote=dict(text=quote, occurrence=1))])
        plan, source = bind_keyframes(self.catalog, row, Chunk(text, 0, text))
        scheduler.text('r', text)
        job = scheduler.add('r', plan, source)
        anchors = [dict(index=i, **u, start=i*.3) for i, u in enumerate(units)]
        scheduler.alignment('r', dict(version=1, anchors=anchors))
        scheduler.playback('r', 100.)
        return scheduler, now, events, job

    def test_negative_start_executes_intact_with_conservative_start_only_boundary(self):
        scheduler, now, events, job = self.setup_reply()
        scheduler.tick()
        cmd = next(v for k, v in events if k == 'gesture.command')
        self.assertEqual(cmd['alignment_mode'], 'sentence_grace')
        self.assertGreater(cmd['anchor_shift_s'], 0)
        self.assertEqual(cmd['transition_s'], .7)
        self.assertEqual(cmd['core_s'], phases(self.catalog.assets[cmd['action']])[1])
        self.assertLess(job.timing['start_s'], job.timing['scope_end_s'])
        self.assertAlmostEqual(job.timing['start_s']-job.timing['original_start_s'], cmd['anchor_shift_s'])
        sequence = MotionExecutor(self.catalog, clock=lambda:now[0]).sequence(cmd)
        self.assertEqual(sequence['序列']['steps'][0]['transition_ms'], 700)

    def test_sentence_grace_accepts_more_than_one_and_half_seconds(self):
        scheduler, now, events, job = self.setup_reply()
        now[0] += 2
        scheduler.tick()
        self.assertEqual(job.status, 'committed')
        self.assertGreater(job.timing['anchor_shift_s'],1.5)

    def test_cannot_start_after_its_sentence_has_finished(self):
        scheduler, now, events, job = self.setup_reply(text='欢迎。接下来介绍很长的机器人技术展示内容。')
        now[0] += .4
        scheduler.tick()
        self.assertEqual(job.reason, 'anchor_grace_scope_exceeded')
        self.assertFalse(any(k == 'gesture.command' for k, _ in events))

    def test_fresh_partial_sentence_can_start_without_future_audio(self):
        prefix='今天欢迎大家参观我们的机器人技术展示区'
        scheduler, now, events, job = self.setup_reply(text=prefix)
        all_anchors=list(scheduler.replies['r'].anchors.values())
        scheduler.alignment('r',dict(version=2,anchors=all_anchors[:4]))
        now[0] += 1
        scheduler.tick()
        self.assertEqual(job.status, 'committed')
        self.assertEqual(job.timing['scope_rule'], 'recent_sentence_evidence')
        self.assertFalse(job.timing['scope_complete'])

    def test_unknown_sentence_stale_alignment_is_not_infinite_grace(self):
        scheduler, now, events, job = self.setup_reply(text='今天欢迎大家参观我们的机器人技术展示区')
        scheduler.alignment('r',dict(version=2,anchors=list(scheduler.replies['r'].anchors.values())[:4]))
        now[0] += 3
        scheduler.tick()
        self.assertEqual(job.reason, 'anchor_grace_alignment_stale')
        self.assertFalse(any(k == 'gesture.command' for k, _ in events))

    def test_unknown_end_does_not_reserve_speculative_distant_start(self):
        timing=dict(start_s=-.2,arrival_s=.8,end_s=1.4,deadline_s=1.5,core_s=.4,hold_s=.2)
        with self.assertRaisesRegex(ValueError,'anchor_grace_boundary_pending'):
            grace_timing(timing,2.,.9,scope_complete=False,playhead_s=1.)
        shifted=grace_timing(timing,1.1,.9,scope_complete=False,playhead_s=1.)
        self.assertEqual(shifted['scope_rule'],'recent_sentence_evidence')
        self.assertAlmostEqual(shifted['core_s'],.4)
        with self.assertRaisesRegex(ValueError,'anchor_grace_scope_exceeded'):
            grace_timing(timing,1.1,.9,scope_complete=True,playhead_s=1.)

    def test_next_sentence_anchor_fences_previous_unknown_tail(self):
        text='欢迎参观。随后介绍。'
        units=units_for(text)
        anchors={0:dict(start=0.,end=.2),4:dict(start=1.,end=1.2)}
        end,complete=sentence_window_s(text,units,anchors,0)
        self.assertEqual(end,1.)
        self.assertTrue(complete)

    def test_strict_prepared_reply_keeps_negative_start_rejection(self):
        scheduler, now, events, job = self.setup_reply()
        scheduler.replies['r'].allow_anchor_grace = False
        scheduler.tick()
        self.assertEqual(job.reason, 'intent_outside_playback_window')

    def test_cancellation_fences_late_actions(self):
        scheduler, now, events, job = self.setup_reply()
        scheduler.cancel('r', 'interrupt')
        scheduler.tick()
        self.assertFalse(any(k == 'gesture.command' for k, _ in events))

    def test_grace_waits_for_preceding_committed_action_without_overlapping(self):
        scheduler, now, events, job = self.setup_reply()
        scheduler.tick()
        units=units_for(scheduler.replies['r'].text)
        row=dict(action='L_Short_Nudge', keyframes=[dict(frame=1,quote=dict(text='欢迎',occurrence=1))])
        plan, source=bind_keyframes(self.catalog,row,Chunk(scheduler.replies['r'].text,0,scheduler.replies['r'].text))
        second=scheduler.add('r',plan,source)
        scheduler.tick()
        self.assertEqual(second.status, 'scheduled')
        self.assertGreaterEqual(second.timing['start_s'],job.timing['deadline_s'])
        self.assertEqual(sum(k == 'gesture.command' for k, _ in events), 1)
        now[0] = 100+job.timing['deadline_s']
        scheduler.execution_result(job.id,True)
        scheduler.tick()
        self.assertEqual(second.status,'committed')

    def test_all_phase_lengths_and_keyframe_offsets_are_preserved(self):
        timing=dict(start_s=-.2, arrival_s=.8, end_s=1.6, deadline_s=1.7,core_s=.5,hold_s=.3,transition_s=1.)
        shifted=grace_timing(timing,.1,2.)
        self.assertAlmostEqual(shifted['end_s']-shifted['arrival_s'],.8)
        self.assertEqual(shifted['core_s'],.5)
        self.assertEqual(shifted['hold_s'],.3)
        self.assertEqual(timing['start_s'],-.2)

    def test_multi_anchor_trajectory_shifts_uniformly(self):
        scheduler, now, events, job = self.setup_reply()
        reply=scheduler.replies['r']
        # Both anchors move together, preserving the fitted core duration.
        plan=self.catalog.validate(dict(action='R_Single_Arm_Beat',keyframes=[
            dict(frame=0,unit=2),dict(frame=1,unit=6)],hold_s=0),range(len(reply.units)),[])
        reply.jobs.clear()
        multi=scheduler.add('r',plan,reply.units)
        now[0]+=.2  # Arrive after the shorter 500ms entry's original start.
        scheduler.tick()
        self.assertEqual(multi.status,'committed')
        self.assertEqual(multi.timing['alignment_mode'],'sentence_grace')
        self.assertAlmostEqual(multi.timing['core_s'],1.2)
        self.assertEqual(multi.timing['transition_s'],.7)

    def test_waiting_unknown_boundary_cannot_survive_playback_limit(self):
        scheduler, now, events, job=self.setup_reply(text='今天欢迎大家参观我们的机器人技术展示区')
        scheduler.alignment('r',dict(version=2,anchors=list(scheduler.replies['r'].anchors.values())[:4]))
        now[0]+=301
        scheduler.tick()
        self.assertEqual(job.reason,'intent_outside_playback_window')
        scheduler.text('r',scheduler.replies['r'].text+'。')
        scheduler.tick()
        self.assertEqual(job.status,'skipped')

    def test_core_and_hold_can_finish_after_sentence_end(self):
        scheduler,now,events,job=self.setup_reply(text='欢迎。随后介绍机器人技术。')
        scheduler.tick()
        self.assertEqual(job.status,'committed')
        self.assertGreater(job.timing['end_s'],job.timing['scope_end_s'])
        timing=dict(start_s=-.2,arrival_s=.8,end_s=4.,deadline_s=4.1,core_s=.5,hold_s=2.7,transition_s=1.)
        shifted=grace_timing(timing,.1,.3)
        self.assertEqual(shifted['hold_s'],2.7)
        self.assertGreater(shifted['end_s'],shifted['scope_end_s'])

    def test_grace_preserves_a_future_on_time_reservation(self):
        scheduler,now,events,job=self.setup_reply()
        reply=scheduler.replies['r']
        # The late full trajectory still overlaps the nearby future reservation.
        row=dict(action='R_Forward_Point',keyframes=[dict(frame=0,quote=dict(text='大家',occurrence=1))])
        plan,source=bind_keyframes(self.catalog,row,Chunk(reply.text,0,reply.text))
        future=scheduler.add('r',plan,source)
        scheduler.tick()
        self.assertEqual(job.status,'scheduled')
        self.assertEqual(future.status,'scheduled')
        self.assertGreaterEqual(job.timing['start_s']+1e-9, future.timing['deadline_s'])
        self.assertFalse(any(k=='gesture.command' for k,_ in events))

    def test_same_batch_collisions_defer_all_intact_trajectories(self):
        scheduler, now, events, first = self.setup_reply()
        reply = scheduler.replies['r']
        jobs = [first]
        for action in ['L_Short_Nudge', 'R_Forward_Point']:
            row = dict(action=action, keyframes=[dict(frame=0,
                       quote=dict(text='欢迎', occurrence=1))])
            plan, source = bind_keyframes(self.catalog, row, Chunk(reply.text, 0, reply.text))
            jobs.append(scheduler.add('r', plan, source))
        originals = [compile_intent(self.catalog.assets[j.plan.action],
                     j.plan.parameters['keyframes'], reply.anchors,
                     j.plan.parameters['hold_s'], allow_negative_start=True,transition_s=.7) for j in jobs]
        scheduler.tick()
        ordered = sorted(jobs, key=lambda j: j.timing['start_s'])
        self.assertEqual(sum(j.status == 'committed' for j in jobs), 1)
        self.assertEqual(sum(j.status == 'scheduled' for j in jobs), 2)
        for previous, following in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(following.timing['start_s'], previous.timing['deadline_s'])
        for job, original in zip(jobs, originals):
            self.assertAlmostEqual(job.timing['deadline_s']-job.timing['start_s'],
                                   original['deadline_s']-original['start_s'])
            self.assertEqual(job.timing['core_s'], original['core_s'])
        # Repeated ticks retain reservations without cumulative drift.
        starts = [j.timing['start_s'] for j in jobs]
        scheduler.tick()
        for job, start in zip(jobs, starts):
            self.assertAlmostEqual(job.timing['start_s'], start)

    def test_same_batch_defer_still_requires_start_inside_sentence(self):
        scheduler, now, events, first = self.setup_reply(text='今天欢迎大家。下一句内容足够长来测试。')
        reply = scheduler.replies['r']
        jobs = [first]
        for action in ['L_Side_Present', 'R_Side_Present', 'R_Forward_Point']:
            row = dict(action=action, keyframes=[dict(frame=0, quote=dict(text='欢迎', occurrence=1))])
            plan, source = bind_keyframes(self.catalog, row, Chunk(reply.text, 0, reply.text))
            jobs.append(scheduler.add('r', plan, source))
        scheduler.tick()
        self.assertTrue(any(j.reason == 'anchor_grace_scope_exceeded' for j in jobs))
        self.assertFalse(any(j.reason == 'semantic_window_conflict' for j in jobs))

    def test_word_end_extends_sentence_eligibility_without_guessing(self):
        text='欢迎。下一句。';units=units_for(text)
        anchors={0:dict(start=0.,end=.2),1:dict(start=.2,end=.6)}
        bound,complete=sentence_window_s(text,units,anchors,0)
        self.assertEqual(bound,.6);self.assertTrue(complete)
        anchors[1]['has_end']=False
        self.assertEqual(sentence_window_s(text,units,anchors,0)[0],.2)

    def test_multi_anchor_79ms_late_is_accepted_without_future_conflict(self):
        scheduler,now,events,_=self.setup_reply()
        reply=scheduler.replies['r'];reply.jobs.clear()
        frames=[dict(frame=0,unit=6),dict(frame=1,unit=10)]
        plan=self.catalog.validate(dict(action='R_Single_Arm_Beat',keyframes=frames,hold_s=0),range(len(reply.units)),[])
        job=scheduler.add('r',plan,reply.units)
        original=compile_intent(self.catalog.assets[plan.action],frames,reply.anchors)
        now[0]=100+original['start_s']+.079
        scheduler.tick()
        self.assertEqual(job.status,'committed')
        self.assertAlmostEqual(job.timing['core_s'],original['core_s'])
        self.assertGreater(job.timing['anchor_shift_s'],.079)

    def test_wire_preserves_word_end_and_marks_legacy_start_only(self):
        from runtime.interfaces.contracts import anchor_to_wire
        row=dict(index=0,text='欢',text_offset=0,start=.2,end=.5)
        wire=anchor_to_wire(row)
        self.assertTrue(wire['has_end']);self.assertEqual(wire['end'],.5)
        self.assertEqual(row['end'],.5)
        row.pop('end');wire=anchor_to_wire(row)
        self.assertFalse(wire['has_end'])
        row['end']=float('nan');self.assertFalse(anchor_to_wire(row)['has_end'])

    def test_model_sees_actual_registered_minimum_phases(self):
        prompt=instructions(self.catalog)
        self.assertIn('minimum_core_s',prompt)
        self.assertIn('每个有信息的短句安排1～2个动作',prompt)


if __name__ == '__main__':
    unittest.main()
