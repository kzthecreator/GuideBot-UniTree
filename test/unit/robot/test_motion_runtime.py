import unittest
import io
import tempfile
from pathlib import Path

from runtime.app.workers.motion import MotionRuntime


class Process:
    returncode = None

    class Input:
        def write(self, value):
            assert value == 'RUN\n'

        def flush(self):
            pass

        def close(self):
            pass

    stdin = Input()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 0

    def terminate(self):
        self.returncode = 1

    def kill(self):
        self.returncode = 1


class MotionRuntimeTests(unittest.TestCase):
    def test_session_owns_and_releases_server(self):
        state = {'ownership': 'released'}
        commands = []
        process = Process()

        def request(payload):
            command = next(iter(payload))
            commands.append(command)
            if command == '状态' and len(commands) == 1:
                raise OSError('No server')
            if command == '接管':
                state['ownership'] = 'owned'
            if command == '释放':
                state['ownership'] = 'released'
            return {'status': dict(state)}

        runtime = MotionRuntime(request=request, popen=lambda *a, **k: process,
                                sleep=lambda _: None)
        runtime.start()
        self.assertEqual(state['ownership'], 'owned')
        runtime.stop()
        self.assertEqual(state['ownership'], 'released')
        self.assertEqual(process.returncode, 0)
        self.assertEqual([c for c in commands if c != '状态'],
                         ['接管', '停止', '释放', '退出'])

    def test_acquire_rejection_preserves_native_output(self):
        process = Process()
        process.returncode = None
        process.stdout = io.StringIO('[ACQUIRE-GUARD] reasons=leg_speed,\n')
        first = [True]
        def request(payload):
            if payload == {'状态': True} and first[0]:
                first[0] = False
                raise OSError('not running')
            return {'status': {'ownership': 'released'}}
        with tempfile.TemporaryDirectory() as directory:
            runtime = MotionRuntime(request=request, popen=lambda *a, **k: process,
                                    sleep=lambda _: None)
            runtime.log_directory = Path(directory)
            with self.assertRaisesRegex(RuntimeError, 'rejected upper-body acquire'):
                runtime.start()
            self.assertIn('reasons=leg_speed', (Path(directory)/'motion-native.log').read_text())
            self.assertEqual(process.returncode, 0)

    def test_navigation_starts_released_and_acquires_only_at_stations(self):
        state={'ownership':'released'};commands=[];first=[True];process=Process()
        def request(payload):
            command=next(iter(payload));commands.append(command)
            if command=='状态' and first[0]:first[0]=False;raise OSError('no server')
            if command=='接管':state['ownership']='owned'
            if command=='释放':state['ownership']='released'
            return {'status':dict(state)}
        runtime=MotionRuntime(request=request,popen=lambda *a,**k:process,sleep=lambda _:None)
        runtime.start(acquire=False)
        self.assertEqual(state['ownership'],'released')
        self.assertNotIn('接管',commands)
        self.assertFalse(runtime.release())
        self.assertTrue(runtime.acquire())
        self.assertFalse(runtime.acquire())
        self.assertEqual(state['ownership'],'owned')
        self.assertTrue(runtime.release())
        self.assertEqual(state['ownership'],'released')
        self.assertTrue(runtime.acquire())
        runtime.stop()
        self.assertEqual([c for c in commands if c!='状态'],
                         ['接管','停止','释放','接管','停止','释放','退出'])

    def test_integrated_voice_activation_defers_native_ownership(self):
        import threading
        from unittest.mock import MagicMock,patch
        from runtime.app.workers.voice import VoiceWorker
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'session').mkdir()
            session=MagicMock();session.ready=threading.Event();session.stopping=threading.Event()
            session.stop.return_value={'errors':[]}
            motion=MagicMock()
            def start():
                motion.start.assert_called_once_with(acquire=False)
                self.assertIs(session.motion_runtime,motion)
                session.ready.set()
            session.start.side_effect=start
            with patch('runtime.app.workers.voice.build_session',return_value=session), \
                 patch('runtime.app.workers.voice.MotionRuntime',return_value=motion):
                worker=VoiceWorker(dict(service='tour',voice_provider='doubao',gesture_backend='unitree',
                    tour_navigation='config.json'),root,'test',{})
                request=dict(session_id='test',generation=1)
                try:
                    worker.rpc(dict(request,op='authorize'))
                    self.assertTrue(worker.rpc(dict(request,op='activate')))
                    motion.acquire.assert_not_called()
                finally:worker.close()
                motion.stop.assert_called_once_with()

    def test_existing_server_is_not_taken_over(self):
        runtime = MotionRuntime(request=lambda _: {'status': {'ownership': 'released'}},
                                popen=lambda *a, **k: self.fail('must not start'))
        with self.assertRaisesRegex(RuntimeError, 'already running'):
            runtime.start()


if __name__ == '__main__':
    unittest.main()
