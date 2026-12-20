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
