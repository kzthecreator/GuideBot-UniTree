"""Fixed recordings must acknowledge upper-body quiescence before navigation."""
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave
from GuideBot.task.runtime import TaskConversation
from GuideBot.task.runner import TaskRunner
from GuideBot.task.context import TaskContext

class RecordingHandoffTests(unittest.TestCase):
    def test_sandbox_recording_requests_listening_pose(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root/'audio.wav'
            with wave.open(str(audio), 'wb') as stream:
                stream.setparams((1, 2, 24000, 0, 'NONE', ''))
                stream.writeframes(bytes(480))
            transport = Mock()
            owner = SimpleNamespace(directory=root, options={}, gesture_factory=Mock(return_value=transport),
                                    stopping=threading.Event(), event=Mock())
            conversation = TaskConversation(owner)
            with patch('GuideBot.conversation.playback.StreamingSpeaker') as speaker:
                callback = []
                def build(*args, on_event, **kwargs):
                    callback.append(on_event)
                    return speaker.return_value
                speaker.side_effect = build
                speaker.return_value.finish.side_effect = lambda rid: callback[0]('playback.drained_estimated')
                conversation.play(dict(id='guide_point1_narration', audio=audio, actions={},
                                       manifest={'audio_sha256':'fixture'}))
            transport.submit.assert_any_call('cancel', unittest.mock.ANY, reason='consultation_listening')
            transport.quiesce_for_navigation.assert_not_called()

    def run_case(self, task, failed=False):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);audio=root/'audio.wav'
            with wave.open(str(audio),'wb') as out:
                out.setnchannels(1);out.setsampwidth(2);out.setframerate(24000)
                out.writeframes(bytes(480))
            sequence=[]
            transport=Mock()
            def handoff(rid):
                if failed:raise RuntimeError('fixture: handoff unacknowledged')
                sequence.append('quiescent')
            transport.quiesce_for_navigation.side_effect=handoff
            owner=SimpleNamespace(directory=root,options={},gesture_factory=Mock(return_value=transport),
                stopping=threading.Event(),event=Mock())
            conversation=TaskConversation(owner)
            conversation.wait_wake=Mock();conversation.narrate_then_consult=Mock()
            # The guide's real stage handoff is covered in test_navigation_handoff.
            conversation.guide=Mock(side_effect=lambda *args:sequence.extend(['navigate:point2','guide']))
            navigation=Mock()
            navigation.navigate.side_effect=lambda point:sequence.append('navigate:'+point)
            assets=Mock()
            assets.get.side_effect=lambda ident:dict(id=ident,audio=audio,actions={},manifest={'audio_sha256':'fixture'})
            context=TaskContext(navigation,conversation,assets,Mock(),stopping=owner.stopping)
            def speaker_factory(*args,**kwargs):
                speaker=Mock();speaker.start.return_value=True
                speaker.finish.side_effect=lambda rid:kwargs['on_event']('playback.drained_estimated',response_id=rid)
                return speaker
            with patch('GuideBot.conversation.playback.StreamingSpeaker',side_effect=speaker_factory):
                if failed:
                    with self.assertRaisesRegex(RuntimeError,'unacknowledged'):TaskRunner(context,task).run()
                    navigation.navigate.assert_not_called()
                else:
                    TaskRunner(context,task).run()
                    if task==1:self.assertEqual(sequence,['quiescent','navigate:point1'])
                    elif task==3:self.assertEqual(sequence,['quiescent','navigate:point3'])
                    else:self.assertEqual(sequence,['quiescent','navigate:point1','quiescent','navigate:point2','guide','quiescent','navigate:point3'])
            transport.submit.assert_any_call('prepared', unittest.mock.ANY,text='{}')
            self.assertFalse(any(call.args[0]=='cancel' for call in transport.submit.call_args_list))

    def test_standalone_welcome_and_departure_acknowledge_before_navigation(self):
        for task in (1,3):
            with self.subTest(task=task):self.run_case(task)

    def test_full_task_sequence_uses_same_handoff(self):self.run_case(None)

    def test_failed_handoff_prevents_navigation_in_both_tasks(self):
        for task in (1,3):
            with self.subTest(task=task):self.run_case(task,failed=True)
