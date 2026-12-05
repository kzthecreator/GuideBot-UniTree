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
 def test_manual_transition_is_preserved_and_out_of_range_is_rejected(self):
  a=self.draft['points']['point_1']['actions'][0];a['transition_override_s']=.8
  row=next(x for x in server.validate(self.draft)['timelines']['point_1'] if x['id']==a['id'])
  self.assertEqual(row['transition_s'],.8);self.assertEqual(row['transition_source'],'manual')
  a['transition_override_s']=.49;self.assertFalse(server.validate(self.draft)['ok'])
 def test_replacement_recomputes_next_pose_connection(self):
  rows=server.validate(self.draft)['timelines']['point_1'];cat=server.Catalog()
  pair=next((a,b) for a,b in zip(rows,rows[1:]) if cat.assets[a['action']]['frames']==1 and cat.assets[b['action']]['frames']==1 and b['recommended_transition_s']>.5)
  a,b=pair;changed=next(x for x in self.draft['points']['point_1']['actions'] if x['id']==a['id']);changed['action']=b['action']
  after=next(x for x in server.validate(self.draft)['timelines']['point_1'] if x['id']==b['id'])
  self.assertEqual(after['recommended_transition_s'],.5)
 def test_baseline_preserved(self):self.assertTrue(server.validate(self.draft)['ok'])
if __name__=='__main__':unittest.main()
