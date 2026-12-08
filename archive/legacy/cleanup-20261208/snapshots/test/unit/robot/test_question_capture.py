"""Question recording must retain raw PCM, reliable labels and partial sessions."""
from collections import Counter
import contextlib
import io
import json
from pathlib import Path
import queue
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave

import numpy as np
from test.diagnostics.audio.collect_questions import Recorder, load_questions, main, Cancelled, REPO, collect_question
from test.diagnostics.audio.repair_question_marks import reinterpret, repair
from GuideBot.robot.audio.m260c.array import mix_microphones


class QuestionCaptureTests(unittest.TestCase):
    def test_stop_while_waiting_for_packet_is_not_a_capture_error(self):
        from unittest.mock import Mock
        from GuideBot.robot.audio.m260c.capture import microphone_packets
        stopping=threading.Event();packets=Mock();reader=Mock()
        reader.is_alive.return_value=False
        def get(**kwargs):
            stopping.set()
            raise queue.Empty()
        packets.get.side_effect=get
        with patch('GuideBot.robot.audio.m260c.capture.queue.Queue',return_value=packets), \
                patch('GuideBot.robot.audio.m260c.capture.threading.Thread',return_value=reader):
            self.assertEqual(list(microphone_packets(stopping,{})),[])

    def test_question_is_displayed_only_after_start_key_and_end_is_acknowledged(self):
        from unittest.mock import Mock
        recorder=Mock();q=load_questions()['questions'][0];output=io.StringIO();calls=[]
        def press(prompt,r):
            calls.append(prompt)
            if len(calls)==1:
                self.assertNotIn(q['text'],prompt)
                self.assertNotIn(q['text'],output.getvalue())
                recorder.begin.assert_not_called()
                return 10.
            recorder.begin.assert_called_once_with(q,10.)
            self.assertIn('请说：'+q['text'],output.getvalue())
            return 12.
        with contextlib.redirect_stdout(output), patch('test.diagnostics.audio.collect_questions.enter',side_effect=press):
            collect_question(recorder,q)
        recorder.end.assert_called_once_with(12.)
        self.assertIn('（Enter）说话结束',output.getvalue())

    def legacy(self):
        rows=[]
        for i,q in enumerate(load_questions()['questions']):
            rows.append(dict(q,start_sample=160+i*320,end_sample=320+i*320,
                start_elapsed=1+(160+i*320)/16000,end_elapsed=1+(320+i*320)/16000))
        return dict(samples=6560,annotations=rows,error='source shutdown error')

    def test_reinterpret_operator_keys_preserves_originals_and_ignores_final_extra_key(self):
        old=self.legacy();before=json.dumps(old)
        rows=reinterpret(old,1.)
        self.assertEqual((rows[0]['start_sample'],rows[0]['end_sample']),(0,160))
        self.assertEqual((rows[1]['start_sample'],rows[1]['end_sample']),(320,480))
        self.assertEqual((rows[-1]['start_sample'],rows[-1]['end_sample']),(6080,6240))
        self.assertEqual(json.dumps(old),before)
        self.assertEqual(rows[1]['original_start_sample'],480)
        self.assertFalse(rows[1]['verbatim_verified'])
        old['annotations'][1]['start_sample']=1
        with self.assertRaises(ValueError):reinterpret(old)

    def test_repair_exports_new_clips_without_mutating_source(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'source';source.mkdir();old=self.legacy()
            blob=json.dumps(old);(source/'session.json').write_text(blob)
            (source/'capture-index.jsonl').write_text(json.dumps(dict(received_elapsed=1.016,samples=256))+'\n')
            with wave.open(str(source/'microphone-16k.wav'),'wb') as f:
                f.setparams((1,2,16000,0,'NONE',''));f.writeframes(np.arange(6560,dtype='<i2').tobytes())
            fixed=repair(source,root/'corrected')
            self.assertEqual((source/'session.json').read_text(),blob)
            self.assertEqual(fixed['source_capture_error'],'source shutdown error')
            self.assertEqual(len(list((root/'corrected/clips').glob('*.wav'))),20)
            with wave.open(str(root/'corrected/clips/question-01.wav'),'rb') as f:
                self.assertEqual(f.readframes(f.getnframes()),np.arange(6560,dtype='<i2').tobytes())
            with self.assertRaises(FileExistsError):repair(source,root/'corrected')

    def test_question_counts_source_quotes_and_follow_up_dependencies(self):
        manifest=load_questions();rows=manifest['questions']
        self.assertEqual(Counter(r['category'] for r in rows),dict(prompt_original=8,follow_up=5,web=5,human=2))
        prompt=(REPO/manifest['prompt_path']).read_text()
        for row in rows:
            self.assertEqual(row['position_index'],(row['id']-1)//5+1)
            if row['category']=='prompt_original':
                self.assertIn('问：'+row['text']+'\n答：'+row['reference_answer'],prompt)
            if row['category']=='follow_up':
                self.assertEqual(row['context_question_id'],row['id']-1)
                self.assertEqual(rows[row['context_question_id']-1]['category'],'prompt_original')

    def test_list_and_startup_cancel_never_construct_recorder(self):
        with patch('test.diagnostics.audio.collect_questions.Recorder') as recorder, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--list']),0)
            recorder.assert_not_called()
            with patch('test.diagnostics.audio.collect_questions.enter',side_effect=Cancelled('operator_stop')):
                self.assertEqual(main([]),0)
            recorder.assert_not_called()

    def test_capture_gap_and_clips_retain_exact_raw_channels_and_mono(self):
        packets=queue.Queue()
        def source(stopping,stats,**kwargs):
            while not stopping.is_set():
                try:yield packets.get(timeout=.02)
                except queue.Empty:continue
        block=np.tile(np.arange(8,dtype='<i2')*111,(256,1))
        with tempfile.TemporaryDirectory() as root:
            r=Recorder(Path(root)/'run',load_questions(),[1,1.5,2,2.5],source=source)
            packets.put((0,block,time.monotonic()));r.start()
            row=load_questions()['questions'][0];r.begin(row,time.monotonic())
            packets.put((2,block,time.monotonic()))
            deadline=time.monotonic()+1
            while r.samples<512 and time.monotonic()<deadline:time.sleep(.005)
            self.assertEqual(r.samples,512)
            r.end(time.monotonic());r.finish('complete')
            meta=json.loads((r.directory/'session.json').read_text())
            self.assertEqual(meta['annotations'][0]['start_sample'],256)
            self.assertEqual(meta['annotations'][0]['end_sample'],512)
            self.assertIsNone(meta['annotations'][0]['actual_distance_m'])
            self.assertFalse(meta['cloud']);self.assertFalse(meta['playback'])
            for name,channels,expected in [('microphone-16k.wav',1,mix_microphones(block).tobytes()*2),
                                          ('microphone-8ch-16k.wav',8,block.tobytes()*2),
                                          ('clips/question-01.wav',1,mix_microphones(block).tobytes()*2)]:
                with wave.open(str(r.directory/name),'rb') as f:
                    self.assertEqual(f.getnchannels(),channels)
                    self.assertEqual(f.getframerate(),16000)
                    self.assertEqual(f.readframes(f.getnframes()),expected)
            events=[json.loads(line) for line in (r.directory/'events.jsonl').read_text().splitlines()]
            gaps=[e for e in events if e['type']=='capture.gap']
            self.assertEqual(gaps[0]['missing_samples'],256)
            self.assertEqual([e['type'] for e in events if e['type'].startswith('speech.')],['speech.start','speech.end'])

    def test_source_failure_and_interrupted_question_are_saved(self):
        gate=queue.Queue()
        def source(stopping,stats,**kwargs):
            yield 0,np.zeros((256,8),dtype='<i2'),time.monotonic()
            gate.get(timeout=1)
            raise RuntimeError('synthetic serial failure')
        with tempfile.TemporaryDirectory() as root:
            r=Recorder(Path(root)/'run',load_questions(),[1,1.5,2,2.5],source=source)
            r.start();r.begin(load_questions()['questions'][0],time.monotonic());gate.put(True)
            self.assertTrue(r.done.wait(1))
            with self.assertRaisesRegex(RuntimeError,'synthetic serial failure'):r.check()
            r.finish('error')
            meta=json.loads((r.directory/'session.json').read_text())
            self.assertEqual(meta['state'],'interrupted')
            self.assertEqual(meta['annotations'][0]['status'],'interrupted')
            self.assertEqual(meta['annotations'][0]['end_reason'],'error')
            with wave.open(str(r.directory/'microphone-16k.wav'),'rb') as f:self.assertEqual(f.getnframes(),256)

    def test_output_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(FileExistsError):Recorder(root,load_questions(),[1,1.5,2,2.5])
