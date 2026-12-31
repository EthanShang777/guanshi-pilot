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
    @patch.object(b,'cohort',return_value=set())
    @patch.object(b,'reviewed_names',return_value={})
    def test_only_business_missing_outside_fixed_cohort(self,*_):
        from tempfile import TemporaryDirectory
        import json
        row=dict(ROW,nameSources=[URL])
        state={'companies':{K:dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='queued')},
               'businessQueue':{'scan':{'next':'2027'}},'primaryReviewPending':[],
               'issuerChecks':{},'profileChecks':{}}
        receipt={'run':'123','rows':{K:[3,3,0]}}
        f=b.SharedFetcher()
        with TemporaryDirectory() as folder,patch.object(f,'json',return_value={K:row}),patch.object(f,'page',return_value=PAGE) as get:
            b.run(state,INV,f,Path(folder),NOW)
            get.assert_not_called()
            report=b.run(state,INV,f,Path(folder),NOW,coverage=receipt)
            self.assertEqual((report['total'],report['newRecords']),(0,0))
            self.assertEqual(report['stats']['newProjectFacts'],1)
            read=json.loads((Path(folder)/'business-report.json').read_bytes())['readDecisions'][0]
            self.assertEqual((read['coverageRun'],read['singleGap']),('123',True))
            self.assertEqual(list(publish.evidence(state,{K:row}))[0][2]['title'],'光通信芯片研发商')
            b.run(state,INV,f,Path(folder),NOW,coverage=receipt)
            get.assert_called_once_with(URL,NOW)

    @patch.object(b,'cohort',return_value=set())
    @patch.object(b,'reviewed_names',return_value={})
    def test_new_business_candidates_cannot_promote_wrong_or_unusable_text(self,*_):
        for wrong in ('另一芯片','抱歉,我无法回答这个问题。','未找到相关结果'):
            f=b.SharedFetcher()
            f.shards={'aa':{K:dict(ROW,nameSources=[URL])}}
            task=dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='queued')
            s={'companies':{K:task},'businessQueue':{'scan':{'next':'2027'}}}
            orig='星蓝芯片' if wrong=='另一芯片' else '光通信芯片研发商'
            page=dict(PAGE,text=PAGE['text'].replace(orig,wrong))
            with TemporaryDirectory() as folder,patch.object(f,'page',return_value=page) as get:
                b.run(s,INV,f,Path(folder),NOW,coverage=dict(run='123',rows={K:[3,3,0]}))
                get.assert_called_once()
                self.assertFalse(s.get('subsectorChecks'))

    def test_business_scheduling_respects_frozen_reviewed_ambiguous_and_not_due(self):
        from datetime import timedelta
        rows={K:dict(ROW,nameSources=[URL])}
        f=b.SharedFetcher()
        task=dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='queued')
        state=dict(companies={K:task},businessQueue={})
        def links(value=None,freeze=()):
            return b.published_profile_gaps(state,INV,rows,f,NOW,set(freeze),
                    dict(run='123',rows={K:value or [3,3,0]}),Counter())
        self.assertEqual(links(),{K:URL})
        self.assertFalse(links(freeze={K}))
        for row in ([3,3,3],[3,3,2],[1,3,0],[3,0,0]):
            self.assertFalse(links(row))
        for key,val in [('primaryReviewPending',[K]),('deferredPublication',{K:{}})]:
            with patch.dict(state,{key:val}):self.assertFalse(links())
        for key,val in [('nextCheckAt',w.iso(NOW+timedelta(hours=1))),('status','identity_conflict'),('active',False)]:
            with patch.dict(task,{key:val}):self.assertFalse(links())
        with patch.dict(rows[K],{'nameSources':[URL,URL.replace('218','219')]}):
            self.assertFalse(links())

    @patch.object(b,'cohort',return_value=set())
    @patch.object(b,'reviewed_names',return_value={})
    def test_reuse_only_completed_same_batch_pages_without_extra_reads(self,*_):
        from concurrent.futures import Future
        from datetime import timedelta
        receipt=dict(run='123',rows={K:[3,3,0]})
        for case in ('good','not_attempted','wrong_owner','not_loaded','unfinished','failed',
                     'wrong_url','conflict','pending','wrong_id','shared'):
            with self.subTest(case=case),TemporaryDirectory() as folder:
                f=b.SharedFetcher()
                row=dict(ROW,id=K,nameSources=[URL])
                if case=='wrong_id':row['id']='b'*24
                if case!='not_loaded':f.shards={'aa':{K:row}}
                task=dict(active=True,nextCheckAt=w.iso(NOW+timedelta(days=2)),company=INV[K],
                          status='identity_conflict' if case=='conflict' else 'evidence_gap')
                state=dict(companies={K:task},businessQueue={'scan':{'next':'2027'}})
                if case=='pending':state['primaryReviewPending']=[K]
                inv,live,attempted=INV,receipt,({K} if case!='not_attempted' else set())
                if case=='shared':
                    other='b'*24
                    inv={K:INV[K],other:dict(INV[K],companyId=other,name='另一家公司')}
                    live=dict(receipt,rows=dict.fromkeys(inv,[3,3,0]))
                    attempted=set(inv)
                    state['companies'][other]=dict(task,company=inv[other])
                    f.shards['aa'][other]=dict(row,id=other,name=inv[other]['name'])
                future=Future()
                if case=='failed':future.set_exception(w.FetchError('source HTTP 429'))
                elif case!='unfinished':
                    future.set_result(dict(PAGE,text=PAGE['text'].replace(LEGAL,'另一家公司'))
                                      if case=='wrong_owner' else PAGE)
                f.pending[URL if case!='wrong_url' else URL+'1']=future
                with patch.object(f,'json',side_effect=AssertionError),patch.object(w.PublicFetcher,'page',side_effect=AssertionError):
                    report=b.run(state,inv,f,Path(folder),NOW,coverage=live,attempted_now=attempted)
                self.assertEqual(report['stats'].get('attempted',0),0)
                self.assertEqual(report['stats'].get('newProjectFacts',0),int(case=='good'))
                if case=='good':
                    self.assertEqual(report['stats']['pageReused'],1)
                    self.assertEqual(report['stats']['sameBatchReused'],1)

    def test_listed_business_gap_reuses_read_without_reclassifying_and_rechecks_code(self):
        import json
        from publication_guard import business_level
        code='300001'
        url=b.SINA.format(code)
        line='进口木材供应链管理的综合物流服务'
        page=dict(finalUrl=url,contentHash='a'*64,
                  text=f'新浪财经 星蓝芯片({code}) 公司名称: {LEGAL} 公司英文名称: X 主营业务: {line} ↑')
        task=dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='fetch_error')
        state=dict(companies={K:task},profileChecks={},subsectorChecks={},issuerChecks={},
                   primaryReviewPending=[],sourceDirectory=dict(tickers={K:code}),
                   businessQueue={'scan':{'next':'2027'}})
        f=b.SharedFetcher()
        f.shards={'aa':{K:ROW}}
        coverage=dict(run='123',rows={K:[3,3,0]})
        with TemporaryDirectory() as folder,patch.object(b,'cohort',return_value={K}),\
                patch.object(b,'reviewed_names',return_value={K:ROW}),\
                patch.object(w.PublicFetcher,'page',return_value=page) as get:
            f.page(url,NOW)
            def run():
                return b.run(state,INV,f,Path(folder),NOW,coverage=coverage,issuer_names={K:LEGAL})
            report=run()
            self.assertEqual(report['newRecords'],1)
            self.assertEqual(report['stats']['pageReused'],1)
            audit=json.loads((Path(folder)/'business-report.json').read_bytes())['readDecisions']
            self.assertEqual([(x['coverageRun'],x['reason']) for x in audit],[('123','accepted')])
            self.assertNotIn(line,str(audit))
            entry=state['businessQueue']['facts'][K]
            self.assertEqual((entry['text'],entry['url'],entry['issuerCode']),(line,url,code))
            for prefix in ('ST','*ST','退市'):
                name=prefix+ROW['name']
                self.assertFalse(b.valid_fact(K,dict(ROW,name=name),dict(entry,name=name)))
            self.assertEqual(run()['newRecords'],0)
            get.assert_called_once()
            self.assertFalse(state['issuerChecks'] or state['subsectorChecks'])
            def projected():
                return list(publish.evidence(state,{K:ROW}))
            item,=projected()
            self.assertEqual(business_level(ROW,dict(intro=item[2]),{}),3)
            for change in (dict(issuerCode='000002'),dict(url=b.SINA.format('000002')),dict(hash='')):
                with patch.dict(entry,change):
                    self.assertFalse(projected())
            for mapping in ({},{K:'300002'},{K:code,'b'*24:code}):
                with patch.dict(state['sourceDirectory'],dict(tickers=mapping)):
                    self.assertFalse(projected())
            for field in ('deferredPublication','primaryReviewPending'):
                with patch.dict(state,{field:[K]}):self.assertFalse(projected())
            with patch.dict(task,{'status':'identity_conflict'}):self.assertFalse(projected())
            with patch.dict(task,{'quarantinedClassifications':[{}]}):self.assertFalse(projected())
            self.assertIn(K,state['businessQueue']['facts'])

    def test_issuer_adoption_cannot_fall_through_to_unbound_text_or_keywords(self):
        import json
        code='300001'
        url=b.SINA.format(code)
        text='新浪财经 星蓝芯片(300001) 公司名称: '+LEGAL+' 公司英文名称: X 主营业务: 进口木材供应链管理的综合物流服务 ↑'
        task=dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='queued')
        coverage=dict(run='123',rows={K:[3,3,0]})
        with TemporaryDirectory() as folder,patch.object(b,'cohort',return_value={K}),\
                patch.object(b,'reviewed_names',return_value={K:ROW}),\
                patch.object(b,'statement',side_effect=AssertionError('unbound fallback')):
            for body,reason in ((text.replace(LEGAL,'另一家物流有限公司'),'issuer_unbound'),
                                (text.replace('300001','300002'),'issuer_unbound'),
                                (text.replace('进口木材供应链管理的综合物流服务','锂离子电池的生产及销售'),'issuer_terms'),
                                (text.replace(' ↑',''),'issuer_review')):
                state=dict(companies={K:task},sourceDirectory=dict(tickers={K:code}),
                           businessQueue={'scan':{'next':'2027'}})
                page=dict(text=body,contentHash='b'*64,finalUrl=url)
                def attempt():
                    fetcher=b.SharedFetcher()
                    fetcher.shards={'aa':{K:ROW}}
                    return b.run(state,INV,fetcher,Path(folder),NOW,coverage=coverage,issuer_names={K:LEGAL})
                with patch.object(w.PublicFetcher,'page',return_value=page) as get:
                    self.assertEqual(attempt()['newRecords'],0)
                    artifact=json.loads((Path(folder)/'business-report.json').read_bytes())
                    audit=artifact['readDecisions']
                    self.assertEqual([x['reason'] for x in audit],[reason])
                    if reason=='issuer_terms':
                        pending=artifact['issuerCandidates'][K]
                        self.assertEqual(pending['text'],'锂离子电池的生产及销售')
                        self.assertEqual(pending['hash'],page['contentHash'])
                        self.assertNotIn(pending['text'],str(state))
                        self.assertNotIn(pending['text'],str(audit))
                    else:
                        self.assertFalse(artifact['issuerCandidates'])
                    self.assertEqual(attempt()['stats']['cooldownSkipped'],1)
                    get.assert_called_once()
                    self.assertFalse(state['businessQueue']['facts'])

    def test_issuer_delay_is_shared_across_unique_pages_and_stops_on_rate_limit(self):
        f=b.SharedFetcher()
        with patch.object(b.time,'monotonic',return_value=50),patch.object(b.time,'sleep') as wait,\
                patch.object(w.PublicFetcher,'page',side_effect=[PAGE,w.FetchError('source HTTP 429')]) as get:
            f.page(b.SINA.format('300001'),NOW)
            with self.assertRaisesRegex(w.FetchError,'429'):f.page(b.SINA.format('300002'),NOW)
            self.assertEqual(f.page(b.SINA.format('300001'),NOW),PAGE)
            with self.assertRaisesRegex(w.FetchError,'paused'):f.page(b.SINA.format('300003'),NOW)
            wait.assert_called_once_with(1)
            self.assertEqual(get.call_count,2)

    def test_listed_gap_needs_current_unique_owner_and_due_clean_identity(self):
        code='300001'
        task=dict(active=True,nextCheckAt=w.iso(NOW),company=INV[K],status='queued')
        state=dict(companies={K:task},profileChecks={},subsectorChecks={},issuerChecks={},
                   primaryReviewPending=[],sourceDirectory=dict(tickers={K:code}),
                   businessQueue={'scan':{'next':'2027'}})
        f=b.SharedFetcher()
        f.shards={'aa':{K:ROW}}
        with TemporaryDirectory() as folder,patch.object(b,'cohort',return_value={K}),\
                patch.object(b,'reviewed_names',return_value={K:ROW}),\
                patch.object(w.PublicFetcher,'page',side_effect=AssertionError('unexpected read')):
            def check(names=None,levels=None,protected=()):
                b.run(state,INV,f,Path(folder),NOW,coverage=dict(run='123',rows={K:levels}),
                      protected=protected,issuer_names=names)
                self.assertFalse(state['businessQueue']['facts'])
            check(levels=[3,3,0])
            check({K:'另一科技有限公司'},[3,3,0])
            def held(levels=None,protected=()):
                check({K:LEGAL},levels or [3,3,0],protected)
            held(protected=[K])
            for levels in ([3,3,3],[3,3,2],[2,3,0]):
                held(levels=levels)
            for key,value in [('active',False),('status','identity_conflict'),('nextCheckAt','2027-01-01T00:00:00Z'),
                              ('quarantinedClassifications',[{}])]:
                with patch.dict(task,{key:value}):held()
            for key,value in [('deferredPublication',{K:{}}),('primaryReviewPending',[K]),
                              ('sourceDirectory',dict(tickers={K:code,'b'*24:code})),
                              ('sourceDirectory',dict(tickers={K:'xy'}))]:
                with patch.dict(state,{key:value}):held()
            with patch.dict(ROW,{'legalCandidates':['other']}):held()
            with patch.dict(b.REVIEWED,{K:{'issuerCode':'000000'}}):held()

    def test_deployment_verifier_can_read_pinned_taxonomy_only(self):
        url = w.DEFAULT_BASE + 'records/industry-taxonomy.json'
        pinned = url + '?verification=' + 'ac' * 32
        budgets = []
        def transport(target, addresses, timeout, limit):
            budgets.append(limit)
            return 200, {'content-type': 'application/json'}, b'{"ok":true}'
        from classification_publish import publication_fetcher
        for fetcher in (publication_fetcher(), b.SharedFetcher()):
            fetcher.resolver = lambda host, port, **kwargs: [(2,1,6,'',('93.184.216.34',port))]
            fetcher.transport = transport
            budgets.clear()
            for name in (pinned, pinned[:-1], pinned+'&x=1', pinned+'#tag',
                         pinned.replace('ethanshang777.github.io','example.org'),
                         pinned.replace('industry-taxonomy', 'identity')):
                self.assertTrue(fetcher.json(name)['ok'])
            self.assertEqual(budgets, [48_000_000]+[24_000_000]*5)
            fetcher.json_max_bytes = 512
            fetcher.json(pinned)
            self.assertEqual(budgets[-1], 512)
            fetcher.transport = lambda *args: (302, {'location':url}, b'')
            with self.assertRaisesRegex(w.FetchError,'redirected'):
                fetcher.json(pinned)

    def test_large_internal_taxonomy_does_not_lift_external_or_document_limits(self):
        fetcher = b.SharedFetcher()
        url = w.DEFAULT_BASE + 'records/industry-taxonomy.json'
        limits = []
        def transport(target, addresses, timeout, limit):
            limits.append(limit)
            return 200, {'content-type': 'application/json'}, b'{"ok":true}'
        fetcher.resolver = lambda host, port, **kwargs: [(2, 1, 6, '', ('93.184.216.34', port))]
        fetcher.transport = transport
        self.assertTrue(fetcher.json(url)['ok'])
        for other in (url + '?other', url.replace('ethanshang777.github.io', 'example.org'),
                      w.DEFAULT_BASE + 'records/identity.json'):
            fetcher.json(other)
        fetcher.raw(url, document=True)
        fetcher.raw(url, max_bytes=512, static_json=True)
        self.assertEqual(limits, [48_000_000, 24_000_000, 24_000_000, 24_000_000, 1_200_000, 512])
        fetcher.transport = lambda *args: (302, {'location': 'https://example.org/test'}, b'')
        with self.assertRaisesRegex(w.FetchError, 'redirected'):
            fetcher.json(url)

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

    def test_paused_source_keeps_cache_without_spending_request_slots(self):
        for status in (403,429):
            f=b.SharedFetcher()
            with patch.object(b.time,'monotonic',return_value=50),patch.object(b.time,'sleep') as wait,\
                    patch.object(w.PublicFetcher,'page',side_effect=[PAGE,w.FetchError(f'source HTTP {status}')]) as get:
                self.assertEqual(f.page(URL,NOW),PAGE)
                with self.assertRaisesRegex(w.FetchError,str(status)):
                    f.page(URL.replace('218','219'),NOW)
                self.assertAlmostEqual(wait.call_args.args[0],1.2)
                wait.reset_mock()
                self.assertEqual(f.page(URL,NOW),PAGE)
                for n in range(220,225):
                    with self.assertRaisesRegex(w.FetchError,'paused after rate limit'):
                        f.page(URL.replace('218',str(n)),NOW)
                wait.assert_not_called()
                self.assertEqual(get.call_count,2)

    def test_pause_while_waiting_skips_request_and_does_not_advance_slot(self):
        f=b.SharedFetcher()
        f.next_read['m.pedaily.cn']=51
        with patch.object(b.time,'monotonic',return_value=50),\
                patch.object(b.time,'sleep',side_effect=lambda _:f.paused.add('m.pedaily.cn')) as wait,\
                patch.object(w.PublicFetcher,'page',return_value=PAGE) as get:
            with self.assertRaisesRegex(w.FetchError,'paused after rate limit'):
                f.page(URL,NOW)
            wait.assert_called_once_with(1)
            self.assertEqual(f.next_read['m.pedaily.cn'],51)
            get.assert_not_called()
            self.assertEqual(f.page('https://example.org/about',NOW),PAGE)
            get.assert_called_once()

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
            state['companies'][K]={'status':'queued'}
            state['primaryReviewPending']=[K]
            b.run(state,INV,f,Path(folder),NOW)
            report=json.loads((Path(folder)/'business-report.json').read_text())
            self.assertEqual(report['reviewEvidenceIds'],[K])
            self.assertFalse(report['heldEvidenceIds'] or report['evidenceIds'])

class SourceAttribution(TestCase):
    def batch(self, groups, result):
        import json
        inventory={}
        state={'companies':{},'businessQueue':{'scan':{'next':'2027'}}}
        fetcher=b.SharedFetcher()
        fetcher.shards['fixtures']={}
        for i,urls in enumerate(groups):
            k=f'{i:024x}'
            row=dict(name=f'示例企业{i}',events=[])
            inventory[k]=dict(row,companyId=k,rootId='unknown',seedSourceUrls=urls)
            fetcher.shards['fixtures'][k]=row
        with TemporaryDirectory() as d,patch.object(b,'cohort',return_value=set(inventory)),patch.object(
                b,'reviewed_names',return_value={}),patch.object(w.PublicFetcher,'page',side_effect=result) as get:
            b.run(state,inventory,fetcher,Path(d),NOW)
            report=json.loads((Path(d)/'business-report.json').read_text())
            self.assertNotIn('sourceReads',state['businessQueue']['report'])
            self.assertNotIn('https://',json.dumps(report['sourceReads']))
            return report,state['businessQueue']['tried'],get.call_count

    def test_same_failed_document_is_one_read(self):
        u='https://example.org/detail'
        report,tried,calls=self.batch([[u],[u]],w.FetchError('source HTTP 404'))
        self.assertEqual(calls,1)
        self.assertEqual(report['sourceReads']['example.org'],{'attempted':1,'fetchErrors':1,
            'error.http_404':1,'pageReused':1,'sharedErrors':1,'shared.http_404':1})
        self.assertEqual(report['stats']['attempted'],1)
        self.assertTrue(all(list(x.values())==['2027-01-07T00:00:00Z'] for x in tried.values()))

    def test_skip_generic_listing_but_keep_next_source(self):
        u='https://www.szse.cn/market/product/stock/list/index.html'
        report,tried,calls=self.batch([[u],[u,'https://z.example.org/detail']],[PAGE])
        self.assertEqual((calls,len(tried),report['stats']['listingOnlySkipped']),(1,1,2))
        self.assertEqual(report['sourceReads'],{'z.example.org':{'attempted':1,'newNoEvidence':1}})
        self.assertFalse(b.listing_only('https://www.szse.cn/disclosure/article.html'))

    def test_partial_outage_preserves_other_hosts(self):
        urls=[['https://example.org/'+str(i)] for i in range(5)]+[['https://other.org/about']]
        report,tried,calls=self.batch(urls,[w.FetchError('source connection failed: TimeoutError')]*3+[PAGE])
        self.assertEqual((calls,len(tried)),(4,4))
        self.assertEqual(report['sourceReads']['example.org'],dict(attempted=3,fetchErrors=3,
                          deferred=2,**{'error.timeout':3}))
        self.assertEqual(report['sourceReads']['other.org']['newNoEvidence'],1)

    def test_respect_rate_limit_and_window(self):
        report,tried,calls=self.batch([['https://example.org/a'],['https://example.org/b']],w.FetchError('source HTTP 429'))
        self.assertEqual((calls,len(tried),report['stats']['sourceDeferred']),(1,1,1))
        self.assertEqual(report['sourceReads']['example.org']['error.http_429'],1)
        self.assertEqual(b.cooldown_days('http_429'),7)
        self.assertEqual(b.cooldown_days('connection'),3)


class AdditionalBusinessSources(TestCase):
    def test_explicit_subject(self):
        url='https://example.org/article'
        def read(text):
            return b.statement(INV[K],dict(text=text,sourceOwnership={'kind':'unresolved'}),url)
        for prefix in ('，','成立于2010年，','（以下简称“星蓝芯片”），','(简称"星蓝芯片"), '):
            line=LEGAL+prefix+'主要从事光通信芯片的研发与制造'
            self.assertEqual(read(line),line)
        for tail in ('（简称“别家”），主要从事芯片研发生产','，其客户主要从事光通信芯片的研发',
                     '，主要从事光通信芯片研发但已停止经营','，主要从事子公司软件开发'):
            self.assertIsNone(read(LEGAL+tail))

    def test_english_only_verified_owner(self):
        company=dict(INV[K],name='AsterCo')
        def read(line,key=K,kind='official'):
            page=dict(text=line,sourceOwnership=dict(kind=kind,companyId=key))
            return b.statement(company,page,'https://example.org/about')
        line='AsterCo is a manufacturer of optical sensors.'
        self.assertEqual(read(line),line)
        self.assertIsNone(read(line,key='other'))
        self.assertIsNone(read(line,kind='unresolved'))
        for tail in ('is a manufacturer of products','is a developer of software for other companies',
                     'is a provider of software, not hardware','is a manufacturer of sensors?'):
            self.assertIsNone(read('AsterCo '+tail))

    def test_reuse_bound_issuer_without_terms(self):
        code='300001'
        url=b.SINA.format(code)
        line='进口木材供应链管理的综合物流服务'
        f=b.SharedFetcher()
        def check(text):
            page=dict(finalUrl=url,contentHash='a'*64,
                      text='新浪财经 星蓝芯片(300001) 公司名称: '+LEGAL+' 公司英文名称: X 主营业务: '+text+' ↑')
            future=b.Future()
            future.set_result(page)
            f.pending[url]=future
            return dict(code=code,identity=b.identity(LEGAL),fact=b.issuer(LEGAL,code,page))
        valid=check(line)
        self.assertFalse(valid['fact']['terms'])
        self.assertEqual(b.issuer_source(LEGAL,valid,f),(line,url,'a'*64))
        self.assertIsNone(b.issuer_source('错配',valid,f))
        self.assertIsNone(b.issuer_source(LEGAL,dict(valid,code='300002'),f))
        self.assertIsNone(b.issuer_source(LEGAL,dict(valid,fact=dict(valid['fact'],hash='b'*64)),f))
        for suffix in (' 计划开发软件',' 电话123456789',' 公司名称:其他',' 主营业务:其他',' 已停止经营','。其他服务'):
            self.assertIsNone(b.issuer_source(LEGAL,check(line+suffix),f))
        future=b.Future()
        f.pending[url]=future
        self.assertIsNone(b.issuer_source(LEGAL,valid,f))
        future.set_exception(w.FetchError('source HTTP 404'))
        self.assertIsNone(b.issuer_source(LEGAL,valid,f))

    def test_review_requires_original_pair_and_unmodified_summary(self):
        for k,item in b.REVIEWED.items():
            self.assertIn(k,b.cohort())
            self.assertNotEqual(item['anchor'],item['url'])
            self.assertTrue(b.allowed(item['anchor']))
            row=dict(name=item['name'],registeredName=item['legal'],nameSources=[item['anchor']])
            line,url,digest=b.reviewed_source(k,row)
            entry=b.archive_fact(row,k,line,url,digest,'reviewed',NOW)
            self.assertTrue(b.valid_fact(k,row,entry))
            for attr,val in [('name','测试'),('registeredName','其他'),('nameSources',[])]:
                self.assertFalse(b.valid_fact(k,dict(row,**{attr:val}),entry))
            for attr,val in [('id',K),('url',URL),('text',line+'服务'),('hash','a'*64)]:
                self.assertFalse(b.valid_fact(k,row,dict(entry,**{attr:val})))

    def test_reviewed_issuer_binds_original_profile_and_exchange(self):
        k,item=next((k,it) for k,it in b.REVIEWED.items() if 'issuerCode' in it)
        row=dict(name=item['name'],registeredName=item['legal'],nameSources=[item['anchor']])
        record=b.archive_fact(row,k,*b.reviewed_source(k,row),'reviewed',NOW)
        for change in (dict(contentHash=''),dict(issuerCode=''),dict(contentHash='b'*64),
                       dict(issuerCode='300000'),dict(url=b.SINA.format('600000')),
                       dict(text='子公司提供研发服务')):
            with patch.dict(b.REVIEWED,{k:item|change}):
                self.assertFalse(b.valid_fact(k,row,record))
                if change!=dict(contentHash='b'*64):
                    self.assertIsNone(b.reviewed_source(k,row))
        for change in (dict(identityCandidates=['another']),dict(redirect=K),
                       dict(namesakes=[K]),dict(classification=dict(status='identity_conflict')),
                       dict(nameSources=[],sourceUrls=[item['anchor']])):
            self.assertFalse(b.valid_fact(k,row|change,record))

    def test_reviewed_issuer_requires_current_unique_roster_at_adoption_and_publication(self):
        k,item=next((k,it) for k,it in b.REVIEWED.items() if 'issuerCode' in it)
        row=dict(name=item['name'],registeredName=item['legal'],nameSources=[item['anchor']],events=[])
        inv={k:dict(row,companyId=k)}
        code=item['issuerCode']
        state=dict(companies={k:dict(active=True)},primaryReviewPending=[],issuerChecks={},
                   profileChecks={},subsectorChecks={},businessQueue={'scan':{'next':'2027'}})
        f=b.SharedFetcher()
        with TemporaryDirectory() as d, patch.object(b,'cohort',return_value={k}), patch.object(
                f,'json',return_value={k:row}), patch.object(f,'page',side_effect=AssertionError):
            def run(tickers):
                state['sourceDirectory']=dict(tickers=tickers)
                return b.run(state,inv,f,Path(d),NOW,bootstrap=True)['newRecords']
            self.assertEqual(run({}),0)
            self.assertEqual(run({k:'000000'}),0)
            self.assertEqual(run({k:code,K:code}),0)
            for field in ('primaryReviewPending','deferredPublication'):
                state[field]=[k]
                self.assertEqual(run({k:code}),0)
                state[field]=[]
            state['companies'][k]['quarantinedClassifications']=['held']
            self.assertEqual(run({k:code}),0)
            del state['companies'][k]['quarantinedClassifications']
            self.assertEqual(run({k:code}),1)
            self.assertEqual(run({k:code}),0)
            self.assertEqual(list(publish.evidence(state,{k:row}))[0][1],'headline')
            state['sourceDirectory']['tickers'][K]=code
            self.assertFalse(list(publish.evidence(state,{k:row})))
            self.assertIn(k,state['businessQueue']['facts'])

    def test_only_dedicated_bootstrap_reads_additional_reviewed_issuer_shards(self):
        reviews={k:v for k,v in b.REVIEWED.items() if v.get('issuerCode')}
        rows={k:dict(name=v['name'],registeredName=v['legal'],nameSources=[v['anchor']])
              for k,v in reviews.items()}
        inv={k:dict(row,companyId=k) for k,row in rows.items()}
        prefixes={k[:2] for k in rows}
        self.assertGreater(len(prefixes),4)
        for dedicated in (False,True):
            f=b.SharedFetcher()
            state=dict(companies={},businessQueue={'scan':{'next':'2027'}},
                       sourceDirectory={'tickers':{k:v['issuerCode'] for k,v in reviews.items()}})
            def shard(url):
                return {k:v for k,v in rows.items() if k[:2]==url[-7:-5]}
            with TemporaryDirectory() as d, patch.object(b,'cohort',return_value=set(rows)), patch.object(
                    f,'json',side_effect=shard) as fetch, patch.object(f,'page',side_effect=AssertionError):
                b.run(state,inv,f,Path(d),NOW,bootstrap=dedicated)
                self.assertEqual(fetch.call_count,min(len(prefixes),32) if dedicated else 4)
                self.assertEqual(len({k[:2] for k in state['businessQueue']['facts']}),fetch.call_count)

    def test_dedicated_run_drains_event_reviews_without_refetching_or_relaxing_holds(self):
        reviews={k:v for k,v in b.REVIEWED.items() if not v.get('issuerCode') and v['url']!=v['anchor']}
        by_shard={k[:2]:k for k in reviews}
        chosen=list(by_shard.values())[:14]
        self.assertGreaterEqual(len(chosen),12)
        rows={k:dict(name=reviews[k]['name'],registeredName=reviews[k]['legal'],
                     events=[['deal.html?id='+K,'2026-12-17','','',[],[reviews[k]['anchor']]]])
              for k in chosen}
        inv={k:dict(row,companyId=k) for k,row in rows.items()}
        def state():
            return dict(companies={k:dict(active=True) for k in chosen},businessQueue={'scan':{'next':'2027'}})
        def run(s,dedicated,protected=()):
            f=b.SharedFetcher()
            def shard(url):
                return {k:v for k,v in rows.items() if k[:2]==url[-7:-5]}
            with TemporaryDirectory() as d, patch.object(b,'cohort',return_value=set(rows)), patch.object(
                    f,'json',side_effect=shard) as fetch, patch.object(f,'page',side_effect=AssertionError):
                b.run(s,inv,f,Path(d),NOW,bootstrap=dedicated,protected=protected)
                return fetch.call_count,set(s['businessQueue']['facts'])
        ordinary=state()
        self.assertEqual(run(ordinary,False)[0],4)
        dedicated=state()
        self.assertEqual(run(dedicated,True),(len(chosen),set(chosen)))
        self.assertEqual(run(dedicated,True),(0,set(chosen)))
        held=state()
        held['primaryReviewPending']=chosen[:1]
        held['deferredPublication']={chosen[1]:{}}
        held['companies'][chosen[2]]['quarantinedClassifications']=['hold']
        rows[chosen[3]]['events']=[]
        rows[chosen[4]]['namesakes']=[K]
        rows[chosen[5]]['classification']=dict(status='identity_conflict')
        rows[chosen[6]]['registeredName']='另一主体'
        rows[chosen[7]]['identityCandidates']=[K]
        self.assertEqual(run(held,True,chosen[8:9])[1],set(chosen[9:]))

    def test_review_once_without_io_or_relaxing_holds(self):
        k,item=next(iter(b.REVIEWED.items()))
        row=dict(name=item['name'],registeredName=item['legal'],nameSources=[item['anchor']],events=[])
        state=dict(companies={},businessQueue={'scan':{'next':'2027'}})
        inv={k:dict(row,companyId=k)}
        f=b.SharedFetcher()
        f.shards['loaded']={k:row}
        with TemporaryDirectory() as folder, patch.object(f,'page',side_effect=AssertionError), patch.object(b,'cohort',return_value={k}):
            def run(**kw):
                return b.run(state,inv,f,Path(folder),NOW,**kw)
            self.assertEqual(run(protected={k})['newRecords'],0)
            row['namesakes']=['another']
            self.assertEqual(run()['newRecords'],0)
            del row['namesakes']
            first=run()
            self.assertEqual(first['stats']['reviewedReused'],1)
            self.assertEqual(first['newRecords'],1)
            self.assertEqual(run()['newRecords'],0)
            self.assertEqual(set(state['businessQueue']['facts']),{k})

    def test_missing_reviewed_shard_uses_cached_public_profile_only(self):
        k,item=next(iter(b.REVIEWED.items()))
        row=dict(name=item['name'],registeredName=item['legal'],nameSources=[item['anchor']],events=[])
        state=dict(companies={},businessQueue={'scan':{'next':'2027'}})
        inv={k:dict(row,companyId=k)}
        f=b.SharedFetcher()
        with TemporaryDirectory() as d, patch.object(f,'page',side_effect=AssertionError), patch.object(
                w.PublicFetcher,'json',return_value={k:row}) as read, patch.object(b,'cohort',return_value={k}):
            def run(**kw):
                return b.run(state,inv,f,Path(d),NOW,**kw)
            self.assertEqual(run(protected={k})['newRecords'],0)
            read.assert_not_called()
            report=run()
            self.assertEqual(report['stats']['reviewProfilesLoaded'],1)
            self.assertEqual(report['stats']['reviewedReused'],1)
            self.assertNotIn('attempted',report['stats'])
            self.assertEqual(run()['newRecords'],0)
            read.assert_called_once_with(b.urljoin(w.DEFAULT_BASE,'records/company-'+k[:2]+'.json'))

    def test_review_profile_unavailable_or_wrong_anchor_never_adopts(self):
        k,item=next(iter(b.REVIEWED.items()))
        inv={k:dict(companyId=k,name=item['name'])}
        for reply in [w.FetchError('offline'),{k:dict(name=item['name'],registeredName=item['legal'])}]:
            state=dict(companies={},businessQueue={'scan':{'next':'2027'}})
            f=b.SharedFetcher()
            with TemporaryDirectory() as d, patch.object(f,'page',side_effect=AssertionError), patch.object(
                    f,'json',side_effect=[reply]), patch.object(b,'cohort',return_value={k}):
                report=b.run(state,inv,f,Path(d),NOW)
                self.assertEqual(report['newRecords'],0)
                self.assertNotIn(k,state['businessQueue']['facts'])

class NamedEvidence(TestCase):
    def test_bound_subject_and_reported_provider(self):
        url='https://www.prnewswire.com/news-releases/demo'
        company=dict(companyId=K,name='AsterCo',sourceUrls=[url],registeredName='AsterCo, Inc.')
        line='AsterCo is the AI workspace for risk analysis.'
        text='AsterCo raises capital\nNews provided by AsterCo\nAbout AsterCo\n'+line
        def read(value,co=company,final=url):
            return b.statement(co,dict(text=value,sourceOwnership={'kind':'third_party','companyId':K},finalUrl=final),url)
        self.assertEqual(read(text),line[:-1])
        for bad in (text.replace('by AsterCo','by RivalCo'),text.replace('About AsterCo','About RivalCo'),
                    text.replace('is the','is not the'),text.replace('risk analysis','other companies'),
                    text.replace('AsterCo raises','RivalCo raises'),text+'\nNews provided by RivalCo'):
            self.assertIsNone(read(bad))
        self.assertIsNone(read(text,final='https://elsewhere.com/news'))
        for change in [dict(namesakes=['another']),dict(registeredName='RivalCo'),dict(sourceUrls=[])]:
            self.assertIsNone(read(text,dict(company,**change)))

    def test_explicit_product_owner(self):
        u='https://example.org/story'
        legal='深圳星蓝芯片科技有限公司'
        co=dict(companyId=K,name='星蓝芯片',registeredName=legal,sourceUrls=[u])
        text=legal+'（以下简称“星蓝芯片公司”）发布消息。星蓝芯片公司成立于2022年，位于深圳，核心产品涵盖网络交换芯片，面向数据中心。'
        def read(t):
            return b.statement(co,dict(text=t,sourceOwnership={'kind':'unresolved'}),u)
        self.assertEqual(read(text),'核心产品涵盖网络交换芯片')
        for bad in [text.replace('星蓝芯片公司','同行科技公司'),text.replace('位于深圳','其客户'),
                    text.replace('芯片公司成立','光学公司成立'),text.replace('位于深圳','已停止生产')]:
            self.assertIsNone(read(bad))

    def test_audit_separates_host_success_from_subject_approval(self):
        def fetch(url,now):
            return dict(text='Unrelated issuer',contentHash='a'*64,sourceOwnership=dict(kind='third_party'))
        url='https://example.org/story'
        report,_,calls=SourceAttribution().batch([[url],[url]],fetch)
        self.assertEqual(calls,1)
        decisions=report['readDecisions']
        self.assertEqual([d['shared'] for d in decisions],[False,True])
        self.assertEqual({d['reason'] for d in decisions},{'no_bound_subject'})
        self.assertNotIn(url,str(decisions))
        self.assertNotIn('Unrelated issuer',str(decisions))

class OfficialBusinessSpecificity(TestCase):
    def test_generic_benefit_is_not_a_product(self):
        company = {'name':'Vestwell','companyId':K}
        page = {'sourceOwnership':{'companyId':K,'kind':'official'}}
        for obj in ('powerful solutions to reduce employee stress and increase financial security.',
                    'innovative solutions for a better future.', 'services to support your business.'):
            page['text']='Vestwell offers '+obj
            self.assertIsNone(b.statement(company,page,'https://www.vestwell.com/'))
        page['text']='Vestwell offers workplace retirement savings plans for small businesses.'
        self.assertEqual(b.statement(company,page,'https://www.vestwell.com/'),page['text'])

class IndependentBusinessTest(TestCase):
    def setUp(self):
        self.fetcher=b.SharedFetcher()
        self.co=dict(ROW,id=K,companyId=K,seedSourceUrls=[URL])
        result=dict(reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')
        self.task=dict(active=True,status='identity_conflict',company=self.co,result=result)
        self.state=dict(companies={K:self.task},businessQueue={})
        self.coverage=dict(rows={K:[3,3,0]})

    def read(self):
        with patch.object(b,'reviewed_names',return_value={}),patch.object(self.fetcher,'page',return_value=PAGE):
            return b.independent_reviews(self.state,self.coverage,INV,self.fetcher,NOW,set(),{})['decisions']

    def test_review_only_cooldown_and_changed_binding(self):
        self.assertEqual(self.read()[0]['title'],'光通信芯片研发商')
        self.assertEqual(self.read(),[])
        self.assertNotIn('facts',self.state['businessQueue'])
        self.assertEqual(self.task['status'],'identity_conflict')
        self.co['registeredName']='其他股份有限公司'
        self.assertEqual(self.read(),[])

    def test_cached_review_expires_and_never_confirms_a_product(self):
        self.read()
        def check(now):
            with patch.object(b,'reviewed_names',return_value={}),patch.object(
                    self.fetcher,'page',return_value=PAGE) as fetch:
                result=b.independent_reviews(self.state,self.coverage,INV,self.fetcher,now,set(),{})
                return result['cachedReviewOnly'],fetch.call_count
        cached,calls=check(NOW)
        self.assertEqual(calls,0)
        self.assertEqual(cached[0]['title'],'光通信芯片研发商')
        self.task['profileHolds']=['hold']
        self.assertEqual(check(NOW),([],0))
        self.task.pop('profileHolds')
        self.assertEqual(check(NOW),([],0))
        self.assertEqual(check(NOW+b.timedelta(days=22)),([],1))
        self.assertNotIn('facts',self.state['businessQueue'])

    def test_project_reuses_only_same_bound_page_already_requested(self):
        self.co['seedSourceUrls']=[]
        self.task.update(status='evidence_gap',result={})
        def check(legal):
            with patch.object(b,'reviewed_names',return_value={}),patch.object(
                    self.fetcher,'page',return_value=PAGE):
                return b.independent_reviews(self.state,self.coverage,INV,self.fetcher,NOW,set(),{},
                    projects={K:(ROW['name'],legal,URL)})['decisions']
        self.assertFalse(check(LEGAL))
        self.fetcher.pending[URL]=object()
        self.assertFalse(check('其他股份有限公司'))
        self.assertTrue(check(LEGAL)[0]['shared'])
        self.assertNotIn('facts',self.state['businessQueue'])

    def test_financing_rounds_share_one_press_review_and_skip_unsupported_links(self):
        press='https://www.chinaventure.com.cn/news/2025/01/123.html'
        event=['id','time','round','amount',[],[press,press+'.pdf','https://qcc.com/a']]
        public={K:dict(ROW,events=[event,event])}
        self.co['seedSourceUrls']=[]
        with patch.object(b,'reviewed_names',return_value={}),patch.object(
                self.fetcher,'page',return_value=dict(PAGE,finalUrl=press)) as fetch:
            report=b.independent_reviews(self.state,self.coverage,INV,self.fetcher,NOW,set(),public)
            fetch.assert_called_once_with(press,NOW)
            self.assertEqual(len(report['decisions']),1)
            self.assertNotIn('facts',self.state['businessQueue'])

    def test_hold_and_real_conflict_never_pass(self):
        self.task['profileHolds']=['hold']
        self.assertEqual(self.read(),[])
        self.task.pop('profileHolds')
        self.task['result']['reason']='主体冲突'
        self.assertEqual(self.read(),[])

    def test_archived_review_has_no_product_due_or_public_side_effects(self):
        self.task.update(status='fetch_error',nextCheckAt='2027-01-01T00:00:00Z')
        self.state.update(primaryReviewPending=[K])
        fact=dict(provider='direct',source=URL,url=URL,brand=ROW['name'],row='c'*64,headline='光通信芯片研发商')
        item=dict(id=K,legal=LEGAL,fact=fact,next='2027-01-01T00:00:00Z')
        self.state['profileChecks']={URL:item}
        self.state['subsectorChecks']={URL:item}
        def scan():
            return b.archived_review_queue(self.state,self.coverage,INV,NOW,set())
        self.assertEqual([x['id'] for x in scan()],[K])
        self.assertEqual(self.state['primaryReviewPending'],[K])
        self.assertEqual(self.state['businessQueue'],{})
        self.assertEqual(b.archived_review_queue(self.state,self.coverage,INV,NOW,{K}),[])
        for change in [dict(id='b'*24),dict(legal='其他有限公司'),dict(fact=dict(fact,row='f'*64)),
                       dict(fact=dict(fact,headline='其他业务'))]:
            self.state['subsectorChecks'][URL]=item|change
            self.assertEqual(scan(),[])

    def test_compact_company_needs_consistent_reviewed_name(self):
        self.co['registeredName']=''
        self.task.update(status='fetch_error')
        fact=dict(provider='direct',source=URL,url=URL,brand=ROW['name'],row='c'*64,headline='光通信芯片研发商')
        self.state['profileChecks']={URL:dict(id=K,legal=LEGAL,fact=fact,next='2027-01-01T00:00:00Z')}
        def scan(binding):
            with patch.object(b,'reviewed_names',return_value={K:binding}):
                return b.archived_review_queue(self.state,self.coverage,{K:self.co},NOW,set())
        self.assertEqual(len(scan(ROW)),1)
        for bad in [{},dict(ROW,name='其他'),dict(ROW,registeredName='其他有限公司')]:
            self.assertEqual(scan(bad),[])
