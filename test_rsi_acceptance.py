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
        sleeps.clear()
        v=iter([False]*4+[True])
        self.assertEqual(delivery.retry(step,sleeps.append,delays=(0,8,24,45,75))['result'],1)
        self.assertEqual(sleeps,[8,24,45,75])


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

    def test_empty_calibration_has_no_company_attribution(self):
        sample=dict(run=None,attempted={},followup={})
        self.raw['coverage-sample.json']=encode(sample)
        self.raw['report.json']=encode(dict(batchMode='quality_calibration',attempted=32))
        report=audit.classification(self.raw)['measurement']
        self.assertNotIn('productCheckedIds',report['activity'])
        self.assertEqual(report['net'],1)
        for bad in [dict(sample,run='9'),dict(sample,attempted={self.key:['reserved',[1,2,3]]})]:
            self.raw['coverage-sample.json']=encode(bad)
            with self.assertRaises(ValueError):
                audit.classification(self.raw)
        self.raw['coverage-sample.json']=encode(sample)
        self.raw['report.json']=encode(dict(batchMode='normal',attempted=32))
        with self.assertRaises(ValueError):
            audit.classification(self.raw)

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
                  dict(status='queued'),dict(id=45)]:
            with patch('rsi_acceptance.api',return_value=dict(meta,**p)), self.assertRaises(ValueError):
                audit.details('44','daily.yml')

    def test_terminal_failure_and_non_delivery(self):
        meta=dict(id=44,path='.github/workflows/daily.yml',head_branch='main',run_attempt=1,
                  head_repository={'full_name':audit.REPO},status='completed',conclusion='failure')
        jobs=dict(jobs=[dict(id=555,steps=[dict(number=22,conclusion='failure')])])
        with patch('rsi_acceptance.api',side_effect=[meta,jobs]), self.assertRaisesRegex(
                audit.SourceFailure,'job 555 step 22'):
            delivery.retry(lambda: audit.observe(audit.DAILY,'44'),self.fail)
        with patch('rsi_acceptance.audit_class',return_value=[]):
            self.assertIn('no new',audit.observe(audit.CLASSIFY,'44')['scope'])
        for state in ('saved_not_confirmed','publication_requested','unlock_blocked','unknown'):
            with self.assertRaises(ValueError):
                audit.classification({'publication-report.json':encode(dict(status=state))})
        self.assertEqual(audit.classification({'publication-report.json':encode(
            dict(status='checkpointed'))})['status'],'checkpointed')

    def test_pinned_artifact_verified_and_negative_replay(self):
        live = dict(run='44',companies=3)
        proof = dict(live,baseline='40',checked=3,losses=[],reducedTotals={})
        daily = Path('.github/workflows/daily.yml').read_text()
        steps = [dict(name=line.strip()[8:],conclusion='success') for line in daily.splitlines()
                 if line.strip().startswith('- name: ') and 'Retry Pages' not in line and 'Allow time' not in line]
        jobs=[dict(name='update',conclusion='success',steps=steps)]
        meta=dict(run_attempt=1,head_sha='a'*40,id=44)
        arts=[dict(id=i,name=n,expired=False,size_in_bytes=1,digest='sha256:'+'b'*64,workflow_run=meta)
              for i,n in enumerate(['github-pages','coverage-preflight-1','rsi-delivery-1'])]
        stamp=dict(revision=meta['head_sha'],attempt='1')
        before=dict(stamp,expected=live,directory=dict(checked=256,repaired=[]))
        def check(after):
            packs=[{'coverage-preflight.json':encode(proof)},
                   {'prepare.json':encode(before),'confirm.json':encode(after)}]
            with patch('rsi_acceptance.details',return_value=(meta,jobs,arts)), patch(
                    'rsi_acceptance.files',side_effect=packs):
                return audit.audit_page(live)
        good=dict(stamp,result=live)
        self.assertEqual(check(good)['verification'],'pinned delivery')
        for patchdata in [dict(result=dict(live,run='45')),dict(attempt='2'),dict(revision='d'*40)]:
            with self.assertRaisesRegex(ValueError,'deployed evidence'):
                check(dict(good,**patchdata))

    def test_backstop_does_not_cherry_pick_green_runs(self):
        rows=[dict(id=3,conclusion='skipped'),dict(id=2,conclusion='failure'),dict(id=1,conclusion='success')]
        with patch('rsi_acceptance.api',return_value=dict(workflow_runs=rows)), patch(
                'rsi_acceptance.observe',side_effect=audit.SourceFailure('upstream')) as audit_run:
            with self.assertRaises(audit.SourceFailure):
                audit.latest_classification()
            audit_run.assert_called_once_with(audit.CLASSIFY,'2')

    def test_mixed_history_not_accepted(self):
        steps={'Check company and sector coverage before upload':'success'}
        self.assertEqual(audit.milestones(steps)['historyReadback'],'not attested')
        self.assertEqual(audit.milestones(steps)['syncStep'],'skipped')
        steps['Read back frozen history from D1 and Pages']='success'
        with self.assertRaisesRegex(ValueError,'partial history'):
            audit.milestones(steps)
        steps.update({'Read back frozen history in Chrome':'success',
                      'Acknowledge verified history versions':'success',
                      'Publish full D1 financing snapshot':'success'})
        self.assertEqual(audit.milestones(steps)['historyReadback'],'workflow verified')

    def test_same_incident_on_retry_not_next_run(self):
        keys=[]
        for rid,attempt in [(44,1),(44,2),(45,1)]:
            meta=dict(id=rid,path='.github/workflows/daily.yml',head_branch='main',run_attempt=attempt,
                      head_repository={'full_name':audit.REPO},status='completed',conclusion='failure')
            jobs=dict(jobs=[dict(id=555,steps=[dict(name='Prepare',number=22,conclusion='failure')])])
            with patch('rsi_acceptance.api',side_effect=[meta,jobs]), self.assertRaises(audit.SourceFailure) as f:
                audit.details(str(rid),audit.DAILY)
            keys.append(f.exception.incident['key'])
        self.assertEqual(keys[0],keys[1])
        self.assertNotEqual(keys[0],keys[2])

    def test_bot_publication_waits_for_its_own_readback(self):
        pending=dict(id=45,path='.github/workflows/daily.yml',head_repository={'full_name':audit.REPO},
                     head_branch='main',status='in_progress')
        batch=dict(batches=[dict(measurement=dict(run='45',companies=9,complete=6))])
        page=dict(scope='live',live=dict(run='45',companies=9,complete=6,fixedRecords=5),
                  workflow=dict(verification='pinned delivery',pagesArtifact=123))
        delays=[]
        with patch('rsi_acceptance.api',side_effect=[pending,dict(pending,status='completed')]), patch(
                'rsi_acceptance.observe',return_value=page) as verify:
            self.assertEqual(audit.follow_publication(batch,sleep=delays.append)['pagesArtifact'],123)
            verify.assert_called_once_with(audit.DAILY,'45')
        self.assertEqual(delays,[10])
        with patch('rsi_acceptance.api',return_value=pending),self.assertRaises(RuntimeError):
            audit.follow_publication(batch,sleep=lambda x:None)
        with patch('rsi_acceptance.api',return_value=dict(pending,head_branch='other')),self.assertRaises(ValueError):
            audit.follow_publication(batch)
        with patch('rsi_acceptance.api',side_effect=AssertionError):
            self.assertEqual(audit.follow_publication(batch,page)['scope'],'live')
            page['live']['complete']=7
            with self.assertRaisesRegex(ValueError,'totals disagree'):
                audit.follow_publication(batch,page)

    def test_restore_only_expected_regular_files(self):
        import tarfile
        def bundle(files):
            stream=io.BytesIO()
            with tarfile.open(fileobj=stream,mode='w') as t:
                for name in files:
                    item=tarfile.TarInfo(name)
                    item.size=2
                    if name=='link':
                        item.type=tarfile.SYMTYPE
                    t.addfile(item,io.BytesIO(b'{}'))
            stream.seek(0)
            return stream
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'public'
            audit.restore_files(bundle(['./records/a','../bad','./unused']),root,{'records/a'})
            self.assertEqual((root/'records/a').read_bytes(),b'{}')
            self.assertFalse((Path(folder)/'bad').exists())
            self.assertFalse((root/'unused').exists())
            for names in (['records/a','./records/a'],['./other'],['link']):
                with self.assertRaises(ValueError):
                    audit.restore_files(bundle(names),root,{'records/a','link'})

    def test_sole_publisher_and_workflow_order(self):
        base=Path('.github/workflows')
        daily=(base/'daily.yml').read_text()
        pin = delivery.digest((base/'daily.yml').read_bytes())
        self.assertIn("DAILY_HASH='"+pin+"'",Path('cloud-watch/watch.py').read_text())
        steps=['python3 publication_guard.py' ,'rsi_delivery.py prepare','actions/upload-pages-artifact@',
               'actions/deploy-pages@','node site_acceptance.cjs','rsi_delivery.py confirm']
        self.assertEqual(steps,sorted(steps,key=daily.index))
        workflow=(base/'rsi-acceptance.yml').read_text()
        self.assertIn('workflow_run:',workflow)
        for src in [audit.DAILY,audit.CLASSIFY]:
            self.assertIn("'"+(base/src).read_text().splitlines()[0].removeprefix('name: ')+"'",workflow)
        self.assertIn("'17 */4 * * *'",workflow)
        self.assertIn('schedule:',workflow)
        self.assertIn('persist-credentials: false',workflow)
        self.assertNotRegex(workflow,r'(?i)secrets\.|:\s*write\b|dispatches|deploy-pages|gh workflow run')
        self.assertNotIn('rsi_delivery.py',daily.split('\n  issuer-batch:')[1])
