"""Only task1 listening completion uses the strict repeated wake word."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from GuideBot.task.runtime import TaskConversation
from GuideBot.task.consultant.wake import configure_exit
from GuideBot.conversation.m260c import WakeWord


class ConsultantExitKeywordTests(unittest.TestCase):
    def test_initial_wake_stays_single_but_listening_exit_is_double(self):
        for listening, expected in [(False,['小波']),(True,['小波小波'])]:
            shared={'wake_words':['小波']}
            prepared={'audio':dict(shared)}
            session=SimpleNamespace()
            owner=SimpleNamespace(gesture_factory=None)
            conversation=TaskConversation(owner)
            with patch.object(conversation,'_options',return_value=({},prepared)), \
                 patch.object(conversation,'_directory',return_value=Path('/unused')), \
                 patch.object(conversation,'_run') as run, \
                 patch('GuideBot.conversation.session.build_session',return_value=session):
                conversation._wake_stage('consultant',listening)
            self.assertEqual(prepared['audio']['wake_words'],expected)
            self.assertEqual(session._initial_dialog_state(),'listen' if listening else 'wake')
            self.assertEqual(shared['wake_words'],['小波'])
            self.assertEqual(session.detect_listen_wake,listening)
            if listening:
                self.assertIn('小波小波',session._ready_message())
                self.assertEqual(prepared['audio']['wake_hotwords'],'小波 小波小波')
            session.task_wake_callback('listen')
            self.assertTrue(run.call_args.args[1].is_set())

    def test_completion_changes_acceptance_but_preserves_asr_hints(self):
        prepared={'audio':{'asr_model':'/unused','wake_words':['小波']}}
        configure_exit(prepared)
        detector=SimpleNamespace(hotwords='auto-generated-four-repeats')
        with patch('GuideBot.conversation.processing.wake.ASRWakeDetector',return_value=detector) as factory:
            wake=WakeWord(prepared['audio'])
        self.assertEqual(factory.call_args.kwargs['keywords'],['小波小波'])
        self.assertEqual(wake.detector.hotwords,'小波 小波小波')
