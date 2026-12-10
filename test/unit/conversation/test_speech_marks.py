"""User markers must help review without changing the websocket conversation."""
import asyncio
import base64
import io
import json
from pathlib import Path
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.conversation.speech_marks import SpeechMarks
from runtime.app.launcher import conversation_command, diagnostic_enter, tour_command
from runtime.app.terminal_input import TerminalInput
from runtime.app.workers.voice import VoiceWorker


class SpeechMarksTests(unittest.TestCase):
    def setUp(self):
        self.rows=[]; self.now=10.
        self.marks=SpeechMarks(lambda kind,**fields:self.rows.append(dict(kind=kind,**fields)),
                               clock=lambda:self.now)
        self.marks.new_listen()

    def test_start_only_marks_each_attempt_after_an_unanswered_question(self):
        self.marks.start(True, 10.)
        self.assertEqual(self.marks.start(True, 12.)['mark_id'], 2)
        self.assertEqual([r['kind'] for r in self.rows], ['start', 'end', 'start'])
        self.assertEqual(self.rows[1]['reason'], 'next_question')
        self.now = 14.
        self.marks.finish('session_stopped')
        self.assertEqual(self.rows[-1]['mark_ids'], [1, 2])

    def test_manual_boundaries_do_not_depend_on_vad(self):
        self.assertEqual(self.marks.toggle(True,10.)['status'],'start')
        self.assertEqual(self.marks.toggle(True,12.)['status'],'end')
        self.assertEqual([r['kind'] for r in self.rows],['start','end'])
        self.assertEqual(self.rows[-1]['duration_s'],2.)
        self.assertEqual(self.rows[-1]['reason'],'enter')

    def test_first_reply_auto_ends_once_then_next_listen_can_start(self):
        self.marks.toggle(True,10.);self.now=13.
        self.marks.reply('r');self.marks.reply('r')
        self.assertEqual([r['kind'] for r in self.rows],['start','end','reply'])
        self.assertEqual(self.rows[1]['reason'],'cloud_reply')
        self.assertEqual(self.rows[-1]['response_id'],'r')
        self.marks.new_listen()
        self.assertEqual(self.marks.toggle(True,14.)['status'],'start')
        self.assertEqual(self.rows[-1]['mark_id'],2)

    def test_manual_end_is_allowed_after_cloud_asr_closed_listening(self):
        self.marks.toggle(True,10.)
        self.assertEqual(self.marks.toggle(False,11.)['status'],'end')
        self.marks.reply('r')
        self.assertEqual([r['kind'] for r in self.rows],['start','end','reply'])

    def test_multiple_attempts_are_candidates_not_multiple_claimed_answers(self):
        self.marks.toggle(True,10.);self.marks.toggle(True,11.)
        self.marks.toggle(True,12.);self.now=13.;self.marks.transcript('重复问题',1)
        self.marks.reply('r')
        self.assertEqual(self.rows[-1]['mark_ids'],[1,2])
        self.assertEqual([r['mark_id'] for r in self.rows if r['kind']=='end' and r['reason']=='cloud_reply'],[2])

    def test_delayed_end_key_cannot_interrupt_after_reply_already_ended(self):
        self.marks.toggle(True,10.);self.now=13.;self.marks.reply('r')
        result=self.marks.toggle(False,12.5)
        self.assertTrue(result['handled']);self.assertEqual(result['status'],'auto_ended')
        self.assertIsNone(self.marks.active)

    def test_outside_listening_key_is_logged_but_not_started(self):
        result=self.marks.toggle(False,10.)
        self.assertFalse(result['handled']);self.assertEqual(self.marks.counter,0)
        self.assertEqual(self.rows[-1]['reason'],'not_listening')

    def test_stop_marks_unfinished_attempt_without_claiming_a_reply(self):
        self.marks.toggle(True,10.);self.now=15.;self.marks.finish('session_stopped')
        self.assertEqual([r['kind'] for r in self.rows],['start','end','unanswered'])
        self.assertEqual(self.rows[-1]['mark_ids'],[1])
        self.assertEqual(self.marks.toggle(True,16.)['status'],'inactive')

    def test_restart_does_not_attach_previous_failed_attempt_to_next_reply(self):
        self.marks.toggle(True,10.);self.now=12.;self.marks.new_listen()
        self.marks.toggle(True,13.);self.now=14.;self.marks.reply('new')
        self.assertEqual(self.rows[-1]['mark_ids'],[2])
        self.assertTrue(any(r['kind']=='unanswered' and r['mark_ids']==[1] for r in self.rows))

    def test_logging_io_failure_does_not_break_marker_or_reply(self):
        m=SpeechMarks(Mock(side_effect=OSError('disk full')),clock=lambda:10.)
        self.assertEqual(m.toggle(True)['status'],'start')
        m.reply('r');self.assertIsNone(m.active)


class MarkerRoutingTests(unittest.TestCase):
    def test_doubao_blank_command_cannot_take_legacy_stop_route(self):
        self.assertEqual(conversation_command('', speech_marks=True), 'mark')
        self.assertEqual(conversation_command('stop', speech_marks=True), 'stop')
        self.assertEqual(conversation_command('', speech_marks=False), 'stop')

    def test_real_event_writer_records_keypress_time_on_session_axis(self):
        s=DoubaoSession.__new__(DoubaoSession);s.started_at=10.;s.log=io.StringIO()
        s.log_lock=threading.Lock();s.stopping=threading.Event();s.audio_mode='listen'
        s.speech_marks=SpeechMarks(s._speech_mark_event,clock=lambda:13.)
        s.mark_speech(11.);s.mark_speech(12.)
        rows=[json.loads(line) for line in s.log.getvalue().splitlines()]
        self.assertEqual([r['type'] for r in rows],['speech_marker.start','speech_marker.end'])
        self.assertEqual(rows[0]['marked_elapsed'],1.)
        self.assertEqual(rows[1]['marked_elapsed'],2.)
        self.assertEqual(rows[1]['start_elapsed'],1.)

    def test_resource_rpc_only_calls_diagnostic_method(self):
        w=VoiceWorker.__new__(VoiceWorker);w.session_id='s';w.generation=1;w.state='active'
        w.options={'voice_provider':'doubao'};w.session=Mock()
        w.session.mark_speech.return_value={'handled':True,'status':'start'}
        r=w.rpc(dict(op='speech_marker',session_id='s',generation=1,pressed_at=12.))
        self.assertTrue(r['handled']);w.session.mark_speech.assert_called_once_with(12.)
        w.session.request_wake.assert_not_called();w.session.control.assert_not_called()
        with self.assertRaises(ValueError):w.rpc(dict(op='speech_marker',session_id='other',generation=1))

    def test_listening_tour_enter_is_consumed_without_control_fallback(self):
        with patch('runtime.app.launcher.call',return_value=dict(handled=True,status='start',mark_id=1)) as call,patch('builtins.print'):
            self.assertTrue(diagnostic_enter(Path('/tmp/example'),'s',True,12.))
        self.assertEqual(call.call_args.args[1]['op'],'speech_marker')

    def test_non_listening_tour_enter_retains_existing_wake_routing(self):
        with patch('runtime.app.launcher.call',return_value=dict(handled=False,status='not_listening')),patch('builtins.print'):
            self.assertFalse(diagnostic_enter(Path('/tmp/example'),'s',True,12.))
        self.assertEqual(tour_command('')['command'],'wake')

    def test_conversation_enter_never_becomes_stop_or_interrupt(self):
        with patch('runtime.app.launcher.call',return_value=dict(handled=False,status='not_listening')),patch('builtins.print'):
            self.assertTrue(diagnostic_enter(Path('/tmp/example'),'s',False,12.))
        with patch('runtime.app.launcher.call',side_effect=TimeoutError()),patch('builtins.print'):
            self.assertTrue(diagnostic_enter(Path('/tmp/example'),'s',True,12.))

    def test_input_markers_run_without_waiting_for_main_health_loop(self):
        calls=[]
        reader=TerminalInput(io.StringIO('\n\nstop\n'),lambda at:calls.append(at) or True)
        self.addCleanup(reader.close);reader.thread.join(timeout=1)
        self.assertFalse(reader.thread.is_alive());self.assertEqual(len(calls),2)
        self.assertLessEqual(calls[0],calls[1])
        self.assertEqual(reader.lines.get_nowait(),'stop\n')
        self.assertEqual(reader.lines.get_nowait(),'')


class MarkerDialogueTests(unittest.TestCase):
    def test_auto_end_on_cloud_reply_keeps_identical_upload_and_control_events(self):
        async def run(marked):
            s=DoubaoSession.__new__(DoubaoSession);s.loop=asyncio.get_running_loop()
            s.stopping=threading.Event();s.input_queue=queue.Queue();s.wake=Mock();s.speaker=Mock()
            s.speaker.is_playing.return_value=False;s.speaker.pending_response_ids.return_value=set()
            s.report=Mock();s.on_event=Mock();s.audio_diagnostic=None
            s.stats={'uploaded_bytes':0};s.current_turn=0;s.response_turns={};s.user_turns={}
            rows=[]
            if marked:s.speech_marks=SpeechMarks(lambda kind,**f:rows.append(dict(kind=kind,**f)))
            pcm=b'\x01\x00'*320;events=asyncio.Queue();sent=[];listens=0
            async def send(message):
                nonlocal listens
                event=json.loads(message);sent.append(event)
                if event['type']=='input_audio_unmute.commit':
                    listens+=1
                    if listens==1:
                        if marked:s.mark_speech()
                        s.input_queue.put_nowait(pcm)
                    else:s.stopping.set()
                if event['type']=='input_audio_buffer.append':
                    for payload in [dict(type='conversation.item.input_audio_transcription.completed',text='第一问'),
                                    dict(type='response.output_audio.delta',delta='AAA='),
                                    dict(type='response.output_audio.done')]:events.put_nowait(json.dumps(payload))
            await asyncio.wait_for(s._turns(SimpleNamespace(send=send,recv=events.get),'listen'),1)
            s.speaker.cancel.assert_not_called();s.wake.detect.assert_not_called()
            return sent,s.stats,rows
        async def exercise():
            baseline,base_stats,_=await run(False);marked,stats,rows=await run(True)
            self.assertEqual(marked,baseline);self.assertEqual(stats,base_stats)
            self.assertEqual([r['kind'] for r in rows],['start','asr','end','reply'])
            self.assertEqual(rows[-2]['reason'],'cloud_reply')
        asyncio.run(exercise())
