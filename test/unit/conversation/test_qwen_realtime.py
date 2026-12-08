"""Offline protocol fixtures only; never use credentials or network."""
import asyncio,base64,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from GuideBot.conversation.providers.qwen.protocol import QwenDialogue,settings


class QwenTests(unittest.TestCase):
    def test_regional_credentials_use_separate_file_without_echoing_key(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'qwen.env';p.write_text("QWEN_API_KEY='private'\nQWEN_REGION=cn-beijing\nQWEN_WORKSPACE_ID=testspace\n")
            with patch.dict('os.environ',{'QWEN_CONFIG_FILE':str(p)},clear=True):cfg=settings()
            self.assertIn('testspace.cn-beijing.maas.aliyuncs.com',cfg['url'])
            self.assertNotIn('private',cfg['url'])
            p.write_text("QWEN_API_KEY=private\nQWEN_REGION=ap-southeast-1\n")
            with patch.dict('os.environ',{'QWEN_CONFIG_FILE':str(p)},clear=True):cfg=settings()
            self.assertIn('dashscope-intl.aliyuncs.com',cfg['url'])

    def test_handshake_declares_16k_pcm_and_24k_pcm_native_search_auto_rate(self):
        async def run():
            q=asyncio.Queue();sent=[]
            for e in [dict(type='session.created'),dict(type='session.updated',session=dict(turn_detection={'type':'smart_turn_v2'},input_audio_format='pcm',output_audio_format='pcm',enable_search=True))]:q.put_nowait(json.dumps(e))
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get))
            await d.initialize('facts')
            cfg=sent[0]['session']
            self.assertEqual(cfg['input_audio_format'],'pcm');self.assertEqual(cfg['output_audio_format'],'pcm')
            self.assertEqual(cfg['speech_rate'],1.)
            self.assertEqual(cfg['turn_detection']['type'],'smart_turn_v2')
            self.assertEqual(cfg['search_options'],{'enable_source':True})
        asyncio.run(run())

    def test_auto_upload_is_bit_identical_16k_and_never_commits_or_clears(self):
        async def run():
            sent=[];wire=[]
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send),wire=lambda pcm,*args:wire.append(pcm))
            await d.send(json.dumps(dict(type='input_audio_unmute.commit')))
            raw=bytes(range(256))*2
            await d.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(raw).decode())))
            await d.send(json.dumps(dict(type='input_audio_mute.commit')))
            self.assertEqual([x['type'] for x in sent],['input_audio_buffer.append'])
            self.assertEqual(base64.b64decode(sent[0]['audio']),raw)
            self.assertEqual(wire,[raw])
            with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
        asyncio.run(run())

    def test_manual_commit_creates_response_once_and_normalizes_audio(self):
        async def run():
            sent=[];q=asyncio.Queue()
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get),turn_mode=None)
            await d.send(json.dumps(dict(type='input_audio_unmute.commit')))
            await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
            with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
            self.assertEqual([e['type'] for e in sent],['input_audio_buffer.clear','input_audio_buffer.commit','response.create'])
            for e in [dict(type='response.created',response={'id':'r'}),dict(type='response.audio.delta',response_id='r',delta='AAA='),dict(type='response.audio_transcript.done',response_id='r',transcript='回答'),dict(type='response.done',response={'id':'r','status':'completed','search_info':{'search_results':[{'title':'来源'}]}})]:q.put_nowait(json.dumps(e))
            events=[json.loads(await d.recv()) for _ in range(4)]
            self.assertEqual([e['type'] for e in events],['response.created','response.output_audio.delta','response.output_text.done','response.output_audio.done'])
            self.assertEqual(events[1]['response_id'],'r')
            self.assertEqual(d.output_samples,1)
        asyncio.run(run())

    def test_handshake_and_response_use_real_runtime_trace_callback(self):
        from GuideBot.conversation.providers.doubao.session import DoubaoSession
        from unittest.mock import Mock
        async def run():
            session = DoubaoSession.__new__(DoubaoSession)
            import threading
            session.log_lock = threading.Lock()
            session._write_log = Mock()
            incoming = asyncio.Queue()
            for event in [dict(type='session.created'),
                          dict(type='session.updated', session=dict(turn_detection={'type':'smart_turn_v2'})),
                          dict(type='response.created', response={'id':'r'}),
                          dict(type='response.done', response={'id':'r', 'status':'completed'})]:
                incoming.put_nowait(json.dumps(event))
            async def send(message):pass
            dialogue = QwenDialogue(SimpleNamespace(send=send, recv=incoming.get),
                                    trace=session._audio_trace)
            await dialogue.initialize('facts')
            await dialogue.recv()
            await dialogue.recv()
            self.assertEqual(session._write_log.call_count, 4)
            self.assertEqual(session._write_log.call_args_list[0].args[0], 'qwen.cloud.session.created')
            self.assertEqual(session._write_log.call_args_list[0].kwargs['provider_event']['type'], 'session.created')
        asyncio.run(run())

    def test_errors_are_redacted(self):
        d=QwenDialogue(None,secret='private')
        self.assertNotIn('private',json.dumps(d.redact({'error':'private','api_key':'private'})))
