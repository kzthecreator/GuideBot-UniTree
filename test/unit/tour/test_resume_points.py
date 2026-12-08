"""Resume cuts use cached acoustic pauses, not blind fixed preroll."""
import copy
import struct
import unittest
from unittest.mock import Mock
from unittest.mock import patch
from types import SimpleNamespace

from GuideBot.task.guide.resume import sentence_start, remaining_gestures
from GuideBot.task.guide.resume_points import sentence_spans, validate_resume_points


class ResumePointTests(unittest.TestCase):
    text = '第一句。第二句。'

    def points(self):
        return [dict(text_offset=0,start_s=0.,offset_s=0.,opening='第一句。',kind='segment_start'),
                dict(text_offset=4,start_s=1.,offset_s=.925,opening='第二句。',
                     quiet_start_s=.86,quiet_end_s=1.,kind='acoustic_pause')]

    def test_decimal_points_do_not_split_sentences(self):
        text = '占地8.7万平方米。共有3.5栋；下一句！'
        spans = sentence_spans(text)
        self.assertEqual([s['text'] for s in spans], ['占地8.7万平方米。','共有3.5栋；','下一句！'])
        self.assertEqual(''.join(s['text'] for s in spans), text)

    def test_cached_cut_skips_previous_tail_that_follows_an_early_quiet_window(self):
        anchors = [dict(text_offset=0,start=.1),dict(text_offset=4,start=.95)]
        samples = [0]*48000
        samples[round(.73*24000):round(.85*24000)] = [5000]*round(.12*24000)
        pcm = struct.pack('<'+'h'*len(samples), *samples)
        old, _ = sentence_start(self.text,anchors,1.1,pcm)
        new, opening = sentence_start(self.text,anchors,1.1,pcm,resume_points=self.points())
        self.assertLess(old,.73)
        self.assertGreater(new,.85)
        self.assertEqual(opening,'第二句。')

    def test_short_real_pause_does_not_require_250ms(self):
        points = self.points()
        points[1].update(quiet_start_s=.94,offset_s=.97)
        validate_resume_points(self.text,points,2.)
        self.assertEqual(sentence_start(self.text,[],1.1,resume_points=points),(.97,'第二句。'))

    def test_missing_boundary_repeats_from_previous_safe_sentence(self):
        # Legacy candidate compatibility only; version 2 forbids missing rows.
        text = '甲。乙。丙。'
        points = [dict(text_offset=0,start_s=0.,offset_s=0.,opening='甲。'),
                  dict(text_offset=4,start_s=3.,offset_s=2.9,opening='丙。',quiet_start_s=2.8,quiet_end_s=3.)]
        self.assertEqual(sentence_start(text,[],2.0,resume_points=points),(0.,'甲。'))
        self.assertEqual(sentence_start(text,[],3.1,resume_points=points),(2.9,'丙。'))

    def complete_points(self):
        points=self.points()
        for index,p in enumerate(points):
            p.update(map_version=2,sentence_id='p:0:'+str(p['text_offset']),
                offset_samples=round(p['offset_s']*24000),source_pcm_sha256='a'*64,
                selection_reason='test')
        return points

    def test_complete_map_rejects_missing_sentence_instead_of_silent_fallback(self):
        with self.assertRaisesRegex(ValueError,'every sentence'):
            validate_resume_points(self.text,self.complete_points()[:1],2.)

    def test_complete_map_selects_current_sentence_with_exact_sample_identity(self):
        points=self.complete_points()
        validate_resume_points(self.text,points,2.)
        self.assertEqual(sentence_start(self.text,[],1.2,resume_points=points),(.925,'第二句。'))
        for change in [dict(offset_samples=1),dict(sentence_id='p:0:0'),
                       dict(source_pcm_sha256='b'*64)]:
            bad=copy.deepcopy(points);bad[1].update(change)
            with self.assertRaises(ValueError):validate_resume_points(self.text,bad,2.)

    def test_asr_opening_check_rejects_previous_word_or_missing_first_character(self):
        from test.tools.tour.narration.verify_resume_speech import prefix_match
        self.assertTrue(prefix_match('比如钛芯动力，连续7年','比如泰新动力连续七年'))
        self.assertTrue(prefix_match('代表提出15件高质量建议','代表提出十五件高质量建议'))
        self.assertFalse(prefix_match('服务范围覆盖园区','合服务范围覆盖园区'))
        self.assertFalse(prefix_match('行政服务上从注册','政服务上从注册'))

    def test_invalid_cuts_and_wrong_sentence_offsets_are_rejected(self):
        for change in [dict(offset_s=.8),dict(text_offset=2),dict(quiet_end_s=.92),dict(start_s=float('nan'))]:
            points = self.points(); points[1].update(change)
            with self.assertRaises(ValueError):
                validate_resume_points(self.text,points,2.)

    def test_gesture_suffix_does_not_keep_original_audio_resume_map(self):
        segment = dict(text=self.text,anchors=[dict(index=0,text='第',text_offset=0,start=.1)],
                       plans=[],excluded=[],resume_points=self.points())
        original = copy.deepcopy(segment)
        suffix = remaining_gestures(segment,.925,Mock())
        self.assertNotIn('resume_points',suffix)
        self.assertEqual(segment,original)
        self.assertEqual(suffix['anchors'][0]['start'],0.)

    def test_candidate_prefers_nearby_pause_over_later_longer_gap(self):
        from test.tools.tour.narration.prepare_resume_cuts import choose_pause
        anchors = [dict(text_offset=0,start=.2),dict(text_offset=2,start=.5),
                   dict(text_offset=3,start=.8)]
        pause, _, review = choose_pause(anchors,2,[(.4,.45),(.9,1.1)])
        self.assertEqual(pause,(.4,.45))
        self.assertEqual(review,'standard_search')

    def test_repeated_interrupt_during_cached_silence_keeps_current_resume_sentence(self):
        from GuideBot.task.guide.doubao import DoubaoTourSession
        s = DoubaoTourSession.__new__(DoubaoTourSession)
        s.tour = SimpleNamespace(phase='NARRATING',output_id='playing',segment_index=0,
            point={'id':'p','segments':[{'key':'k','text':self.text}]})
        s.resume_point = dict(key='k',offset_s=.925,opening='第二句。')
        s.resume_segments = {'k':dict(anchors=[dict(text_offset=0,start=.1),dict(text_offset=4,start=.95)],
                                     resume_points=self.points())}
        s.speaker = Mock();s.speaker.estimated_played_seconds.return_value=.01
        s.bundle = {};s.report=Mock()
        with patch('GuideBot.task.guide.doubao.read_pcm',return_value=bytes(96000)):
            s._capture_resume_point()
        self.assertEqual(s.resume_point,dict(key='k',offset_s=.925,opening='第二句。'))
