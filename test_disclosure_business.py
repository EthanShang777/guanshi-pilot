import unittest
from copy import deepcopy
from unittest.mock import patch

import company_enrichment as ce
from profile_sources import identity


class FilingTests(unittest.TestCase):
    def setUp(self):
        self.key, spec=next((k,x) for k,x in ce.disclosure_reviews().items() if x[1]=='300024')
        k=self.key
        legal,code,url,digest,page,term,title,pin=spec
        company=dict(id=k,companyId=k,name='机器人')
        public=dict(companyId=k,name='机器人',status='fetch_error')
        source=ce.ISSUER.format(code)
        self.row=dict(name='机器人',registeredName=legal,classification=public,
                      nameSources=['https://www.szse.cn/market/product/stock/list/index.html'],
                      subsector={'url':source})
        self.state=dict(companies={k:dict(company=company,status='fetch_error',active=True,result=public)},
                        sourceDirectory={'tickers':{k:code}},profileChecks={},subsectorChecks={},
                        primaryReviewPending=[],issuerChecks={k:dict(code=code,identity=identity(legal),
                        fact=dict(url=source,hash='a'*64,terms=[term]))})
        self.expected=dict(title=title,url=url,hash=digest)

    def check(self,state=None,row=None,prior=None):
        return list(ce.evidence(state or self.state,{self.key:row or self.row},prior,isolated=set()))

    def test_exact_independent_review(self):
        result=[(self.key,'headline',self.expected)]
        self.assertEqual(self.check(),result)
        self.assertEqual(self.check(prior={self.key:self.expected}),result)
        self.assertNotEqual(self.check(prior={self.key:dict(title='other')}),result)
        for pos in (0,1,2,3,4,5,6,7):
            modified=deepcopy(ce.disclosure_reviews())
            entry=modified[self.key]
            entry[pos]=entry[pos]+1 if pos==4 else entry[pos]+'a'
            with patch.object(ce,'disclosure_reviews',return_value=modified):
                self.assertNotEqual(self.check(),result)

    def test_conflict_or_missing_exchange_proof(self):
        for change in [dict(nameSources=[]),dict(registeredName='另一家股份有限公司'),
                       dict(name='ST机器人'),dict(legalCandidates=['duplicate']),dict(subsector={})]:
            self.assertFalse(any(r[1]=='headline' for r in self.check(row=dict(self.row,**change))))
        for change in [dict(sourceDirectory={'tickers':{self.key:'300024','other':'300024'}}),
                       dict(primaryReviewPending=[self.key]),dict(deferredPublication={self.key:{}})]:
            self.assertFalse(any(r[1]=='headline' for r in self.check(state=dict(self.state,**change))))
        self.state['companies'][self.key]['result']['status']='identity_conflict'
        self.assertFalse(any(r[1]=='headline' for r in self.check()))

    def test_only_retain_same_prior_after_product_verification(self):
        key=self.key
        self.row.pop('subsector')
        task=self.state['companies'][key]
        task['status']='verified'
        proof=dict(id='e1',url=self.expected['url'],sourceCaptureSha256=self.expected['hash'],
                   subjectQuote=self.row['registeredName'],sourceKind='regulatory_filing',quote='工业机器人')
        task['result'].update(status='verified',products=[dict(evidenceRefs=['e1'],factsVerified=True,
                              pathVerified=True)],evidence=[proof])
        prior={key:self.expected}
        expected=[(key,'retained',self.expected)]
        self.assertEqual(self.check(prior=prior),expected)
        self.assertNotEqual(self.check(),expected)
        self.assertNotEqual(self.check(prior={key:dict(self.expected,title='different')}),expected)
        for field in ('subjectQuote','sourceCaptureSha256','url','id','sourceKind'):
            with patch.dict(proof,{field:'wrong'}):
                self.assertNotEqual(self.check(prior=prior),expected)
        with patch.dict(task,quarantinedClassifications=['conflict']):
            self.assertNotEqual(self.check(prior=prior),expected)

    def test_wrong_pdf_page_or_issuer_closed(self):
        from classification_review_batch import filing_page
        from types import SimpleNamespace
        from hashlib import sha256
        import sys
        company=dict(companyId=self.key,registeredName=self.row['registeredName'])
        row=dict(url=self.expected['url'],filingPage=2,quote='工业机器人')
        body=b'%PDF-123'
        reader=SimpleNamespace(is_encrypted=False,pages=[SimpleNamespace(extract_text=lambda:'300024')])
        fetcher=SimpleNamespace(raw=lambda *a,**kw:(row['url'],{},body))
        with patch.dict(sys.modules,pypdf=SimpleNamespace(PdfReader=lambda _:reader)):
            with self.assertRaisesRegex(ValueError,'issuer'):
                filing_page(dict(company,registeredName='其他'),row,fetcher,None)
            with self.assertRaisesRegex(ValueError,'bytes'):
                filing_page(company,row,fetcher,None)
            spec=deepcopy(ce.disclosure_reviews()[self.key])
            spec[3]=sha256(body).hexdigest()
            with patch.object(ce,'disclosure_reviews',return_value={self.key:spec}):
                with self.assertRaisesRegex(ValueError,'unavailable'):
                    filing_page(company,row,fetcher,None)
                with self.assertRaisesRegex(ValueError,'Unmatched'):
                    filing_page(company,dict(row,filingPage=1),fetcher,None)

    def test_filing_retries_only_resolver_error_once(self):
        from classification_review_batch import filing_page, FetchError
        from unittest.mock import Mock
        import sys
        company=dict(companyId=self.key,registeredName=self.row['registeredName'])
        row=dict(url=self.expected['url'],filingPage=2,quote='工业机器人')
        for reason,n in [('source DNS lookup failed',2),('source DNS returned a non-public address',1),
                         ('source HTTP 429',1),('source HTTP 403',1)]:
            fetcher=Mock()
            fetcher.raw.side_effect=FetchError(reason)
            with patch.dict(sys.modules,pypdf=Mock()),patch('time.sleep'),self.assertRaises(FetchError):
                filing_page(company,row,fetcher,None)
            self.assertEqual(fetcher.raw.call_count,n)

    def test_checkpoint_drift_cannot_replace_a_review(self):
        import classification_review_batch as rb
        from unittest.mock import Mock
        self.state['ruleVersion']='test'
        case=dict(id=self.key,checkpointDigest='0'*64)
        plan=dict(cohort=[self.key],targetCount=1,ruleVersion='test',cases=[case])
        with self.assertRaisesRegex(ValueError,'checkpoint'):
            rb.prepare(plan,self.state,dict(companies={}),Mock(),None)

    def test_remove_only_superseded_fallback_from_projection(self):
        import classification_review_batch as rb
        old=dict(subsectorDecisions={'a':1,'b':2,'c':3},companies={})
        updates={k:dict(status='verified',attempts=1,checkedAt='t',nextCheckAt='n',
                  products=[dict(pathVerified=k=='a',direction='d',group='g')]) for k in ['a','b']}
        state=dict(companies={'a':{},'b':{}})
        with patch.object(rb,'public_output',return_value=dict(companies=updates,inventoryCoverage={})):
            merged=rb.merge(state,old,updates)
        self.assertEqual(merged['subsectorDecisions'],{'b':2,'c':3})
        self.assertEqual(len(old['subsectorDecisions']),3)
        self.assertEqual(merged['coverage']['verified'],2)

    def test_product_context_never_replaces_manual_business(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        k=self.key
        task=self.state['companies'][k]
        self.row.pop('subsector')
        task['status']='verified'
        proof=dict(id='e1',url=self.expected['url'],sourceCaptureSha256=self.expected['hash'],
                   subjectQuote=self.row['registeredName'],sourceKind='regulatory_filing',quote='工业机器人')
        task['result'].update(status='verified',products=[dict(evidenceRefs=['e1'],factsVerified=True,
                              pathVerified=True,id='p1',description='工业机器人')],evidence=[proof])
        b=[dict(text='工业机器人',classificationProductId='p1',classificationStatus='verified',
                sources=[self.expected['url']])]
        self.row['research']=dict(fields=dict(business=b))
        with TemporaryDirectory() as folder, patch.object(ce,'ACCEPTED_FILING_PINS',{k:ce.disclosure_reviews()[k][-1]}):
            root=Path(folder)
            ce.write(root/('company-'+k[:2]+'.json'),{k:self.row})
            def run(keys):
                ce.restore_filing_context(root,{k:self.row},self.state,keys)
            run(set())
            with patch.dict(b[0],text='人工核验'):run({k})
            self.assertEqual(len(b),1)
            run({k})
            run({k})
            self.assertEqual([x['text'] for x in b],[self.expected['title'],'工业机器人'])

    def test_correction_never_supersedes_other_verified_products(self):
        import classification_review_batch as rb
        from unittest.mock import Mock
        from pathlib import Path
        import json
        plan=json.loads((Path(__file__).parent/'classification-reviews/52327268405.json').read_bytes())
        case=plan['cases'][0]
        profile={'name':'北京众鸣世纪科技有限公司'}
        task=dict(lastAttemptAt=case['baselineAttemptAt'],status='verified',company={},result={})
        fetcher=Mock()
        with self.assertRaisesRegex(ValueError,'no longer matches'):
            rb.contributor_correction(case,task,{},profile,fetcher,None)
        with self.assertRaisesRegex(ValueError,'Unapproved'):
            rb.contributor_correction(case,task,{},dict(profile,namesakes=['other']),fetcher,None)
        fetcher.page.assert_not_called()
