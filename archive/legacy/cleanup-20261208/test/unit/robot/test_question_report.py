import unittest
import json,csv,tempfile
from pathlib import Path
from test.diagnostics.audio.report_question_matrix import latency, build

class ReportTimingTests(unittest.TestCase):
    def test_uses_observed_marker_for_complete_input(self):
        d={'marker_walls':{'2_end_sample':5.}}
        value,kind=latency(dict(id=2,end_sample=16000),dict(first_audio_wall=7.,source_end=20000),d,[])
        self.assertEqual(value,2.);self.assertEqual(kind,'observed_marker')

    def test_pause_before_manual_end_does_not_include_own_reply_in_end_reference(self):
        d={'marker_walls':{'2_end_sample':100.}}
        events=[dict(type='client.input_audio_mute.commit',source_sample=8000,wall=1.)]
        value,kind=latency(dict(id=2,end_sample=16000),dict(first_audio_wall=2.,source_end=8000),d,events)
        self.assertEqual(value,.5);self.assertEqual(kind,'extrapolated_from_input_pause')

    def test_early_reply_is_not_clamped_and_late_reply_keeps_real_wait(self):
        events=[dict(type='client.input_audio_mute.commit',source_sample=8000,wall=1.)]
        value,_=latency(dict(id=1,end_sample=32000),dict(first_audio_wall=2.,source_end=8000),{'marker_walls':{}},events)
        self.assertEqual(value,-.5)
        value,_=latency(dict(id=1,end_sample=32000),dict(first_audio_wall=50.,source_end=64000),{'marker_walls':{'1_end_sample':5.}},events)
        self.assertEqual(value,45.)

    def test_new_noagc_group_retains_reviewed_multi_response_text_without_changing_raw(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source';source.mkdir()
            (source/'session.json').write_text(json.dumps(dict(annotations=[dict(id=1,text='区位？',category='prompt_original',end_sample=16000)])))
            name='stepfun-none-noagc-auto';group=root/name;group.mkdir()
            raw=json.dumps(dict(complete=True,error=None,source_cursor=32000,marker_walls={'1_end_sample':1},rounds=[dict(id=1,text='搜索后天气答复',audio_samples=24000,first_audio_wall=2,source_end=32000)]))
            (group/'results.json').write_text(raw);(group/'events.jsonl').write_text('')
            (root/'reviewed-assignments.json').write_text(json.dumps({name:dict(answers={'1':[1]},perfect=[1],response_text_overrides={'1':'区位答复\n搜索后天气答复'})}))
            summaries=build(root,source)
            result=next(x for x in summaries if x['condition']==name)
            self.assertEqual(result['answered'],1)
            with (root/'all-questions.csv').open(encoding='utf-8-sig') as handle:
                records=list(csv.DictReader(handle))
            self.assertIn('区位答复',records[0]['回答内容'])
            self.assertEqual((group/'results.json').read_text(),raw)
