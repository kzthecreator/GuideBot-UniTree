"""The HTML artifact must preserve evidence and safely embed arbitrary reply text."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from test.experiments.gesture.html_timeline import render


class HTMLTimelineTests(unittest.TestCase):
    def test_embedded_data_is_exact_and_cannot_end_the_json_script(self):
        value=dict(responses=[dict(text='欢迎</script><script>alert(1)</script> & <测试>')])
        with tempfile.TemporaryDirectory() as directory, \
             patch('test.experiments.gesture.html_timeline.build_data',return_value=value):
            page=render('/unused',directory)
            html=page.read_text()
            payload=re.search(r'<script id="timeline-data" type="application/json">(.*?)</script>',
                              html,re.S).group(1)
            self.assertNotIn('</script>',payload)
            self.assertEqual(json.loads(payload)['responses'],value['responses'])
            saved=json.loads((Path(directory)/'data.json').read_text())
            self.assertEqual(json.loads(payload),saved)
            self.assertNotIn('__TIMELINE_DATA__',html)
            self.assertNotIn('<script src=',html)
