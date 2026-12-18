import unittest,json
from pathlib import Path
from record_identity import reconcile_disclosures,stable_id
class ArchiveSourceTest(unittest.TestCase):
 def test_original(self):
  group=next(g for g in json.loads(Path('company-archive-groups.json').read_text()) if g['canonical']=='4812fb36c3c2fbaf6c94c7e5')
  pair=group['matchingRecords'][0]
  self.assertEqual(pair['otherSignature'],['2026-12-07','PRE-A轮',''])
  self.assertEqual(pair['other'],stable_id('event','cv:flash:90335'))
  r=dict(event_id='cv:flash:90335',company_id='x',date='2026-12-07',date_key='2026-12-07',round='PRE-A轮',amount='',sources_json=json.dumps([pair['otherSource']]),investors_json='[]',company_name='开物纪')
  p=dict(r,event_id='primary',date='2026-07-09',round='Pre-A轮',amount='约1亿美元')
  g=dict(group,canonical=stable_id('company','x'),matchingRecords=[dict(pair,primary=stable_id('event','primary'))])
  for diff in [dict(sources_json='[]'),dict(amount='约2亿美元'),dict(round='B轮'),dict(date='2026-12-08')]:
   with self.assertRaises(ValueError):reconcile_disclosures({'primary':p,r['event_id']:r|diff},[g])
  self.assertTrue(reconcile_disclosures({'primary':p,r['event_id']:r},[g]))
  self.assertTrue(reconcile_disclosures({'primary':p,r['event_id']:r|dict(amount='近1亿美元')},[g]))
  with self.assertRaises(ValueError):reconcile_disclosures({'primary':p,r['event_id']:r|dict(amount='近1亿美元',sources_json='[]')},[g])
