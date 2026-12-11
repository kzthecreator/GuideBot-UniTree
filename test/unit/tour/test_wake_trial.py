"""Real local playback/capture/controller loops with fake SDK/DSP, never network."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
import wave
import numpy as np
import importlib
wake_trial=importlib.import_module('tools.task2:guide.test_tour_wake')
build_trial,mark_attempt,main=wake_trial.build_trial,wake_trial.mark_attempt,wake_trial.main

class Identity:
    def __init__(self,*args,**kwargs):self.stats={}
    def reset(self):pass
    def process(self,pcm,received_at=None,*args,**kwargs):
        self.received_at=received_at
        return pcm
    def output_end_at(self):return self.received_at
    def close(self):pass
    def add_reference(self,*args,**kwargs):pass
    def stop_reference(self,*args):pass
    def begin_playback(self,*args):pass
    def reset_timeline(self):pass

class Wake:
    def __init__(self,options):self.detector=Mock();self.calls=0
    def reset(self):pass
    def discontinuity(self,n):pass
    def detect(self,pcm):
        self.calls+=1;return self.calls in (3,6)
    def close(self):pass

class WakeTrialTests(unittest.TestCase):
    def asset(self,root):
        audio=root/'audio.wav'
        with wave.open(str(audio),'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(24000);out.writeframes(bytes(48000))
        text='欢迎，继续。'
        units=[dict(text=c,text_offset=i,start=t) for i,c,t in [(0,'欢',0.),(1,'迎',.15),(3,'继',.5),(4,'续',.75)]]
        digest=hashlib.sha256(audio.read_bytes()).hexdigest()
        (root/'timestamps.json').write_text(json.dumps(dict(text=text,units=units,
            audio='audio.wav',audio_sha256=digest,duration_s=1.,point_id='point_1')))
        return dict(id='guide_point1_sandbox',path=root,audio=audio,text=text,
                    actions={},manifest={'audio_sha256':digest})

    def test_two_real_local_interrupt_resume_cycles_finish_without_api_or_enter_control(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);asset=self.asset(root);directory=root/'session'
            args=argparse.Namespace(point=1,mode='simulate',pause=.02,gain=1.,control=None,data=None)
            def source(stopping,*args,**kwargs):
                seq=0
                while not stopping.wait(.016):
                    yield seq,np.ones((256,8),dtype='<i2'),time.monotonic();seq+=1
            client=Mock();client.SetVolume.return_value=0;client.GetVolume.return_value=(0,{'volume':100});client.PlayStream.return_value=(0,None)
            with patch.object(wake_trial,'AssetStore') as store, \
                    patch('GuideBot.conversation.m260c.WakeWord',Wake), \
                    patch('GuideBot.conversation.m260c.audio_settings',return_value={'denoise_model':'unused','listen_denoise':False,'listen_agc':False,'aec_threads':1}), \
                    patch('GuideBot.conversation.configuration.apply_audio',side_effect=lambda value:value), \
                    patch('GuideBot.conversation.processing.frontend.DPDFNet',Identity), \
                    patch('GuideBot.conversation.processing.frontend.PlaybackEcho',Identity), \
                    patch('GuideBot.conversation.processing.frontend.installation',return_value=root), \
                    patch('GuideBot.robot.audio.m260c.capture.microphone_packets',side_effect=source), \
                    patch('GuideBot.conversation.playback.load_audio_sdk',return_value=(Mock(),lambda:client)), \
                    patch('GuideBot.conversation.providers.qwen.session.connect') as connect, \
                    patch('GuideBot.conversation.providers.qwen.session.settings') as credentials,patch('builtins.print'):
                store.return_value.get.return_value=asset
                session,_=build_trial(args,directory)
                self.assertEqual(session.audio_options['wake_words'],['小波小波'])
                try:
                    session.start();self.assertTrue(session.ready.wait(2),str(session.errors))
                    self.assertFalse(session.terminal_wake.is_set())
                    mark_attempt(session,1,time.monotonic(), '小波')
                    self.assertFalse(session.terminal_wake.is_set())
                    self.assertTrue(session.task_completed.wait(7),str(session.errors))
                    self.assertEqual(session.errors,[])
                finally:result=session.stop()
                connect.assert_not_called();credentials.assert_not_called()
                self.assertFalse(result['errors'])
            events=[json.loads(line) for line in (directory/'events.jsonl').read_text().splitlines()]
            self.assertEqual(sum(e['type']=='client.qwen.wake_detected' for e in events),2)
            self.assertEqual(sum(e['type']=='client.experiment.simulated_reply' for e in events),2)
            self.assertEqual(sum(e['type']=='frontend.playback_stopped' for e in events)>=2,True)
            marks = [e for e in events if e['type'] == 'client.experiment.wake_mark']
            self.assertEqual([e['expected_phrase'] for e in marks], ['小波'])
            for track in ('microphone', 'microphone-aec', 'wake-input'):
                with wave.open(str(directory / (track + '-16k.wav'))) as recording:
                    self.assertGreater(recording.getnframes(), 0)
            self.assertEqual(sum(e['type']=='client.tour.narrating' for e in events),3)

    def test_cancel_before_start_never_loads_models_or_cloud(self):
        with patch('builtins.input',side_effect=EOFError),patch.object(wake_trial,'build_trial') as build,patch('builtins.print'):
            self.assertEqual(main([]),0)
            build.assert_not_called()
