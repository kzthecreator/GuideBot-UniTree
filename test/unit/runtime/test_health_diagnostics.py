"""Health retries preserve outcomes and leave bounded, credential-free timings."""
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from runtime.app.launcher import check_session_health
from runtime.ipc.health import health_span


class HealthDiagnosticsTests(unittest.TestCase):
    def rows(self, root):
        return [json.loads(line) for line in (root/'health-checks.jsonl').read_text().splitlines()]

    def test_retry_records_timeout_and_success_without_error_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('runtime.app.launcher.session_control', side_effect=[
                    socket.timeout('private-secret'), {'state': 'active'}]) as control, patch('builtins.print'):
                self.assertEqual(check_session_health(root, 's', 'voice'), {'state': 'active'})
            self.assertEqual([c.args[-1] for c in control.call_args_list], [5, 2])
            rows = self.rows(root)
            self.assertEqual([r['stage'] for r in rows], ['health.first', 'health.retry'])
            self.assertEqual(rows[0]['outcome'], type(socket.timeout()).__name__)
            self.assertEqual(rows[1]['outcome'], 'ok')
            self.assertTrue(all(r['duration_ms'] >= 0 for r in rows))
            self.assertNotIn('private-secret', (root/'health-checks.jsonl').read_text())

    def test_two_timeouts_still_fail_instead_of_reporting_healthy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('runtime.app.launcher.session_control', side_effect=socket.timeout()), patch('builtins.print'):
                with self.assertRaisesRegex(RuntimeError, '连续两次超时'):
                    check_session_health(root, 's', 'voice')
            self.assertEqual(len(self.rows(root)), 2)

    def test_timing_failure_does_not_change_health_result(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch('runtime.app.launcher.session_control', return_value={'state': 'active'}):
                self.assertEqual(check_session_health(Path(directory)/'missing', 's', 'voice'), {'state': 'active'})

    def test_disabled_span_does_not_create_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            with health_span(directory, 'session', 'activate', enabled=False):
                pass
            self.assertFalse((Path(directory)/'health-checks.jsonl').exists())
