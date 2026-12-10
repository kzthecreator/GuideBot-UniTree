import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from GuideBot.navigation.runtime_client import NavigationRuntime

class RuntimeClientTests(unittest.TestCase):
    def status(self,path,token='owned',age=0,mode='standby'):
        (path/'navigation_runtime_status.json').write_text(json.dumps(dict(token=token,mode=mode,error=None,updated_monotonic=time.monotonic()-age)))

    def test_stale_or_replaced_runtime_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder);runtime=NavigationRuntime(path,token='owned')
            for token,age in [('replacement',0),('owned',5)]:
                self.status(path,token,age)
                with self.assertRaises(RuntimeError):runtime.call('resume',pose={})
            self.assertFalse((path/'navigation_runtime_command.json').exists())

    def test_old_result_is_not_reused_and_actor_failure_propagates(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder);self.status(path);runtime=NavigationRuntime(path,token='owned')
            result=path/'navigation_runtime_result.json';result.write_text(json.dumps(dict(token='owned',seq='old',result={},error=None)))
            def actor():
                command=path/'navigation_runtime_command.json'
                deadline=time.monotonic()+1
                while not command.exists() and time.monotonic()<deadline:time.sleep(.001)
                row=json.loads(command.read_text())
                result.write_text(json.dumps(dict(token='owned',seq=row['seq'],result={},error='No new AMCL',duration_s=.1)))
            thread=threading.Thread(target=actor);thread.start()
            with self.assertRaisesRegex(RuntimeError,'No new AMCL'):runtime.call('resume',pose={})
            thread.join(1)
