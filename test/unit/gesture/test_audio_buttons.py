"""Local MP3/Markdown paired playback and fail-closed API-free caches."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from GuideBot.gesture.catalog import Catalog
from GuideBot.gesture.timing import compile_intent, phases
from test.tools.gesture.audio_buttons import (load_track, packets_for, prepared_timeline,
    save_cache, read_cache, cache_from_session, catalog_signature)


class AudioButtonsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def commands(self):
        core = phases(self.catalog.assets['R_Single_Arm_Beat'])[1] + .4
        return [dict(action='R_Single_Arm_Beat', start_s=1., arrival_s=1.5,
                     end_s=1.5+core+.5+.1, core_s=core, hold_s=.5),
                dict(action='L_Side_Present', start_s=4.5, arrival_s=5., end_s=5.6,
                     core_s=0., hold_s=.5)]

    def test_cache_preserves_dynamic_core_and_static_timing(self):
        rows=self.commands(); segment=prepared_timeline(rows,self.catalog)
        anchors={a['index']:a for a in segment['anchors']}
        for row,plan in zip(rows,segment['plans']):
            result=compile_intent(self.catalog.assets[plan['action']],plan['keyframes'],anchors,plan['hold_s'])
            for key in ['start_s','arrival_s','core_s','hold_s']:
                self.assertAlmostEqual(result[key],row[key])

    def test_invalid_overlapping_and_empty_cache_are_rejected(self):
        with self.assertRaises(ValueError):prepared_timeline([],self.catalog)
        rows=self.commands();rows[1].update(start_s=.6,arrival_s=1.6)
        with self.assertRaises(ValueError):prepared_timeline(rows,self.catalog)

    def test_cache_signature_checks_and_atomic_roundtrip(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'audio1.json';track=dict(source='original')
            rows=self.commands()
            value=dict(version=1, source='original', catalog=catalog_signature(self.catalog),
                       commands=rows, prepared=prepared_timeline(rows,self.catalog))
            self.assertIsNone(read_cache(p,track,self.catalog))
            save_cache(p,value)
            self.assertEqual(read_cache(p,track,self.catalog),value)
            with self.assertRaises(ValueError):read_cache(p,dict(source='changed'),self.catalog)
            value['commands'][0]['arrival_s']+=.2;save_cache(p,value)
            with self.assertRaises(ValueError):read_cache(p,track,self.catalog)

    def test_packet_modes_and_exact_pcm_reconstruction(self):
        track=dict(name='audio1',text='这是本地测试。',pcm=b'\x01\x00'*7000)
        live=packets_for(track);cached=packets_for(track,True)
        self.assertEqual(live[0]['kind'],'text');self.assertEqual(live[1]['kind'],'done')
        self.assertEqual(cached[0]['kind'],'prepared')
        self.assertFalse(any(p['kind'] in {'text','done','text_delta'} for p in cached))
        self.assertEqual(b''.join(p['pcm'] for p in cached if p['kind']=='audio'),track['pcm'])
        self.assertEqual(cached[-1]['at'],.4)

    def test_extracts_only_successful_commands_not_neutral_or_failed(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);track=dict(name='audio1',source='hash',text='原文',duration_s=10.)
            row=self.commands()[0]
            event=dict(kind='gesture.command',response_id='audio1',job_id='ok',timing_mode='semantic_keyframes',
                       action=row['action'],start_monotonic=100+row['start_s'],
                       arrival_monotonic=100+row['arrival_s'],end_monotonic=100+row['end_s'],
                       core_s=row['core_s'],hold_s=row['hold_s'])
            events=[dict(kind='playback.started',response_id='audio1',monotonic=100.),event,
                    dict(event,job_id='failed'),dict(event,response_id='__scheduler__'),
                    dict(kind='gesture.execution_result',response_id='audio1',job_id='ok',success=True)]
            (p/'recorded-playback.jsonl').write_text('\n'.join(json.dumps(e) for e in events))
            (p/'gesture-summary.json').write_text(json.dumps(dict(responses=[dict(response_id='audio1',candidates=[])])))
            result=cache_from_session(p,track,self.catalog)
            self.assertEqual(len(result['commands']),1)
            self.assertEqual(result['commands'][0]['action'],row['action'])

    def test_offline_inference_cache_compiles_without_physical_executor(self):
        from test.tools.gesture.audio_buttons import plan_offline
        from GuideBot.gesture.catalog import units_for
        text='欢迎大家参观机器人技术展示。'
        anchors=[dict(index=i,**u,start=i*.3,end=(i+1)*.3) for i,u in enumerate(units_for(text))]
        track=dict(name='audio1',text=text,source='test',duration_s=6.)
        rows=[dict(action='R_Single_Arm_Beat',keyframes=[dict(frame=1,
                   quote=dict(text='参观',occurrence=1))],hold_s=0.)]
        value=plan_offline(track,anchors,rows,self.catalog,Path('/tmp/test-only'),dict(provider='test'))
        self.assertEqual(value['generation'],'offline_inference_virtual_schedule')
        self.assertFalse(value['physical_execution_verified'])
        self.assertEqual(len(value['commands']),1)
        self.assertEqual(value['prepared'],prepared_timeline(value['commands'],self.catalog))

    def test_no_actions_in_first_track_still_reaches_second_enter(self):
        from test.tools.gesture.audio_buttons import main
        with TemporaryDirectory() as tmp:
            track=dict(name='audio1',text='测试。',pcm=b'\x01\x00',duration_s=1.,source='test',audio='/tmp/audio1.mp3')
            def load(directory,name):return dict(track,name=name,audio='/tmp/'+name+'.mp3')
            with patch('test.tools.gesture.audio_buttons.load_track',side_effect=load), \
                 patch('test.tools.gesture.audio_buttons.cache_from_session',side_effect=ValueError('No successful live actions')), \
                 patch('test.experiments.gesture.play_recorded_stream.run',return_value=Path(tmp)) as run:
                self.assertEqual(main(['--cache-directory',tmp]),0)
                self.assertEqual(run.call_count,2)

    def test_local_audio_alignment_finishes_before_speaker_and_live_planning(self):
        from test.experiments.gesture.play_recorded_stream import run
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
            track=dict(name='audio1',text='欢迎。',pcm=b'\x01\x00',duration_s=1.)
            runtime=Mock(root=root);gestures=Mock(failed=threading.Event(),session_id='local-test')
            timestamps=Mock();speaker=Mock();speaker.start.return_value=True
            completed=[]
            def alignment_factory(*a,**kw):
                def send(kind,rid,payload=None):
                    if kind=='done':
                        callback=a[1]
                        callback('alignment.starts',response_id=rid,version=1,anchors=[
                            dict(index=0,text='欢',text_offset=0,start=0.,end=.1),
                            dict(index=1,text='迎',text_offset=1,start=.1,end=.2)])
                        callback('alignment.final',response_id=rid)
                        completed.append(True)
                timestamps.send.side_effect=send
                self.assertFalse(kw['alignment_options']['punctuation_window'])
                self.assertTrue(kw['alignment_options']['final_repair'])
                return timestamps
            def speaker_factory(*a,**kw):
                self.assertTrue(completed)
                callback=kw['on_event']
                speaker.feed_pcm16.side_effect=lambda rid,pcm:callback('playback.started',response_id=rid)
                speaker.finish.side_effect=lambda rid:callback('playback.drained_estimated',response_id=rid)
                return speaker
            with patch('dotenv.load_dotenv'),patch.dict('os.environ',{'DEEPSEEK_API_KEY':'test-not-real'}), \
                 patch('builtins.input',return_value=''), \
                 patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime), \
                 patch('runtime.ipc.transport.ROSGestureService',return_value=gestures), \
                 patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps',side_effect=alignment_factory), \
                 patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory):
                run(SimpleNamespace(fixture=root,round=1,gesture_backend='simulated',local_alignment=track),
                    packets_for(track),{'audio1'})
            self.assertEqual(timestamps.send.call_count,3)
            gestures.submit.assert_any_call('alignment','audio1',version=1,anchors=unittest.mock.ANY)
            gestures.submit.assert_any_call('text','audio1',text=track['text'])

    def test_warm_cached_standby_gates_all_audio_and_gestures_on_enter(self):
        from test.experiments.gesture.play_recorded_stream import run
        for cancel in (False, True):
            with self.subTest(cancel=cancel), TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
                runtime=Mock(root=root);motion=Mock();speaker=Mock();speaker.start.return_value=True
                gestures=Mock(failed=threading.Event(),session_id='warm-test')
                pressed=[]
                def gesture_factory(*a,**kw):
                    def submit(kind,rid=None,**fields):
                        if kind=='prepared':a[1]('gesture.prepared',response_id=rid,actions=2)
                    gestures.submit.side_effect=submit
                    return gestures
                def speaker_factory(*a,**kw):
                    callback=kw['on_event']
                    def feed(rid,pcm):
                        self.assertTrue(pressed)
                        callback('playback.started',response_id=rid)
                    speaker.feed_pcm16.side_effect=feed
                    speaker.finish.side_effect=lambda rid:callback('playback.drained_estimated',response_id=rid)
                    return speaker
                def enter(message):
                    self.assertIn('已就绪',message)
                    runtime.start.assert_called_once();motion.start.assert_called_once()
                    speaker.start.assert_called_once();speaker.feed_pcm16.assert_not_called()
                    self.assertFalse(any(c.args[0]=='playback' for c in gestures.submit.call_args_list))
                    self.assertEqual(sum(c.args[0]=='prepared' for c in gestures.submit.call_args_list),1)
                    if cancel:raise EOFError()
                    pressed.append(True)
                    return ''
                track=dict(name='audio1',text='原文',pcm=b'\x01\x00')
                options=SimpleNamespace(fixture=root,round=1,gesture_backend='unitree',
                    prepared=prepared_timeline(self.commands(),self.catalog),warm_before_enter=True)
                with patch.dict('os.environ',{},clear=True),patch('builtins.input',side_effect=enter), \
                     patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime), \
                     patch('runtime.app.workers.motion.MotionRuntime',return_value=motion), \
                     patch('runtime.ipc.transport.ROSGestureService',side_effect=gesture_factory), \
                     patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory), \
                     patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps') as alignment, \
                     patch('requests.sessions.Session.request',side_effect=AssertionError('Unexpected API')):
                    if cancel:
                        with self.assertRaises(EOFError):run(options,packets_for(track,True),{'audio1'})
                    else:run(options,packets_for(track,True),{'audio1'})
                alignment.assert_not_called()
                runtime.stop.assert_called_once();motion.stop.assert_called_once();speaker.close.assert_called_once()
                if cancel:speaker.feed_pcm16.assert_not_called()
                else:self.assertEqual(sum(c.args[0]=='prepared' for c in gestures.submit.call_args_list),1)

    def test_two_cached_tracks_share_devices_and_wait_for_each_enter(self):
        from test.experiments.gesture.play_recorded_stream import run
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
            runtime=Mock(root=root);motion=Mock();speaker=Mock();speaker.start.return_value=True
            gestures=Mock(failed=threading.Event(),session_id='shared-test');pressed=[];fed=[]
            def gesture_factory(*a,**kw):
                def submit(kind,rid=None,**fields):
                    if kind=='prepared':a[1]('gesture.prepared',response_id=rid,actions=2)
                gestures.submit.side_effect=submit
                return gestures
            def speaker_factory(*a,**kw):
                callback=kw['on_event']
                def feed(rid,pcm):
                    self.assertEqual(len(pressed),len(fed)+1)
                    fed.append(rid);callback('playback.started',response_id=rid)
                speaker.feed_pcm16.side_effect=feed
                speaker.finish.side_effect=lambda rid:callback('playback.drained_estimated',response_id=rid)
                return speaker
            def enter(message):
                runtime.start.assert_called_once();motion.start.assert_called_once();speaker.start.assert_called_once()
                runtime.stop.assert_not_called();motion.stop.assert_not_called();speaker.close.assert_not_called()
                self.assertEqual(sum(c.args[0]=='prepared' for c in gestures.submit.call_args_list),2)
                expected='audio1' if not pressed else 'audio2'
                self.assertIn(expected,message)
                self.assertEqual(fed,pressed)
                pressed.append(expected);return ''
            segment=prepared_timeline(self.commands(),self.catalog)
            one=dict(name='audio1',text='原文',pcm=b'\x01\x00')
            two=dict(one,name='audio2')
            packets=packets_for(one,True)+[dict(kind='operator_enter',response_id='audio2',previous_response_id='audio1',at=0.)]+packets_for(two,True)
            options=SimpleNamespace(fixture=root,round=None,gesture_backend='unitree',prepared=segment,
                cached_prepared=dict(audio1=segment,audio2=segment),warm_before_enter=True)
            with patch.dict('os.environ',{},clear=True),patch('builtins.input',side_effect=enter), \
                 patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime), \
                 patch('runtime.app.workers.motion.MotionRuntime',return_value=motion), \
                 patch('runtime.ipc.transport.ROSGestureService',side_effect=gesture_factory), \
                 patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory), \
                 patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps') as alignment, \
                 patch('requests.sessions.Session.request',side_effect=AssertionError('Unexpected API')):
                run(options,packets,{'audio1','audio2'})
            self.assertEqual(fed,['audio1','audio2']);self.assertEqual(pressed,fed)
            alignment.assert_not_called()
            runtime.stop.assert_called_once();motion.stop.assert_called_once();speaker.close.assert_called_once()
            result=json.loads((root/'session/recorded-result.json').read_text())
            self.assertEqual(result['drained'],['audio1','audio2'])

    def test_every_cached_track_stop_returns_to_rest(self):
        import time
        from GuideBot.gesture.service import GestureService
        from test.tools.gesture.audio_buttons import prepared_timeline
        for reason, expected in [('cached_segment_drained','listening'),('recorded_playback_drained','listening')]:
            with self.subTest(reason=reason), TemporaryDirectory() as tmp:
                events=[];sent=threading.Event();stopped=threading.Event();neutral_ready=threading.Event()
                def callback(kind,**fields):
                    events.append(dict(kind=kind,**fields))
                    if kind=='gesture.command' and fields.get('response_id')=='one':sent.set()
                    if kind=='gesture.command' and fields.get('action')=='B_Neutral_Rest':neutral_ready.set()
                    if kind=='gesture.mode' and fields.get('reason')==reason:stopped.set()
                planner=SimpleNamespace(semantic=True,model='test/cached-only')
                service=GestureService(tmp,callback,catalog=self.catalog,planner=planner)
                row=dict(action='L_Side_Present',start_s=.6,arrival_s=1.1,end_s=1.7,core_s=0.,hold_s=.5)
                segment=prepared_timeline([row],self.catalog)
                try:
                    service.start()
                    service.submit('prepared','one',text=json.dumps(segment))
                    service.submit('playback','one',origin=time.monotonic())
                    self.assertTrue(sent.wait(2))
                    service.submit('cancel','one',reason=reason)
                    self.assertTrue(stopped.wait(2))
                    self.assertEqual(service.mode,expected)
                    self.assertIn('one',service.scheduler.closed)
                    self.assertTrue(any(e['kind']=='gesture.reset' for e in events))
                    if expected=='listening':self.assertTrue(neutral_ready.wait(2))
                    neutral=[e for e in events if e['kind']=='gesture.command' and e.get('action')=='B_Neutral_Rest']
                    self.assertTrue(neutral)
                finally:service.close()

    def test_cli_uses_one_runner_for_two_valid_caches(self):
        from test.tools.gesture.audio_buttons import main
        with TemporaryDirectory() as tmp:
            track=dict(name='audio1',text='测试。',pcm=b'\x01\x00',duration_s=1.,source='test',audio='/tmp/audio1.mp3')
            cache=dict(prepared=prepared_timeline(self.commands(),self.catalog),commands=self.commands())
            def load(directory,name):return dict(track,name=name,audio='/tmp/'+name+'.mp3')
            with patch('test.tools.gesture.audio_buttons.load_track',side_effect=load), \
                 patch('test.tools.gesture.audio_buttons.read_cache',return_value=cache), \
                 patch('test.experiments.gesture.play_recorded_stream.run') as run:
                self.assertEqual(main(['--cache-directory',tmp]),0)
            run.assert_called_once()
            options,packets,selected=run.call_args.args
            self.assertEqual(selected,{'audio1','audio2'})
            self.assertEqual(set(options.cached_prepared),selected)
            self.assertEqual(sum(p['kind']=='operator_enter' for p in packets),1)

    def test_cached_runner_needs_no_key_no_alignment_and_uses_enter(self):
        from test.experiments.gesture.play_recorded_stream import run
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'session').mkdir();(root/'ipc').mkdir()
            runtime=Mock(root=root);gestures=Mock(failed=threading.Event(),session_id='cache-test')
            speaker=Mock();speaker.start.return_value=True
            gated=[]
            runtime.start.side_effect=lambda:self.assertTrue(gated)
            def speaker_factory(*a,**kw):
                callback=kw['on_event']
                speaker.feed_pcm16.side_effect=lambda rid,pcm:callback('playback.started',response_id=rid)
                speaker.finish.side_effect=lambda rid:callback('playback.drained_estimated',response_id=rid)
                return speaker
            segment=prepared_timeline(self.commands(),self.catalog)
            track=dict(name='audio1',text='原文',pcm=b'\x01\x00')
            with patch.dict('os.environ',{},clear=True), \
                 patch('builtins.input',side_effect=lambda message:gated.append(True)), \
                 patch('runtime.app.local_runtime.LocalRuntime',return_value=runtime) as factory, \
                 patch('runtime.ipc.transport.ROSGestureService',return_value=gestures), \
                 patch('GuideBot.conversation.alignment.timestamps.StreamingTimestamps') as alignment, \
                 patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory), \
                 patch('requests.sessions.Session.request',side_effect=AssertionError('Unexpected API')):
                directory=run(SimpleNamespace(fixture=root,round=1,gesture_backend='simulated',prepared=segment),
                              packets_for(track,True),{'audio1'})
            self.assertEqual(directory,root/'session')
            factory.assert_called_once_with(prepared_only=True)
            alignment.assert_not_called()
            gestures.submit.assert_any_call('prepared','audio1',text=json.dumps(segment,ensure_ascii=False))
            self.assertFalse(any(c.args[0] in {'text','text_delta','done'} for c in gestures.submit.call_args_list))


if __name__=='__main__':unittest.main()
