import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from issuer_quarantine import components, review_queue, assess, main
from issuer_review import conflicts, audit
from company_enrichment import evidence


class Isolation(TestCase):
    def setUp(self):
        code = 'A'*18
        self.rows = {'a':dict(name='测试甲科技有限公司'),
                     'b':dict(name='乙',registration=dict(creditCode=code)),
                     'c':dict(name='丙',registration=dict(creditCode=code)),
                     'd':dict(name='丁'), 'e':dict(name='戊')}
        self.claims = {'b':{'测试甲科技有限公司'}}
        self.events = dict(a=['x'], b=[], c=['y'], d=['y'], e=['z'])
        self.identity = dict(company={'old':'b'},deal={'prev':'x'})
        self.index = {k:[k]+['']*10+['company.html?id='+v] for k,v in zip('xyz','ace')}
        self.deals = dict(x=dict(parties=[['投资方','institution.html?id=i']]),y={},z={})

    def queue(self):
        errors, _ = conflicts(self.rows,self.claims)
        return review_queue(errors,self.rows,self.claims,self.events,self.index,
                            self.identity,lambda kind,k:self.deals[k])

    def test_connected_scope(self):
        case, = self.queue()
        self.assertEqual(case['companies'],list('abcd'))
        self.assertEqual(case['events'],['x','y'])
        self.assertEqual(case['institutions'],['i'])
        self.assertEqual(case['redirects'],self.identity)
        self.assertNotIn('测试',str(case))
        self.assertNotIn('投资方',str(case))
        self.assertNotIn('A'*18,str(case))
        self.assertEqual(components(set(), self.events),[])
        self.assertEqual(len(components({('issuer_credit_split','a','b'),
                                         ('issuer_legal_split','c','d')},self.events)),2)

    def test_independent_review(self):
        case, = self.queue()
        a = dict(caseId=case['caseId'],revision=case['revision'],reviewer='Alice',
                 decision='separate',evidence=['https://example.org/1'])
        b = dict(a,reviewer='Bob')
        self.assertEqual(assess(case,[]),'pending')
        self.assertEqual(assess(case,[a]),'pending')
        self.assertEqual(assess(case,[a,b]),'ready_for_manual_fix')
        self.assertEqual(assess(case,[a,dict(b,decision='merge')]),'disputed')
        for change in (dict(reviewer='alice'),dict(caseId='other'),dict(evidence=[]),
                       dict(decision='approve'),dict(evidence=['http://example.org'])):
            with self.assertRaises(ValueError):
                assess(case,[a,dict(b,**change)])
        self.deals['x']['amount']='变更'
        updated, = self.queue()
        self.assertEqual(updated['caseId'],case['caseId'])
        self.assertEqual(assess(updated,[a,b]),'stale')

    def test_enrichment_blocks_shared_timeline_only(self):
        from test_company_enrichment import Projection
        p = Projection()
        p.setUp()
        rows = dict(self.rows,k=dict(p.row,events=[['deal.html?id=y']]))
        before = deepcopy(rows)
        self.assertEqual(list(evidence(p.state,rows))[0][1],'headline')
        rows['c']=dict(rows['c'],events=[['deal.html?id=y']])
        self.assertEqual(list(evidence(p.state,rows)),[('k','identity',None)])
        self.assertEqual(list(evidence(p.state,rows,{'k':{}})),[('k','identity',None)])
        rows['c']=before['c']
        self.assertEqual(rows,before)

    def test_final_audit_keeps_blockers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            docs = {'company-aa.json':{k:dict(r,events=[['deal.html?id='+v] for v in self.events[k]])
                                       for k,r in self.rows.items()},
                    'financing-profiles.json':{'b':dict(legal=next(iter(self.claims['b'])))},
                    'recent-company-evidence.json':dict(facts={}),
                    'ledger.json':dict(events=[]),'daily-profile-review.json':{}}
            with patch.object(Path,'read_bytes',lambda path:json.dumps(docs[path.name]).encode()), \
                    patch.object(Path,'glob',return_value=[root/'company-aa.json']), \
                    patch('issuer_review.namesake_review',return_value=[]):
                report, errors = audit(root,self.index,self.identity,lambda kind,k:self.deals[k],[])
            self.assertEqual(errors,conflicts(self.rows,self.claims)[0])
            self.assertEqual(report['quarantine'][0]['companies'],list('abcd'))

    def test_offline_handoff_from_blocked_preflight(self):
        from classification_preflight import check_result
        from contextlib import redirect_stdout
        from io import StringIO
        case, = self.queue()
        before = dict(run='1',rows={},recent=[],window=[],introduced=1,cohort=1)
        after = dict(before,run='2',financing=dict(errors=case['conflicts'],
                                                   issuerAudit=dict(quarantine=[case])))
        with TemporaryDirectory() as folder:
            report = Path(folder)/'preflight.json'
            with self.assertRaises(ValueError):
                check_result(before,after,{},report)
            original = report.read_bytes()
            with redirect_stdout(StringIO()) as out:
                main([str(report)])
            self.assertEqual(json.loads(out.getvalue())[0]['revision'],case['revision'])
            args = [str(report),case['caseId']]
            for user in ('Alice','Bob'):
                path = Path(folder)/(user+'.json')
                path.write_text(json.dumps(dict(caseId=case['caseId'],revision=case['revision'],
                    reviewer=user,decision='correct',evidence=['https://example.org/evidence'])))
                args.append(str(path))
            with redirect_stdout(StringIO()) as out:
                main(args)
            self.assertEqual(json.loads(out.getvalue())['status'],'ready_for_manual_fix')
            self.assertEqual(report.read_bytes(),original)

    def test_fresh_revision_and_hold(self):
        case, = self.queue()
        vote = dict(caseId=case['caseId'],revision=case['revision'],reviewer='Alice',
                    decision='hold',evidence=['https://example.org/review'])
        self.assertEqual(assess(case,[vote]),'hold')
        self.rows['e']['name']='无关变更'
        self.assertEqual(self.queue(),[case])
        self.claims['b'].add('另一测试主体有限公司')
        self.assertEqual(assess(self.queue()[0],[vote]),'stale')

    def test_profile_claim_and_shared_investor(self):
        from company_enrichment import isolated_issuers
        rows = {k:dict(name=k) for k in 'abc'}
        rows['a']['registeredName'] = '测试甲科技有限公司'
        profile = dict(disclosedLegal=rows['a']['registeredName'])
        self.assertEqual(isolated_issuers(rows,{'b':profile}),{'a','b'})
        self.assertFalse(isolated_issuers(rows,{'b':dict(profile,pending=True)}))
        self.deals['z'] = deepcopy(self.deals['x'])
        self.assertNotIn('e',self.queue()[0]['companies'])
