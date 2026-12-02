import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from company_names import refresh_snapshot


class NameProjectionTests(unittest.TestCase):
    def test_evidence_only_update_and_legacy_financing_alias(self):
        key = 'ab' * 12
        href = 'company.html?id=' + key
        label = dict(name='品牌', registeredName='法人全称', aliases=[], sources=['https://issuer.example/brand'])
        row = dict(name='品牌', registeredName='法人全称', aliases=[], formerNames=[], nameSources=[])
        event = ['event', '品牌', [], '', '', '', '', [], '', '', '', href, []]
        with tempfile.TemporaryDirectory() as folder, patch('company_names.reviewed_names', return_value={key: label}):
            records = Path(folder)
            for filename, data in {
                'company-ab': {key: row}, 'manifest': {'years': ['2026']},
                'company-lookup': [], 'search-2026': [event],
            }.items():
                (records / (filename + '.json')).write_text(json.dumps(data))
            refresh_snapshot(records)
            self.assertEqual(json.loads((records / 'company-ab.json').read_bytes())[key]['nameSources'], label['sources'])
            index = records / 'search-2026.json'
            self.assertEqual(json.loads(index.read_bytes())[0][2], ['法人全称'])
            saved = index.read_bytes()
            refresh_snapshot(records)
            self.assertEqual(index.read_bytes(), saved)
