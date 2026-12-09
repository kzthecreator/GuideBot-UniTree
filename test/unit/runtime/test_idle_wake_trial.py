"""Strict repeated-keyword acceptance; markers never influence ASR."""
import importlib
import re
import unittest
from unittest.mock import Mock,patch
import numpy as np
from GuideBot.conversation.processing.wake import ASRWakeDetector

trial=importlib.import_module('tools.task1:consultant.test_idle_wake')


class IdleWakeTrialTests(unittest.TestCase):
    def detector(self,text,timestamps=None):
        detector=ASRWakeDetector.__new__(ASRWakeDetector)
        detector.keywords=('小波小波',);detector.pattern=re.compile('小波小波')
        detector.hotwords='小波 小波小波';detector.trace=Mock()
        detector.model=Mock()
        detector.model.generate.return_value=[dict(text=text,timestamp=timestamps or [])]
        return detector

    def test_only_complete_repeated_keyword_is_accepted(self):
        for text,hit in [('小波',False),('你好小波',False),('小波小波',True),
                         ('小 波 小 波',True),('小波，小波',False),('小波你好小波',False)]:
            with self.subTest(text=text):
                detector=self.detector(text)
                self.assertEqual(bool(detector._recognize_spans(np.zeros(32000,dtype='<i2'))),hit)
                detector.trace.assert_called_once()

    def test_no_concatenation_of_single_keywords_across_windows(self):
        detector=self.detector('小波')
        for offset in (0,16000):
            self.assertEqual(detector._recognize_spans(np.zeros(32000,dtype='<i2'),sample_offset=offset),[])

    def test_full_word_timestamps_define_confirmation_span(self):
        detector=self.detector('小 波 小 波',[[100,200],[200,300],[400,500],[500,600]])
        self.assertEqual(detector._recognize_spans(np.zeros(32000,dtype='<i2')),[(100,600)])

    def test_acceptance_override_does_not_change_shared_asr_hotwords(self):
        wake=Mock()
        with patch('GuideBot.conversation.m260c.WakeWord',return_value=wake) as factory:
            self.assertIs(trial.strict_wake({'wake_words':['小波']}),wake)
        self.assertEqual(factory.call_args.args[0]['wake_words'],['小波小波'])
        self.assertEqual(wake.detector.hotwords,'小波 小波小波')

    def test_enter_is_only_a_log_marker(self):
        recorder=Mock()
        with patch('builtins.print'):
            trial.mark_attempt(recorder,3)
        recorder.event.assert_called_once()
        self.assertEqual(recorder.event.call_args.args[0],'wake.mark')
        recorder.detect.assert_not_called()

    def test_cancel_before_authorization_creates_no_recording_or_detector(self):
        with patch('builtins.input',side_effect=EOFError),patch('builtins.print'), \
             patch.object(trial,'Recorder') as recorder,patch.object(trial,'IdleMonitor') as monitor:
            self.assertEqual(trial.main([]),0)
        recorder.assert_not_called();monitor.assert_not_called()
