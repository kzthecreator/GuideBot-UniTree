"""Standalone task1 consultation reuses the formal frontend and wake exit."""
import argparse
import importlib
import io
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

trial = importlib.import_module('tools.task1:consultant.test_conversation')


class ConsultantTrialTests(unittest.TestCase):
    def test_three_providers_use_formal_task_profile_and_listening_wake(self):
        for provider in ('qwen','stepfun','doubao'):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as directory:
                session=SimpleNamespace(started_at=time.monotonic(),report=Mock())
                prepared=dict(audio={},greeting=True)
                args=argparse.Namespace(voice_provider=provider,force_submit=None)
                with patch.object(trial.TaskConversation,'_options',return_value=(dict(voice_provider=provider),prepared)) as profile, \
                     patch('GuideBot.conversation.session.build_session',return_value=session) as build:
                    built,finished,wake,selected=trial.build_trial(args,Path(directory))
                profile.assert_called_once_with('consultant')
                self.assertFalse(prepared['greeting']);self.assertTrue(prepared['audio']['listen_wake'])
                self.assertEqual(prepared['audio']['wake_words'],['小波小波'])
                self.assertEqual(prepared['audio']['wake_hotwords'],'小波 小波小波')
                self.assertIsNone(build.call_args.args[3])
                self.assertEqual(session._initial_dialog_state(),'listen')
                self.assertTrue(session.detect_listen_wake)
                session.task_wake_callback('listen')
                self.assertTrue(finished.is_set());self.assertEqual(wake['state'],'listen')
                self.assertEqual(selected,provider)
                self.assertEqual((Path(directory)/'prompt.md').read_bytes(),
                    (trial.REPO/'GuideBot/task/consultant/providers'/provider/'prompt.md').read_bytes())

    def test_production_wake_stop_is_success_not_unexpected_shutdown(self):
        from GuideBot.conversation.m260c import M260CSession
        finished=threading.Event()
        session=SimpleNamespace(errors=[],stopping=threading.Event(),task_wake_callback=lambda state:finished.set())
        self.assertTrue(M260CSession._task_wake(session,'listen'))
        self.assertTrue(session.stopping.is_set())
        self.assertEqual(trial.interact(session,finished),'wake_detected')

    def test_enter_only_marks_speech_and_stop_exits(self):
        session=SimpleNamespace(errors=[],stopping=threading.Event(),mark_speech=Mock())
        stream=io.StringIO('\nstop\n')
        with patch.object(trial.select,'select',return_value=([stream],[],[])):
            self.assertEqual(trial.interact(session,threading.Event(),stream),'operator_stop')
        session.mark_speech.assert_called_once()

    def test_insufficient_voiceprint_samples_allow_operator_to_continue_and_stop(self):
        session = SimpleNamespace(errors=[], stopping=threading.Event(), mark_speech=Mock(),
                                  voiceprint_failure='insufficient_samples')
        stream = io.StringIO('\nstop\n')
        with patch.object(trial.select, 'select', return_value=([stream], [], [])):
            self.assertEqual(trial.interact(session, threading.Event(), stream), 'operator_stop')
        session.mark_speech.assert_called_once()

    def test_startup_cancel_never_builds_cloud_or_audio(self):
        with patch('builtins.input',side_effect=EOFError),patch.object(trial,'build_trial') as build,patch('builtins.print'):
            self.assertEqual(trial.main([]),0)
        build.assert_not_called()

    def test_wake_completion_saves_result_and_closes_session(self):
        with tempfile.TemporaryDirectory() as parent:
            directory=Path(parent)/'new'
            session=SimpleNamespace(start=Mock(),stop=Mock(return_value={'ok':True}),errors=[],audio_options={'wake_words':['小波']})
            with patch('builtins.input',return_value=''),patch('builtins.print'), \
                 patch.object(trial,'build_trial',return_value=(session,threading.Event(),{'state':'listen'},'qwen')), \
                 patch.object(trial,'wait_ready'),patch.object(trial,'interact',return_value='wake_detected'):
                self.assertEqual(trial.main(['--output',str(directory)]),0)
            session.start.assert_called_once();session.stop.assert_called_once()
            self.assertEqual(json.loads((directory/'experiment.json').read_text())['stop_reason'],'wake_detected')
            self.assertTrue((directory/'result.json').is_file())
