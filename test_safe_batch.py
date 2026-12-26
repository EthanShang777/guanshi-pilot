"""Synthetic Pages trees. Use the real projection, financing and coverage gates."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import safe_batch as batch
import publication_guard as guard
from industry_v2 import level_receipt

A,B,C,D = ['aa'+str(i)*22 for i in range(4)]
URL = 'https://m.pedaily.cn/vc/company/706042.html'
TITLE = '台式扫描电子显微镜制造商'


def put(folder, name, obj):
    (folder/'records'/(name+'.json')).write_text(json.dumps(obj))


def get(folder, name):
    return guard.read(folder/'records'/(name+'.json'))


class BatchFixture(TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.old,self.new,self.out = [tmp/k for k in ('old','new','out')]
        data = {'ledger.json':{'events':[]},'daily-profile-review.json':{},
                'issuer-reviews.json':[], 'company-classifications.json':{},
                'company-archive-groups.json':[]}
        orig = Path.read_bytes
        self.enterContext(patch.object(Path,'read_bytes',lambda p:
            json.dumps(data[p.name]).encode() if p.name in data and not p.is_relative_to(tmp) else orig(p)))
        self.enterContext(patch('record_identity.reviewed_rules',return_value={'version':20}))
        self.enterContext(patch('business_queue.cohort',return_value={C}))
        self.enterContext(patch('publication_guard.print',create=True))
        self.state = dict(companies={},primaryReviewPending=[],subsectorChecks={},issuerChecks={},
            profileChecks={URL:dict(id=C,legal='测试仪器有限公司',fact=dict(url=URL,headline=TITLE,
                objects=[],row='b'*64))})
        for folder,run in ((self.old,'1'),(self.new,'2')):
            (folder/'records').mkdir(parents=True)
            (folder/'index.html').write_text(run)
            rows = {k:dict(name=name,events=[]) for k,name in zip((A,B,C,D),
                    ('测试第一有限公司','测试第二有限公司','测试仪器有限公司','测试第四有限公司'))}
            overview = {k:dict(events=[]) for k in rows}
            if folder == self.new:
                rows[B]['registeredName']=rows[A]['name']
                overview[C]['intro']=dict(title=TITLE,url=URL)
            else:
                overview[A]['intro']=dict(title='保留原文',url='https://example.org/old')
            inv = {k:['unknown','x'] for k in rows}
            tax = {'rows':{'unknown':{'x':['x','','']}}}
            primary = {k:['unknown','','','',''] for k in rows}
            levels = level_receipt(inv,tax,{k:('unknown','','') for k in rows})
            for name,obj in {
                'company-aa':rows,'company-overview-aa':overview,'answer-briefs':{},
                'identity':dict(company={},deal={}), 'manifest':dict(companies=4,years=[]),
                'recent-company-evidence':dict(facts={}), 'financing-profiles':{},
                'recent-financing-company-audit':dict(run=run,companies=0,items={},events=0,linkageErrors=0,
                    completeness=dict(items={},events=0,queue=[],missing=dict(industry=0,secondary=0,tertiary=0))),
                'company-coverage':dict(run=run,companies=4,publicationGuard=1,introduced=1,
                    status=dict(headline=1,missing=3),businessQueue=dict(covered=int(run=='2'),total=1)),
                'classification-levels':dict(levels,run=run),'primary-a':primary,
                'primary-index':dict(lookup=dict.fromkeys(rows,0),paths=[primary[A]]),
                'industry-taxonomy':tax,'answer-companies':[]
            }.items():
                put(folder,name,obj)
            for prefix in '0123456789abcdef':
                put(folder,'industry-company-'+prefix,inv if prefix=='a' else {})
        put(self.old,'publication-coverage',guard.snapshot(self.old/'records','1'))
        self.pin = batch.fingerprint(self.old)

    def stage(self):
        return batch.stage(self.old,self.new,self.out,self.state,self.pin,'3')

    def change(self,folder,name,fn):
        obj=get(folder,name)
        fn(obj)
        put(folder,name,obj)

    def blocked(self):
        with self.assertRaises(ValueError):
            self.stage()
        self.assertFalse(self.out.exists())


class Batch(BatchFixture):
    def test_isolated_same_shard(self):
        original = batch.fingerprint(self.new)
        report = self.stage()
        self.assertEqual(report['updated'],[C])
        self.assertEqual(report['held'],[A,B])
        self.assertEqual(batch.fingerprint(self.old),self.pin)
        self.assertEqual(batch.fingerprint(self.new),original)
        self.assertEqual((self.out/'index.html').read_text(),'1')
        self.assertEqual(get(self.out,'company-aa'),get(self.old,'company-aa'))
        overview = get(self.old,'company-overview-aa')
        overview[C] = get(self.new,'company-overview-aa')[C]
        self.assertEqual(get(self.out,'company-overview-aa'),overview)
        coverage = get(self.out,'publication-coverage')
        self.assertEqual((coverage['run'],coverage['cohort'],coverage['introduced']),('3',1,2))
        self.assertEqual(coverage['rows'][C][2],3)
        self.assertEqual(get(self.out,'company-coverage')['publicationGuard'],1)
        self.assertEqual(batch.fingerprint(self.out),report['output'])

    def test_stale_baseline(self):
        (self.old/'index.html').write_text('changed')
        self.blocked()

    def test_missing_safe_version(self):
        self.change(self.old,'company-aa',lambda rows:rows[B].update(registeredName=rows[A]['name']))
        self.pin = batch.fingerprint(self.old)
        self.blocked()

    def test_missing_proof(self):
        self.state['profileChecks'].clear()
        self.blocked()

    def test_shared_event_across_snapshots(self):
        for folder in (self.old,self.new):
            self.change(folder,'company-aa',lambda rows:rows[C].update(events=[['deal.html?id=e']]))
        self.change(self.old,'company-aa',lambda rows:rows[A].update(events=[['deal.html?id=e']]))
        self.pin=batch.fingerprint(self.old)
        self.blocked()

    def test_mixed_errors(self):
        put(self.new,'deal-aa',{A:dict(key=A,stage='A轮',company='甲',day='',amount='',investors=[],companyHref='')})
        self.blocked()

    def test_changed_actor(self):
        self.change(self.new,'company-aa',lambda rows:rows[C].update(name='其他企业'))
        self.blocked()

    def test_redirect_drift(self):
        self.change(self.new,'identity',lambda obj:obj['company'].update({D:C}))
        self.blocked()

    def test_existing_output(self):
        self.out.mkdir()
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual(list(self.out.iterdir()),[])

    def test_overlapping_source(self):
        self.change(self.new,'company-aa',lambda rows:rows[A].update(sources=[URL]))
        self.blocked()

    def test_candidate_text_must_match_evidence(self):
        self.change(self.new,'company-overview-aa',lambda views:views[C]['intro'].update(title='未经确认'))
        self.blocked()

    def test_held_peer(self):
        self.change(self.new,'company-overview-aa',lambda views:views[B].update(peers=[dict(id=C)]))
        self.blocked()

    def test_unrelated_candidate_loss_is_not_copied(self):
        self.change(self.new,'company-aa',lambda rows:rows[D].update(name='另一名称'))
        self.stage()
        self.assertEqual(get(self.out,'company-aa')[D],get(self.old,'company-aa')[D])

    def test_old_receipt_mismatch(self):
        self.change(self.old,'publication-coverage',lambda data:data['rows'][A].__setitem__(2,0))
        self.pin=batch.fingerprint(self.old)
        self.blocked()

    def test_same_score_substitution(self):
        original=batch.apply_batch
        def mutate(root,*args):
            original(root,*args)
            self.change(root.parent,'company-overview-aa',lambda data:data[A]['intro'].update(title='替换原文'))
        with patch.object(batch,'apply_batch',mutate):
            self.blocked()

    def test_changed_input_during_build(self):
        original=batch.apply_batch
        def mutate(root,*args):
            original(root,*args)
            (self.new/'index.html').write_text('changed')
        with patch.object(batch,'apply_batch',mutate):
            self.blocked()

    def test_final_gate_rejects_new_errors(self):
        original=batch.inspect
        def final(root):
            data,finance=original(root)
            if data['run']=='3':
                finance['errors']=[['issuer_timeline',A]]
            return data,finance
        with patch.object(batch,'inspect',final):
            self.blocked()

    def test_ordinary_release_not_eligible(self):
        self.change(self.new,'company-aa',lambda rows:rows[B].pop('registeredName'))
        self.blocked()

    def test_symlink_not_followed(self):
        (self.new/'linked').symlink_to(self.old/'index.html')
        self.blocked()

    def test_no_unrelated_files_can_change(self):
        original=batch.apply_batch
        def mutate(root,*args):
            original(root,*args)
            (root.parent/'index.html').write_text('changed')
        with patch.object(batch,'apply_batch',mutate):
            self.blocked()

    def test_credit_split_and_terms(self):
        def credit(rows):
            rows[B].pop('registeredName')
            for k in (A,B):
                rows[k]['registration']=dict(creditCode='A'*18)
        self.change(self.new,'company-aa',credit)
        terms=['测试仪器设计']
        self.state['profileChecks'][URL]['fact'].update(headline='',objects=terms)
        self.change(self.new,'company-overview-aa',lambda views:views[C].update(intro=dict(terms=terms,url=URL)))
        result=self.stage()
        self.assertEqual(result['held'],[A,B])
        self.assertEqual(get(self.out,'publication-coverage')['rows'][C][2],2)
