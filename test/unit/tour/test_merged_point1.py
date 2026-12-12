"""The opening and sandbox narration share one transcript and motion timeline."""
import json
import unittest
import wave

from GuideBot.asset_store import AssetStore, REPO, legacy_scene_path, scene_path
from GuideBot.navigation.navigator import itinerary, validate_waypoints



class MergedPoint1Tests(unittest.TestCase):
    def test_merged_recording_uses_qwen_and_includes_both_scripts(self):
        opening = legacy_scene_path('point_0')
        body = legacy_scene_path('point_1')
        asset = AssetStore().get('guide_point1_sandbox')
        with wave.open(str(asset['audio'])) as stream:
            frames, rate = stream.getnframes(), stream.getframerate()
        self.assertEqual(rate, 24000)
        self.assertAlmostEqual(frames / rate, asset['timestamps']['duration_s'])
        voice = asset['manifest']['voice_source']
        qwen = json.loads((REPO / 'GuideBot/conversation/providers/qwen/config/realtime.json').read_text())
        self.assertEqual((voice['provider'], voice['voice'], voice['speech_rate']),
                         ('qwen', qwen['voice'], 1.1))
        self.assertEqual(asset['text'], (opening / 'text.txt').read_text().strip() + '\n'
                         + (body / 'text.txt').read_text().strip())

    def test_word_starts_and_action_indices_share_new_timeline(self):
        opening = legacy_scene_path('point_0')
        body = legacy_scene_path('point_1')
        body_words = json.loads((body / 'timestamps.json').read_text())
        opening_words = json.loads((opening / 'timestamps.json').read_text())
        asset = AssetStore().get('guide_point1_sandbox')
        base = len(opening_words['units'])
        text_offset = len(opening_words['text']) + 1
        words = asset['timestamps']['units']
        self.assertEqual(len(words), base + len(body_words['units']))
        for original, merged in zip(body_words['units'], words[base:]):
            self.assertEqual(original['text'], merged['text'])
            self.assertEqual(merged['text_offset'], original['text_offset'] + text_offset)
        self.assertEqual(words, [{key: row[key] for key in ('text', 'text_offset', 'start')}
                                 for row in asset['actions']['anchors']])
        opening_actions=json.loads((opening/'actions.json').read_text())['prepared']['plans']
        opening_plans, body_plans = asset['actions']['plans'][:6], asset['actions']['plans'][6:]
        self.assertEqual(opening_plans, opening_actions)
        self.assertEqual(len(body_plans),71)
        self.assertTrue(all(k['unit']>=base for row in body_plans for k in row['keyframes']))
        self.assertTrue(any(row['transition_s']<.5 for row in body_plans))
        self.assertEqual(scene_path('point_1'),asset['path'])

    def test_point0_is_not_a_navigation_destination_in_any_mode(self):
        for task in (None,1,2,3):
            self.assertNotIn('point0',itinerary(task))
        point=dict(x=0.,y=0.,yaw=0.,audience_yaw=0.)
        validate_waypoints(dict(map_id='test',waypoints=dict(point1=point,point2=point,point3=point)))
