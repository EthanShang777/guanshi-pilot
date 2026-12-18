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

    def test_exact_version_receipts(self):
        p={'entries':[dict(entry='001697',version='a'),dict(entry='001698',version='b')]}
        self.assertEqual(accepted_names(p,{'receipts/001697-a.json','receipts/001698-other.json'}),{'001697'})

if __name__ == '__main__':
    unittest.main()
