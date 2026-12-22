from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import business_queue as b
import classification_worker as w
import company_enrichment as publish

NOW=datetime(2026,12,17,tzinfo=timezone.utc)
K='a'*24
LEGAL='宁波星蓝芯片科技有限公司'
URL='https://m.pedaily.cn/vc/company/218.html'
ROW={'registeredName':LEGAL,'name':'星蓝芯片','events':[]}
INV={K:{**ROW,'companyId':K,'rootId':'unknown'}}
PAGE=dict(finalUrl=URL,contentHash='f'*64,
          text='星蓝芯片_光通信芯片研发商|投资界\n星蓝芯片\n光通信芯片研发商\n最新轮次 A轮 所属行业 芯片半导体\n工商信息显示， 宁波星蓝芯片科技有限公司 法定代表人 某某')


class Queue(TestCase):
    def test_cohort(self):
        self.assertEqual(len(b.cohort()),18474)

    def test_bound(self):
        u='https://example.org/news'
        quote=LEGAL+'主营业务为光通信芯片的研发和销售'
        def read(s):
            return b.statement(INV[K],{'text':s,'sourceOwnership':{'kind':'unresolved'}},u)
        self.assertEqual(read(quote),quote)
        for line in ['星蓝芯片提供光通信芯片服务',quote+'有望进入市场',quote+'？','客户'+quote,
                     '宁波星蓝芯片有限公司提供光通信芯片研发',quote+'电话12345678901']:
            self.assertIsNone(read(line))

    def test_one_get_even_concurrent(self):
        f=b.SharedFetcher()
        with patch.object(w.PublicFetcher,'page',return_value=PAGE) as get:
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda i:f.page('https://example.org/about#'+str(i),NOW),range(5)))
            get.assert_called_once()
            with self.assertRaises(w.FetchError):
                f.page('https://www.qcc.com/firm/a',NOW)
            self.assertEqual(f.reused,4)

    def test_missing_pager_and_duplicate_stop(self):
        f=b.SharedFetcher()
        page=dict(finalUrl=b.ROOT,links=[dict(url=URL,text='星蓝芯片')])
        q={}
        with patch.object(f,'page',side_effect=[page,dict(page,finalUrl=b.ROOT+'p2')]) as get:
            counts=Counter()
            b.discover(INV,{K},q,f,NOW,counts,6)
            self.assertEqual(get.call_count,2)
            self.assertEqual(counts['duplicateListing'],1)
            self.assertEqual(q['scan']['page'],1)
            b.discover(INV,{K},q,f,NOW,counts,6)
            self.assertEqual(get.call_count,2)

    def test_previous_end_marker_without_retrying_limits(self):
        f=b.SharedFetcher()
        q={'report':{'stats':{'directoryPages':1}},'scan':{'next':'2027','page':1}}
        with patch.object(f,'page',side_effect=w.FetchError('source HTTP 429')) as get:
            b.discover(INV,{K},q,f,NOW,Counter(),6)
            b.discover(INV,{K},q,f,NOW,Counter(),6)
            get.assert_called_once_with(b.ROOT+'p2',NOW)
            self.assertEqual(q['scan']['page'],2)

    def test_directory_is_lead_only(self):
        f=b.SharedFetcher()
        listing=dict(finalUrl=b.ROOT,links=[dict(url=URL,text='星蓝芯片 光通信芯片研发商'),
                                         dict(url=b.ROOT+'p2',text='下一页')])
        q={}
        with patch.object(f,'page',return_value=listing):
            b.discover(INV,{K},q,f,NOW,Counter(),1)
        self.assertEqual(q['directory'],{K:[URL]})
        self.assertEqual(q['scan']['page'],2)
        self.assertNotIn('facts',q)
        with patch.object(f,'page',return_value=listing):
            other={}
            b.discover({**INV,'other':INV[K]},{K},other,f,NOW,Counter(),1)
            self.assertFalse(other['directory'])

    @patch.object(b,'cohort',return_value={K})
    @patch.object(b,'reviewed_names',return_value={})
    def test_mismatch_reuse_and_backoff(self,*_):
        state={'companies':{},'businessQueue':{'scan':{'next':'2027'},'directory':{K:[URL]}}}
        f=b.SharedFetcher()
        f.shards['aa']={K:ROW}
        with TemporaryDirectory() as folder, patch.object(f,'page',return_value=dict(PAGE,text=PAGE['text'].replace('宁波','上海'))) as get:
            for _ in range(2):
                b.run(state,INV,f,Path(folder),NOW)
            get.assert_called_once()
            self.assertFalse(state.get('subsectorChecks'))
            state['businessQueue']['tried']={}
            get.return_value=PAGE
            b.run(state,INV,f,Path(folder),NOW)
            b.run(state,INV,f,Path(folder),NOW)
            self.assertEqual(get.call_count,2)
            self.assertEqual(state['subsectorChecks'][URL]['fact']['headline'],'光通信芯片研发商')

    @patch.object(b,'cohort',return_value={K})
    @patch.object(b,'reviewed_names',return_value={})
    def test_binding_survives_shard_rotation(self,*_):
        inv={K:dict(INV[K],registeredName='')}
        s={'companies':{},'subsectorChecks':{URL:dict(id=K,legal=LEGAL,fact=dict(url=URL,headline='光通信芯片研发商'))},
           'businessQueue':{'scan':{'next':'2027'}},'profileDecisions':{K:dict(name='星蓝芯片',legal=LEGAL)}}
        f=b.SharedFetcher()
        with TemporaryDirectory() as folder,patch.object(f,'page') as call:
            for values in ({},{'aa':{K:ROW}},{}):
                f.shards=values
                self.assertEqual(b.run(s,inv,f,Path(folder),NOW)['status'],{'evidence':1})
                s.pop('profileDecisions',None) if values else None
            call.assert_not_called()

    def test_research_approval_does_not_set_sector(self):
        u='https://example.org/products'
        line='官网展示光通信芯片产品和系统平台'
        row=dict(ROW,research={'documents':[{'claims':[{'text':line+'。','sources':[{'url':u}]}]}]})
        record=b.archive_fact(row,K,line,u,'a'*64,'research',NOW)
        state=dict(companies={},profileChecks={},subsectorChecks={},issuerChecks={},primaryReviewPending=[K],
                   businessQueue={'facts':{K:record}})
        self.assertEqual(list(publish.evidence(state,{K:row}))[0][2]['title'],line)
        self.assertEqual(state['primaryReviewPending'],[K])
        self.assertFalse(list(publish.evidence(state,{K:dict(row,registeredName='另一公司')})))
        self.assertFalse(list(publish.evidence(state,{K:ROW})))
        self.assertEqual(list(publish.evidence(state,{K:dict(row,namesakes=['other'])}))[0][1],'identity')

class EvidenceReceipt(TestCase):
    @patch.object(b,'cohort',return_value={K})
    @patch.object(b,'reviewed_names',return_value={})
    def test_held_evidence_is_distinct_from_removed(self,*_):
        import json
        state={'companies':{},'subsectorChecks':{URL:dict(id=K,legal=LEGAL,fact=dict(url=URL,headline='光通信芯片研发商'))},
               'businessQueue':{'scan':{'next':'2027'}}}
        f=b.SharedFetcher()
        with TemporaryDirectory() as folder,patch.object(f,'page',side_effect=AssertionError):
            for held in [False,True]:
                state['companies'][K]={'status':'identity_conflict' if held else 'verified'}
                b.run(state,INV,f,Path(folder),NOW)
                report=json.loads((Path(folder)/'business-report.json').read_text())
                self.assertEqual(report['evidenceIds'],[] if held else [K])
                self.assertEqual(report['heldEvidenceIds'],[K] if held else [])
                self.assertNotIn('evidenceIds',state['businessQueue']['report'])
