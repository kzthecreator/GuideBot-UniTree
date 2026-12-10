"""Portable confirmed audio must reproduce the published PCM without TTS."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from GuideBot.task.guide import manual
from GuideBot.task.guide.assets import CONFIG, load_bundle
from GuideBot.task.guide.registration import prepare

class VersionedAudioTests(unittest.TestCase):
    def test_unreadable_source_machine_path_uses_versioned_audio(self):
        directory = Path(__file__).resolve().parents[3]/'archive/legacy/audio'
        import hashlib
        digest = hashlib.sha256((directory/'point0-before-merge-20261208/audio.wav').read_bytes()).hexdigest()
        entry = {'file':'point0-before-merge-20261208/audio.wav'}
        original = Path.is_file
        def denied(path):
            if str(path) == '/inaccessible/source.wav':
                raise PermissionError('source belongs to another account')
            return original(path)
        with patch.object(Path, 'is_file', denied):
            result = manual.source_audio_path(dict(source_audio='/inaccessible/source.wav', source_sha256=digest))
        self.assertEqual(result, (directory/entry['file']).resolve())

    def test_clean_cache_without_original_machine_recordings(self):
        original = manual.source_audio_path
        def portable(row):
            return original(dict(row, source_audio='/missing-guidebot-original/audio.wav'))
        with tempfile.TemporaryDirectory() as reference:
            prepare(CONFIG, root=Path(reference))
            current = load_bundle(CONFIG, root=Path(reference))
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
