"""Never mistake narration start for Qwen accepting the microphone."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('transition_report',ROOT/'tools/navigation/report_transitions.py')
report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report)


class TransitionReportTests(unittest.TestCase):
    def test_uses_actual_upload_and_keeps_unmeasured_as_null(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            rows=[dict(event='navigation.arrived_confirmed',point='point1',elapsed=1,monotonic=101),
                  dict(event='recording.started',elapsed=1.1,monotonic=101.1),
                  dict(event='voice.input_ready',elapsed=4,monotonic=104),
                  dict(event='navigation.arrived_confirmed',point='point2',elapsed=20,monotonic=120)]
            (root/'task-events.jsonl').write_text(''.join(json.dumps(v)+'\n' for v in rows))
            result=report.summarize(root)['transitions']
            self.assertEqual(result[0]['seconds'],3)
            self.assertIsNone(result[1]['seconds'])
