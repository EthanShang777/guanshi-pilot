import base64
import json
import unittest
from review16 import LOCK, load, verify_history, products


class Review16(unittest.TestCase):
    def test_receipts(self):
        versions = load(LOCK)['history']
        def get(path):
            if '/refs/' in path:
                return {'object':{'sha':'tip'}}
            key = path.split('/')[-1][:6]
            body = dict(entry=key,version=versions[key],batches=[int(key)],status='accepted',
                        acceptedAt='2026-12-16',run=1)
            if key=='001671':
                body.update(change)
            return {'content':base64.b64encode(json.dumps(body).encode())}
        change = {}
        self.assertEqual(len(verify_history(versions,get)['receipts']),28)
        for change in [dict(status='queued'),dict(version='old'),dict(batches=[1655]),dict(entry='001670')]:
            with self.assertRaises(ValueError):
                verify_history(versions,get)

    def test_paths(self):
        rows=load(LOCK)['companies']
        self.assertEqual(len(rows),39)
        self.assertEqual(sum(len(c['products']) for c in rows.values()),42)
        spec=rows['59e8a21a50369b9ed14f1b61']['products']
        p=spec['6a30b1969fa782ff']
        self.assertEqual(p['urls'],['https://www.yunzhou-tech.com/info/368.html'])
        row=dict(products=[dict(p,pathVerified=True,factsVerified=True,evidenceRefs=['ref'])],
                 evidence=[dict(id='ref',url=p['urls'][0])])
        self.assertEqual(products(row),spec)
        row['evidence'][0]['url']+='?changed'
        self.assertNotEqual(products(row),spec)
        row['products'][0]['pathVerified']=False
        with self.assertRaises(ValueError):
            products(row)
