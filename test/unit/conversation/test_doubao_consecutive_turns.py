"""A completed reply must reopen actual uplink, not only print 'listening'."""
import asyncio
import base64
import json
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from GuideBot.conversation.providers.doubao.session import DoubaoSession


class ConsecutiveTurnTests(unittest.TestCase):
    def test_second_question_is_uploaded_after_first_asr_and_reply(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        s=DoubaoSession.__new__(DoubaoSession)
        s.loop=asyncio.get_running_loop();s.stopping=threading.Event()
        s.input_queue=queue.Queue();s.wake=Mock();s.speaker=Mock()
        s.speaker.is_playing.return_value=False
        s.speaker.pending_response_ids.return_value=set()
        s.report=Mock();s.on_event=Mock();s.audio_diagnostic=None
        s.stats={'uploaded_bytes':0};s.current_turn=0;s.response_turns={};s.user_turns={}
        first=b'\x01\x00'*320;second=b'\x02\x00'*320
        listening=0;uploaded=[];events=asyncio.Queue()

        async def send(message):
            nonlocal listening
            event=json.loads(message)
            if event['type']=='input_audio_unmute.commit':
                listening+=1
                s.input_queue.put_nowait(first if listening==1 else second)
            if event['type']=='input_audio_buffer.append':
                uploaded.append(base64.b64decode(event['audio']))
                if len(uploaded)==1:
                    for payload in [
                        dict(type='conversation.item.input_audio_transcription.completed',text='第一问'),
                        dict(type='response.output_audio.delta',delta='AAA='),
                        dict(type='response.output_audio.done'),
                    ]:events.put_nowait(json.dumps(payload))
                else:s.stopping.set()

        task=asyncio.create_task(s._turns(SimpleNamespace(send=send,recv=events.get),'listen'))
        try:
            await asyncio.wait_for(task,.5)
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
        self.assertEqual(listening,2)
        self.assertEqual(uploaded,[first,second])
        self.assertEqual(s.stats['uploaded_bytes'],1280)
