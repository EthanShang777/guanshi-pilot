import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from classification_saved import checked_result,source_hash,DATA


class SavedOnly(unittest.TestCase):
    def test_pinned_evidence(self):
        with TemporaryDirectory() as name:
            root=Path(name)
            state=root/'company-classification-state/classification-state.json'
            state.parent.mkdir()
            state.write_bytes(b'{}')
            current=root/'latest'
            current.write_bytes(b'{}')
            folder=root/'company-classification'
            folder.mkdir()
            (folder/DATA).write_bytes(b'{}')
            profile=folder/'profile-report.json'
            profile.write_text(json.dumps(dict(run='12',verifyOnly=False)))
            pub=folder/'publication-report.json'
            pub.write_text(json.dumps(dict(status='checkpointed',expectedSourceHash=source_hash({}))))
            def read():
                return checked_result(root,current,'12')
            self.assertEqual(read(),b'{}')
            for p in (current,profile,pub,folder/DATA):
                original=p.read_bytes()
                p.write_bytes(b'{"run":"17"}')
                with self.assertRaises(ValueError):
                    read()
                p.write_bytes(original)

    def test_fixed_review_requires_exact_plan_and_output(self):
        with TemporaryDirectory() as name:
            root=Path(name)
            current=root/'company-classification-state/classification-state.json'
            current.parent.mkdir()
            current.write_bytes(b'{}')
            folder=root/'company-classification'
            folder.mkdir()
            plan=json.loads(Path('classification-reviews/52677638007.json').read_bytes())
            key=plan['cases'][0]['id']
            value={'companies':{key:{}}}
            (folder/DATA).write_text(json.dumps(value))
            (folder/'publication-report.json').write_text(json.dumps(dict(
                status='checkpointed',expectedSourceHash=source_hash(value))))
            receipt=dict(run='123',kind='fixed-review',verifyOnly=False,sourceRun=52677638007,
                         outputHash=source_hash(value),planHash=source_hash(plan),newlyVerified=1,
                         updatedIds=[key],reviewed={key:'verified'})
            def check(**changes):
                (folder/'report.json').write_text(json.dumps(receipt|changes))
                return checked_result(root,current,'123')
            self.assertEqual(json.loads(check()),value)
            for change in (dict(run='124'),dict(verifyOnly=True),dict(kind='other'),
                           dict(updatedIds=[]),dict(reviewed={}),dict(outputHash=''),
                           dict(planHash=''),dict(sourceRun='../bad'),dict(newlyVerified=2)):
                with self.assertRaises(ValueError):
                    check(**change)
