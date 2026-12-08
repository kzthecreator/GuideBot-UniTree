"""Recorded packet boundaries and text must survive fixture export intact."""
import json
from pathlib import Path
import tempfile
import unittest
import wave
from unittest.mock import Mock,patch
from GuideBot.actions.catalog import Catalog
from test.experiments.gesture.replay_session import build_fixture,stream_inputs,replay,plan_stream

class RecordedStreamTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'source';self.source.mkdir()
        self.output=self.root/'fixture';rid='r'
        def e(kind,t,**fields):return dict(type=kind,elapsed=t,response_id=rid,**fields)
        self.events=[e('response.audio_transcript.delta',1.,delta='你'),
            e('response.audio.delta',1.01,audio_bytes=6),
            e('response.audio_transcript.delta',1.02,delta='好'),
            e('response.audio.delta',1.03,audio_bytes=6),
            e('response.audio_transcript.done',1.04,transcript='你好'),
            e('client.cloud-done',1.05),e('client.playback.started',1.06),
            e('client.playback.drained_estimated',1.07)]
        self.save_events()
        (self.source/'audio-index.jsonl').write_text(json.dumps(dict(track='speaker',response_id=rid,
            sample_offset=0,samples=4,code=0))+'\n')
        (self.source/'gesture-summary.json').write_text(json.dumps(dict(responses=[dict(response_id=rid,
            planner_requests=[],candidates=[],scheduled=[],skipped=[],dispatched=[],completed=[])])))
        with wave.open(str(self.source/'speaker-16k.wav'),'wb') as dest:
            dest.setparams((1,2,16000,0,'NONE','not compressed'));dest.writeframes(b'\x01\x00\x02\x00\x03\x00\x04\x00')

    def save_events(self):
        (self.source/'events.jsonl').write_text(''.join(json.dumps(e,ensure_ascii=False)+'\n' for e in self.events))

    def test_exact_text_audio_and_arrival_spacing_survive_export(self):
        build_fixture(self.source,self.output)
        events=list(stream_inputs(self.output))
        self.assertEqual(''.join(e['text'] for e in events if e['kind']=='text_delta'),'你好')
        self.assertEqual([e['pcm'] for e in events if e['kind']=='audio'],[b'\x01\x00\x02\x00',b'\x03\x00\x04\x00'])
        self.assertAlmostEqual(next(e['at'] for e in events if e['kind']=='playback'),.06)
        result=replay(self.output)
        self.assertEqual(result['audio_samples'],{'r':4})
        self.assertEqual(result['stepfun_requests'],0)

    def test_missing_delta_is_rejected_instead_of_fabricated(self):
        del self.events[0]['delta'];self.save_events()
        with self.assertRaises((KeyError,ValueError)):build_fixture(self.source,self.output)

    def test_fractional_resample_packet_boundary_uses_continuous_sample_cursor(self):
        self.events[1]['audio_bytes']=4;self.events[3]['audio_bytes']=8;self.save_events()
        build_fixture(self.source,self.output)
        packets=[e for e in stream_inputs(self.output) if e['kind']=='audio']
        self.assertEqual([e['samples'] for e in packets],[1,3])
        self.assertEqual(b''.join(e['pcm'] for e in packets),b'\x01\x00\x02\x00\x03\x00\x04\x00')

    def test_missing_audio_is_rejected(self):
        (self.source/'audio-index.jsonl').write_text('')
        with self.assertRaises(ValueError):build_fixture(self.source,self.output)

    def test_changed_fixture_audio_is_rejected(self):
        build_fixture(self.source,self.output)
        with wave.open(str(self.output/'reply-01.wav'),'wb') as dest:
            dest.setparams((1,2,16000,0,'NONE','not compressed'));dest.writeframes(b'\x00\x00'*4)
        with self.assertRaisesRegex(ValueError,'changed'):list(stream_inputs(self.output))

    def test_action_planner_experiment_consumes_recorded_text_without_stepfun(self):
        self.output.mkdir()
        planner=Mock(semantic=True,catalog=Catalog(),model='fake')
        planner.analyze.return_value={'actions':[]}
        inputs=[dict(kind='text_delta',response_id='r',text='欢迎来到我们的机器人展厅。'),
                dict(kind='done',response_id='r')]
        with patch('dotenv.load_dotenv'), \
             patch('GuideBot.actions.semantic_planner.SemanticPlanner',return_value=planner), \
             patch('test.experiments.gesture.replay_session.stream_inputs',return_value=iter(inputs)):
            result=plan_stream(self.output)
        self.assertEqual(result['stepfun_requests'],0)
        planner.analyze.assert_called_once()
        self.assertEqual(result['deepseek_requests'],1)
