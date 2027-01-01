from collections import Counter
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import classification_continue as continuation
import focus_batch as f


class Focus(TestCase):
    def setUp(self):
        self.ids=[k for ids in f.cohorts().values() for k in ids]
        self.inv={k:dict(name=k,id=k,companyId=k) for k in self.ids}
        self.cov=dict(rows={k:[3,3,0] for k in self.ids},run='12345678')
        self.state=dict(companies={k:dict(company=row,active=True,status='evidence_gap',
                                          nextCheckAt='2100-01-01T00:00:00Z') for k,row in self.inv.items()})

    def test_selection_and_separate_clock(self):
        self.assertEqual(list(map(len,f.cohorts().values())),[682,600,137])
        self.assertEqual(len(set(self.ids)),1419)
        a,b,c,d,e,g=self.ids[:6]
        self.cov['rows'][a]=[3]*3
        self.state['companies'][b]['profileHolds']=['hold']
        self.state['companies'][d]['status']='identity_conflict'
        self.state['primaryReviewPending']=[e]
        self.state['deferredPublication']={g:{}}
        plan,more=f.plan(self.state,self.inv,self.cov,{c})
        self.assertEqual(more,1013)
        self.assertEqual(Counter(v[0] for v in plan.values()),dict(discover=240,special=80,reuse=80))
        self.assertFalse(set(self.ids[:6])&plan.keys())
        self.assertTrue(all(v['nextCheckAt'].startswith('2100') for v in self.state['companies'].values()))

    def test_empty_results_rotate_and_regressions_block(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)
            plan,more=f.plan(self.state,self.inv,self.cov,())
            k=next(iter(plan))
            queries={k:dict(strategy='portfolio',urls=[],status='empty')}
            f.record(self.state,self.inv,self.cov,plan,more,(queries,{k:self.inv[k]}),{},folder)
            nxt,_=f.plan(self.state,self.inv,self.cov,())
            self.assertNotIn(k,nxt)
            self.assertEqual(nxt[next(iter(nxt))][1],'financing')
            self.assertFalse(set(plan)&set(nxt))
            def put(name,**value):
                (folder/(name+'.json')).write_text(json.dumps(value))
            data=dict(websites=[],products=[],productSources=[],sourceHash='x')
            put('efficiency-before',**self.cov,**data)
            put('publication-report',status='published',snapshotRun=self.cov['run'],
                expectedSourceHash='x',confirmedSourceHash='x')
            for first,expected in [(3,'12345679'),(2,'')]:
                put('efficiency-after',run='12345679',rows={**self.cov['rows'],k:[first,3,0]},**data)
                self.assertEqual(continuation.progress(folder),expected)
            put('focus-batch',**dict(continuation.read(folder/'focus-batch.json'),queries={}))
            self.assertFalse(continuation.rotating(folder,self.cov))

    def test_only_promote_inside_free_slots_with_a_reason(self):
        k,m,n=self.ids[:3]
        order=['hold','first',m,'control',k,n]
        lanes=dict.fromkeys(order,'double')
        rows=dict.fromkeys(order,[2,1,3])
        f.promote(order,[1,2,4,5],lanes,rows,{m:'empty',k:'directory',n:'bound'},
                  self.state['companies'],{n})
        self.assertEqual(order,['hold',k,'first','control',m,n])

    def test_search_context_never_becomes_a_fact(self):
        row=dict(name='示例企业',registeredName='北京示例企业有限公司',
                 events=[['deal','date','round','amount',[['测试创投','institution.html?id=1']]]])
        self.assertIn('测试创投',f.question(row,'portfolio'))
        self.assertEqual(len({f.question(row,s) for s in f.STRATEGIES}),6)
        links=['https://qcc.com/a','https://36kr.com.fake.test/a','https://36kr.com/p/404']
        hits=[['示例企业',u,'',[]] for u in links]
        self.assertEqual(list(f.documents(row,hits)),links[-1:])

    def test_read_only_recovery_requires_exact_runs(self):
        case=dict(batches=[dict(measurement=dict(run='123',complete=1,companies=2,degraded=0))])
        pages=dict(scope='live',live=dict(run='123',complete=1,companies=2))
        with patch('rsi_acceptance.observe',side_effect=[case,pages,case,pages]):
            self.assertTrue(continuation.independent_read('222','123'))
            self.assertFalse(continuation.independent_read('222','124'))

    def test_project_first_and_throttling_not_counted(self):
        row=dict(name='示例企业',registeredName='北京示例企业有限公司')
        urls=['https://36kr.com/p/404','https://pitchhub.36kr.com/project/123']
        self.assertEqual(list(f.documents(row,[[row['name'],u,'',[]] for u in urls])),urls[::-1])
        self.assertIn('site:pitchhub.36kr.com',f.question(row,'project'))
        k=self.ids[0]
        with tempfile.TemporaryDirectory() as root:
            queries={k:dict(status='429',urls=[],strategy='portfolio')}
            f.record(self.state,self.inv,self.cov,{k:['discover','portfolio']},1,
                     (queries,{k:row}),{},Path(root))
            self.assertNotIn(k,self.state['focusDiscovery']['checked'])
            self.assertFalse(continuation.rotating(Path(root),self.cov))

    def test_index_budget_and_subject_priority(self):
        ids=self.ids[:20]
        plan={k:['reuse' if i else 'discover','project'] for i,k in enumerate(ids)}
        rows={k:dict(name='示例企业',registeredName='北京示例企业有限公司') for k in ids}
        with patch('site_search.fetch',return_value=dict(status='ok',pages=[['其他','https://36kr.com/p/1','',[]]])), patch('focus_batch.time.sleep'):
            from site_search import ENGINES
            from urllib.parse import urlsplit
            paused={urlsplit(u).hostname for i,u in ENGINES.items() if i!='naver'}
            audit=f.search(plan,rows,paused,float('inf'))
            self.assertEqual(len(audit),12)
            self.assertNotIn(ids[0],audit)
