"""Handoff uses peer PID and waits for the actual shared lock, without robot SDK."""
import io,json,os,signal,socket,subprocess,sys,tempfile,time,unittest,uuid
from pathlib import Path
from unittest.mock import patch,Mock
from GuideBot.robot.motion import takeover
from GuideBot.robot.motion.client import request

CHILD=r'''
import fcntl,json,os,socket,sys,time
fd=open(sys.argv[1],'w');fcntl.flock(fd,fcntl.LOCK_EX)
s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);s.bind('\0'+sys.argv[2]);s.listen(4)
print(os.getpid(),flush=True)
while True:
 c,_=s.accept();raw=c.recv(1024)
 if not raw:c.close();continue
 data=json.loads(raw);print(json.dumps(data,ensure_ascii=False),flush=True)
 c.sendall(b'{"ok":true,"status":{"ownership":"owned"}}\n');c.close()
 if data.get('退出'):
  time.sleep(.2);fd.close();s.close();break
'''

class TakeoverTests(unittest.TestCase):
    def test_live_socket_identity_and_delayed_lock_release(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'lock';name='guidebot-takeover-test-'+uuid.uuid4().hex
            process=subprocess.Popen([sys.executable,'-u','-c',CHILD,str(path),name],stdout=subprocess.PIPE,text=True)
            try:
                pid=int(process.stdout.readline());self.assertEqual(takeover.lock_owner(path),pid)
                self.assertFalse(takeover.lock_free(path))
                with self.assertRaisesRegex(OSError,'replacement'):
                    request('\0'+name,{'退出':True},expected_pid=pid+1)
                # Fake only the executable name, not PID credentials or flock.
                original=takeover.identity(pid)
                original=(['/test/motion_library_server','--socket-name',name],original[1],original[2])
                began=time.monotonic()
                with patch.object(takeover,'identity',return_value=original):
                    takeover.retire_existing(Mock(side_effect=AssertionError('must use holder endpoint')),lock_path=path)
                self.assertGreaterEqual(time.monotonic()-began,.15)
                self.assertTrue(takeover.lock_free(path));process.wait(timeout=2)
                self.assertEqual(json.loads(process.stdout.readline()),{'退出':True})
            finally:
                if process.poll() is None:process.terminate();process.wait(timeout=2)
                process.stdout.close()

    def test_unrecognized_holder_is_not_signaled(self):
        with patch.object(takeover,'lock_owner',return_value=123),patch.object(takeover,'identity',return_value=(['/bin/other'],1,0)),patch.object(takeover,'lock_free',return_value=False),patch.object(takeover.os,'kill') as kill:
            with self.assertRaisesRegex(RuntimeError,'unrecognized'):takeover.retire_existing(Mock())
            kill.assert_not_called()

    def test_unresponsive_holder_is_not_force_killed(self):
        now=[0.]
        def sleep(n):now[0]+=n
        identity=(['motion_library_server'],1,os.getuid())
        with patch.object(takeover,'lock_owner',return_value=123),patch.object(takeover,'identity',return_value=identity),patch.object(takeover,'socket_request',side_effect=OSError('not listening')),patch.object(takeover,'lock_free',return_value=False),patch.object(takeover.os,'kill') as kill:
            with self.assertRaises(TimeoutError):takeover.retire_existing(Mock(),clock=lambda:now[0],sleep=sleep,timeout=.2)
            kill.assert_called_once_with(123,signal.SIGTERM)
