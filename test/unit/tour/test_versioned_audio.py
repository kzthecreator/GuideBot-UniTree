"""Portable confirmed audio must reproduce the published PCM without TTS."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from GuideBot.tour import manual
from GuideBot.tour.assets import CONFIG, load_bundle
from GuideBot.tour.registration import prepare

class VersionedAudioTests(unittest.TestCase):
    def test_clean_cache_without_original_machine_recordings(self):
        original = manual.source_audio_path
        def portable(row):
            return original(dict(row, source_audio='/missing-guidebot-original/audio.wav'))
        current = load_bundle()
        with tempfile.TemporaryDirectory() as directory, patch.object(manual, 'source_audio_path', side_effect=portable):
            result = prepare(CONFIG, root=Path(directory))
            rebuilt = load_bundle(CONFIG, root=Path(directory))
            self.assertEqual(result['bundle_id'], current['definition']['bundle_id'])
            self.assertEqual(rebuilt['audio'], current['audio'])
            release = json.loads((CONFIG / 'release.json').read_text())
            self.assertEqual(len(rebuilt['audio']), sum(point['segments'] for point in release['points']))

    def test_unknown_source_hash_is_rejected(self):
        with self.assertRaises(FileNotFoundError):
            manual.source_audio_path(dict(source_audio='/missing-guidebot-original/audio.wav', source_sha256='0'*64))
