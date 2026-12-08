"""No-hardware checks for the on-demand live-audio entry."""
import unittest
from unittest.mock import Mock,patch
import server,realtime
class RealtimeTests(unittest.TestCase):
 def setUp(self):server.RUN.update(process=None,state='idle',log=None,segment=None,revision=None)
 def test_fresh_inference_bypasses_all_gesture_caches(self):
  args=realtime.launch_args(dict(directory='/tmp/audio',id='audio1'),'/tmp/new-live-cache')
  self.assertIn('--refresh',args);self.assertNotIn('--prepare-only',args);self.assertEqual(args[args.index('--cache-directory')+1],'/tmp/new-live-cache')
 def test_web_start_is_single_instance_and_has_no_automatic_start_on_read(self):
  proc=Mock();proc.poll.return_value=None
  with patch.object(realtime,'tracks',return_value=[dict(id='audio1')]),patch.object(server.subprocess,'Popen',return_value=proc) as spawn:
   server.start_realtime(dict(revision=3),'audio1');cmd=spawn.call_args[0][0]
   self.assertIn('--web-start',cmd);self.assertIn('--track',cmd);self.assertEqual(server.RUN['segment'],'实时规划 audio1')
   with self.assertRaises(ValueError):server.start_realtime(dict(revision=3),'audio1')
 def test_unknown_track_does_not_launch(self):
  with patch.object(realtime,'tracks',return_value=[dict(id='audio1')]),patch.object(server.subprocess,'Popen') as spawn:
   with self.assertRaises(ValueError):server.start_realtime(dict(revision=3),'wrong')
   spawn.assert_not_called()
 def test_real_recordings_available_without_hardware(self):
  rows=realtime.tracks();self.assertEqual([r['id'] for r in rows],['audio1','audio2'])
  self.assertTrue(all(0<r['duration_s']<30 and r['text'] for r in rows))
if __name__=='__main__':unittest.main()
