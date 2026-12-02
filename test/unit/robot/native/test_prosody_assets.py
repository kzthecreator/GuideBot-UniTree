"""Prosody authoring stays on the existing physical asset pipeline; no hardware."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from GuideBot.robot.motion import assets
from GuideBot.robot.motion.paths import ASSETS

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'test/tools/motion'))
import motion_library

PROSODY = {
    'L_Short_Nudge': 'beat', 'R_Short_Nudge': 'beat', 'B_Lateral_Beat': 'beat',
    'B_Sync_Push_Pull': 'beat', 'L_Single_Arm_Beat': 'beat', 'R_Single_Arm_Beat': 'beat',
    'L_Center_Rest': 'posture',
}


class ProsodyAssetsTest(unittest.TestCase):
    def setUp(self):
        self.entries = assets.catalog_entries(ASSETS / 'config/motion_catalog.json')

    def test_recorded_prosody_paths(self):
        for name in PROSODY:
            with self.subTest(action=name):
                entry = self.entries[name]
                kind, category = ('pose', 'basic') if name == 'L_Center_Rest' else ('motion', 'prosody')
                self.assertEqual((entry['type'], entry['category']), (kind, category))
                directory = 'poses' if kind == 'pose' else 'motions'
                self.assertEqual(assets.asset_path(entry, ASSETS/'motions', ASSETS/'poses'),
                                 ASSETS/directory/category/(name + '.dat'))

    def test_prosody_descriptions_and_recorded_assets(self):
        document = json.loads((ASSETS/'prosody_catalog.json').read_text())
        self.assertEqual(document['version'], 1)
        self.assertEqual({row['id']: row['family'] for row in document['actions']}, PROSODY)
        for row in document['actions']:
            with self.subTest(action=row['id']):
                self.assertIs(row['enabled'], True)
                self.assertTrue(row['description'])
                result, errors, _ = assets.inspect(row['id'], self.entries, ASSETS/'motions',
                                                  ASSETS/'poses', ASSETS/'metadata')
                self.assertFalse(errors)
                self.assertIsNotNone(result)

    def test_dynamic_catalog_and_invalid_categories_or_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'catalog.json'
            for names in (['B_Neutral_Rest'], list(PROSODY), list(self.entries)):
                path.write_text(json.dumps(dict(schema_version=1,
                                                actions=[self.entries[n] for n in names])))
                self.assertEqual(set(assets.catalog_entries(path)), set(names))
            for category, kind in [('prosody', 'pose'), ('unknown', 'motion'), ('basic', 'motion')]:
                entry = dict(self.entries['B_Lateral_Beat'], category=category, type=kind)
                path.write_text(json.dumps(dict(schema_version=1, actions=[entry])))
                with self.assertRaises(ValueError):
                    assets.catalog_entries(path)

    def test_all_entries_use_existing_parser_and_metadata_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, entry in self.entries.items():
                path = assets.asset_path(entry, root/'motions', root/'poses')
                path.parent.mkdir(parents=True, exist_ok=True)
                frames = 1 if entry['type'] == 'pose' else 3
                path.write_text(f'{frames}\n14\n' + ('0.3 ' + ' '.join(['0']*14) + '\n')*frames)
                points, errors, _ = assets.parse_motion(path)
                self.assertFalse(errors)
                motion_library.write_meta(root/'metadata'/(name+'.json'),
                                          motion_library.metadata_for(entry, path, points))
                result, errors, _ = assets.inspect(name, self.entries, root/'motions',
                                                  root/'poses', root/'metadata')
                self.assertFalse(errors, (name, errors))
                self.assertEqual(result[1]['category'], entry['category'])
