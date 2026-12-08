"""The ROS worker calls stop(), including activation failures."""
import threading
import unittest
from unittest.mock import Mock, patch
from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.conversation.realtime import ServiceRealtimeSession


class FrontendStopTests(unittest.TestCase):
    def session(self):
        s=DoubaoSession.__new__(DoubaoSession)
        s.stopping=threading.Event();s.workers=[];s._close_socket=Mock()
        s.frontend=Mock();s.frontend.stats={'listen_samples':0}
        s.wake=Mock();s.audio_options={'listen_agc':True}
        return s

    def test_ros_stop_closes_frontend_and_reports_actual_provider(self):
        s=self.session()
        with patch.object(ServiceRealtimeSession,'stop',return_value={'model':'stepaudio-3-realtime-preview'}):
            result=s.stop()
        self.assertEqual(result['model'],'seeduplex-1.2.6.1')
        self.assertEqual(result['microphone_backend'],'m260c')
        self.assertEqual(result['cloud_rate'],16000)
        s.frontend.close.assert_called_once()
        self.assertTrue(result['agc2_enabled'])
        self.assertIsNone(result['agc2_stats'])
        self.assertTrue(s.stopping.is_set())

    def test_ros_stop_failure_still_releases_frontend(self):
        s=self.session()
        with patch.object(ServiceRealtimeSession,'stop',side_effect=RuntimeError('simulated shutdown failure')):
            with self.assertRaisesRegex(RuntimeError,'simulated shutdown failure'):s.stop()
        s.frontend.close.assert_called_once()
