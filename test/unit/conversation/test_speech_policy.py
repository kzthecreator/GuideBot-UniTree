import os
import unittest
from unittest.mock import patch
from GuideBot.speech import settings, voice, speed
from GuideBot.conversation.session import build_session

class SpeechPolicyTests(unittest.TestCase):
    def test_single_normal_female_voice(self):
        self.assertEqual((voice(),speed()),('jingdiannvsheng',1.0))
        self.assertEqual(settings()['model'],'stepaudio-3-tts')
    def test_conflicting_overrides_are_rejected(self):
        with self.assertRaises(ValueError):voice('cixingnansheng')
        with self.assertRaises(ValueError):speed(1.2)
    def test_environment_does_not_override_conversation(self):
        with patch.dict(os.environ,{'STEP_VOICE':'cixingnansheng'}),patch('GuideBot.conversation.session.RealtimeSession') as factory:
            build_session({},'/tmp',dict(secret='test',vector_store_id=None,instructions='test'),None)
            self.assertIsNone(factory.call_args.args[2])
    def test_tts_rejects_conflict_before_network(self):
        from GuideBot.conversation.providers.stepfun.tts import StepFunTTS
        from unittest.mock import Mock
        network=Mock();tts=StepFunTTS('test',network)
        with self.assertRaises(ValueError):tts.synthesize('你好',dict(voice='cixingnansheng',speed=1.0))
        network.post.assert_not_called()
