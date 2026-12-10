from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from GuideBot.conversation.processing.resident import ResidentAudio

class ResidentAudioTests(unittest.TestCase):
    def test_asr_model_is_reused_but_stage_detector_is_new(self):
        resources=ResidentAudio();model=object()
        options={'asr_model':'/model','wake_words':['小波']}
        with patch('GuideBot.conversation.m260c.WakeWord',side_effect=lambda *a,**k:SimpleNamespace(detector=SimpleNamespace(model=model))) as build:
            resources.wake(options);resources.wake(dict(options,wake_words=['小波小波']))
        self.assertEqual(build.call_count,2)
        self.assertEqual(build.call_args.kwargs,dict(model=model))
        with self.assertRaises(ValueError):resources.wake(dict(options,asr_model='/other'))

    def test_native_and_denoiser_models_survive_stage_close_and_reset_history(self):
        resources=ResidentAudio();options=dict(denoise_model='/model',listen_denoise=True,listen_agc=True,aec_threads=1)
        echo=SimpleNamespace(reset_stage=Mock(),close=Mock(),on_event=None,on_far=None)
        gain=SimpleNamespace(reset=Mock(),close=Mock())
        with patch('GuideBot.conversation.processing.denoise.DPDFNet',side_effect=lambda *a:Mock()) as denoise, \
             patch('GuideBot.conversation.processing.reference.PlaybackEcho',return_value=echo) as aec, \
             patch('GuideBot.conversation.processing.agc2.AGC2',return_value=gain):
            first=resources.frontend(options,True)
            first['echo'].on_event='old_callback';first['echo'].close();first['gain'].close()
            second=resources.frontend(options,True)
        self.assertEqual(denoise.call_count,2);self.assertEqual(aec.call_count,1)
        self.assertIs(first['denoiser'],second['denoiser']);first['denoiser'].reset.assert_called_once()
        gain.reset.assert_called_once();gain.close.assert_not_called();echo.close.assert_not_called()
        self.assertEqual(echo.reset_stage.call_count,2);self.assertIsNone(echo.on_event)
        resources.close();gain.close.assert_called_once();echo.close.assert_called_once()

    def test_speaker_sdk_is_initialized_once(self):
        resources=ResidentAudio();client=Mock();client.SetVolume.return_value=0;initialize=Mock()
        with patch('GuideBot.robot.audio.runtime.load_audio_sdk',return_value=(initialize,Mock(return_value=client))):
            one=resources.speaker_client();two=resources.speaker_client()
        self.assertIs(one[0],two[0]);initialize.assert_called_once();client.Init.assert_called_once()

    def test_sdk_environment_disables_idle_worker_spinning(self):
        from runtime.app.environment import sdk_environment
        env=sdk_environment()
        self.assertEqual(env['OMP_WAIT_POLICY'],'PASSIVE');self.assertEqual(env['GOMP_SPINCOUNT'],'0')
        self.assertEqual(env['OPENBLAS_NUM_THREADS'],'1')

class NavigationAudioBoundaryTests(unittest.TestCase):
    def session(self):
        from GuideBot.conversation.m260c import M260CSession
        s=M260CSession.__new__(M260CSession)
        s.stopping=threading.Event();s.capture_paused=threading.Event();s.microphone_suspended=threading.Event()
        s.frontend=Mock()
        s.wake=Mock();s.timestamps=Mock();s.report=Mock();s._set_audio_mode=Mock();s._discard_microphone=Mock();s._capture=Mock()
        s.workers=[SimpleNamespace(name='g1-microphone',join=Mock(),is_alive=Mock(return_value=False))]
        return s

    def test_movement_waits_for_capture_asr_and_alignment_then_resets_reference(self):
        s=self.session();order=[]
        s.workers[0].join.side_effect=lambda **k:order.append('serial_stopped')
        s.wake.quiesce.side_effect=lambda:order.append('asr_idle')
        s.timestamps.pause.side_effect=lambda:order.append('alignment_idle')
        s.pause_for_navigation()
        self.assertEqual(order,['serial_stopped','asr_idle','alignment_idle'])
        self.assertTrue(s.capture_paused.is_set());self.assertTrue(s.microphone_suspended.is_set())
        with patch('GuideBot.conversation.m260c.threading.Thread') as thread:s.resume_after_navigation()
        s.timestamps.resume.assert_called_once();s.frontend.reset_capture.assert_called_once()
        self.assertFalse(s.capture_paused.is_set());self.assertFalse(s.microphone_suspended.is_set())
        s.frontend.echo.reset_stage.assert_called_once();thread.return_value.start.assert_called_once()

    def test_new_narration_restores_wake_mode_after_navigation(self):
        s=self.session();s.idle_after_reply=True
        with patch('GuideBot.conversation.realtime.ServiceRealtimeSession._playback_event'):
            s._playback_event('playback.started')
        s._set_audio_mode.assert_called_once_with('tour_playback')

    def test_blocked_capture_prevents_navigation(self):
        s=self.session();s.workers[0].is_alive.return_value=True
        with self.assertRaisesRegex(RuntimeError,'采音尚未停止'):s.pause_for_navigation()
        s.timestamps.pause.assert_not_called()
