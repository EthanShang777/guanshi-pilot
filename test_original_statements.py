"""An investor/issuer business reference cannot promote an unverified product."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import company_enrichment as ce
from profile_sources import identity


class OriginalReview(TestCase):
    def setUp(self):
        self.key = key = '1'*24
        self.url = url = 'https://example.org/disclosure.pdf'
        self.legal = legal = '测试甲装备有限公司'
        co = dict(companyId=key, name='测试甲', rootId='industrial')
        cur = dict(co, status='identity_conflict', inputFingerprint='a'*64, checkedAt='2026-09-09T00:00:00Z',
                   reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。')
        self.row = dict(name=co['name'], registeredName=legal, primaryId=co['rootId'], sub='生产装备',
                        classification=cur, events=[['link','2024-12-16','A轮','',[],[url]]])
        self.task = dict(active=True, company=dict(co,id=key),status=cur['status'],
                         result=dict(cur, sourceAssessments=[dict(companyId=key,kind='third_party')]))
        self.entry = dict(legal=legal,title='研发和制造自动化生产设备',
                          references=[dict(url=url,digest='b'*64,context='c'*64,pages=[17,5])])
        self.entry['pin']=ce.original_review_pin(key,self.row,self.task,self.entry)
        self.state=dict(companies={key:self.task}, primaryReviewPending=[],issuerChecks={},
                        subsectorChecks={},profileChecks={})
        view=patch.object(ce,'original_reviews',return_value={key:self.entry})
        view.start()
        self.addCleanup(view.stop)
    def test_separate_issuer_statement_is_bound_to_existing_product_gap(self):
        k=self.key
        self.state['sourceDirectory']={'tickers':{k:'603001'}}
        z=dict(legal=self.legal,code='603001',productReview=ce.original_review_pin(k,self.row,self.task,{}),run='123')
        def allowed():
            return ce.product_gap_statement(k,self.state,self.row,z)
        self.assertTrue(allowed())
        for obj,change in [(self.task['result'],dict(products=[{}])),
                           (self.row['classification'],dict(checkedAt='changed')),
                           (self.task['result']['sourceAssessments'][0],dict(kind='official')),
                           (self.state['sourceDirectory']['tickers'],dict(peer='603001')),
                           (z,dict(direction='其他')), (self.row,dict(namesakes=['x']))]:
            with self.subTest(change=change),patch.dict(obj,change):
                self.assertFalse(allowed())


    def test_reference_reuse_never_promotes_product_or_changes_status(self):
        baseline=deepcopy(self.state)
        hits=list(ce.evidence(self.state,{self.key:self.row},isolated=set()))
        self.assertEqual(hits,[(self.key,'headline',dict(title=self.entry['title'],hash='b'*64,url=self.url+'#page=17'))])
        self.assertEqual(baseline,self.state)
        for state in [dict(primaryReviewPending=[self.key]),dict(deferredPublication={self.key:{}})]:
            hits=list(ce.evidence(dict(self.state,**state),{self.key:self.row},isolated=set()))
            self.assertFalse(any(reason=='headline' for k,reason,fact in hits))

    def test_changed_page_owner_or_product_holds_close_review(self):
        for obj, change in [
            (self.row,dict(registeredName='测试乙装备有限公司')), (self.row,dict(events=[])),
            (self.row,dict(namesakes=['other'])), (self.entry,dict(title='销售其他自动化生产设备')),
            (self.entry['references'][0],dict(pages=[18])),(self.entry['references'][0],dict(digest='f'*64)),
            (self.task,dict(quarantinedClassifications=['unresolved'])),(self.task,dict(profileHolds=['held'])),
            (self.task['result'],dict(products=[{}])),(self.task['result'],dict(checkedAt='changed')),
            (self.row['classification'],dict(usingLastVerified=True)),
            (self.task['result']['sourceAssessments'][0],dict(kind='official'))]:
            with self.subTest(change=change),patch.dict(obj,change):
                self.assertIsNone(ce.original_statement(self.key,self.row,self.task))
        self.assertIsNone(ce.original_statement('2'*24,self.row,self.task))

    def test_product_evidence_requires_copyright_and_matching_issuer(self):
        k=self.key
        row=self.row
        row['classification']['status']='queued'
        official='https://example.org/products/'
        owner='版权 '+self.legal
        t=self.task
        t['status']='multi_business'
        cur=t['result']
        cur.update(status=t['status'],products=[dict(factsVerified=True,pathVerified=True,rootId='industrial',evidenceRefs=['p'])],
                   evidence=[dict(id='p',url=official,quote='研发和制造自动化生产设备',sourceKind='official_product',
                                  subjectQuote=owner,contentHash='a'*64)],
                   sourceAssessments=[dict(kind='official',companyId=k,sourceUrl=official,url=official,
                                           method='copyright',ownerQuote=owner)])
        t['lastVerified']=deepcopy(cur)
        check=dict(code='300111',identity=identity(self.legal),
                   fact=dict(terms=['自动化生产设备'],url=ce.ISSUER.format('300111'),hash='b'*64))
        self.state.update(sourceDirectory=dict(tickers={k:check['code']}),issuerChecks={k:check})
        entry=dict(url=official,title=cur['evidence'][0]['quote'])
        entry['pin']=ce.product_statement_pin(k,row,t,check,entry)
        sources={check['fact']['url']:(None,check['fact']['terms'],'b'*64)}
        with patch.object(ce,'product_statements',return_value={k:entry}):
            def result():
                return ce.product_statement(k,row,self.state,sources)
            self.assertEqual(result()['url'],official)
            for obj,change in [(self.state['sourceDirectory']['tickers'],dict(peer='300111')),
                                (entry,dict(title='研发和制造其他自动化生产设备')),
                                (cur['evidence'][0],dict(subjectQuote='其他公司')),
                                (cur['products'][0],dict(evidenceRefs=['y'])),
                                (t,dict(lastVerified={})),(check['fact'],dict(hash='c'*64))]:
                with self.subTest(change=change),patch.dict(obj,change):
                    self.assertIsNone(result())

    def test_agreed_issuer_direction_and_statement_fail_closed(self):
        from profile_subsectors import validate,decide
        from profile_sources import SINA
        import json
        from hashlib import sha256
        k=self.key
        code='300001'
        legal=self.legal
        url=SINA.format(code)
        term='汽车用橡胶零部件'
        prev=dict(url=url,terms=[term],hash='d'*64)
        co=dict(name='测试甲',companyId=k,rootId='auto-mobility',originalDirection='汽车制造')
        row=dict(name=co['name'],primaryId=co['rootId'],sub=co['originalDirection'],registeredName=legal,
                 nameSources=['https://www.szse.cn/market/product/stock/list/index.html'],
                 classification=dict(co,status='fetch_error'))
        task=dict(active=True,company=dict(co,id=k),result=dict(row['classification']),status='fetch_error')
        state=dict(companies={k:task},sourceDirectory=dict(tickers={k:code}),
                   issuerChecks={k:dict(fact=prev,code=code,identity=identity(legal))})
        approval=dict(code=code,name=co['name'],legal=legal,root=co['rootId'],raw=co['originalDirection'],
                      original=prev['hash'],group='整车与零部件',direction=term,digest='b'*64,fieldPin='f'*64,
                      title='研发、生产和销售汽车用橡胶零部件',termsPin=sha256(json.dumps([term]).encode()).hexdigest())
        approval['pin']=ce.pair_pin(k,approval)
        with patch.object(ce,'paired_reviews',return_value={k:approval}):
            def view():
                return ce.paired_statement(k,state,row,{url:(None,[term],'d'*64)})
            self.assertEqual(view()['title'],approval['title'])
            detail=ce.pair_detail(k)
            validate(detail,k)
            with self.assertRaises(ValueError):
                validate(dict(detail,direction='汽车整车'),k)
            with patch('profile_subsectors.public_path',return_value=('auto-mobility','整车与零部件','')):
                def project(**kwargs):
                    return decide({k:co},{},{},{},{},{},set(),{},legal_names={k:legal},paired_details={k:detail},**kwargs)[0]
                self.assertEqual(project(),{k:detail})
                self.assertEqual(project(conflicts={k}),{})
            for obj,change in [(row,dict(nameSources=[])),(state['sourceDirectory']['tickers'],dict(other=code)),
                               (prev,dict(terms=['其他'])),(prev,dict(hash='e'*64)),(approval,dict(code='300111')),
                               (row,dict(sub='汽车后市场')),(task,dict(profileHolds=['hold']))]:
                with self.subTest(change=change),patch.dict(obj,change):
                    self.assertIsNone(view())
