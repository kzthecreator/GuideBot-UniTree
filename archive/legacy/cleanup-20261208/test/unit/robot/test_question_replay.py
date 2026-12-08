"""End labels may change reports, never upload bytes or commit decisions."""
import asyncio,base64
from contextlib import asynccontextmanager
import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave
import numpy as np
from test.diagnostics.audio.replay_question_matrix import Replay, CachedPipeline, Pipeline

class ReplayTests(unittest.TestCase):
    def test_no_agc_preserves_pcm_and_does_not_load_gain_processor(self):
        raw=np.array([-32768,-1000,-1,0,1,1000,32767]*100,dtype='<i2')
        with patch('test.diagnostics.audio.replay_question_matrix.AGC2',side_effect=AssertionError('AGC must remain unloaded')):
            pipe=Pipeline('none',agc=False)
            frames=[]
            for start in range(0,len(raw),320):
                frames.extend(pipe.process(raw[start:start+320]))
            self.assertEqual(b''.join(frames)+bytes(pipe.pending),raw.tobytes())
            self.assertIsNone(pipe.close()['agc_stats'])

    def test_causal_cache_does_not_release_future_output_and_checks_source(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);raw=np.arange(640,dtype='<i2')
            (root/'pipeline.json').write_text(json.dumps(dict(input_sha256=hashlib.sha256(raw.tobytes()).hexdigest())))
            (root/'ticks.json').write_text(json.dumps([dict(input_samples=320,emitted_frames=0,compute_s=.001),dict(input_samples=320,emitted_frames=2,compute_s=.002)]))
            (root/'emitted-pcm16.bin').write_bytes(raw.tobytes())
            cache=CachedPipeline(root);cache.check_source(raw)
            with self.assertRaises(ValueError):cache.check_source(np.zeros(640,dtype='<i2'))
            self.assertEqual(cache.process(raw[:320]),[])
            self.assertEqual(cache.last_compute_s,.001)
            self.assertEqual(cache.process(raw[320:]),[raw[:320].tobytes(),raw[320:].tobytes()])
            self.assertTrue(cache.close()['all_ticks_replayed'])

    def test_changed_end_labels_do_not_change_upload_or_forced_commit(self):
        async def exercise(end_sample):
            with tempfile.TemporaryDirectory() as root:
                root=Path(root);src=root/'src';src.mkdir()
                (src/'session.json').write_text(json.dumps(dict(annotations=[dict(id=1,start_sample=0,end_sample=end_sample)],samples=1280)))
                with wave.open(str(src/'microphone-16k.wav'),'wb') as f:
                    f.setparams((1,2,16000,0,'NONE',''));f.writeframes(np.arange(1280,dtype='<i2').tobytes())
                class Pipe:
                    def __init__(self,mode):pass
                    def process(self,raw):return [raw.astype('<i2').tobytes()]
                    def close(self):return {}
                class Vad:
                    def reset(self):self.calls=0
                    def accept(self,pcm):self.calls+=1;return self.calls==2
                q=asyncio.Queue();sent=[]
                class WS:
                    async def send(self,message):
                        e=json.loads(message);sent.append(e)
                        if e['type']=='input_audio_buffer.commit':
                            q.put_nowait(json.dumps(dict(type='response.output_text.done',text='answer')))
                            q.put_nowait(json.dumps(dict(type='response.output_audio.done')))
                    async def recv(self):return await q.get()
                @asynccontextmanager
                async def cloud(*args):yield WS(),json.loads
                with patch('test.diagnostics.audio.replay_question_matrix.Pipeline',Pipe), \
                     patch('test.diagnostics.audio.replay_question_matrix.endpoint',return_value=Vad()), \
                     patch('test.diagnostics.audio.replay_question_matrix.cloud',cloud):
                    r=Replay(src,root/'out','doubao','none',True);r.track=r.raw;r.eof_wait_s=.05
                    await r.run()
                    self.assertIsNone(r.error);self.assertTrue(r.stop)
                    self.assertTrue(r.rounds)
                return [(e['type'],e.get('audio')) for e in sent]
        first=asyncio.run(exercise(320));second=asyncio.run(exercise(1200))
        self.assertEqual(first,second)
        self.assertEqual(sum(t=='input_audio_buffer.commit' for t,_ in first),2)
        pcm=b''.join(base64.b64decode(b) for t,b in first if t=='input_audio_buffer.append')
        self.assertEqual(pcm,np.arange(1280,dtype='<i2').tobytes())

    def test_qwen_final_asr_does_not_pause_input_before_cloud_turn_decision(self):
        async def run():
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder);source=root/'source';source.mkdir()
                (source/'session.json').write_text(json.dumps(dict(annotations=[dict(id=1,start_sample=0,end_sample=1200)])))
                raw=np.arange(1280,dtype='<i2')
                with wave.open(str(source/'microphone-16k.wav'),'wb') as f:
                    f.setparams((1,2,16000,0,'NONE',''));f.writeframes(raw.tobytes())
                class Pipe:
                    def __init__(self,mode):pass
                    def process(self,raw):return [raw.tobytes()]
                    def close(self):return {}
                queue=asyncio.Queue();sent=[];appends=0
                class WS:
                    async def send(self,message):
                        nonlocal appends
                        e=json.loads(message);sent.append(e)
                        if e['type']=='input_audio_buffer.append':
                            appends+=1
                            if appends==1:queue.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed',item_id='u1',transcript='speech')))
                            if appends==2:
                                for event in (dict(type='input_audio_buffer.committed',item_id='u1'),dict(type='response.created',response_id='r1'),dict(type='response.output_text.done',response_id='r1',text='answer'),dict(type='response.output_audio.done',response_id='r1')):queue.put_nowait(json.dumps(event))
                    async def recv(self):return await queue.get()
                @asynccontextmanager
                async def cloud(*args):yield WS(),json.loads
                with patch('test.diagnostics.audio.replay_question_matrix.Pipeline',Pipe),patch('test.diagnostics.audio.replay_question_matrix.cloud',cloud):
                    replay=Replay(source,root/'out','qwen','none',False);replay.track=replay.raw;replay.eof_wait_s=.03
                    await asyncio.wait_for(replay.run(),2)
                self.assertIsNone(replay.error);self.assertTrue(replay.stop)
                self.assertEqual(appends,4)
                self.assertNotIn('input_audio_buffer.commit',[x['type'] for x in sent])
                first_pause=next(x for x in replay.events if x['type']=='client.input_audio_mute.commit')
                self.assertEqual(first_pause['source_sample'],640)
        asyncio.run(run())
