"""Added actions must enter the same timeline and native rehearsal checks."""
import copy, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import server
class AddedActionTests(unittest.TestCase):
 def setUp(self):self.draft=server.initial()
 def added(self):
  p=self.draft['points']['point_1'];p['actions'][0]['deleted']=True
  a=copy.deepcopy(p['actions'][0]);a.update(id='point_1_new_'+'a'*32,deleted=False);p['actions'].append(a);return a
 def test_added_action_reaches_native_package(self):
  a=self.added();check=server.validate(self.draft);self.assertTrue(check['ok'],check['issues'])
  self.assertIn(a['id'],[x['id'] for x in check['timelines']['point_1']])
  with tempfile.TemporaryDirectory() as tmp,patch.object(server,'STATE',Path(tmp)):
   r=server.prepare(self.draft,'point_1','point_1_01');summary=server.json.loads((Path(r['path'])/'summary.json').read_text())
   self.assertIn(a['id'],[x['id'] for x in summary['actions']]);self.assertEqual(summary['native_offline_checks']['status'],'passed')
 def test_new_overlap_is_reported(self):
  a=self.added();self.draft['points']['point_1']['actions'][0]['deleted']=False
  self.assertFalse(server.validate(self.draft)['ok'])
 def test_invalid_and_duplicate_anchor(self):
  a=self.added();a['keyframes'].append(copy.deepcopy(a['keyframes'][0]));self.assertFalse(server.validate(self.draft)['ok'])
  a['keyframes']=[];self.assertFalse(server.validate(self.draft)['ok'])
 def test_duplicate_identity_rejected(self):
  a=self.added();self.draft['points']['point_1']['actions'].append(copy.deepcopy(a))
  with self.assertRaises(ValueError):server.validate(self.draft)
 def test_baseline_preserved(self):self.assertTrue(server.validate(self.draft)['ok'])
if __name__=='__main__':unittest.main()
