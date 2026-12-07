"""Wake corpus marks never interrupt playback; devices are always mocked."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch

from test.diagnostics.audio.collect_wake_during_tour import WakeRecorder,Trial,main,Cancelled


class WakeCorpusTests(unittest.TestCase):
    def test_each_enter_is_a_new_start_only_mark_with_capture_offset(self):
        with tempfile.TemporaryDirectory() as parent:
            r=WakeRecorder(Path(parent)/'recording')
            r.samples=3200
            a=r.mark(r.started+1.2,1.)
            r.samples=4800
            b=r.mark(r.started+2.3,2.)
            r.finish('complete')
            saved=json.loads((r.directory/'session.json').read_text())
            self.assertEqual([m['id'] for m in saved['wake_markers']],[1,2])
            self.assertEqual(a['capture_sample_offset'],3200)
            self.assertEqual(b['capture_sample_offset'],4800)
            self.assertNotIn('end_elapsed',b)
            self.assertEqual(saved['annotations'],[])
            self.assertFalse(saved['wake_detection'])
            self.assertFalse(saved['cloud'])
            self.assertEqual(saved['state'],'complete')

    def test_mark_only_queries_playhead_never_cancels_audio(self):
        recorder=Mock();speaker=Mock();speaker.estimated_played_seconds.return_value=17.5
        t=Trial(recorder,speaker_factory=Mock(return_value=speaker))
        t.mark(123.)
        recorder.mark.assert_called_once_with(123.,17.5)
        speaker.interrupt.assert_not_called();speaker.cancel.assert_not_called();speaker.close.assert_not_called()
        t.drained.set();speaker.is_playing.return_value=True
        self.assertFalse(t.completed())
        speaker.is_playing.return_value=False
        self.assertTrue(t.completed())

    def test_cancel_at_authorization_never_constructs_devices(self):
        with patch('test.diagnostics.audio.collect_wake_during_tour.enter',side_effect=Cancelled()), \
             patch('test.diagnostics.audio.collect_wake_during_tour.WakeRecorder') as rec, \
             patch('test.diagnostics.audio.collect_wake_during_tour.Trial') as trial,patch('builtins.print'):
            self.assertEqual(main([]),0)
            rec.assert_not_called();trial.assert_not_called()

    def test_natural_playback_completion_finishes_and_saves_automatically(self):
        with tempfile.TemporaryDirectory() as root:
            r=Mock();r.directory=Path(root);r.metadata={};r.error=None
            t=Mock();t.completed.return_value=True;t.reference_samples=10;t.failed=threading.Event()
            order=[]
            with patch('test.diagnostics.audio.collect_wake_during_tour.enter',side_effect=lambda *args:order.append('authorized')), \
                 patch('test.diagnostics.audio.collect_wake_during_tour.WakeRecorder',side_effect=lambda *a,**kw:order.append('recorder') or r), \
                 patch('test.diagnostics.audio.collect_wake_during_tour.Trial',return_value=t),patch('builtins.print'):
                self.assertEqual(main(['--output',root]),0)
            self.assertEqual(order,['authorized','recorder'])
            t.start.assert_called_once();t.close.assert_called_once()
            r.finish.assert_called_once_with('complete')
            self.assertTrue((Path(root)/'narration-source-24k.wav').is_file())
