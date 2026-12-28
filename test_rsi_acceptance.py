import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import fast_views
import rsi_acceptance as audit
import rsi_delivery as delivery

encode = fast_views.encode


class Directory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        rec = self.root/'records'
        rec.mkdir()
        self.out = self.root/'delivery'
        self.out.mkdir()
        self.lookup = rec/'company-lookup.json'
        self.lookup.write_bytes(encode([[chr(0x5000+i), ['甲']] for i in range(256)]))
        (rec/'manifest.json').write_bytes(encode(dict(companies=256)))
        self.index = fast_views.directory(rec,self.out)
        (self.root/'companies.html').write_bytes(b'window.guanshiNames='+encode(self.index)+b';')
        self.shard = self.out/'directory-9.json'

    def test_bad_and_missing_then_no_more_writes(self):
        raw = self.shard.read_bytes()
        self.shard.write_bytes(b'broken')
        (self.out/'directory-20.json').unlink()
        self.assertEqual(delivery.reconcile(self.root)['repaired'],['directory-9.json','directory-20.json'])
        self.assertEqual(raw,self.shard.read_bytes())
        with patch('rsi_delivery.replace_one',side_effect=AssertionError):
            self.assertEqual(delivery.reconcile(self.root)['repaired'],[])

    def test_never_change_target_after_input_drift(self):
        self.shard.write_bytes(b'broken')
        rows = json.loads(self.lookup.read_bytes())
        rows[0][0] = '乙'
        self.lookup.write_bytes(encode(rows))
        with self.assertRaisesRegex(ValueError,'disagrees'):
            delivery.reconcile(self.root)
        self.assertEqual(self.shard.read_bytes(),b'broken')

    def test_no_links(self):
        self.shard.unlink()
        self.shard.symlink_to(self.lookup)
        with self.assertRaisesRegex(ValueError,'shard type'):
            delivery.reconcile(self.root)

    def test_check_actually_rereads_after_repair(self):
        self.shard.write_bytes(b'broken')
        with patch('rsi_delivery.replace_one'), self.assertRaisesRegex(ValueError,'recheck failed'):
            delivery.reconcile(self.root)

    def test_fixed_records_and_corrupted_backlinks(self):
        run='101'
        data={delivery.MARK:encode(dict(run=run,publicationGuard=1,companies=3)),
              'companies.html':(self.root/'companies.html').read_bytes(),
              'records/manifest.json':encode(dict(companies=3)),
              'records/publication-coverage.json':encode(dict(run=run,rows={k:[2,2,2] for k in delivery.EVENTS})),
              'records/recent-financing-company-audit.json':encode(dict(run=run,companies=0,linkageErrors=0,items={},events=0)),
              'records/website-progress.json':encode(dict(run=run,verified=2))}
        for key in delivery.CHUNKS:
            data[key]=(self.root/key).read_bytes()
        for key,eid in delivery.EVENTS.items():
            data['records/company-'+key[:2]+'.json']=encode({key:dict(name='ok',events=[['deal.html?id='+eid]])})
        href='company.html?id='+delivery.COMPANY
        data['records/deal-83.json']=encode({delivery.DEAL:dict(key=delivery.DEAL,companyHref=href,
                                            parties=[['x','institution.html?id='+delivery.FUND]])})
        data['records/institution-67.json']=encode({delivery.FUND:dict(events=[['deal.html?id='+delivery.DEAL]+['']*6+[href]])})
        expected=delivery.online(run,get=data.__getitem__)
        self.assertEqual(expected['fixedRecords'],5)
        with self.assertRaises(ValueError):
            delivery.online('102',get=data.__getitem__)
        for key,obj in [('records/institution-67.json',{delivery.FUND:dict(events=[])}),
                        ('records/website-progress.json',dict(run='102',verified=2)),
                        ('records/website-progress.json',dict(run=run,verified=3)),
                        (delivery.CHUNKS[0],dict(revision='bad',data=[]))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                delivery.online(run,expected,get={**data,key:encode(obj)}.__getitem__)
        marks=iter([data[delivery.MARK],b'{}'])
        with self.assertRaisesRegex(ValueError,'changed during'):
            delivery.online(run,get=lambda k: next(marks) if k==delivery.MARK else data[k])

    def test_bounded_get_recovery(self):
        v=iter([False,False,True])
        def step():
            delivery.need(next(v),'transient')
            return 1
        sleeps=[]
        self.assertEqual(delivery.retry(step,sleeps.append)['result'],1)
        self.assertEqual(sleeps,[8,24])
        with self.assertRaises(ValueError):
            delivery.retry(lambda: delivery.need(False,'persistent'),sleeps.append)
        self.assertEqual(sleeps,[8,24]*2)


class Receipts(unittest.TestCase):
    def setUp(self):
        self.key='a'*24
        self.origin=dict(run='10',rows={self.key:[1,2,3]},products=[],productSources=[],websites=[])
        self.end=dict(self.origin,run='11',rows={self.key:[3,3,3]},sourceHash='a'*64)
        self.raw={'publication-report.json':encode(dict(status='published',snapshotRun='10',
                          expectedSourceHash='a'*64,confirmedSourceHash='a'*64)),
                  'efficiency-before.json':encode(self.origin),'efficiency-after.json':encode(self.end)}

    def test_rebuild_from_pair_preserves_old(self):
        self.raw['efficiency.json']=b'bad'
        result=audit.classification(self.raw)
        self.assertIn('rebuilt',result['status'])
        self.assertEqual(result['measurement']['newComplete'],1)
        self.assertEqual(self.raw['efficiency.json'],b'bad')
        self.raw['efficiency.json']=encode(result['measurement'])
        self.assertEqual(audit.classification(self.raw)['status'],'matched')

    def test_missing_frozen_input(self):
        del self.raw['efficiency-before.json']
        with self.assertRaises(KeyError):
            audit.classification(self.raw)

    def test_stale_source_changed_scope_or_degradation(self):
        for patchdata in [dict(sourceHash='b'*64),dict(rows={'c'*24:[3,3,3]}),dict(rows={self.key:[0,3,3]})]:
            self.raw['efficiency-after.json']=encode(dict(self.end,**patchdata))
            with self.assertRaises(ValueError):
                audit.classification(self.raw)

    def test_artifact_invalid_or_expired(self):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            z.writestr('../efficiency.json',b'{}')
        contents=stream.getvalue()
        item=dict(size_in_bytes=len(contents),digest='sha256:'+delivery.digest(contents),id=1,name='A',expired=True)
        with self.assertRaises(ValueError):
            audit.find({},[item],'A')
        with patch('rsi_acceptance.request',return_value=contents):
            with self.assertRaisesRegex(ValueError,'unexpected file'):
                audit.files(item,{'efficiency.json'})
            with self.assertRaisesRegex(ValueError,'digest'):
                audit.files(dict(item,digest='bad'),{'efficiency.json'})

    def test_bad_coverage(self):
        run=dict(run='11',companies=10)
        proof=dict(run,checked=10,losses=[],reducedTotals={})
        audit.verify_preflight(proof,run)
        for update in [dict(losses=[1]),dict(reducedTotals={'x':1}),dict(run='10'),
                       dict(companies=9),dict(financing={'errors':['a']})]:
            with self.assertRaises(ValueError):
                audit.verify_preflight(dict(proof,**update),run)

    def test_wrong_repository_or_failed_source(self):
        meta=dict(id=44,path='.github/workflows/daily.yml',head_branch='main',
                  head_repository={'full_name':audit.REPO},status='completed',conclusion='success')
        for p in [dict(head_branch='test'),dict(head_repository={'full_name':'other'}),
                  dict(conclusion='failure'),dict(status='queued'),dict(id=45)]:
            with patch('rsi_acceptance.api',return_value=dict(meta,**p)), self.assertRaises(ValueError):
                audit.details('44','daily.yml')

    def test_sole_publisher_and_workflow_order(self):
        base=Path('.github/workflows')
        daily=(base/'daily.yml').read_text()
        steps=['python3 publication_guard.py','rsi_delivery.py prepare','actions/upload-pages-artifact@',
               'actions/deploy-pages@','node site_acceptance.cjs','rsi_delivery.py confirm']
        self.assertEqual(steps,sorted(steps,key=daily.index))
        workflow=(base/'rsi-acceptance.yml').read_text()
        self.assertIn('workflow_run:',workflow)
        self.assertIn('schedule:',workflow)
        self.assertIn('persist-credentials: false',workflow)
        self.assertNotRegex(workflow,r'(?i)secrets\.|:\s*write\b|dispatches|deploy-pages|gh workflow run')
        self.assertNotIn('rsi_delivery.py',daily.split('\n  issuer-batch:')[1])
