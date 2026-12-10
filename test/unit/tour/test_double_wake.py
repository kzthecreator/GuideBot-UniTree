"""Exercise tour transcript matching without opening audio devices."""
import re
import unittest
from unittest.mock import Mock

import numpy as np

from GuideBot.conversation.processing.wake import ASRWakeDetector
from GuideBot.task.guide.doubao import TourQuestionSession


class DoubleWakeTests(unittest.TestCase):
    def setUp(self):
        self.detector = ASRWakeDetector.__new__(ASRWakeDetector)
        self.detector.keywords = TourQuestionSession.interrupt_wake_words
        self.detector.pattern = re.compile('|'.join(map(re.escape, self.detector.keywords)))
        self.detector.hotwords = ' '.join(self.detector.keywords)
        self.detector.max_keyword_gap_ms = TourQuestionSession.interrupt_max_keyword_gap_ms
        self.detector.trace = None
        self.detector.model = Mock()
        self.samples = np.zeros(self.detector.window, dtype='<i2')

    def spans(self, text, timestamp):
        self.detector.model.generate.return_value = [{'text': text, 'timestamp': timestamp}]
        return self.detector._recognize_spans(self.samples)

    def test_fallback_requires_full_phrase_in_one_result(self):
        for text, expected in [
            ('小波', False), ('小 波 马 板', False), ('小波你好小波', False),
            ('小 波 小 波', True), ('小波小波请问这里是什么', True),
        ]:
            for timestamps in ([], None, [[None, None]] * 4):
                with self.subTest(text=text, timestamps=timestamps):
                    self.assertEqual(bool(self.spans(text, timestamps)), expected)

    def test_timestamps_limit_gap_and_isolated_hits_do_not_accumulate(self):
        single = [[100, 200], [200, 300]]
        self.assertEqual(self.spans('小 波', single), [])
        self.assertEqual(self.spans('小 波', single), [])
        self.assertEqual(self.spans('小 波 小 波', single + [[900, 950], [950, 1000]]),
                         [(100, 1000)])
        self.assertEqual(self.spans('小波小波', single + [[901, 950], [950, 1000]]), [])
        self.detector.model.generate.assert_called_with(
            input=unittest.mock.ANY, hotword='小波小波', disable_pbar=True)
