"""Use real transcript matching without loading ASR or starting devices."""
import re
import unittest
from unittest.mock import Mock
import numpy as np
from GuideBot.conversation.processing.wake import ASRWakeDetector
from GuideBot.task.guide.doubao import TourQuestionSession

class DoubleWakeTests(unittest.TestCase):
    def test_single_keyword_triggers_playback_interruption(self):
        detector = ASRWakeDetector.__new__(ASRWakeDetector)
        detector.keywords = TourQuestionSession.interrupt_wake_words
        detector.pattern = re.compile('|'.join(map(re.escape,detector.keywords)))
        detector.hotwords = '小波 小波小波'
        detector.trace = None
        detector.model = Mock()
        for text, expected in [('小波',True),('小 波 马 板',True),
                               ('小波，小波',True),('小 波 小 波',True),
                               ('小波小波',True),('小波小波请问这里是什么',True),('你好',False)]:
            with self.subTest(text=text):
                detector.model.generate.return_value = [{'text':text,'timestamp':[]}]
                self.assertEqual(bool(detector._recognize_spans(np.zeros(32000,dtype='<i2'))),expected)
