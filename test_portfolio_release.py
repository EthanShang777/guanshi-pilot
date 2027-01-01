from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from history_worker import portfolio_release as release
from history_queue import digest_bytes
from institution_evidence import SEED, compile_evidence


class PortfolioRelease(TestCase):
    def test_requires_one_public_append_and_no_other_changes(self):
        company = 'a'*24
        fact = dict(kind='portfolio',institution='甲投资',asOf='2025-02-01',
                    observedOn='2026-01-01',source='https://m.pedaily.cn/vc/vc/1234.html',companyId=company)
        row, = compile_evidence([fact])
        key, _, firm = row[:3]
        paths = [f'records/company-aa.json:{company}',f'records/institution-{firm[:2]}.json:{firm}']
        proof = dict(files={str(SEED):[]},batches=[1],web=dict.fromkeys(paths,'c'*64),
                     browser=[{},{}],replay=release.REPLAY,
                     perBatchProof={'1':dict(replay=release.REPLAY)},
                     perBatch={'1':dict(institutionKeys=[firm],records=paths)},
                     checks=[dict(template='institution_facts',key=firm,before={},after={key:'d'*64}),
                             dict(template='institution_schema')])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/SEED).parent.mkdir()
            (root/SEED).write_bytes(b'[]')
            (root/'blobs').mkdir()
            def run(entry, facts=None):
                body = json.dumps([fact] if facts is None else facts).encode()
                version = digest_bytes(body)
                (root/'blobs'/version).write_bytes(body)
                files = {str(SEED):[digest_bytes(b'[]'), version]}
                with patch.object(release,'compile_plan',return_value=(files,[],{},[])):
                    return release.eligible(root,root,[entry])
            self.assertTrue(run(proof))
            self.assertFalse(run(proof, []))
            self.assertFalse(run(proof, [fact,fact]))
            self.assertFalse(run(proof,[dict(fact,source='https://example.org/other')]))
            self.assertFalse(run(dict(proof,replay=dict(release.REPLAY,eventInserts=1))))
            self.assertFalse(run(dict(proof,files={'historical-financing/other.csv':[]})))
            altered=deepcopy(proof)
            altered['checks'][0]['before']={'prior':'e'*64}
            self.assertFalse(run(altered))
            self.assertFalse(release.eligible(root,root,[proof,proof]))
            (root/SEED).write_bytes(b'[ ]')
            self.assertFalse(run(proof))
