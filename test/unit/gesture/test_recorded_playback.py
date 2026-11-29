"""Hardware replay adapter tests; no SDK initialization or APIs."""
import threading
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import tempfile
import json

from GuideBot.conversation.playback import StreamingSpeaker
from test.experiments.gesture.play_recorded_stream import deliver


class RecordedPlaybackTests(unittest.TestCase):
    def test_preprocessed_pcm_is_preserved_without_second_gain_or_resampling(self):
        speaker=StreamingSpeaker(threading.Event(),Mock(),gain=4)
        try:
            pcm=b'\x01\x00\xff\x7f\x00\x80'
            self.assertEqual(speaker.feed_pcm16('r',pcm),pcm)
            self.assertEqual(bytes(speaker.responses['r'].data),pcm)
            self.assertEqual(speaker.buffered_bytes,len(pcm))
            speaker.finish('r')
            self.assertTrue(speaker.responses['r'].done)
        finally:speaker.close()

    def test_recorded_packets_use_live_alignment_and_preprocessed_speaker_input(self):
        gestures=Mock();timestamps=Mock();speaker=Mock()
        deliver(dict(kind='audio',response_id='r',pcm=b'\x01\x00'),gestures,timestamps,speaker)
        timestamps.send.assert_called_once_with('audio','r',b'\x01\x00')
        speaker.feed_pcm16.assert_called_once_with('r',b'\x01\x00')
        gestures.submit.assert_not_called()

    def test_historical_motion_and_playback_are_never_replayed(self):
        gestures=Mock();timestamps=Mock();speaker=Mock()
        for kind in ('plan','alignment','completed','playback','cancel'):
            deliver(dict(kind=kind,response_id='r'),gestures,timestamps,speaker)
        gestures.submit.assert_not_called();timestamps.send.assert_not_called();speaker.feed_pcm16.assert_not_called()

    def test_transcript_done_does_not_finalize_audio_alignment_early(self):
        gestures=Mock();timestamps=Mock();speaker=Mock()
        deliver(dict(kind='done',response_id='r'),gestures,timestamps,speaker)
        gestures.submit.assert_called_once_with('done','r')
        timestamps.send.assert_not_called();speaker.finish.assert_not_called()

    def test_full_runner_uses_enter_gate_and_actual_playback_callbacks(self):
        from argparse import Namespace
        from test.experiments.gesture.play_recorded_stream import run
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
            runtime=Mock(root=root)
            gestures=Mock(failed=threading.Event(),session_id='recorded-test')
            def planner_start():
                self.assertTrue((root/'ipc/resources.sock').exists(),
                                'Real ROS session requires the replay resource endpoint')
            gestures.start.side_effect=planner_start
            timestamps=Mock()
            speaker=Mock();speaker.start.return_value=True
            gated=[]
            def runtime_start():self.assertTrue(gated)
            runtime.start.side_effect=runtime_start
            def speaker_factory(*args,**kw):
                callback=kw['on_event']
                speaker.feed_pcm16.side_effect=lambda rid,pcm:callback('playback.started',response_id=rid)
                speaker.finish.side_effect=lambda rid:callback('playback.drained_estimated',response_id=rid)
                return speaker
            packets=[dict(kind='text_delta',response_id='r',text='欢迎来到我们的机器人技术展厅。',at=0),
                     dict(kind='done',response_id='r',at=0),
                     dict(kind='audio',response_id='r',pcm=b'\x01\x00',at=0)]
            with patch('dotenv.load_dotenv'),patch.dict('os.environ',{'DEEPSEEK_API_KEY':'offline-test-only'}), \
                 patch('builtins.input',side_effect=lambda message:gated.append(True)), \
                 patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime), \
                 patch('runtime.ipc.transport.ROSGestureService',return_value=gestures), \
                 patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps',return_value=timestamps), \
                 patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory):
                run(Namespace(fixture=root,round=1,gesture_backend='simulated'),packets,{'r'})
            gestures.submit.assert_any_call('playback','r',origin=unittest.mock.ANY)
            gestures.submit.assert_any_call('cancel','r',reason='recorded_playback_drained')
            timestamps.send.assert_any_call('done','r')
            result=json.loads((root/'session/recorded-result.json').read_text())
            self.assertEqual(result['errors'],[])
            self.assertEqual(result['drained'],['r'])
            runtime.stop.assert_called_once()

    def test_slow_alignment_start_is_visible_and_interrupt_is_reported(self):
        from argparse import Namespace
        from test.experiments.gesture.play_recorded_stream import run
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
            runtime=Mock(root=root);timestamps=Mock()
            def slow_start():
                rows=[json.loads(line) for line in (root/'session/recorded-playback.jsonl').read_text().splitlines()]
                self.assertTrue(any(row.get('kind')=='startup.phase.started' and row.get('phase')=='alignment'
                                    for row in rows),'GPU startup is silent before any audio can play')
                raise KeyboardInterrupt()
            timestamps.start.side_effect=slow_start
            with patch('dotenv.load_dotenv'),patch.dict('os.environ',{'DEEPSEEK_API_KEY':'offline-test-only'}), \
                 patch('builtins.input',return_value=''), \
                 patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime), \
                 patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps',return_value=timestamps):
                with self.assertRaises(KeyboardInterrupt):
                    run(Namespace(fixture=root,round=1,gesture_backend='simulated'),[],{'r'})
            result=json.loads((root/'session/recorded-result.json').read_text())
            self.assertEqual(result['status'],'interrupted')
            self.assertEqual(result['phase'],'alignment')

    def test_recorded_resources_implements_managed_ros_lifecycle_and_fencing(self):
        from test.experiments.gesture.play_recorded_stream import RecordedResources
        from runtime.ipc.channel import call
        with tempfile.TemporaryDirectory() as tmp:
            stopping=threading.Event()
            worker=RecordedResources(Path(tmp),'replay-session',stopping)
            def rpc(op,session='replay-session'):
                return call(worker.path,dict(op=op,session_id=session,generation=1))
            try:
                self.assertFalse(rpc('health')['active'])
                self.assertTrue(rpc('activate'))
                self.assertEqual(rpc('health'),dict(active=True,failed=False))
                self.assertTrue(rpc('heartbeat'))
                with self.assertRaises(RuntimeError):rpc('activate',session='other')
                self.assertTrue(rpc('deactivate'))
                self.assertTrue(stopping.is_set())
                self.assertFalse(rpc('health')['active'])
            finally:worker.close()
            self.assertFalse(worker.path.exists())
