"""Imported fixed narration is validated and published without a planner or TTS."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import wave
from GuideBot.gesture.catalog import Catalog
from GuideBot.tour.assets import load_bundle, plan
from GuideBot.tour.gestures import load_gestures
from GuideBot.tour.registration import prepare


class ManualTourTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.config=self.root/'config';self.config.mkdir()
        (self.config/'motion_plans').mkdir();self.source=self.root/'source.wav'
        with wave.open(str(self.source),'wb') as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(bytes(64000))
        self.text='欢迎';self.catalog=Catalog();m=self.catalog.assets['B_Open_Hold']['metadata']
        self.value=dict(version=1,text=self.text,source_audio=str(self.source),source_sha256=hashlib.sha256(self.source.read_bytes()).hexdigest(),motion_snapshot={'B_Open_Hold':{k:m[k] for k in ('sha256','version')}},segments=[dict(start_s=0,end_s=2,prefix_s=.2,suffix_s=.1,prepared=dict(text=self.text,anchors=[dict(index=i,text=x,text_offset=i,start=1+i*.2) for i,x in enumerate(self.text)],plans=[dict(action='B_Open_Hold',keyframes=[dict(frame=0,unit=0)],hold_s=.5)],excluded=[]))])
        (self.config/'points.json').write_text(json.dumps(dict(schema_version=1,points=[dict(id='p',name='test',script=self.text)])))
        (self.config/'speech.json').write_text(json.dumps(dict(model='stepaudio-3-tts',voice='jingdiannvsheng',speed=1.,sample_rate=24000,response_format='wav',max_segment_chars=180)))
        self.save()

    def save(self):
        (self.config/'motion_plans/p.json').write_text(json.dumps(self.value))

    def test_prepare_load_and_reuse_without_tts_or_planner(self):
        assets=self.root/'assets';prepare(self.config,assets)
        b=load_bundle(self.config,assets);g=load_gestures(b,self.catalog)
        self.assertEqual(len(g['segments']),1)
        self.assertAlmostEqual(next(iter(b['audio'].values()))['duration_s'],2.3,places=3)
        self.assertTrue(prepare(self.config,assets)['reused_bundle'])
        self.source.unlink()  # Runtime needs only the published bundle.
        self.assertIsNotNone(load_gestures(load_bundle(self.config,assets),self.catalog))

    def test_changed_motion_or_text_rejected(self):
        self.value['motion_snapshot']['B_Open_Hold']['version']=-1;self.save()
        with self.assertRaisesRegex(ValueError,'motion changed'):plan(self.config)
        self.value['text']='changed';self.save()
        with self.assertRaisesRegex(ValueError,'text changed'):plan(self.config)

    def test_changed_audio_rejected_before_publish(self):
        self.source.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'source audio changed'):prepare(self.config,self.root/'assets')
        self.assertFalse(list((self.root/'assets/bundles').glob('*/manifest.json')))
