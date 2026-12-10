"""Arrival announcement may overlap setup, never microphone upload."""
import asyncio
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from GuideBot.conversation.m260c import M260CSession
from GuideBot.task.runtime import TaskConversation


class ArrivalGateTests(unittest.TestCase):
    def test_waits_without_blocking_async_loop_and_stops_promptly(self):
        async def run():
            obj=SimpleNamespace(listening_gate=threading.Event(),stopping=threading.Event())
            waiting=asyncio.create_task(M260CSession._wait_for_listening_gate(obj))
            await asyncio.sleep(.025);self.assertFalse(waiting.done())
            obj.listening_gate.set();await asyncio.wait_for(waiting,.1)
            obj.listening_gate.clear();waiting=asyncio.create_task(M260CSession._wait_for_listening_gate(obj))
            obj.stopping.set()
            with self.assertRaises(InterruptedError):await waiting
        asyncio.run(run())

    def test_prompt_and_setup_overlap_but_ready_event_follows_gate(self):
        with tempfile.TemporaryDirectory() as d:
            sequence=[];finished=threading.Event()
            owner=SimpleNamespace(options={'voice_provider':'qwen'},current=None,stopping=threading.Event(),
                                  event=lambda kind,**kw:sequence.append(kind))
            session=SimpleNamespace(directory=Path(d),ready=threading.Event(),stopping=threading.Event(),
                                    startup_timeout_s=1,errors=[],report=Mock())
            def start():
                sequence.append('session_start');session.ready.set()
                def uploading():
                    session.listening_gate.wait(1)
                    session.report('doubao.first_uplink','sent')
                    finished.set()
                session.thread=threading.Thread(target=uploading);session.thread.start()
            session.start=start
            def stop():session.thread.join(1);return {}
            session.stop=stop
            conv=TaskConversation(owner)
            def play(asset):
                self.assertTrue(session.ready.is_set());self.assertFalse(session.listening_gate.is_set())
                self.assertNotIn('voice.input_ready',sequence);sequence.append('announcement_done')
            conv.play=play
            conv._run(session,finished,readiness_prompt={'id':'arrival'})
            self.assertLess(sequence.index('session_start'),sequence.index('announcement_done'))
            self.assertLess(sequence.index('announcement_done'),sequence.index('voice.input_ready'))
