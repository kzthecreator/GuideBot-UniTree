"""No hardware/cloud: final Enter follows actual capture, never thread startup."""
import asyncio
from contextlib import asynccontextmanager
import io
from pathlib import Path
import queue
import threading
import time
import tempfile
import wave
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from runtime.app.startup_gate import StartupGate
from runtime.app.launcher import confirm_initialized_start
from runtime.app.workers.voice import VoiceWorker
from GuideBot.conversation.core import RealtimeSession
from GuideBot.conversation.m260c import M260CSession, CloudResponseIdleTimeout


READY = '已就绪，请说“小波”唤醒；普通对话不打断；聆听时空回车标记发言起止，stop停止会话。'


class StartupGateTests(unittest.TestCase):
    def test_missing_or_stale_capture_never_releases_and_announce_is_once(self):
        gate = StartupGate(); healthy = Mock(return_value=False); announce = Mock(); owner = object()
        with self.assertRaises(RuntimeError): gate.release()
        gate.prepare(owner, healthy, announce)
        self.assertFalse(gate.status()['ready'])
        with self.assertRaises(RuntimeError): gate.release()
        healthy.return_value = True
        self.assertTrue(gate.status()['ready']); self.assertFalse(gate.released.is_set())
        gate.release(); gate.release()
        announce.assert_called_once(); self.assertTrue(gate.released.is_set())
        self.assertIsNone(gate.owner)

    def test_connection_reopen_withdraws_readiness_and_old_owner_cannot_clear_new(self):
        gate = StartupGate(); old, new = object(), object()
        gate.prepare(old, lambda:True, Mock()); gate.withdraw(old)
        self.assertFalse(gate.status()['ready'])
        gate.prepare(new, lambda:True, Mock()); gate.withdraw(old)
        self.assertTrue(gate.status()['ready'])

    def test_resource_control_preserves_session_fences(self):
        worker = VoiceWorker.__new__(VoiceWorker)
        worker.session_id='s'; worker.generation=1; worker.state='active'
        worker.session=SimpleNamespace(stopping=threading.Event(), errors=[])
        worker.startup_gate=StartupGate()
        request=dict(op='startup_confirm', session_id='wrong', generation=1)
        with self.assertRaisesRegex(ValueError, 'fence'): worker.rpc(request)
        request['session_id']='s'
        with self.assertRaises(RuntimeError): worker.rpc(request)
        worker.startup_gate.prepare(worker, lambda:True, Mock())
        self.assertTrue(worker.rpc(dict(request, op='startup_status'))['ready'])
        self.assertTrue(worker.rpc(request))


class CaptureStartupTests(unittest.TestCase):
    def session(self):
        session=M260CSession.__new__(M260CSession)
        session.stopping=threading.Event(); session.ready=threading.Event()
        session.capture_ready=threading.Event(); session.capture_paused=threading.Event()
        session.capture_last_received=session.capture_probe_started=None
        session.lifecycle=threading.Lock(); session.stats={}; session.audio_options={}
        session.frontend=SimpleNamespace(snapshot=lambda:None)
        session.speaker=Mock(); session.speaker.start.return_value=True
        session._process_capture_packet=Mock(); session._audio_trace=Mock(); session.report=Mock()
        session.fail=Mock(side_effect=lambda error:session.stopping.set())
        return session

    def test_no_raw_audio_fails_before_ready_is_set(self):
        session=self.session()
        def broken(*args, **kw):
            raise RuntimeError('M260C capture failed: 两秒内未收到原始音频。')
            yield
        with patch('GuideBot.robot.audio.m260c.capture.microphone_packets', side_effect=broken):
            self.assertFalse(RealtimeSession._start_audio(session))
        self.assertFalse(session.ready.is_set())
        self.assertIn('两秒内未收到', str(session.fail.call_args))
        for worker in session.workers:worker.join(1)

    def test_silent_raw_packets_suffice_without_saying_wake_word(self):
        session=self.session()
        def raw(stopping, *args, **kw):
            i=0
            while not stopping.is_set():
                yield i, np.zeros((256,8), dtype='<i2'), time.monotonic()
                i+=1; session.stopping.wait(.02)
        with patch('GuideBot.robot.audio.m260c.capture.microphone_packets', side_effect=raw):
            try:
                self.assertTrue(RealtimeSession._start_audio(session))
                self.assertTrue(session.ready.is_set())
                self.assertTrue(session._capture_is_ready())
            finally:
                session.stopping.set()
                for worker in session.workers:worker.join(1)

    def test_stale_last_packet_revokes_capture_readiness(self):
        session=self.session();session.capture_ready.set()
        session.capture_last_received=time.monotonic()-1
        self.assertFalse(session._capture_is_ready())
        session.capture_last_received=time.monotonic()
        self.assertTrue(session._capture_is_ready())


class FinalEnterTests(unittest.TestCase):
    def test_queued_tty_keys_are_flushed_before_showing_final_prompt(self):
        stream=Mock();stream.isatty.return_value=True;stream.fileno.return_value=99
        stream.readline.return_value='\n';child=Mock();child.poll.return_value=None
        with patch('runtime.app.launcher.call', side_effect=[dict(ready=True,failed=False),True]), \
                patch('runtime.app.launcher.select.select',return_value=([stream],[],[])), \
                patch('termios.tcflush') as flush,patch('sys.stdout',new_callable=io.StringIO):
            confirm_initialized_start(Path('/unused'), 's', child, input_stream=stream)
        flush.assert_called_once()
        self.assertEqual(flush.call_args.args[0],99)

    def test_enter_during_initialization_is_discarded_and_final_enter_only_releases(self):
        stream=io.StringIO('\n\n'); child=Mock(); child.poll.return_value=None
        statuses=[dict(ready=False, failed=False), dict(ready=True, failed=False), True]
        with patch('runtime.app.launcher.call', side_effect=statuses) as rpc, \
                patch('runtime.app.launcher.select.select', return_value=([stream], [], [])), \
                patch('sys.stdout', new_callable=io.StringIO):
            confirm_initialized_start(Path('/unused'), 's', child, input_stream=stream)
        self.assertEqual([c.args[1]['op'] for c in rpc.call_args_list],
                         ['startup_status','startup_status','startup_confirm'])

    def test_fault_aborts_before_printing_final_enter_or_releasing(self):
        child=Mock();child.poll.return_value=None
        with patch('runtime.app.launcher.call', return_value=dict(ready=False, failed=True, errors=['raw audio absent'])) as rpc, \
                patch('sys.stdout', new_callable=io.StringIO) as out:
            with self.assertRaisesRegex(RuntimeError, 'raw audio absent'):
                confirm_initialized_start(Path('/unused'), 's', child)
        self.assertNotIn('最后一次', out.getvalue()); self.assertEqual(rpc.call_count,1)


class DialogueGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_dialogue_keeps_wake_and_business_start_blocked_until_final_enter(self):
        session=M260CSession.__new__(M260CSession)
        session.ready=threading.Event();session.stopping=threading.Event()
        session.startup_gate=StartupGate();session.microphone_suspended=threading.Event()
        session.audio_options=dict(wake_words=['小波']);session.idle_after_reply=False
        session._initial_dialog_state=lambda:'wake'; session._discard_microphone=Mock()
        session._set_audio_mode=Mock();session._capture_is_ready=lambda:True
        session._ready_message=lambda:'Qwen'+READY
        session.report=Mock();session._decode=Mock(return_value={})
        incoming=asyncio.Queue()
        @asynccontextmanager
        async def connected():yield SimpleNamespace(recv=incoming.get)
        session._connected_dialog=connected
        def audio():session.ready.set();return True
        session._start_audio=audio
        session._transport_ready=AsyncMock()
        async def turns(*args):
            self.assertTrue(session.startup_gate.released.is_set())
            session.stopping.set();return 'wake'
        session._turns=AsyncMock(side_effect=turns)
        task=asyncio.create_task(session._dialogue())
        for _ in range(100):
            if session.startup_gate.status()['ready']:break
            await asyncio.sleep(.01)
        self.assertTrue(session.startup_gate.status()['ready'])
        self.assertTrue(session.microphone_suspended.is_set())
        session._transport_ready.assert_not_awaited();session._turns.assert_not_awaited()
        self.assertFalse(any(c.args[0]=='ready' for c in session.report.call_args_list))
        session.startup_gate.release()
        session.report.assert_called_with('ready', READY)
        await asyncio.wait_for(task,1)
        session._transport_ready.assert_awaited_once();session._turns.assert_awaited_once()

    async def test_idle_cloud_connection_is_replaced_before_final_enter(self):
        session=M260CSession.__new__(M260CSession)
        session.ready=threading.Event();session.stopping=threading.Event()
        session.startup_gate=StartupGate();session.microphone_suspended=threading.Event()
        session.audio_options=dict(wake_words=['小波']);session.idle_after_reply=False
        session._initial_dialog_state=lambda:'wake';session._discard_microphone=Mock()
        session._set_audio_mode=Mock();session._capture_is_ready=lambda:True
        session._ready_message=lambda:'Qwen'+READY;session.report=Mock()
        session._decode=Mock(side_effect=CloudResponseIdleTimeout('expired'))
        incoming=asyncio.Queue();connections=[]
        @asynccontextmanager
        async def connected():
            connections.append(object())
            yield SimpleNamespace(recv=incoming.get)
        session._connected_dialog=connected
        def audio():session.ready.set();return True
        session._start_audio=audio;session._transport_ready=AsyncMock()
        async def turns(*args):session.stopping.set();return 'wake'
        session._turns=AsyncMock(side_effect=turns)
        task=asyncio.create_task(session._dialogue())
        for _ in range(100):
            if session.startup_gate.status()['ready']:break
            await asyncio.sleep(.01)
        incoming.put_nowait('expired')
        for _ in range(100):
            if len(connections)==2 and session.startup_gate.status()['ready']:break
            await asyncio.sleep(.01)
        self.assertEqual(len(connections),2)
        session._transport_ready.assert_not_awaited()
        session.startup_gate.release();await asyncio.wait_for(task,1)
        session._transport_ready.assert_awaited_once()


class PreparedPlaybackGateTests(unittest.TestCase):
    def test_standalone_task3_does_not_play_before_final_enter(self):
        from GuideBot.task.runtime import TaskConversation
        callbacks={}; fed=threading.Event()
        class Speaker:
            def __init__(self, *args, **kwargs):callbacks['event']=kwargs['on_event']
            def start(self):return True
            def feed(self, *args):fed.set()
            def finish(self, *args):callbacks['event']('playback.drained_estimated')
            def close(self):pass
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); audio=root/'audio.wav'
            with wave.open(str(audio),'wb') as stream:
                stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(24000)
                stream.writeframes(bytes(480))
            owner=SimpleNamespace(directory=root, startup_gate=StartupGate(), gesture_factory=None,
                                  stopping=threading.Event(), event=Mock(), options={})
            conversation=TaskConversation(owner)
            asset=dict(id='elevator_point3_departure', audio=audio, manifest=dict(audio_sha256='test'))
            errors=[]
            def run():
                try:conversation.play(asset)
                except BaseException as error:errors.append(error)
            with patch('GuideBot.conversation.playback.StreamingSpeaker',Speaker), patch('sys.stdout',new_callable=io.StringIO):
                thread=threading.Thread(target=run);thread.start()
                try:
                    for _ in range(100):
                        if owner.startup_gate.status()['ready']:break
                        time.sleep(.01)
                    self.assertTrue(owner.startup_gate.status()['ready'])
                    self.assertFalse(fed.is_set());owner.event.assert_not_called()
                    owner.startup_gate.release();thread.join(1)
                    self.assertTrue(fed.is_set());self.assertFalse(thread.is_alive())
                    self.assertEqual(errors,[])
                finally:
                    owner.stopping.set();thread.join(1)
