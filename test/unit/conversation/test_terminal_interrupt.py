"""Terminal interrupts ordinary Doubao without reusing the stop key."""
import asyncio,json,queue,threading,unittest
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
from GuideBot.conversation.doubao import DoubaoSession
from runtime.app.launcher import conversation_command
from runtime.app.workers.voice import VoiceWorker
class TerminalInterruptTests(unittest.TestCase):
 def session(self):
  s=DoubaoSession.__new__(DoubaoSession);s.ready=threading.Event();s.ready.set();s.stopping=threading.Event();s.terminal_wake=threading.Event();s.microphone_suspended=threading.Event();s.input_queue=queue.Queue();s.loop=asyncio.get_running_loop();s.report=Mock();s.wake=Mock();s.wake.detect.return_value=True;s.speaker=Mock();s.gesture_enabled=True;s.gestures=Mock();s.discarded=set();s.on_event=Mock();s._listen=AsyncMock();s.current_turn=0;s.response_turns={};s.user_turns={};return s
 def test_terminal_commands_do_not_conflict(self):
  self.assertEqual(conversation_command(''),'stop');self.assertEqual(conversation_command(' '),'stop');self.assertEqual(conversation_command('stop'),'stop');self.assertEqual(conversation_command('wake'),'interrupt')
  with self.assertRaises(ValueError):conversation_command('unknown')
 def test_default_starts_listening_and_opt_in_restores_keyword_mode(self):
  s=DoubaoSession.__new__(DoubaoSession);self.assertFalse(s.voice_interrupt_enabled);self.assertEqual(s._initial_dialog_state(),'listen');s.voice_interrupt_enabled=True;self.assertEqual(s._initial_dialog_state(),'wake')
 def test_false_keyword_does_not_interrupt_but_command_does(self):
  async def run():
   s=self.session()
   async def receive():await asyncio.Future()
   ws=SimpleNamespace(send=AsyncMock(),recv=receive);task=asyncio.create_task(s._turns(ws,'reply'))
   try:
    await asyncio.sleep(0);s.input_queue.put_nowait(b'keyword');await asyncio.sleep(.03);self.assertFalse(task.done());s.wake.detect.assert_not_called();s.request_wake();self.assertEqual(await asyncio.wait_for(task,1),'listen')
    s.report.assert_any_call('doubao.terminal_interrupt','已收到终端 wake，正在准备收音。',source='terminal_command')
   finally:task.cancel();await asyncio.gather(task,return_exceptions=True)
  asyncio.run(run())
 def test_command_cancels_reply_audio_and_gestures(self):
  async def run():
   s=self.session();events=asyncio.Queue();events.put_nowait(json.dumps(dict(type='response.output_audio.delta',delta='AAA=')))
   s.on_event.side_effect=lambda e:s.request_wake() if e['type']=='response.audio.delta' else None
   ws=SimpleNamespace(send=AsyncMock(),recv=events.get);self.assertEqual(await asyncio.wait_for(s._turns(ws,'listen'),1),'listen')
   self.assertEqual(s.speaker.cancel.call_args.args[1],'terminal_command');s.gestures.submit.assert_called_once();self.assertEqual(s.gestures.submit.call_args.kwargs['reason'],'conversation_answer_interrupted')
   self.assertIn('response.cancel',[json.loads(c.args[0])['type'] for c in ws.send.call_args_list])
  asyncio.run(run())
 def test_command_while_listening_does_not_restart(self):
  async def run():
   s=self.session();s.request_wake()
   async def receive():await asyncio.Future()
   ws=SimpleNamespace(send=AsyncMock(),recv=receive);task=asyncio.create_task(s._turns(ws,'listen'))
   try:
    await asyncio.sleep(.03);self.assertFalse(task.done());s.speaker.cancel.assert_not_called();ws.send.assert_not_awaited();self.assertFalse(s.terminal_wake.is_set())
   finally:task.cancel();await asyncio.gather(task,return_exceptions=True)
  asyncio.run(run())
 def test_command_cancels_waiting_model_reply(self):
  async def run():
   s=self.session();events=asyncio.Queue();events.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed',text='新问题')))
   s.on_event.side_effect=lambda e:s.request_wake() if e['type']=='conversation.item.input_audio_transcription.completed' else None
   ws=SimpleNamespace(send=AsyncMock(),recv=events.get);self.assertEqual(await asyncio.wait_for(s._turns(ws,'listen'),1),'listen');self.assertIn('response.cancel',[json.loads(c.args[0])['type'] for c in ws.send.call_args_list])
  asyncio.run(run())
 def test_resource_rpc_is_fenced_and_doubao_only(self):
  w=VoiceWorker.__new__(VoiceWorker);w.session_id='s';w.generation=1;w.state='active';w.options=dict(service='conversation',voice_provider='doubao');w.session=Mock();req=dict(op='conversation_interrupt',session_id='s',generation=1)
  self.assertEqual(w.rpc(req),dict(accepted=True));w.session.request_wake.assert_called_once()
  w.state='standby'
  with self.assertRaises(ValueError):w.rpc(req)
  w.state='active';w.options['voice_provider']='stepfun'
  with self.assertRaises(ValueError):w.rpc(req)
if __name__=='__main__':unittest.main()
