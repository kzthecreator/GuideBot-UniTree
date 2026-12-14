"""Competition sequencing and task boundaries without devices, ROS or API."""
import asyncio
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from GuideBot.asset_store import AssetStore
from GuideBot.configuration import REPO
from GuideBot.navigation.navigator import validate_waypoints
from GuideBot.task.context import TaskContext
from GuideBot.task.runner import TaskRunner
from GuideBot.task.runtime import preflight, SharedGestureHandle
from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.conversation.providers.qwen.session import QwenM260CSession
from GuideBot.conversation.providers.stepfun.session import StepFunM260CSession, StepFunDialogue
from runtime.app.launcher import parser


class CompetitionTasksTests(unittest.TestCase):
    def context(self):
        events=[]
        nav=SimpleNamespace(navigate=lambda point:events.append(('navigate',point)))
        speech=SimpleNamespace(wait_wake=lambda task:events.append(('wake',task)),
            play=lambda asset:events.append(('play',asset)),
            narrate_then_consult=lambda asset:events.extend([('play',asset),('questions','consultant')]),
            guide=lambda asset,navigation:events.extend([('navigate','point2'),('guide',asset)]))
        context=TaskContext(nav,speech,SimpleNamespace(get=lambda key:key),lambda *a,**kw:None,stopping=threading.Event())
        return context,events

    def test_full_flow_order(self):
        context,events=self.context()
        result=TaskRunner(context).run()
        self.assertIsNone(result.next_task)
        self.assertEqual(events,[('wake','consultant'),('play','guide_point0_welcome'),
            ('navigate','point1'),('play','guide_point1_narration'),('questions','consultant'),
            ('play','guide_point2_departure'),('navigate','point2'),
            ('guide','guide_point2_company_wall'),('play','elevator_point3_departure'),('navigate','point3')])

    def test_standalone_does_not_travel_to_start_or_run_next_task(self):
        for task,next_task in [(1,2),(2,3),(3,None)]:
            with self.subTest(task=task):
                context,events=self.context()
                result=TaskRunner(context,task).run()
                self.assertEqual(result.next_task,next_task)
                self.assertNotIn(('navigate','point0'),events)
                if task==1:self.assertNotIn(('guide','guide_point1_sandbox'),events)
                if task==2:self.assertNotIn(('navigate','point3'),events)
                if task==3:self.assertEqual(events,[('play','elevator_point3_departure'),('navigate','point3')])

    def test_failure_stops_sequence(self):
        context,events=self.context()
        context.navigation.navigate=Mock(side_effect=RuntimeError('navigation failed'))
        with self.assertRaises(RuntimeError):TaskRunner(context).run()
        self.assertEqual(events,[('wake','consultant'),('play','guide_point0_welcome')])

    def test_navigation_only_validates_selected_itinerary(self):
        config=dict(map_id='test',waypoints=dict(point2=dict(x=0.,y=1.,yaw=0.,audience_yaw=0.)))
        validate_waypoints(config,2)
        with self.assertRaises(ValueError):validate_waypoints(config,3)
        with self.assertRaises(ValueError):validate_waypoints(config)

    def test_existing_scenes_validate_with_cached_actions(self):
        self.assertEqual(len(AssetStore().get('guide_point1_sandbox')['actions']['plans']),77)
        self.assertEqual(len(AssetStore().get('guide_point2_company_wall')['actions']['plans']),65)

    def test_placeholders_fail_before_device_or_cloud_construction(self):
        # Operator-prepared assets must not make this placeholder fixture pass.
        with patch.object(AssetStore, 'get', side_effect=ValueError(
                'guide_point0_welcome: 请配置')):
            with self.assertRaisesRegex(ValueError,'guide_point0_welcome'):
                preflight(dict(task=1,voice_provider='qwen'))

    def test_main_flag_keeps_configurable_action_backend(self):
        options=parser().parse_args(['--task','2','--no-motion','--gesture-backend','unitree'])
        self.assertEqual(options.task,2)
        self.assertTrue(options.no_motion)
        self.assertEqual(options.gesture_backend,'unitree')

    def test_providers_do_not_inherit_each_others_session(self):
        self.assertFalse(issubclass(QwenM260CSession,DoubaoSession))
        self.assertFalse(issubclass(StepFunM260CSession,DoubaoSession))

    def test_gesture_stage_close_keeps_host_transport_running(self):
        transport=Mock(running=True)
        handle=SharedGestureHandle(transport)
        handle.start();handle.close()
        transport.start.assert_not_called();transport.close.assert_not_called()
        handle.submit('prepared','id',text='fixture')
        transport.submit.assert_called_once_with('prepared','id',text='fixture')

    def test_stepfun_custom_tool_continuation_does_not_use_search_prompt(self):
        async def exercise():
            socket=SimpleNamespace(send=AsyncMock())
            handler=Mock(return_value=dict(ok=True,spoken_prefix='已讲过'))
            dialogue=StepFunDialogue(socket,tools=[dict(type='function',function=dict(name='tour_resume'))],tool_handler=handler)
            dialogue.tool_calls={'a':dict(name='tour_resume',arguments='{"action":"context","interruption_id":"test"}')}
            finished=await dialogue._search_results()
            self.assertFalse(finished)
            self.assertEqual(dialogue.search_count,0)
            handler.assert_called_once_with('tour_resume',dict(action='context',interruption_id='test'))
            sent=[json.loads(call.args[0]) for call in socket.send.call_args_list]
            self.assertEqual(sent[-1],dict(type='response.create',response={}))
            self.assertIn('已讲过',sent[0]['item']['output'])
        asyncio.run(exercise())

    def test_stepfun_plan_after_audio_can_finish_without_extra_response(self):
        async def exercise():
            socket=SimpleNamespace(send=AsyncMock())
            dialogue=StepFunDialogue(socket,tool_handler=lambda name,args:dict(ok=True,_finish_response=True))
            dialogue.tool_calls={'a':dict(name='tour_resume',arguments='{}')}
            self.assertTrue(await dialogue._search_results())
            sent=[json.loads(call.args[0]) for call in socket.send.call_args_list]
            self.assertFalse(any(event['type']=='response.create' for event in sent))
            self.assertNotIn('_finish_response',sent[0]['item']['output'])
        asyncio.run(exercise())

class ListeningWakeAudioTests(unittest.TestCase):
    def test_consultation_wake_uses_denoised_audio_before_agc(self):
        import numpy as np
        from GuideBot.conversation.processing.frontend import Frontend
        class Identity:
            def reset(self):pass
            def process(self,samples):return samples.copy()
        class Gain:
            stats = {}
            def process(self,pcm):return (np.frombuffer(pcm,'<i2')*2).astype('<i2').tobytes()
            def close(self):pass
        wake=Mock()
        frontend=Frontend(dict(listen_wake=True,listen_denoise=True,listen_agc=True),
            tour=False,wake=wake,denoiser=Identity(),listen_denoiser=Identity(),gain=Gain())
        frontend.set_mode('listen')
        raw=np.full(256,100,dtype='<i2').tobytes()
        frames=frontend.process(raw,0.)+frontend.process(raw,.016)
        self.assertEqual(len(frames),1)
        self.assertTrue(np.all(np.frombuffer(frames[0],'<i2')==200))
        self.assertTrue(np.all(np.frombuffer(frames[0].wake_pcm,'<i2')==100))
        frontend.close()

class ThreeProviderGuideTests(unittest.TestCase):
    def test_all_three_construct_shared_function_resume_without_models(self):
        import tempfile
        from GuideBot.task.runtime import TaskConversation
        second=AssetStore().get('guide_point2_company_wall')
        for provider in ('qwen','stepfun','doubao'):
            with self.subTest(provider=provider),tempfile.TemporaryDirectory() as directory:
                owner=SimpleNamespace(options=dict(voice_provider=provider),directory=Path(directory),gesture_factory=None)
                conversation=TaskConversation(owner)
                prepared=dict(secret='test-only',instructions='task prompt',knowledge='facts',vector_store_id=None,
                    audio={},voice='longanqian_v3.1' if provider=='qwen' else 'jingdiannvsheng',speech_rate=1.,lead_ms=0,greeting=False)
                captured=[]
                conversation._run=lambda session,event,**kwargs:captured.append(session)
                with patch.object(conversation,'_options',return_value=(owner.options,prepared)),patch('GuideBot.conversation.m260c.WakeWord') as wake_factory:
                    conversation.guide(second,Mock())
                self.assertEqual(wake_factory.call_args.args[0]['wake_words'], ['小波小波'])
                self.assertNotIn('wake_hotwords', wake_factory.call_args.args[0])
                self.assertNotIn('wake_max_keyword_gap_ms', wake_factory.call_args.args[0])
                self.assertNotIn('wake_words', prepared['audio'])
                session=captured[0]
                self.assertFalse(session.voice_interrupt_enabled)
                session.planner.interrupt(17.)
                token=session.planner.interruption_id
                self.assertEqual(session._tool('tour_resume',dict(action='context',interruption_id=token))['spoken_prefix'],session.planner.prefix)
                self.assertEqual(session._tool('tour_resume',dict(action='plan',interruption_id='old',resume_text='bad'))['error'],'stale_interruption')
                self.assertEqual(session._tool('tour_resume',dict(action='plan',interruption_id=token,boundary_id={}))['error'],'invalid_arguments')
                boundary=next(iter(session.planner.boundaries))
                self.assertTrue(session._tool('tour_resume',dict(action='plan',interruption_id=token,resume_text=session.planner.text[session.planner.boundaries[boundary]['text_offset']:]))['ok'])
                session.tour.phase='NARRATING';session.tour.interaction='ANSWERING';session.tour.output_id='reply'
                session._set_audio_mode('tour_playback')
                self.assertEqual(session.audio_mode,'off')
                self.assertTrue(session.mark_speech()['handled'])
                session.tour.interaction='LISTENING';session.tour.output_id='recording'
                session._set_audio_mode('tour_playback')
                self.assertEqual(session.audio_mode,'tour_playback')
                self.assertFalse(session.mark_speech()['handled'])

class CompetitionEntryPreflightTests(unittest.TestCase):
    def test_task2_check_with_lab_configuration_does_not_construct_runtime(self):
        from runtime.app.launcher import main
        original=Path.read_text
        example=(REPO/'GuideBot/navigation/config/lab05.example.json').read_text()
        def configured(path,*args,**kwargs):
            if path == REPO/'GuideBot/navigation/config/competition.json':return example
            return original(path,*args,**kwargs)
        with patch.object(Path,'read_text',configured),patch('runtime.app.launcher.LocalRuntime') as runtime, \
                patch('websockets.asyncio.client.connect') as connect,patch('builtins.print'):
            self.assertEqual(main(['--task','2','--check','--no-motion']),0)
            runtime.assert_not_called();connect.assert_not_called()

class DeferredConsultantWakeTests(unittest.TestCase):
    def test_completed_listening_window_waits_for_reply_drain(self):
        async def exercise():
            from test.unit.conversation.test_terminal_interrupt import TerminalInterruptTests
            session=TerminalInterruptTests().session()
            session.detect_listen_wake=True
            session.task_wake_callback=Mock()
            session.speaker.pending_response_ids.return_value={'reply'}
            session.speaker.is_playing.return_value=True
            async def receive():await asyncio.Future()
            socket=SimpleNamespace(send=AsyncMock(),recv=receive)
            task=asyncio.create_task(session._turns(socket,'drain'))
            try:
                await asyncio.sleep(.03)
                self.assertTrue(session.task_wake_pending)
                session.task_wake_callback.assert_not_called()
                session.speaker.cancel.assert_not_called()
                session.speaker.pending_response_ids.return_value=set()
                session.speaker.is_playing.return_value=False
                await asyncio.wait_for(task,1.)
                session.task_wake_callback.assert_called_once_with('listen')
                socket.send.assert_not_awaited()
            finally:
                task.cancel();await asyncio.gather(task,return_exceptions=True)
        asyncio.run(exercise())

    def test_reentering_listen_preserves_old_complete_asr_job(self):
        async def exercise():
            import time
            from GuideBot.conversation.m260c import M260CSession
            session=M260CSession.__new__(M260CSession)
            session.detect_listen_wake=True;session.task_wake_detector_started=True
            session.listen_gap_started=time.monotonic()-1.
            session.wake=Mock();session._discard_microphone=Mock()
            session._send_event=AsyncMock();session.report=Mock()
            await session._listen(Mock())
            session.wake.reset.assert_not_called()
            self.assertGreaterEqual(session.wake.discontinuity.call_args.args[0],16000)
        asyncio.run(exercise())

class CompetitionHostReadinessTests(unittest.TestCase):
    def test_host_heartbeat_is_available_before_first_stage_initializes(self):
        import tempfile
        from GuideBot.task.runtime import CompetitionSession
        from runtime.ipc.transport import ROSGestureService
        from runtime.ipc.channel import call
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'ipc').mkdir()
            release = threading.Event()
            def factory(path, callback, **kwargs):
                transport = ROSGestureService(path, callback, root=root/'ipc',
                    managed=True, session_id='fixture', **kwargs)
                transport._control = Mock(return_value={'accepted': True})
                return transport
            owner = CompetitionSession(dict(task=2,gesture_backend='simulated'),
                root/'session', dict(navigation={}), factory)
            with patch('GuideBot.task.runtime.Navigator', return_value=Mock(close=Mock())) as navigator, \
                    patch('GuideBot.task.runtime.TaskRunner') as runner:
                runner.return_value.run.side_effect = lambda: release.wait(3)
                try:
                    owner.start()
                    self.assertTrue(owner.ready.wait(1))
                    self.assertTrue(call(root/'ipc/host.sock', dict(op='heartbeat',
                        session_id='fixture',generation=1), 1))
                finally:
                    release.set()
                    owner.thread.join(5)
                    try:
                        self.assertFalse(owner.thread.is_alive())
                        navigator.return_value.close.assert_called_once_with()
                        self.assertEqual(owner.errors, [])
                        log = (root/'session'/'task-events.jsonl').read_text()
                        self.assertIn('"event": "cleanup.finished"', log)
                    finally:
                        owner.stop()
