"""Official conversation starts only on explicit browser action."""
import unittest
from unittest.mock import Mock,patch
import server
class ConversationTests(unittest.TestCase):
 def setUp(self):server.RUN.update(process=None,state='idle',log=None,segment=None,revision=None)
 def test_uses_official_launcher_and_keeps_stdin_for_enter_authorization(self):
  proc=Mock();proc.poll.return_value=None
  with patch.object(server.subprocess,'Popen',return_value=proc) as start:
   server.start_conversation(dict(revision=0));cmd=start.call_args[0][0];kwargs=start.call_args[1]
   self.assertIn(str(server.ROOT/'main.py'),cmd);self.assertEqual(cmd[cmd.index('--service')+1],'conversation')
   self.assertEqual(cmd[cmd.index('--gesture-backend')+1],'unitree')
   self.assertNotIn('--voice-provider',cmd);self.assertNotIn('--refresh',cmd)
   self.assertEqual(kwargs['stdin'],server.subprocess.PIPE);proc.stdin.write.assert_called_once_with('\n');proc.stdin.flush.assert_called_once()
   self.assertNotIn('GUIDEBOT_GESTURE_EXPERIMENT',kwargs['env'])
   self.assertEqual(server.RUN['segment'],'正式实时对话')
 def test_repeated_start_is_rejected(self):
  proc=Mock();proc.poll.return_value=None;server.RUN.update(process=proc,state='running')
  with patch.object(server.subprocess,'Popen') as start:
   with self.assertRaises(ValueError):server.start_conversation(dict(revision=0))
   start.assert_not_called()
if __name__=='__main__':unittest.main()
