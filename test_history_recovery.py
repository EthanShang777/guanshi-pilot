import copy
import json
import unittest
from history_recovery import original_eligible, accepted_names

class RecoveryGateTests(unittest.TestCase):
    def setUp(self):
        self.run=dict(path='.github/workflows/daily.yml',head_branch='main',status='completed',run_attempt=1)
        self.steps={k:'success' for k in (
            'Freeze the scheduled history queue','Precheck frozen history and stage reviewed data',
            'Sync reviewed historical financing batches','Deploy published pages')}
        self.steps['Read back frozen history from D1 and Pages']='failure'

    def test_requires_original_write_and_deployment(self):
        self.assertTrue(original_eligible(self.run,self.steps))
        for step in ('Sync reviewed historical financing batches','Deploy published pages','Precheck frozen history and stage reviewed data'):
            modified=self.steps|{step:'skipped'}
            self.assertFalse(original_eligible(self.run,modified))
        self.assertFalse(original_eligible(self.run|{'run_attempt':2},self.steps))
        self.assertFalse(original_eligible(self.run|{'head_branch':'other'},self.steps))

    def test_no_recovery_for_unrelated_failure(self):
        steps=self.steps|{'Read back frozen history from D1 and Pages':'success','Verify the deployed website at three widths':'failure'}
        self.assertFalse(original_eligible(self.run,steps))

    def test_readonly_synced_release_needs_all_guards(self):
        steps=self.steps.copy()
        for k in ('Verify saved ledger and original pending history',
                  'Verify previously synchronized history without writes',
                  'Publish full D1 financing snapshot','Check company and sector coverage before upload'):
            steps[k]='success'
        for k in ('Sync reviewed historical financing batches','Fetch ChinaVenture and supplemental disclosures',
                  'Sync changed disclosures to financing master','Save ledger and pages'):
            steps[k]='skipped'
        self.assertTrue(original_eligible(self.run,steps))
        for k in steps:
            self.assertFalse(original_eligible(self.run,{n:v for n,v in steps.items() if n!=k}),k)

    def test_recovery_pins_deployed_artifact(self):
        from history_recovery import recovery_pointer
        plan=dict(snapshot='f'*40,entries=[{},{}])
        verified=dict(run=10,manifestSha256='a'*64)
        origin=dict(pagesRun='8',pagesHead='b'*40)
        result=recovery_pointer(plan,verified,origin)
        self.assertEqual((result['source'],result['recheck'],result['versions']),(8,10,2))
        for bad in (dict(pagesRun=''),dict(pagesHead='unknown')):
            with self.assertRaises(ValueError):recovery_pointer(plan,verified,origin|bad)

    def test_exact_version_receipts(self):
        p={'entries':[dict(entry='001697',version='a'),dict(entry='001698',version='b')]}
        self.assertEqual(accepted_names(p,{'receipts/001697-a.json','receipts/001698-other.json'}),{'001697'})

if __name__ == '__main__':
    unittest.main()
