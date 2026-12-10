from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock
import threading
from GuideBot.conversation.alignment.resident import ResidentTimestamps

class FakeWorker:
    def __init__(self, directory, callback, **kwargs):
        self.callback=callback;self.enabled=False;self.process=None
        self.start_calls=0;self.close_calls=0;self.sent=[]
    def start(self):
        self.start_calls+=1;self.enabled=True
        self.callback(kind='alignment.ready',warmup={'seconds':2})
    def send(self,*args):self.sent.append(args)
    def close(self):self.close_calls+=1;self.enabled=False
    def pause(self):pass

class ResidentTimestampTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.pool=ResidentTimestamps(Path(tmp.name),factory=FakeWorker)
        self.addCleanup(self.pool.close)
        self.template=SimpleNamespace(model_path='/model',alignment_options={'step':.5},backend_options={'threads':2})
    def lease(self):
        callback=Mock();return self.pool.lease(self.template,callback),callback
    def test_two_stages_load_and_warm_once_and_close_once(self):
        a,ca=self.lease();a.start();worker=self.pool.worker
        a.send('text','same','hello');a.close()
        self.assertTrue(worker.enabled);self.assertEqual(worker.close_calls,0)
        b,cb=self.lease();b.start();b.send('text','same','new')
        self.assertTrue(b.reused);self.assertIs(self.pool.worker,worker)
        self.assertEqual(worker.start_calls,1)
        self.assertNotEqual(worker.sent[0][1],worker.sent[-1][1])
        cb.assert_called_once_with(kind='alignment.ready',warmup={'seconds':2},reused=True)
        b.close();self.pool.close();self.pool.close()
        self.assertEqual(worker.close_calls,1)
    def test_late_result_cannot_cross_stage_boundary(self):
        a,ca=self.lease();a.start();a.send('audio','rid',b'pcm');old=a.prefix+'rid';a.close()
        b,cb=self.lease();b.start();cb.reset_mock();ca.reset_mock()
        self.pool.route('alignment.final',response_id=old)
        cb.assert_not_called();ca.assert_not_called()
        self.pool.route('alignment.starts',response_id=b.prefix+'rid',anchors=[])
        cb.assert_called_once_with(kind='alignment.starts',response_id='rid',anchors=[])
    def test_detach_cancels_pending_and_idle_sends_are_ignored(self):
        a,ca=self.lease();a.start();a.send('audio','rid',b'pcm');a.close()
        self.assertEqual(self.pool.worker.sent[-1],('cancel',a.prefix+'rid'))
        count=len(self.pool.worker.sent);a.send('audio','rid',b'old')
        self.pool.route('alignment.final',response_id=a.prefix+'rid')
        self.assertEqual(len(self.pool.worker.sent),count)
        self.assertFalse(self.pool.status()['active'])
    def test_conflicting_config_and_concurrent_leases_are_rejected(self):
        a,_=self.lease();a.start();b,_=self.lease()
        with self.assertRaisesRegex(RuntimeError,'still active'):b.start()
        a.close();b.template=SimpleNamespace(model_path='/other',alignment_options={},backend_options={})
        with self.assertRaisesRegex(ValueError,'configuration changed'):b.start()
    def test_dead_worker_is_not_silently_reloaded(self):
        a,_=self.lease();a.start();a.close();self.pool.worker.enabled=False
        b,_=self.lease()
        with self.assertRaisesRegex(RuntimeError,'unavailable'):b.start()
        self.assertEqual(self.pool.worker.start_calls,1)

    def test_old_stage_cannot_pause_new_stage_by_closing_twice(self):
        a,_=self.lease();a.start();a.close()
        b,_=self.lease();b.start();self.pool.worker.pause=Mock()
        a.close();a.pause()
        self.pool.worker.pause.assert_not_called()
        self.assertIs(self.pool.active,b)

    def test_task_stages_borrow_worker_and_leave_it_alive_between_sessions(self):
        from GuideBot.task.runtime import TaskConversation
        owner=SimpleNamespace(timestamp_runtime=self.pool,current=None,stopping=threading.Event(),event=Mock())
        conversation=TaskConversation(owner)
        with tempfile.TemporaryDirectory() as folder:
            for index in range(2):
                session=SimpleNamespace(timestamps=self.template,_alignment_event=Mock(),
                    ready=threading.Event(),stopping=threading.Event(),startup_timeout_s=1,
                    errors=[],directory=Path(folder)/str(index))
                session.directory.mkdir()
                def start(s=session):s.timestamps.start();s.ready.set()
                def stop(s=session):s.timestamps.close();return {'errors':[]}
                session.start=start;session.stop=stop
                finished=threading.Event();finished.set()
                conversation._run(session,finished)
                self.assertIsNone(owner.current)
                self.assertTrue(self.pool.worker.enabled)
                self.assertFalse(self.pool.status()['active'])
        self.assertEqual(self.pool.worker.start_calls,1)
