"""Merged narration must preserve PCM, transcript offsets and offline action timing."""
import unittest
import wave

from GuideBot.asset_store import AssetStore, scene_path
from GuideBot.navigation.navigator import itinerary, validate_waypoints


def pcm(path):
    with wave.open(str(path)) as stream:
        return stream.readframes(stream.getnframes()), stream.getnframes(), stream.getframerate()


class MergedPoint1Tests(unittest.TestCase):
    def test_merged_recording_is_exact_source_concatenation(self):
        opening=AssetStore().get('guide_point0_welcome')['path']
        old_body=AssetStore().get('guide_point1_narration')['path']
        new=AssetStore().get('guide_point1_sandbox')
        first,n0,rate=pcm(opening/'audio.wav');second,n1,rate1=pcm(old_body/'audio.wav')
        joined,n,rate2=pcm(new['audio'])
        self.assertEqual((rate,rate1,rate2),(24000,24000,24000))
        self.assertEqual(joined,first+second)
        self.assertEqual(n,n0+n1)
        self.assertEqual(new['text'],(opening/'text.txt').read_text().strip()+'\n'+(old_body/'text.txt').read_text().strip())

    def test_word_starts_and_action_indices_shift_by_opening(self):
        import json
        opening=AssetStore().get('guide_point0_welcome')['path']
        old_body=AssetStore().get('guide_point1_narration')['path']
        old_words=json.loads((old_body/'timestamps.json').read_text())
        opening_words=json.loads((opening/'timestamps.json').read_text())
        asset=AssetStore().get('guide_point1_sandbox')
        _,n0,rate=pcm(opening/'audio.wav');offset=n0/rate
        base=len(opening_words['units']);text_offset=len(opening_words['text'])+1
        for original,merged in zip(old_words['units'],asset['timestamps']['units'][base:]):
            self.assertEqual(original['text'],merged['text'])
            self.assertEqual(merged['text_offset'],original['text_offset']+text_offset)
            self.assertAlmostEqual(merged['start'],original['start']+offset,places=8)
        opening_actions=json.loads((opening/'actions.json').read_text())['prepared']['plans']
        opening_plans, body_plans = asset['actions']['plans'][:6], asset['actions']['plans'][6:]
        self.assertEqual(opening_plans, opening_actions)
        self.assertEqual(len(body_plans),71)
        split_plans = AssetStore().get('guide_point1_narration')['actions']['plans']
        self.assertEqual([plan['action'] for plan in split_plans], [plan['action'] for plan in body_plans])
        self.assertTrue(all(k['unit']>=base for row in body_plans for k in row['keyframes']))
        self.assertTrue(any(row['transition_s']<.5 for row in body_plans))
        self.assertEqual(scene_path('point_1'),asset['path'])

    def test_point0_is_not_a_navigation_destination_in_any_mode(self):
        for task in (None,1,2,3):
            self.assertNotIn('point0',itinerary(task))
        point=dict(x=0.,y=0.,yaw=0.,audience_yaw=0.)
        validate_waypoints(dict(map_id='test',waypoints=dict(point1=point,point2=point,point3=point)))
