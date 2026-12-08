"""Shared cloud/frontend wiring and real local tour controller, no hardware."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from GuideBot.task.guide.stepfun import StepFunTourSession
from GuideBot.conversation.providers.stepfun.session import StepFunM260CSession, settings
from test.unit.tour.test_tour_interruption import AdapterTests


class StepFunDefaultTests(unittest.TestCase):
    def test_default_settings_enable_dpdfnet_and_agc(self):
        with patch('GuideBot.conversation.providers.stepfun.session.load_secret',return_value='dummy'), \
             patch('GuideBot.conversation.providers.stepfun.session.audio_settings',return_value={}), \
             patch('GuideBot.conversation.providers.stepfun.session.read_conversation_prompt',return_value='prompt'):
            cfg=settings({})
        self.assertTrue(cfg['audio']['listen_denoise'])
        self.assertTrue(cfg['audio']['listen_agc'])

    def test_tour_uses_shared_stepfun_transport_preserving_interrupt_resume(self):
        with tempfile.TemporaryDirectory() as tmp, patch('GuideBot.conversation.m260c.WakeWord'):
            s=AdapterTests().session(tmp,StepFunTourSession,stepfun=dict(knowledge='园区资料',audio={}))
            self.assertIsInstance(s,StepFunM260CSession)
            self.assertTrue(s.input_commit_events)
            self.assertTrue(s.voice_interrupt_enabled)
            self.assertFalse(s.force_submit)
            self.assertIsNone(s.endpoint)
            original=s.tour.output_id
            s._dispatch('question_begin')
            self.assertIsNone(s.tour.output_id)
            instructions=s._dialog_instructions()
            self.assertIn('"当前点位":',instructions)
            self.assertNotIn('园区资料',instructions)
            self.assertTrue(instructions.startswith(s.base_prompt+'\n\n'))
            self.assertNotIn('调用 get_tour_state',instructions)
            s._dispatch('playback_drained',response_id=original)
            s._dispatch('question_finish')
            self.assertEqual(s.tour.segment_index,0)
            self.assertNotEqual(s.tour.output_id,original)
            s._dispatch('question_begin')
            s._dispatch('play_point',index=1)
            selected=s.tour.output_id
            self.assertTrue(s._question_cancelled())
            s._dispatch('question_finish')
            self.assertEqual(s.tour.output_id,selected)

    def test_routed_conversation_uses_shared_stepfun(self):
        from GuideBot.conversation.session import prepare,build_session
        with patch('GuideBot.conversation.providers.stepfun.session.settings',return_value={'secret':'test','audio':{}}) as factory:
            self.assertEqual(prepare({"voice_provider":"stepfun"})['secret'],'test')
            factory.assert_called_once()
        with patch('GuideBot.conversation.providers.stepfun.session.StepFunM260CSession') as factory:
            build_session({"voice_provider":"stepfun"},Path('/tmp/not-started'),dict(secret='test',instructions='facts',vector_store_id=None),None)
            self.assertFalse(factory.call_args.kwargs['force_submit'])
