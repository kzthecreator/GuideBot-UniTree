"""Hardware-free checks for browser execution lifecycle."""
import unittest
from unittest.mock import patch,Mock
import server
class ExecutionTests(unittest.TestCase):
 def setUp(self):server.RUN.update(process=None,state='idle',log=None,segment=None,revision=None)
 def test_start_stop_and_duplicate(self):
  proc=Mock();proc.poll.return_value=None
  package={'path':str(server.STATE/'test-no-hardware')}
  with patch.object(server,'prepare',return_value=package),patch.object(server.subprocess,'Popen',return_value=proc) as spawn:
   server.start_robot({'revision':7},'point_1','point_1_01')
   self.assertIn('--web-start',spawn.call_args[0][0]);self.assertEqual(server.run_status()['state'],'running')
   with self.assertRaises(ValueError):server.start_robot({'revision':7},'point_1','point_1_01')
   server.stop_robot();proc.send_signal.assert_called_once_with(server.signal.SIGINT)
   self.assertEqual(server.run_status()['state'],'stopping');proc.poll.return_value=-2
   self.assertEqual(server.run_status()['state'],'stopped')
 def test_precheck_failure_never_starts(self):
  with patch.object(server,'prepare',side_effect=ValueError('conflict')),patch.object(server.subprocess,'Popen') as spawn:
   with self.assertRaises(ValueError):server.start_robot({'revision':0},'point_1','point_1_01')
   spawn.assert_not_called()
 def test_completion_failure(self):
  proc=Mock();proc.poll.return_value=0;proc.returncode=0;server.RUN.update(process=proc,state='running')
  self.assertEqual(server.run_status()['state'],'completed')
  server.RUN['state']='running';proc.poll.return_value=1;proc.returncode=1
  self.assertEqual(server.run_status()['state'],'failed')
if __name__=='__main__':unittest.main()
