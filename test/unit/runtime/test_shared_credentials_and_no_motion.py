"""Credential routing and no-live-planner behavior, without hardware or API."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from GuideBot.credentials import credential_file
from GuideBot.actions.service import GestureService
from GuideBot.actions.catalog import units_for
from runtime.app.launcher import parser
from test.tools.deployment.install_shared_credentials import install


class SharedCredentialsTests(unittest.TestCase):
    def test_shared_default_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / 'shared'
            shared.mkdir()
            (shared / 'qwen.env').write_text('QWEN_API_KEY=test-only\n')
            with patch.dict(os.environ, {'XDG_CONFIG_HOME': str(root / 'user')}, clear=True), \
                    patch('GuideBot.credentials.API_KEYS_DIRECTORY', shared):
                self.assertEqual(credential_file('qwen.env', 'QWEN_CONFIG_FILE'), shared / 'qwen.env')
                with patch.dict(os.environ, {'QWEN_CONFIG_FILE': str(root / 'explicit')}):
                    self.assertEqual(credential_file('qwen.env', 'QWEN_CONFIG_FILE'), root / 'explicit')
                self.assertEqual(credential_file('conversation.env', 'GUIDEBOT_CONFIG_FILE'),
                                 root / 'user/guidebot/conversation.env')

    def test_migration_preserves_data_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source', root / 'shared'
            source.mkdir()
            (source / 'qwen.env').write_bytes(b'QWEN_API_KEY=test-only\n')
            with patch('builtins.print'):
                install(source, destination)
                install(source, destination)
            self.assertTrue((source / 'qwen.env').is_symlink())
            self.assertEqual((source / 'qwen.env').read_bytes(), b'QWEN_API_KEY=test-only\n')
            self.assertEqual((destination / 'qwen.env').stat().st_mode & 0o777, 0o644)
            self.assertEqual(destination.stat().st_mode & 0o777, 0o755)

    def test_conflict_leaves_source_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source', root / 'shared'
            source.mkdir(); destination.mkdir()
            (source / 'qwen.env').write_text('new')
            (destination / 'qwen.env').write_text('old')
            with self.assertRaises(ValueError):
                install(source, destination)
            self.assertEqual((source / 'qwen.env').read_text(), 'new')
            self.assertFalse((source / 'qwen.env').is_symlink())


class NoMotionTests(unittest.TestCase):
    def test_flag_does_not_clear_action_backend(self):
        args = parser().parse_args(['--service', 'competition', '--gesture-backend', 'unitree', '--no-motion'])
        self.assertTrue(args.no_motion)
        self.assertEqual(args.gesture_backend, 'unitree')

    def test_live_text_never_calls_planner_but_prepared_is_accepted(self):
        planner = Mock(semantic=True, realtime_planning=False, model='test-no-live')
        events = []
        with tempfile.TemporaryDirectory() as directory:
            service = GestureService(directory, lambda kind, **fields: events.append((kind, fields)),
                                     planner=planner, execution_mode='simulation')
            service.start()
            try:
                service.submit('text', 'live', text='这是实时回答。')
                service.submit('done', 'live')
                service.submit('prepared', 'recording', text=json.dumps(
                    {'text': '预录。', 'anchors': [dict(index=i, start=i * .1, **u) for i, u in enumerate(units_for('预录。'))], 'plans': []}, ensure_ascii=False))
                deadline = time.monotonic() + 2
                while not any(k in {'gesture.prepared', 'gesture.rejected'} and f.get('response_id') == 'recording'
                              for k, f in events) and time.monotonic() < deadline:
                    time.sleep(.01)
                planner.analyze.assert_not_called()
                planner.plan.assert_not_called()
                self.assertTrue(any(k == 'gesture.prepared' for k, _ in events), events)
            finally:
                service.close()
