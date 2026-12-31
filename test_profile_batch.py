import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import classification_worker as w
from profile_batch import ParallelReview, after_source, decide_profiles, protected, select
from profile_evidence import resolve, direct_page, read_archive, distinctive
from profile_projection import verify_index, validate
from record_identity import stable_id
from test_classification_worker import make_state, Fetcher, NOW, A, B, C, D

LEGAL='宁波星蓝芯片科技有限公司'
LINK='https://m.pedaily.cn/vc/company/152.html'
ROW=dict(brand='星蓝芯片',url=LINK,source='https://m.pedaily.cn/vc/invest/v1556',provider='pedaily',label='芯片半导体',row='2345')
INV={A:dict(name=LEGAL,rootId='unknown')}


def proposals(rows,aliases=None,manual=None,owners=None,links=None,inv=None):
    return resolve(inv or INV,aliases or {},manual or {},set(),rows,owners or {},links or {A:{LINK}},{})[0]


class SourceTests(unittest.TestCase):
    def test_name_cannot_be_guessed_and_one_listing_is_insufficient(self):
        self.assertEqual(proposals({}),{})
        self.assertEqual(proposals({A:[ROW]},links={B:{LINK}}),{})
        self.assertEqual(proposals({A:[ROW,dict(ROW,source=ROW['source']+'-p2')]},links={B:{LINK}}),{})
        other=dict(ROW,source='https://m.pedaily.cn/vc/vc/234.html')
        result=proposals({A:[ROW,other]},links={B:{LINK}})[A]
        self.assertEqual((result['name'],result['root']),('星蓝芯片','chips-computing'))
        validate(A,result)

    def test_different_legal_name_on_one_source_blocks_it(self):
        self.assertEqual(proposals({A:[ROW]},owners={LINK:{'其他公司'}}),{})

    def test_generic_or_collision_does_not_change_title(self):
        for name in ['芯片半导体','虚拟现实','未知','微光智造','星蓝<科技','+星蓝','星蓝有限公司']:
            self.assertFalse(distinctive(name,LEGAL))
        self.assertNotIn('name',proposals({A:[ROW]},aliases={B:['星蓝芯片']},inv={**INV,B:dict(name='其他公司',rootId='ai')})[A])
        self.assertNotIn('name',proposals({A:[ROW]},manual={A:dict(name='星蓝',registeredName=LEGAL)})[A])
        self.assertNotIn('name',proposals({A:[ROW,dict(ROW,brand='星蓝科技')]})[A])
        self.assertEqual(proposals({A:[ROW]},inv={A:INV[A],B:INV[A]}),{})

    def test_sector_conflict_and_existing_sector(self):
        self.assertNotIn('root',proposals({A:[ROW,dict(ROW,label='新能源')]})[A])
        self.assertNotIn('root',proposals({A:[dict(ROW,label='商业服务')]})[A])
        self.assertNotIn('root',proposals({A:[ROW]},inv={A:dict(INV[A],rootId='health')})[A])

    def test_exact_header_and_no_related_company(self):
        p=dict(finalUrl=LINK,contentHash='f'*64,
               text='星蓝芯片_芯片研发商|投资界\n星蓝芯片\n最新轮次 A轮 所属行业 芯片半导体\n工商信息显示， 宁波星蓝芯片科技有限公司 法定代表人 某某')
        self.assertEqual(direct_page(LEGAL,LINK,p)['brand'],'星蓝芯片')
        self.assertIsNone(direct_page('上海星蓝芯片科技有限公司',LINK,p))
        self.assertIsNone(direct_page(LEGAL,LINK,dict(p,finalUrl=LINK+'?next=1')))
        self.assertIsNone(direct_page(LEGAL,LINK,dict(p,text=p['text'].replace('工商','AI市场洞察 工商'))))

    def test_website_is_a_lead_only_after_registration(self):
        u='https://pitchhub.36kr.com/project/123'
        p=dict(finalUrl=u,contentHash='a'*64,text='星蓝芯片 | 项目信息-36氪\n星蓝芯片 A轮\n官方网址：https://example.org/\n项目简介\n工商全称 宁波星蓝芯片科技有限公司 英文全称 Example')
        fact=direct_page(LEGAL,u,p)
        self.assertEqual(fact['website'],'https://example.org/')
        self.assertNotIn('root',fact)
        self.assertIsNone(direct_page(LEGAL,u,dict(p,text=p['text'].replace('宁波','上海'))))

    def test_qcc_requires_same_published_event_source_and_legal_name(self):
        with TemporaryDirectory() as folder:
            p=Path(folder)/'qcc-candidates'
            p.mkdir()
            token='a'*32
            source='https://www.qcc.com/investor/'+token+'.html'
            firm='https://www.qcc.com/firm/'+'b'*32+'.html'
            x=dict(cid='canonical',source=source,firm=firm,day='2020-01-01',stage='B轮',eid='event',company=LEGAL,
                   brand='星蓝芯片',page=1,row=2)
            (p/(token+'.json')).write_text(json.dumps([x]))
            key=stable_id('company','canonical')
            def run(day=x['day'],urls=(firm,source),legal=LEGAL):
                return read_archive(p.parent,{key:legal},{(key,'event'):(day,x['stage'],set(urls))})[0]
            self.assertEqual(run()[key][0]['brand'],'星蓝芯片')
            self.assertFalse(run('2020-01-02'))
            self.assertFalse(run(urls=[firm]))
            self.assertFalse(run(legal='其他有限公司'))

    def test_untrusted_source_not_published(self):
        d=proposals({A:[ROW]})[A]
        d['proof'][0]['source']='https://example.com/?private=1'
        with self.assertRaises(ValueError):
            validate(A,d)

    def test_snapshot_alignment(self):
        with self.assertRaises(w.InventoryError):
            decide_profiles(INV,[[A,'错名',[]]],{}, {},Path('.'),None,NOW,0)

    def test_live_report_requires_both_indexes_and_legal_alias(self):
        d=proposals({A:[ROW]})
        data={'answer-companies.json':[[A,'星蓝芯片',[LEGAL]]],'industry-company-1.json':{A:['chips-computing','','星蓝芯片']}}
        self.assertEqual(verify_index(d,data.get),dict(liveNames=1,livePrimary=1,notConfirmed=[]))
        data['answer-companies.json'][0][2]=[]
        self.assertEqual(verify_index(d,data.get)['notConfirmed'],[A])


class BatchTests(unittest.TestCase):
    def test_spare_slots_promote_only_overdue_single_gaps_with_links(self):
        from copy import deepcopy
        keys=[f'{i:024x}' for i in range(120)]
        state=make_state(*keys)
        tasks=state['companies']
        for k in keys:
            tasks[k]['company'].update(rootId='finance',seedSourceUrls=[])
        stale=keys[84:]
        for k in stale:
            tasks[k].update(status='evidence_gap',attempts=1)
        state['businessQueue']={'seenLinks':dict.fromkeys(stale,True)}
        state['deferredPublication']={stale[0]:{}}
        state['primaryReviewPending']=[stale[1]]
        state['recentFinancing']=[keys[1],stale[2]]
        tasks[stale[3]]['lastVerified']={'decision':'accepted'}
        tasks[stale[4]]['nextCheckAt']=w.iso(NOW+timedelta(days=1))
        tasks[stale[5]]['status']='identity_conflict'
        tasks[stale[6]]['company']['identityCandidates']=['other']
        tasks[stale[7]]['requeueReason']='audit'
        tasks[stale[8]]['quarantinedClassifications']=['x']
        tasks[stale[9]]['status']='verified'
        coverage=dict(run='42',rows={k:([3,1,3] if k in stale else [1,1,0]) for k in keys})
        coverage['rows'][stale[10]]=[3,3,3]
        coverage['rows'][stale[11]]=[2,1,3]
        coverage['rows'][keys[3]]=[3,3,1]
        leads={keys[0]:LINK}
        old_state=deepcopy(state)
        with patch('profile_batch.prioritize_due_singles'):
            old=select(state,NOW,len(keys),leads,coverage=coverage)
        sample={}
        new=select(state,NOW,len(keys),leads,coverage=coverage,sample=sample)
        self.assertEqual(new[0],keys[0])
        self.assertNotIn(stale[4],new)
        self.assertCountEqual(new,old)
        self.assertNotEqual(old,new)
        self.assertEqual(len(new),len(set(new)))
        self.assertEqual(state,old_state)
        self.assertEqual(new[:23],select(state,NOW,23,leads,coverage=coverage))
        self.assertEqual(select(state,NOW,0,leads,coverage=coverage),[])
        for i,(left,right) in enumerate(zip(old,new)):
            if left==right:
                continue
            for k in (left,right):
                self.assertEqual(sample[k][0],'prioritized')
                self.assertNotIn(k,stale[:12]+[keys[0],keys[1],keys[3]])
            if right in stale:
                self.assertIn(i%10,(0,8))
                self.assertNotIn(left,stale)
                self.assertGreater(old.index(right),i)
            else:
                self.assertIn(left,stale)
        with patch('profile_batch.prioritize_due_singles') as promote:
            select(state,NOW,30,leads)
            promote.assert_not_called()

    def test_spare_slots_require_a_saved_source_and_never_replace_a_current_lead(self):
        from profile_batch import prioritize_due_singles
        keys=[A,B,C,D]
        tasks=make_state(*keys)['companies']
        tasks[B]['status']='rule_unmatched'
        tasks[C]['status']='fetch_error'
        tasks[D]['status']='evidence_gap'
        sample={k:['prioritized'] for k in keys}
        rows={A:[1,1,0],B:[1,3,3],C:[3,1,3],D:[3,3,0]}
        for ranks,expected in (
                ([2,2,2,2],[A,B,C,D]),([0,1,1,1],[A,B,C,D]),
                ([2,2,1,1],[C,B,A,D]),([2,1,1,1],[B,A,C,D])):
            order=list(keys)
            rank=dict(zip(keys,ranks))
            prioritize_due_singles(order,[0],tasks,set(),rows,sample,rank.get,{B,C,D})
            self.assertEqual(order,expected)
        rows[A]=[3,3,3]
        order=list(keys)
        prioritize_due_singles(order,[0],tasks,set(),rows,sample,rank.get,{B,C,D})
        self.assertEqual(order,[B,A,C,D])
        rows[A]=[3,3,0]
        order=list(keys)
        prioritize_due_singles(order,[0],tasks,set(),rows,sample,rank.get,{B,C,D})
        self.assertEqual(order,keys)

    def test_profiles_only_keeps_zero_attempts_and_never_completes_a_calibration(self):
        from copy import deepcopy
        state=make_state(A,B)
        worker=ParallelReview(state,Fetcher(),lambda s:None,now=lambda:NOW)
        with self.assertRaisesRegex(ValueError,'calibration'):
            worker.run_joint(0,{})
        self.assertNotEqual(state['ruleCalibration']['status'],'completed')
        state['ruleCalibration']['status']='completed'
        before=deepcopy(state)
        writes=[]
        worker=ParallelReview(state,Fetcher(),lambda s:writes.append(deepcopy(s)),now=lambda:NOW)
        worker.run_joint(0,{A:LINK})
        self.assertEqual(worker.report['selected'],0)
        self.assertEqual(worker.report['attempted'],0)
        self.assertEqual(writes,[before])
        self.assertEqual(state,before)

    def test_reviewed_path_requires_the_exact_prior_source_and_no_true_conflict(self):
        from profile_batch import retain_reviewed_paths
        from copy import deepcopy
        root='chips-computing'
        item=dict(companyId=A,id=A,rootId=root,name='星蓝芯片',originalDirection='芯片半导体')
        d=dict(root=root,raw=item['originalDirection'],legal=LEGAL,url=LINK,hash='b'*64,
               headline='毫米波雷达芯片研发商',group='半导体',direction='毫米波雷达芯片')
        prior=dict(companies={A:dict(item,status='queued')},subsectorDecisions={A:d})
        check=dict(id=A,legal=LEGAL,next=w.iso(NOW+timedelta(days=1)),
                   fact=dict(url=LINK,provider='direct',brand=item['name'],row=d['hash'],headline=d['headline']))
        state=dict(companies={A:dict(active=True,company=item)},subsectorChecks={LINK:check})
        approved=[item['name'],d['hash'],LINK,root,'芯片设计',d['direction']]
        tax=dict(companyLevels={A:0},levelPaths=[[root,d['raw'],d['group'],d['direction']]])
        def attempt(ambiguous=0,reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',frozen=()):
            v=deepcopy(prior)
            v['companies'][A].update(status='identity_conflict',reason=reason,
                                    diagnostics=dict(counts=dict(ambiguousMatches=ambiguous)))
            original=deepcopy(state)
            with patch('industry_v2.approved_product_index',return_value={A:approved}):
                kept=retain_reviewed_paths(v,prior,state,{A:item},tax,{A:LEGAL},frozen,NOW)
            self.assertEqual(state,original)
            self.assertEqual(v==prior,bool(kept))
            return kept
        self.assertTrue(attempt())
        self.assertFalse(attempt(ambiguous=1))
        self.assertFalse(attempt(reason='证据不足以区分同名主体并核准产品。'))
        self.assertFalse(attempt(frozen={A}))
        check['fact']['row']='1'*64
        self.assertFalse(attempt())
        check['fact']['row']=d['hash']
        check['next']=w.iso(NOW)
        self.assertFalse(attempt())

    def test_retaining_a_reviewed_header_cannot_change_it_or_bypass_a_missing_legal_binding(self):
        import profile_subsectors as levels
        from profile_batch import retain_reviewed_paths
        root='health'
        row=dict(companyId=A,id=A,rootId=root,name=LEGAL,originalDirection='医疗器械',status='queued')
        d=dict(root=root,raw='医疗器械',legal=LEGAL,url=LINK,hash='d'*64,
               headline='耳鼻咽喉科医疗器械制造商',group='医疗器械与诊断',direction='耳鼻咽喉科医疗器械')
        pin=levels.title_binding(A,root,d['raw'],LEGAL,LINK,d['hash'],d['headline'],d['group'],d['direction'])
        check=dict(id=A,legal=LEGAL,next=w.iso(NOW+timedelta(days=1)),
                   fact=dict(url=LINK,provider='direct',brand=LEGAL,row=d['hash'],headline=d['headline']))
        state=dict(companies={A:dict(active=True,company=row)},profileChecks={LINK:check})
        tax=dict(companyLevels={A:0},levelPaths=[[root,d['raw'],d['group'],d['direction']]])
        prior=dict(companies={A:row},subsectorDecisions={A:d})
        with patch.object(levels,'title_reviews',return_value={A:[d['group'],d['direction'],pin]}):
            for legal,expected in [(LEGAL,True),('不同主体',False)]:
                v=dict(companies={A:row})
                result=retain_reviewed_paths(v,prior,state,{A:row},tax,{A:legal},set(),NOW)
                self.assertEqual(bool(result),expected)
                self.assertEqual(v==prior,expected)

    def test_homepages_require_complete_same_run_and_unique_bound_eligible_owner(self):
        from profile_batch import homepage_leads
        from website_index import keyhash
        co=dict(companyId=A,id=A,name='星蓝芯片',registeredName=LEGAL)
        other=dict(co,companyId=B,id=B,name='小星',registeredName='小星信息科技有限公司')
        receipt=dict(run='22',rows={A:[1,3,3],B:[3,3,3]})
        url='https://www.example.com/'
        site=dict(url=url,identity=keyhash(co))
        parts=['website-'+h+'.json'for h in '0123456789abcdef']
        files={n:dict(run='22',facts={})for n in parts}
        files['website-progress.json']=dict(run='22',shards=parts,verified=1)
        files['company-coverage.json']=dict(run='22')
        files[parts[1]]['facts'][A]=site
        task=dict(active=True,status='queued',nextCheckAt=w.iso(NOW))
        def run(frozen=(),leads=None,**kw):
            return homepage_leads(lambda u:files[u.split('/')[-1]],receipt,{A:co,B:other},
                                  dict(companies={A:dict(task,**kw)}),NOW,frozen,leads or {})
        self.assertEqual(run(),{A:(url,keyhash(co))})
        for options in [dict(frozen=[A]),dict(leads={A:'more'}),dict(status='identity_conflict'),
                        dict(nextCheckAt=w.iso(NOW+timedelta(days=1))),dict(lastVerified={'products':[1]})]:
            self.assertEqual(run(**options),{})
        unbound=dict(status='identity_conflict',companyId=A,name=co['name'],
            reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。',
            diagnostics=dict(counts=dict(ambiguousMatches=0)),
            sourceAssessments=[dict(kind='third_party',url=LINK,companyId=A)])
        def retry(**changes):
            return run(status='identity_conflict',result=dict(unbound,**changes))
        self.assertEqual(retry(),{A:(url,keyhash(co))})
        for change in [dict(companyId=B),dict(name='其他'),dict(reason='工商字段不一致'),
                       dict(products=[1]),dict(evidence=[1]),dict(sourceAssessments=[]),
                       dict(fetchErrors=[dict(url='https://example.com/news')]),
                       dict(diagnostics=dict(counts=dict(ambiguousMatches=1)))]:
            self.assertFalse(retry(**change))
        for change in [dict(kind='official'),dict(ownerQuote=LEGAL),dict(url=url),dict(companyId=B)]:
            self.assertFalse(retry(sourceAssessments=[dict(unbound['sourceAssessments'][0],**change)]))
        files[parts[0]]['run']='20'
        self.assertEqual(run(),{})
        files[parts[0]]['run']='22'
        site.update(identity=keyhash(other))
        self.assertEqual(run(),{})
        site.update(identity=keyhash(co),url='https://www.qcc.com/')
        self.assertEqual(run(),{})
        site.update(url=url)
        files[parts[2]]['facts'][B]=dict(url='https://example.com/',identity=keyhash(other))
        files['website-progress.json']['verified']=2
        self.assertEqual(run(),{})

    def test_homepage_is_a_fresh_lead_only_and_never_overrides_another_binding(self):
        from profile_batch import homepage_profile
        co=dict(companyId=A,id=A,name='星蓝芯片',registeredName=LEGAL)
        url='https://www.example.com/'
        from website_index import keyhash
        lead=(url,keyhash(co))
        result=homepage_profile(A,co,co,lead)
        self.assertEqual(result,dict(co,websiteUrl=url))
        compact=dict(co,registeredName='')
        self.assertEqual(homepage_profile(A,co,compact,lead),result)
        self.assertIs(homepage_profile(A,compact,compact,lead),compact)
        self.assertIs(homepage_profile(A,co,compact,(url,keyhash(compact))),co)
        context=w.company_context(co,result)
        self.assertEqual(context['officialDomains'],[])
        self.assertEqual(context['sourceUrls'][0],url)
        for row in [dict(co,id=B),dict(co,name='另一家公司'),dict(co,registeredName='其他有限公司'),
                    dict(co,namesakes=[B]),dict(co,website='https://company.example/'),
                    dict(co,classification=dict(status='identity_conflict'))]:
            self.assertIs(homepage_profile(A,row,co,lead),row)

    def test_reviewed_detail_requires_exact_home_and_fresh_owner(self):
        from profile_batch import homepage_profile, ProductReview
        from website_index import keyhash
        key='58dd55ce7b840a87eef5394d'
        url='https://www.embedway.com/product/detail/417'
        owner='恒为科技（上海）股份有限公司'
        company=dict(companyId=key,id=key,name='恒为科技',rootId='unknown',aliases=[],seedSourceUrls=[])
        row=dict(name='恒为科技',registeredName=owner)
        lead=('https://embedway.com/',keyhash(row))
        source=homepage_profile(key,row,company,lead)
        self.assertEqual(source['websiteUrl'],url)
        self.assertNotIn('websiteUrl',row)
        self.assertFalse(w.company_context(company,source)['officialDomains'])
        for changed,co,hint in [(dict(row,classification={'companyId':B}),company,lead),
                (dict(row,companyId=B),company,lead),(dict(row,id=B),company,lead),(row,dict(company,id=B),lead),
                (dict(row,namesakes=[A]),company,lead),(row,company,(lead[0],'a'*20)),
                (row,company,('https://example.com/',lead[1])),
                (dict(row,registeredName=LEGAL),company,(lead[0],keyhash(dict(name=LEGAL))))]:
            self.assertNotEqual(homepage_profile(key,changed,co,hint).get('websiteUrl'),url)
        for footer in (owner,LEGAL):
            state={}
            w.reconcile_inventory(state,{key:company},'v1',NOW)
            fetcher=Fetcher((key,))
            fetcher.profiles[key]=source
            fetcher.text=('OptiPlus U系列产品是恒为科技研发的一款高密度流量采集汇聚与分发设备。'
                          '\nCopyright © 2026 '+footer)
            job=ProductReview(state,fetcher,lambda _:None,now=lambda:NOW)
            job.process(key)
            self.assertEqual(fetcher.page_calls,[url])
            products=state['companies'][key]['result']['products']
            self.assertEqual([p['productName'] for p in products],['OptiPlus U'] if footer==owner else [])

    def test_coverage_requires_a_complete_stable_online_version(self):
        from profile_batch import coverage_snapshot
        anchor=dict(run='20',publicationGuard=1,companies=1)
        receipt=dict(run='20',rows={A:[2,3,3]})
        def check(index=receipt,marker=anchor):
            sequence=iter([anchor,index,marker])
            return coverage_snapshot(lambda _:next(sequence),{A:None},dict(run='20',linkageErrors=0))
        self.assertEqual(check(),receipt)
        self.assertIsNone(check(marker=dict(anchor,run='21')))
        self.assertIsNone(check(dict(receipt,run='19')))
        for rows in ({B:[2,3,3]},{A:[True,3,3]},{A:[4,3,3]},{}):
            self.assertIsNone(check(dict(receipt,rows=rows)))

    def test_gap_rank_preserves_source_due_original_and_reserved_positions(self):
        from profile_batch import gap_rank
        keys=[f'{i:024x}' for i in range(100,132)]
        state=make_state(*keys)
        state['recentFinancing']=[keys[4]]
        state['deferredPublication']={keys[9]:{}}
        for t in state['companies'].values():
            t['company']['seedSourceUrls']=[LINK]
        state['companies'][keys[2]]['nextCheckAt']=w.iso(NOW+timedelta(days=1))
        state['companies'][keys[3]]['nextCheckAt']=w.iso(NOW-timedelta(days=2))
        state['companies'][keys[6]]['company']['seedSourceUrls']=[]
        state['companies'][keys[7]]['status']='identity_conflict'
        old=select(state,NOW,len(keys),{keys[0]:LINK})
        coverage=dict(run='123',rows={k:[3,3,3] if i<20 else [1,3,3] for i,k in enumerate(keys)})
        sample={}
        new=select(state,NOW,len(keys),{keys[0]:LINK},coverage=coverage,sample=sample)
        self.assertCountEqual(old,new)
        self.assertNotIn(keys[2],new)
        self.assertFalse({keys[i] for i in (0,2,3,4,6,7,9)} & sample.keys())
        self.assertEqual(sum(r[0]=='original' for r in sample.values()),len(sample)//5)
        treatment=[k for k in new if k in sample and sample[k][0]=='prioritized']
        for i,k in enumerate(old):
            if k not in treatment:
                self.assertEqual(new[i],k)
        self.assertNotEqual(new,old)
        self.assertEqual(treatment,sorted(treatment,key=lambda k:gap_rank(coverage['rows'][k])))
        self.assertEqual([gap_rank(x) for x in ([1,3,3],[3,1,3],[3,3,0],[1,3,0],[0,0,0],[3,3,3])],
                         [0,1,1,2,3,4])
        self.assertEqual(new[:10],select(state,NOW,10,{keys[0]:LINK},coverage=coverage))

    def test_unverified_rule_rechecks_prioritize_missing_fields_without_moving_identity_reviews(self):
        from profile_batch import order_by_coverage
        keys=[f'{i:024x}' for i in range(100,175)]
        state=make_state(*keys)
        tasks=state['companies']
        # These due placeholders already have a cursor from a previous
        # classification rule. The fresh queue has no applicable verdict.
        for k in keys:
            tasks[k].update(attempts=2,result=dict(companyId=k,status='queued'))
            tasks[k]['company']['seedSourceUrls']=[]
        state['recentFinancing']=[keys[0]]
        state['deferredPublication']={keys[1]:{}}
        tasks[keys[2]]['lastVerified']={'decision':'accepted'}
        tasks[keys[3]]['company']['identityCandidates']=['x']
        tasks[keys[4]]['status']='identity_conflict'
        tasks[keys[5]]['result']['status']='identity_conflict'
        tasks[keys[6]]['quarantinedClassifications']=['x']
        tasks[keys[7]]['result']['companyId']=keys[-1]
        tasks[keys[8]]['requeueReason']='followup'
        tasks[keys[9]]['nextCheckAt']=w.iso(NOW+timedelta(hours=1))
        tasks[keys[10]]['nextCheckAt']=w.iso(NOW-timedelta(days=2))
        tasks[keys[11]]['result']['products']=['x']
        tasks[keys[12]]['result']['diagnostics']={'status':'unknown'}
        tasks[keys[13]]['status']='fetch_error'
        tasks[keys[14]].update(attempts=0,result={})
        rows={k:[3,3,3] if i<45 else [2,3,3] for i,k in enumerate(keys)}
        sample={}
        changed=list(order_by_coverage(keys,state,NOW,rows,lambda k:2,sample))
        self.assertCountEqual(changed,keys)
        self.assertEqual(changed[:15],keys[:15])
        self.assertEqual(set(sample),set(keys[15:]))
        self.assertEqual(sum(x[0]=='original' for x in sample.values()),12)
        for i,k in enumerate(keys[15:],15):
            if sample[k][0]=='original':
                self.assertEqual(changed[i],k)
        self.assertGreater(sum(rows[k]==[2,3,3] for k in changed[:35]),0)
        self.assertEqual(changed,list(order_by_coverage(keys,state,NOW,rows,lambda k:2,{})))

    def test_dispatch_preserves_protections_controls_and_prefix(self):
        from profile_batch import batch_plan
        from copy import deepcopy
        keys=[f'{i:024x}' for i in range(800)]
        state=make_state(*keys)
        tasks=state['companies']
        for k in keys:
            tasks[k]['company']['seedSourceUrls']=[LINK]
        state['recentFinancing']=[keys[0]]
        state['primaryReviewPending']=[keys[1]]
        state['deferredPublication']={keys[2]:{}}
        tasks[keys[3]]['lastVerified']={'decision':'accepted'}
        tasks[keys[4]]['status']='identity_conflict'
        tasks[keys[5]]['company']['namesakes']=['other']
        tasks[keys[6]]['nextCheckAt']=w.iso(NOW+timedelta(days=1))
        tasks[keys[7]]['requeueReason']='review'
        tasks[keys[8]]['quarantinedClassifications']=['held']
        leads={keys[9]:LINK}
        rows={k:[[3,1,3],[1,1,3],[1,1,0],[3,3,3]][i//200] for i,k in enumerate(keys)}
        receipt=dict(run='10',rows=rows)
        saved=deepcopy(state)
        groups={}
        old=select(state,NOW,len(keys),leads,coverage=receipt,sample=groups)
        new,lanes=batch_plan(state,NOW,len(keys),leads,receipt,{})
        self.assertCountEqual(new,old)
        self.assertEqual(saved,state)
        self.assertNotIn(keys[6],new)
        for i,k in enumerate(old):
            if k in keys[:10] or groups.get(k,[None])[0]=='original':
                self.assertEqual(new[i],k)
                self.assertNotIn(k,lanes)
        from collections import Counter
        self.assertEqual(Counter([lanes[k] for k in new if k in lanes][:100]),
                         dict(single=50,double=25,discovery=20,maintenance=5))
        self.assertEqual(batch_plan(state,NOW,23,leads,receipt,{})[0],new[:23])
        self.assertEqual(batch_plan(state,NOW,0,leads,receipt,{}),([],{}))
        self.assertEqual(batch_plan(state,NOW,23,leads,None,{}),(select(state,NOW,23,leads),{}))
        self.assertEqual(batch_plan(state,NOW,23,leads,receipt,{},calibration=True),(old[:23],{}))

    def test_dispatch_does_not_credit_seen_links_or_retry_blindly(self):
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(140)]
        state=make_state(*keys)
        state['businessQueue']={'seenLinks':dict.fromkeys(keys[:40],True)}
        for i,k in enumerate(keys):
            task=state['companies'][k]
            task['company']['seedSourceUrls']=[LINK] if i>=40 else []
            if i<40 or i>=90:
                task.update(attempts=3,status='fetch_error',result=dict(companyId=k,status='fetch_error'))
        rows=dict.fromkeys(keys,[3,3,0])
        batch,lanes=batch_plan(state,NOW,140,{},dict(run='1',rows=rows),{})
        self.assertTrue(any(k in lanes for k in keys[:40]))
        self.assertTrue(all(lanes[k]=='discovery' for k in keys[:40] if k in lanes))
        self.assertTrue(all(lanes[k]=='maintenance' for k in keys[90:] if k in lanes))
        self.assertEqual(len(set(batch)),140)

    def test_archive_promotion_requires_a_new_bound_heading_and_a_classification_gap(self):
        from profile_batch import heading_signals, batch_plan
        keys=[f'{i:024x}' for i in range(80)]
        state=make_state(*keys)
        tasks=state['companies']
        k=keys[-1]
        tasks[k].update(attempts=1,status='evidence_gap',result=dict(companyId=k,status='evidence_gap'))
        tasks[k]['company'].update(name='星蓝芯片',registeredName=LEGAL)
        fact=dict(url=LINK,source=LINK,brand='星蓝芯片',provider='direct',row='d'*64,headline='毫米波雷达芯片研发商')
        check=dict(id=k,legal=LEGAL,next=w.iso(NOW+timedelta(days=2)),fact=fact)
        state['profileChecks']={LINK:check}
        def signals():
            return heading_signals(state,{k:LEGAL},NOW)
        signals1=signals()
        self.assertEqual(set(signals1),{k})
        for extra in (dict(id=A),dict(legal='别家公司'),dict(next=w.iso(NOW)),dict(fact=dict(fact,brand='另一品牌')),
                      dict(fact=dict(fact,headline='没有找到')),dict(fact=dict(fact,row='x'))):
            with patch.dict(check,extra):
                self.assertFalse(signals())
        with patch.dict(state,subsectorChecks={LINK:dict(check,id=A)}):
            self.assertFalse(signals())
        receipt=dict(run='20',rows={key:[3,3,3] for key in keys})
        def scheduled(**kw):
            return batch_plan(state,NOW,len(keys),{},receipt,{},headings=signals(),**kw)[1].get(k)
        receipt['rows'][k]=[3,3,0]
        self.assertIsNone(scheduled())
        receipt['rows'][k]=[1,3,3]
        self.assertEqual(scheduled(),'single')
        self.assertIsNone(scheduled(held=[k]))
        self.assertIsNone(scheduled(published={k:dict(status='identity_conflict')}))
        state['batchReviewSignals']=signals1
        self.assertIsNone(scheduled())
        fact['row']='c'*64
        self.assertEqual(scheduled(),'single')

    def test_only_real_attempts_enter_observations_and_followup(self):
        state=make_state(A,B,C,D)
        state['ruleCalibration']['status']='completed'
        receipt=dict(run='10',rows={k:[3,3,0] for k in state['companies']})
        def scan(limit,seconds=300):
            worker=ParallelReview(state,Fetcher(),lambda s:None,now=lambda:NOW,max_seconds=seconds)
            worker.run_joint(limit,{},coverage=receipt)
            return worker
        self.assertEqual(scan(2,10).report['attempted'],0)
        self.assertNotIn('batchObservation',state)
        first=scan(2)
        self.assertEqual(set(first.coverage_sample['attempted']),set(state['batchObservation']['attempted']))
        self.assertEqual(sum(map(lambda c:sum(c.values()),first.report['attemptedByLane'].values())),2)
        self.assertEqual(sum(first.report['followupCounts'].values()),2-first.report['verified'])
        second=scan(2)
        self.assertEqual(second.report['attempted'],2)
        self.assertEqual(len(state['batchObservation']['attempted']),4)
        receipt=dict(run='11',rows={k:[3,3,3] for k in state['companies']})
        self.assertEqual(scan(0).report['observedBatchChange']['netComplete'],4)
        self.assertNotIn('batchObservation',state)

    def test_dispatch_observation_requires_another_live_receipt(self):
        from profile_batch import batch_outcomes
        observation=dict(run='10',attempted={A:['single',[3,3,0]],B:['double',[1,1,3]],
                                            C:['maintenance',[3,3,3]],D:['single',[3,3,0]]})
        receipt=dict(run='11',rows={A:[3,3,3],B:[2,1,3],C:[3,1,3]})
        self.assertFalse(batch_outcomes(observation,None))
        self.assertFalse(batch_outcomes(observation,dict(receipt,run='10')))
        self.assertFalse(batch_outcomes(observation,dict(receipt,run='9')))
        report=batch_outcomes(observation,receipt)
        self.assertEqual(report['lanes']['single'],dict(compared=1,newComplete=1,improved=1,unmatched=1))
        self.assertEqual(report['lanes']['double'],dict(compared=1,improved=1))
        self.assertEqual(report['lanes']['maintenance'],dict(compared=1,degraded=1,lostComplete=1))
        self.assertEqual(report['netComplete'],0)

    def test_calibration_and_serial_checkpoint(self):
        state=make_state(A,B,C,D)
        seen=[]
        worker=ParallelReview(state,Fetcher(),lambda s:seen.append(sum(t['attempts'] for t in s['companies'].values())),
                              now=lambda:NOW,calibration_limit=3)
        worker.run_joint(10,{},stride=2)
        self.assertEqual(seen,[2,3])
        self.assertEqual(worker.report['firstChecks'],3)
        self.assertEqual(state['ruleCalibration']['status'],'completed')
        self.assertEqual(sum(worker.report['statusCounts'].values()),3)

    def test_fixed_attempts_and_queued_items(self):
        state=make_state(A,B,C,D)
        state['companies'][B]['company']['rootId']='unknown'
        state['companies'][C]['status']='fetch_error'
        state['companies'][D]['company']['rootId']='health'
        with patch('profile_batch.protected',return_value={A}):
            self.assertEqual(set(select(state,NOW,10,{A:'url'})),{B,C,D})
        self.assertEqual(len(protected(state)),39)
        state['review49186550839']={'acceptedRun':'success'}
        self.assertFalse(protected(state))

    def test_source_trigger_requires_trusted_run_and_missing_progress(self):
        repo='EthanShang777/guanshi-pilot'
        record=dict(head_branch='main',conclusion='success',path='.github/workflows/history-source-worker.yml',
                    event='schedule',head_repository={'full_name':repo})
        def check(age,failed=False):
            def get(path):
                if '/commits/' in path:
                    return dict(commit=dict(committer=dict(date=w.iso(NOW-timedelta(minutes=age)))))
                if '/workflows/' in path:
                    return dict(workflow_runs=[dict(conclusion='failure',created_at=w.iso(NOW))] if failed else [])
                return record
            return after_source(repo,'859',get,NOW)
        self.assertTrue(check(80))
        self.assertFalse(check(80,True))
        self.assertFalse(check(5))
        record['head_branch']='branch'
        self.assertFalse(check(80))


class ProductQualityTests(unittest.TestCase):
    def setUp(self):
        from profile_quality import risk, review
        self.risk, self.review = risk, review

    def test_sensor_workflow_is_not_a_system_integration_product(self):
        text='我们把器件研发、系统集成和数据采集连接起来。'
        p=dict(direction='系统集成',productName='',description=text)
        self.assertEqual(self.risk(p),'development_workflow')
        self.assertFalse(self.risk(dict(p,description='公司为制造企业提供系统集成服务。')))
        self.assertFalse(self.risk(dict(p,description=text+'另向客户交付系统集成项目。')))
        self.assertFalse(self.risk(dict(p,productName='触觉采集仪')))
        self.assertFalse(self.risk(dict(p,direction='力传感器')))
        task=self.task()
        task['result']['products'][0].update(p)
        self.assertFalse(self.review(task,dict(products=[dict(id='p1')]),NOW))
        holds=self.review(task,{},NOW)
        self.assertEqual(holds['p1']['product']['description'],text)
        self.assertEqual(task['status'],'evidence_gap')
        self.assertNotIn('lastVerified',task)

    def test_unsupported_labels_and_internal_tasks(self):
        for name in ['Built-in','AI-powered','Introducing Atlas 2','L4']:
            self.assertTrue(self.risk(dict(productName=name,description=name+' CRM',direction='CRM')))
        for direction,text in [('建筑','开放接口满足建筑物需求'),('锂电池','为锂电池工厂打造物流解决方案'),
                               ('服务机器人','发布《服务机器人》白皮书'),
                               ('软件开发智能体','Our own marketing website is built with coding agents.'),
                               ('社交','打造社交智能酒店'),('模型与智能体评测','Protein model evaluation')]:
            self.assertTrue(self.risk(dict(description=text,direction=direction)),text)
        self.assertFalse(self.risk(dict(productName='Atlas 2',direction='人形机器人',description='发布人形机器人Atlas 2')))
        self.assertFalse(self.risk(dict(direction='锂电池',description='发布用于电动车的锂电池系列产品')))

    def task(self):
        p=dict(id='p1',productName='AI-powered',direction='CRM',description='AI-powered CRM',evidenceRefs=['one'])
        value=dict(products=[p],status='verified',evidence=[dict(id='one',contentHash='source1')],nextCheckAt=w.iso(NOW))
        return dict(status='verified',result=value,lastVerified=value)

    def test_no_reappearance_via_last_verified(self):
        t=self.task()
        self.assertEqual(set(self.review(t,{},NOW)),{'p1'})
        self.assertEqual(t['status'],'evidence_gap')
        self.assertNotIn('lastVerified',t)
        self.assertEqual(t['result']['products'],[])
        self.assertEqual(t['profileHolds']['p1']['evidence'][0]['contentHash'],'source1')
        self.assertEqual(self.review(t,{},NOW),{})

    def test_keep_good_ids_and_only_their_bound_evidence(self):
        t=self.task()
        product=dict(id='p2',productName='Spectrum 3',direction='CRM',
                     description='We launched Spectrum 3 CRM',evidenceRefs=['two'])
        t['result']['products'].append(product)
        t['result']['evidence'].append(dict(id='two',contentHash='source2'))
        self.review(t,{},NOW)
        self.assertEqual(t['result']['products'],[product])
        self.assertEqual(t['lastVerified']['products'],[product])
        self.assertEqual([e['id'] for e in t['result']['evidence']],['two'])
        self.assertEqual(t['status'],'verified')

    def test_unchanged_live_facts_not_rewritten_by_an_increment(self):
        t=self.task()
        self.assertFalse(self.review(t,t['result'],NOW))
        self.assertEqual(t['status'],'verified')

    def test_battery_roll_press_does_not_supply_batteries(self):
        t=self.task()
        product=t['result']['products'][0]
        product.update(productName='',direction='锂电池',description='自主研发的高精度锂电池辊压机核心技术')
        self.assertEqual(set(self.review(t,t['result'],NOW)),{'p1'})
        self.assertNotIn('lastVerified',t)
        from profile_quality import risk
        self.assertFalse(risk(dict(product,description='研发生产锂电池和锂电池辊压机')))

    def test_website_lead_precedes_rechecking_other_holds(self):
        state=make_state(A,B)
        state['companies'][A]['quarantinedClassifications']=[{}]
        self.assertEqual(select(state,NOW,1,{B:'https://example.org/'}),[B])

    def test_prioritize_existing_public_sources_only_within_due_work(self):
        state=make_state(A,B,C,D)
        state['companies'][A]['company']['seedSourceUrls']=['https://www.qcc.com/firm/example']
        state['companies'][C]['company']['seedSourceUrls']=[LINK]
        state['companies'][D]['nextCheckAt']=w.iso(NOW+timedelta(days=1))
        state['businessQueue']={'seenLinks':{A:False,B:True,D:True}}
        self.assertEqual(select(state,NOW,3,{}),[C,B,A])
        self.assertEqual(select(state,NOW,1,{A:LINK,D:LINK}),[A])

    def test_prior_sources_do_not_promote_identity_holds(self):
        state=make_state(A,B)
        for task in state['companies'].values():
            task['status']='identity_conflict'
        state['companies'][B]['status']='rule_unmatched'
        state['businessQueue']={'seenLinks':{A:True,B:True}}
        self.assertEqual(select(state,NOW,2,{}),[B,A])


class SubsectorTests(unittest.TestCase):
    def test_reviewed_spaced_title_is_bound_to_the_whole_record(self):
        import profile_subsectors as p
        key='a'*24
        root,raw,group='chips-computing','芯片半导体','半导体'
        term='ASIC MEMS传感芯片'
        title=term+'设计商'
        fields=(key,root,raw,LEGAL,LINK,'b'*64)
        approval=[group,term,p.title_binding(*fields,title,group,term)]
        decision=dict(root=root,raw=raw,group=group,direction=term,legal=LEGAL,
                      url=LINK,hash='b'*64,headline=title)
        unapproved='Mini LED驱动芯片'
        other=unapproved+'研发销售商'
        trial=[group,unapproved,p.title_binding(*fields,other,group,unapproved)]
        with patch.object(p,'title_reviews',return_value={key:trial}):
            self.assertIsNone(p.reviewed_title(*fields,other))
        with patch.object(p,'title_reviews',return_value={}):
            self.assertIsNone(p.reviewed_title(*fields,title))
        with patch.object(p,'title_reviews',return_value={key:approval}):
            self.assertEqual(p.reviewed_title(*fields,title),(group,term))
            p.validate(decision,key)
            for field,bad in [('hash','d'*64),('legal','成都同名科技有限公司'),('raw','集成电路'),
                              ('url',LINK.replace('152','456')),('headline',term+'代销商')]:
                with self.assertRaises(ValueError):
                    p.validate(dict(decision,**{field:bad}),key)
            with self.assertRaises(ValueError):
                p.validate(decision,'d'*24)
            tax={'rows':{root:{raw:['芯片与算力',group,'']}}}
            source=dict(provider='direct',url=LINK,headline=title,row='b'*64)
            def proposed(fact=source,frozen=(),conflicts=()):
                result=p.decide({key:dict(rootId=root,originalDirection=raw)},tax,{},{},
                                {key:(LEGAL,LINK)},{key:fact},set(frozen),{},conflicts=set(conflicts))[0]
                return result.get(key,{}).get('direction')
            self.assertEqual(proposed(),term)
            self.assertFalse(proposed(dict(source,provider='listing')))
            self.assertFalse(proposed(dict(source,row='c'*64)))
            self.assertFalse(proposed(frozen=[key]))
            self.assertFalse(proposed(conflicts=[key]))

    def test_nonstandard_boundaries_never_transfer_between_families_or_roles(self):
        import profile_subsectors as p
        key='e'*24
        for root,group,term,suffix in p.REVIEWED_TITLE_FORMS:
            self.assertTrue(term and suffix)
            self.assertNotIn('代理',term+suffix)
            raw={'chips-computing':'芯片半导体','health':'医疗服务'}.get(root,'')
            fields=(key,root,raw,LEGAL,LINK,'f'*64)
            title=term+suffix
            def approved(t,word=term,family=group):
                pin=p.title_binding(*fields,t,family,word)
                with patch.object(p,'title_reviews',return_value={key:[family,word,pin]}):
                    return p.reviewed_title(*fields,t)
            self.assertEqual(approved(title),(group,term))
            self.assertIsNone(approved(title+'兼营'))
            self.assertIsNone(approved(term+'代理商'))
            self.assertIsNone(approved('客户'+title))
            self.assertIsNone(approved(title,term,'其他二级'))
            self.assertIsNone(approved('相似 业务'+suffix,'相似 业务'))
            pin=p.title_binding(*fields,title,group,term)
            with patch.object(p,'title_reviews',return_value={key:[group,term,pin]}):
                self.assertIsNone(p.reviewed_title(*fields,'相似业务'+suffix))
                self.assertIsNone(p.reviewed_title('1'*24,*fields[1:],title))


    def test_reviewed_title_is_bound_to_one_record_and_one_family(self):
        import profile_subsectors as p
        k='a'*24
        group='医疗器械与诊断'
        term='植入式给药装置'
        title=term+'研发商'
        legal='测试器械有限公司'
        url='https://m.pedaily.cn/vc/company/12345.html'
        raw='医疗器械'
        pin=p.title_binding(k,'health',raw,legal,url,'b'*64,title,group,term)
        d=dict(root='health',raw=raw,group=group,direction=term,legal=legal,url=url,hash='b'*64,headline=title)
        row=dict(rootId='health',originalDirection=raw)
        tax={'rows':{'health':{raw:['医疗健康',group,'']}}}
        fact=dict(provider='direct',url=url,headline=title,row='b'*64)
        def propose(conflicts=(),frozen=(),source=fact):
            proposals=p.decide({k:row},tax,{},{},{k:(legal,url)},{k:source},set(frozen),{},conflicts=conflicts)[0]
            return proposals.get(k,{}).get('direction')
        self.assertIsNone(p.headline_path('health',title))
        with patch.object(p,'title_reviews',return_value={k:[group,term,pin]}):
            p.validate(d,k)
            self.assertEqual(propose(),term)
            self.assertFalse(propose(conflicts={k}))
            self.assertFalse(propose(frozen={k}))
            self.assertFalse(propose(source=dict(fact,url=url+'x')))
            self.assertFalse(propose(source=dict(fact,provider='listing')))
            for field,value in (('hash','c'*64),('url',url.replace('12345','23456')),
                                ('headline',term+'代理商'),('legal','另一器械有限公司'),
                                ('group','诊疗与健康服务'),('direction','给药装置')):
                with self.assertRaises(ValueError):
                    p.validate(dict(d,**{field:value}),k)
            with self.assertRaises(ValueError):
                p.validate(d,'f'*24)
        with patch.object(p,'title_reviews',return_value={}):
            with self.assertRaises(ValueError):
                p.validate(d,k)

    def test_preserve_complete_compound_and_reject_dangling_title_fragments(self):
        import profile_subsectors as p
        k='a'*24
        fields=(k,'energy-environment','公用事业',LEGAL,LINK,'b'*64)
        group='供能与公用设施'
        for term,suffix,accept in [('燃气综合开发','商',True),('燃气项目','商',False),
                                   ('供热与','开发商',False),('燃气第三方','服务商',False)]:
            headline=term+suffix
            pin=p.title_binding(*fields,headline,group,term)
            with patch.object(p,'title_reviews',return_value={k:[group,term,pin]}):
                self.assertEqual(bool(p.reviewed_title(*fields,headline)),accept)
                self.assertFalse(p.reviewed_title(*fields,headline+'兼营'))

    def test_exact_development_title_needs_review_and_the_right_sector(self):
        import profile_subsectors as p
        k='a'*24
        group,term='开发与工程','房地产开发'
        for root,raw,headline,accept in [
                ('property-construction','房地产','房地产开发商',True),
                ('property-construction','房地产','房地产开发销售商',True),
                ('property-construction','房地产','房地产开发',False),
                ('property-construction','房地产','房地产开发代理商',False),
                ('energy-environment','公用事业','房地产开发商',False)]:
            fields=(k,root,raw,LEGAL,LINK,'b'*64)
            pin=p.title_binding(*fields,headline,group,term)
            with patch.object(p,'title_reviews',return_value={k:[group,term,pin]}):
                self.assertEqual(bool(p.reviewed_title(*fields,headline)),accept)
                self.assertFalse(p.reviewed_title('c'*24,*fields[1:],headline))
                self.assertFalse(p.reviewed_title(*fields[:-1],'d'*64,headline))

    def test_compound_roles_still_require_one_pinned_specialty(self):
        import profile_subsectors as p
        k='a'*24
        term='泌尿手术机器人'
        g='医疗器械与诊断'
        fields=(k,'health','医疗器械',LEGAL,LINK,'b'*64)
        for suffix,acceptable in [('研发推广商',True),('研发制备商',True),('研发代理商',False),
                                   ('研发及材料销售',False),('研发推广商兼医院',False)]:
            title=term+suffix
            pin=p.title_binding(*fields,title,g,term)
            with patch.object(p,'title_reviews',return_value={k:[g,term,pin]}):
                self.assertEqual(bool(p.reviewed_title(*fields,title)),acceptable)
                self.assertFalse(p.reviewed_title(*fields,term+'生产经营商'))

    def test_reviewed_first_party_business_never_transfers_to_a_namesake(self):
        from profile_subsectors import REVIEWED_BUSINESS, decide, validate
        for key, pin in REVIEWED_BUSINESS.items():
            if pin['raw']:
                continue
            with self.subTest(key=key):
                record=dict(rootId=pin['root'],originalDirection='',name=pin['legal'])
                tax={'rows':{pin['root']:{'':['','待细分','']}}}
                def evaluate(owner, legal, conflict=(), frozen=(), **changes):
                    inventory={owner:dict(record,**changes)}
                    return decide(inventory,tax,{}, {}, {}, {},set(frozen),{},
                                  conflicts=conflict,legal_names={owner:legal})[0]
                self.assertEqual(evaluate(key,pin['legal']),{key:pin})
                self.assertFalse(evaluate('0'*24,pin['legal']))
                self.assertFalse(evaluate(key,pin['legal']+'分公司'))
                self.assertFalse(evaluate(key,pin['legal'],conflict={key}))
                self.assertFalse(evaluate(key,pin['legal'],frozen={key}))
                self.assertFalse(evaluate(key,pin['legal'],identityCandidates=[pin['legal']]))
                for change in ({'url':pin['url']+'x'}, {'hash':'0'*64}, {'legal':'不同主体'}):
                    with self.assertRaises(ValueError):
                        validate(dict(pin,**change),key)

    def test_independent_review_requires_exact_identity_and_path(self):
        from profile_subsectors import REVIEWED_BUSINESS,decide,validate
        k,d=next(iter(REVIEWED_BUSINESS.items()))
        row=dict(rootId=d['root'],originalDirection=d['raw'])
        tax={'rows':{d['root']:{d['raw']:['工业制造','生产装备','']}}}
        def proposal(legal,conflicts=()):
            return decide({k:row},tax,{}, {}, {}, {},set(),{},conflicts=conflicts,legal_names={k:legal})[0]
        self.assertEqual(proposal(d['legal']),{k:d})
        self.assertFalse(proposal('另一家公司'))
        self.assertFalse(proposal(d['legal'],{k}))
        with self.assertRaises(ValueError):
            validate(d,'other')
        with self.assertRaises(ValueError):
            validate(dict(d,hash='0'*64),k)

    def test_parent_required_and_unknown_does_not_count(self):
        from profile_subsectors import depth, source_path
        self.assertEqual(depth('unknown','医疗器械与诊断','基因检测'),0)
        self.assertEqual(depth('ai','方向已知 · 交付待核','AI编程'),1)
        self.assertEqual(depth('ai','应用软件与智能体','智能体（任务待核）'),2)
        self.assertEqual(depth('health','医疗健康','医疗器械'),1)
        self.assertEqual(depth('health','诊断','诊断'),2)
        self.assertEqual(depth('tourism-hospitality','住宿与接待'),2)
        self.assertEqual(source_path('chips-computing','芯片半导体'),('半导体',''))
        self.assertEqual(source_path('health','医疗器械'),('医疗器械与诊断',''))
        self.assertEqual(source_path('health','射频芯片'),('待细分',''))
        self.assertEqual(source_path('chips-computing','射频芯片'),('芯片设计','射频芯片'))
        self.assertEqual(source_path('media','游戏'),('内容制作与发行',''))

    def test_direct_proof_requires_repeated_header_and_same_registration(self):
        from profile_subsectors import headline_path, validate
        page=dict(finalUrl=LINK,contentHash='a'*64,
            text='星蓝芯片_射频芯片研发商|投资界\n星蓝芯片\n射频芯片研发商\n工商信息显示， '+LEGAL+' 法定代表人 张某')
        fact=direct_page(LEGAL,LINK,page)
        self.assertEqual(headline_path('chips-computing',fact['headline']),('芯片设计','射频芯片'))
        self.assertFalse(direct_page(LEGAL,LINK,dict(page,text=page['text'].replace('\n星蓝芯片\n','\n星蓝芯片\n推荐公司\n')))['headline'])
        for label in ('面向射频芯片研发商','射频芯片与疫苗研发商','射频芯片检测设备商','射频芯片投资机构'):
            self.assertIsNone(headline_path('chips-computing',label))
        d=dict(root='chips-computing',raw='芯片半导体',group='芯片设计',direction='射频芯片',
               headline=fact['headline'],url=LINK,legal=LEGAL,hash=fact['row'])
        validate(d)
        for invalid in [dict(d,url=LINK+'?x=1'),dict(d,hash=''),dict(d,raw='光刻胶'),dict(d,headline='工业软件研发商')]:
            with self.assertRaises(ValueError):
                validate(invalid)

    def test_only_unique_registered_sources(self):
        from profile_subsectors import targets, links_for
        manual={A:dict(name='星蓝芯片',registeredName=LEGAL,sources=[LINK])}
        inv={A:dict(name='星蓝芯片')}
        self.assertFalse(targets(inv,manual,{}, {},set()))
        self.assertFalse(targets(inv,manual,{A:[LEGAL]}, {},{A}))
        legal=targets(inv,manual,{A:[LEGAL]}, {},set())
        self.assertEqual(links_for(legal,{},{},{},manual),{A:(LEGAL,LINK)})
        self.assertFalse(links_for(legal,{}, {LINK:{'冲突'}},{},manual))
        self.assertFalse(links_for(legal,{}, {},{A:{LINK.replace('152','153')}},manual))

    def test_industry_only_uses_ties_without_displacing_recent_or_due_reviews(self):
        from profile_subsectors import lookup
        first,last=sorted((A,B))
        inv={k:dict(rootId='chips-computing',originalDirection='芯片半导体') for k in (A,B)}
        sources={first:(LEGAL,LINK),last:(LEGAL,LINK.replace('152','135'))}
        for flags,expected in [({},first),({'industryOnly':{last}},last),
                               ({'industryOnly':{last},'recentFinancing':[first]},first),
                               ({'industryOnly':{last},'primaryReviewPending':[first]},first)]:
            with patch.object(w.PublicFetcher,'page',side_effect=w.FetchError('source HTTP 429')) as get:
                _,stats,ids=lookup(inv,{},sources,flags,w.PublicFetcher(),NOW,1)
                self.assertEqual(ids,{expected})
                self.assertEqual(stats['industryOnlyAttempted'],int(expected==last))
                self.assertEqual(get.call_count,1)

    def test_cached_retries_and_source_pause(self):
        from profile_subsectors import lookup
        inv={k:dict(rootId='chips-computing',originalDirection='芯片半导体') for k in (A,B)}
        sources={A:(LEGAL,LINK),B:(LEGAL,LINK.replace('152','135'))}
        state={}
        with patch.object(w.PublicFetcher,'page',side_effect=w.FetchError('source HTTP 429')) as get:
            result,stats,ids=lookup(inv,{},sources,state,w.PublicFetcher(),NOW,2)
            self.assertEqual((stats['rateLimited'],get.call_count,stats['dueRemaining']),(1,1,1))
            lookup(inv,{}, {A:sources[A]},state,w.PublicFetcher(),NOW,2)
            self.assertEqual(get.call_count,1)

    def test_one_company_one_count_and_same_source_replay(self):
        from profile_subsectors import decide, verify_index as check, compact
        inv={k:dict(rootId='consumer-retail',originalDirection='跨境电商') for k in (A,B,C)}
        tax={'rows':{'consumer-retail':{'跨境电商':['消费与零售','零售与交易平台','']}}}
        p=dict(rootId='consumer-retail',group='生活商品与服务',direction='护肤',pathVerified=True)
        products={C:dict(products=[p,p])}
        d,m,progress,report=decide(inv,tax,{},products,{},{},{B},{})
        self.assertEqual(set(d),{A})
        self.assertEqual(m,{B:[3,'reserved']})
        self.assertEqual(report['L3']['newVsLive'],2)
        self.assertEqual(decide(inv,tax,{},products,{},{},{B},progress)[3]['L3']['newVsCheckpoint'],0)
        shard={A:['consumer-retail','跨境电商','甲']}
        tax.update(compact(shard,d))
        read=lambda f:tax if f=='industry-taxonomy.json' else shard if f=='industry-company-1.json' else {}
        self.assertEqual(check(d,read)['confirmed'],1)
        shard[A][1]='其他电商'
        tax['rows']['consumer-retail']['其他电商']=['消费与零售','零售与交易平台','']
        self.assertEqual(check(d,read)['notConfirmed'],[A])

    def test_snapshot_removed_or_wrong_identity_does_not_retain_overlay(self):
        from profile_subsectors import project
        with TemporaryDirectory() as folder:
            records=Path(folder)
            shard=records/'company-11.json'
            source=records/'result.json'
            detail=dict(root='chips-computing',raw='芯片半导体',group='芯片设计',direction='射频芯片',
                        headline='射频芯片研发商',url=LINK,legal=LEGAL,hash='a'*64)
            source.write_text(json.dumps({'subsectorDecisions':{A:detail}}))
            row=dict(primaryId='chips-computing',sub='芯片半导体',name=LEGAL)
            shard.write_text(json.dumps({A:row}))
            project(records,source)
            after=json.loads(shard.read_text())[A]
            self.assertEqual(after['subsector']['direction'],'射频芯片')
            self.assertEqual(after['sub'],row['sub'])
            shard.write_text(json.dumps({A:dict(after,name='其他公司')}))
            project(records,source)
            self.assertNotIn('subsector',json.loads(shard.read_text())[A])

    def test_descriptor_is_a_whole_business_phrase_not_a_client_or_related_product(self):
        from profile_subsectors import headline_path as path
        self.assertEqual(path('industrial','台式扫描电子显微镜制造商'),('生产装备','扫描电子显微镜'))
        self.assertEqual(path('health','靶向抗肿瘤新药研发商'),('药品与生物制品','抗肿瘤药物'))
        self.assertEqual(path('health','眼科专科医疗服务商'),('诊疗与健康服务','眼科医疗'))
        self.assertEqual(path('health','生物诊断试剂生产商'),('医疗器械与诊断','诊断试剂'))
        self.assertEqual(path('chips-computing','5G中高频体声波滤波器芯片制造商'),('半导体','体声波滤波器芯片'))
        self.assertEqual(path('chips-computing','射频芯片制造商'),('半导体','射频芯片'))
        self.assertEqual(path('chips-computing','射频芯片研发商'),('芯片设计','射频芯片'))
        for label in ('医疗器械生产销售商','诊断试剂设备生产商','服务于抗肿瘤新药研发商','非诊断试剂',
                      '血糖仪销售管理软件开发商','基因检测报告解读','诊断试剂和呼吸机供应商','推荐企业 诊断试剂供应商'):
            self.assertIsNone(path('health',label),label)
        self.assertIsNone(path('industrial','生物诊断试剂生产商'))
        self.assertIsNone(path('chips-computing','半导体器件专用设备制造商'))
        self.assertIsNone(path('chips-computing','芯片产业园运营商'))
        self.assertIsNone(path('ai','企业智能体平台服务商'))

    def test_header_cannot_replace_a_preexisting_verified_family(self):
        from profile_subsectors import decide
        inv={A:dict(rootId='health',originalDirection='医疗器械')}
        tax={'rows':{'health':{'医疗器械':['医疗健康','医疗器械与诊断','']}}}
        data={A:dict(headline='靶向抗肿瘤新药研发商',row='a'*64)}
        d,m,_,_=decide(inv,tax,{}, {},{A:(LEGAL,LINK)},data,set(),{})
        self.assertEqual((d,m),({},{A:[3,'familyConflict']}))


class BusinessSourceTests(unittest.TestCase):
    def test_exchange_join_uses_both_code_and_company(self):
        from profile_sources import listed,issuer,SINA
        short='星蓝'
        m={A:dict(name=short,sources=['https://www.szse.cn/market/product/stock/list/index.html'])}
        row=dict(zwjc=short,code='300001',category='A股')
        self.assertEqual(listed(m,dict(stockList=[row])),{A:'300001'})
        self.assertFalse(listed(m,dict(stockList=[row,dict(row,code='300002')])))
        page=dict(finalUrl=SINA.format('300001'),contentHash='b'*64,
                  text=f'星蓝(300001)公司资料_新浪财经 公司名称： {LEGAL} 公司英文名称： Star 公司简介：电商 主营业务：主要从事储能电池的研发、生产和销售。 ↑')
        self.assertEqual(issuer(LEGAL,'300001',page)['terms'],['储能电池'])
        for broken in (page['text'].replace('300001','300002'),page['text'].replace(LEGAL,'另一家公司'),
                       page['text']+'主营业务：储能电池'):
            self.assertIsNone(issuer(LEGAL,'300001',dict(page,text=broken)))
        self.assertIsNone(issuer(LEGAL,'300001',dict(page,finalUrl='https://example.org')))

    def test_no_cross_sector_or_planned_business_inference(self):
        from profile_business import product,archive_object,objects
        self.assertEqual(product('health','基因组编辑技术研发商'),('生物技术','基因编辑'))
        self.assertEqual(archive_object('software-enterprise','油田设备管理软件'),('管理与行业软件','油田设备管理软件'))
        self.assertEqual(archive_object('robotics-automation','隧道巡检机器人'),('机器人整机','隧道巡检机器人'))
        for word in ['医疗器械','通用机器人','软件机器人','巡检机器人解决方案','拟研发巡检机器人','生产和销售机器人']:
            self.assertIsNone(archive_object('robotics-automation',word))
        self.assertIsNone(product('energy-environment','储能电池生产设备制造商'))
        self.assertIsNone(product('health','储能电池'))
        for t in ('客户主要生产诊断试剂','计划从事细胞治疗','主要产品应用于基因编辑','公司不从事储能电池的生产'):
            self.assertFalse(objects(t))
        self.assertEqual(objects('公司专注于手术机器人的研发。客户主要从事基因检测。'),['手术机器人'])

    def test_captured_intro_is_isolated_from_other_projects(self):
        p=dict(finalUrl=LINK,contentHash='b'*64,text='星蓝_芯片企业|投资界\n星蓝\n芯片企业\n最新轮次 A轮 所属行业 芯片半导体\n星蓝主要从事电源管理芯片的研发。\n工商信息显示， '+LEGAL+' 法定代表人 张某\nAI市场洞察\n公司主要产品为存储芯片')
        self.assertEqual(direct_page(LEGAL,LINK,p)['objects'],['电源管理芯片'])
        self.assertFalse(direct_page(LEGAL,LINK,dict(p,text=p['text'].replace('星蓝主要','其他公司主要')))['objects'])

    def test_multi_business_and_replayed_provenance(self):
        from profile_sources import choose,valid,SINA
        stocks={A:dict(url=SINA.format('300001'),hash='f'*64,terms=['锂离子电池','储能系统'])}
        roots={A:'energy-environment'}
        self.assertEqual(choose(roots,{A:LEGAL},{},stocks),({},{A}))
        stocks[A]['terms']=['锂离子电池']
        extra=choose(roots,{A:LEGAL},{},stocks)[0][A]
        d=dict(extra,root=roots[A],group='储能与电池',direction='锂离子电池')
        self.assertTrue(valid(d))
        self.assertFalse(valid(dict(d,url=LINK)))
        self.assertFalse(valid(dict(d,term='储能系统')))

    def test_portal_links_rebind_and_deduplicate(self):
        from profile_sources import direct_links,expand
        links=direct_links(dict(nameSources=['https://vc.pedaily.cn/company/152.html',LINK+'?token=no'],
                                events=[['','','','','',[LINK]]]))
        self.assertEqual(links,[LINK])
        directory=dict(links={A:links})
        sources={}
        self.assertFalse(expand(directory,{A:LEGAL},{LINK:{'错误主体'}},{},sources))
        self.assertEqual(expand(directory,{A:LEGAL},{},{},sources),{A})
        self.assertFalse(expand(dict(links={A:links,B:links}),{A:LEGAL,B:'第二家公司'},{},{},{}))

    def test_press_statement_requires_about_subject_and_excludes_clients(self):
        from profile_sources import press_fact
        url='https://www.prnewswire.com/news-releases/example-123.html'
        text='Blue Labs raises funding\nAbout Blue Labs\nBlue Labs develops gene therapies for patients.'
        page=dict(text=text,finalUrl=url,contentHash='c'*64)
        self.assertEqual(press_fact('Blue Labs','health',url,page)['term'],'基因治疗')
        self.assertFalse(press_fact('Other','health',url,page))
        self.assertFalse(press_fact('Blue Labs','health',url,dict(page,text=text.replace('develops','develops software for'))))
        self.assertFalse(press_fact('Blue Labs','health',url,dict(page,text=text.replace('About Blue Labs','About Other'))))

    def test_exchange_failure_is_rate_limited(self):
        from profile_sources import stocks
        with patch.object(w.PublicFetcher,'page',side_effect=w.FetchError('source HTTP 429')) as get:
            _,attempts,stats=stocks({},{A:'300001',B:'300002'},{A:LEGAL,B:'第二家公司'},
                                     {A:'health',B:'health'},w.PublicFetcher(),NOW,2)
            self.assertEqual((get.call_count,len(attempts),stats['rateLimited']),(1,1,1))


class CompoundDisclosureTests(unittest.TestCase):
    def test_extraction_retail_and_hardware_titles_require_the_full_original_title(self):
        import profile_subsectors as levels
        # Each example uses the existing direct publisher record and a complete title.
        cases = (
            (('42c9b694a3e46063b92eed24', 'energy-environment', '石油矿采', '雅安华荥矿业有限公司', 'https://m.pedaily.cn/vc/company/878595.html', '45cfdfd912ac15abad9a6fe20851de81cd260cae406f7a457b95c47a7c7ac865'), '石灰石开采服务商', ('发电与能源开发', '石灰石开采')),
            (('ef7bd70ba620d3acbef47613', 'communications-electronics', '通信制造', '江西遂川通明电子科技有限公司', 'https://m.pedaily.cn/vc/company/904551.html', 'e70b1559d4c6b7aacc3f20377989546a7afb534d5810943ef0a9e4e1d576080d'), '线路板电子材料制造商', ('通信设备与网络', '线路板电子材料')),
            (('72d3deaaebf06d4bed120b77', 'auto-mobility', '汽车制造', '江西博能上饶客车有限公司', 'https://m.pedaily.cn/vc/company/663833.html', '8fd46076a10fd82fc135478b52359d573aaa2edb7a03799e8b163993d1cc616a'), '整车制造商', ('整车与零部件', '整车制造')),
            (('8b9ec52824f511b1561b99b5', 'health', '医疗器械', '河南容汇医药有限公司', 'https://m.pedaily.cn/vc/company/889189.html', '02064213c8efc3200d4368296ee82233ccab596ecd50f33fafe05aa4d318c85d'), '药品医疗器械销售服务商', ('医疗器械与诊断', '药品医疗器械')),
            (('30465be08d649fddc2c96540', 'energy-environment', '石油矿采', '云南煤化工集团有限公司', 'https://m.pedaily.cn/vc/company/42201.html', 'b145dcc270c450bb48723936b8999a917e8aedf626ae3a5b684467c38d58db7c'), '煤炭化工能源综合服务商', ('发电与能源开发', '煤炭化工能源综合')),
            (('acde19e9751015fdab93e843', 'consumer-retail', '批发零售', '昆山盈意贸易有限公司', 'https://m.pedaily.cn/vc/company/702696.html', 'd4097d1e29717da71365f34152ee1055eff764414f71529e7bd45c1a12812113'), '地板销售商', ('零售与交易平台', '地板销售')),
            (('74dd2a85fe097e6213adee39', 'communications-electronics', '通信制造', '浙江羽默电子科技有限公司', 'https://m.pedaily.cn/vc/company/700616.html', '420afd10d7955dee1d28f442248bb5a1aef24505b65ea5f1adb49925d99ee2c3'), '电子硬件设计制造服务商', ('通信设备与网络', '电子硬件')),
            (('d50726d07dc81c5ecbbe61b5', 'energy-environment', '石油矿采', '广西华锡集团股份有限公司', 'https://m.pedaily.cn/vc/company/7733.html', 'a0a69fc76968a82dff81fbe70b9d751c3049fa1d78f0faef43836a58a4fe33f6'), '有色金属探采选冶深加工制造商', ('发电与能源开发', '有色金属探采选冶深加工')),
            (('589deaeb281f0deb3ab80667', 'energy-environment', '石油矿采', '贵州天弘矿业股份有限公司', 'https://m.pedaily.cn/vc/company/25917.html', '3b1b3b7926eff2729881489f8b70a43af198d0d901aed956049a117eff63c52e'), '重晶石萤石采选深加工生产商', ('发电与能源开发', '重晶石萤石采选深加工')),
            (('eb68775b510c6a5f9adc3a12', 'energy-environment', '石油矿采', '四川蜀能矿产有限责任公司', 'https://m.pedaily.cn/vc/company/615760.html', 'e5ddd973b29d975089869e5b9606d0c2aeb737910636361fb50fd3d9ece21083'), '矿产资源开采勘查服务商', ('发电与能源开发', '矿产资源开采勘查')),
            (('d1bef522af71c7043bd97005', 'energy-environment', '石油矿采', '马鞍山南方材料有限公司', 'https://m.pedaily.cn/vc/company/673650.html', '64d3cb50f868626946f8bd314c93990432ca6d3e481cffaf914963ff71bd8938'), '矿产资源开采商', ('发电与能源开发', '矿产资源开采')),
            (('d73f70b22cd80d027794fc3f', 'communications-electronics', '通信制造', '成都飞锐特科技有限公司', 'https://m.pedaily.cn/vc/company/689164.html', 'f67cc2842058e59b9014d8d93bed8edcd54cc9298ee288bbdfb20ebf1ad709d2'), '光电晶体材料及元器件研发商', ('通信设备与网络', '光电晶体材料及元器件')),
            (('98fdb2f00287a93220c1da67', 'health', '医疗器械', '利穗科技（苏州）有限公司', 'https://m.pedaily.cn/vc/company/36819.html', '6acd72672fa2b049a78a0915de8f2a0e20a5f2c57ebecd01aff4cf0cc4f845a8'), '分离纯化设备研发商', ('医疗器械与诊断', '分离纯化设备')),
            (('5326d6baa9f3ea8537699e53', 'energy-environment', '石油矿采', '四川启成矿业有限公司', 'https://m.pedaily.cn/vc/company/858629.html', 'b3f82e081bb67dd66e02e5783148e9dfdc472aed37103c6b5a179fa215fd8056'), '锂矿资源开发商', ('发电与能源开发', '锂矿资源')),
            (('39433b75801fd87e2f7114aa', 'health', '医药', '德生堂医药股份有限公司', 'https://m.pedaily.cn/vc/company/22988.html', '29b9a1fdfde671fefeb813aed4e45e5ded3619dff61976a199e544a397188770'), '连锁医药零售商', ('药品与生物制品', '连锁医药零售')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_conflicting_environmental_service_header_cannot_raise_or_remove_the_published_family(self):
        import profile_subsectors as p
        key,root,raw,legal,url,digest = ('8e569fce075cf8977b6a292c', 'energy-environment', '环保', '武汉中电节能有限公司', 'https://m.pedaily.cn/vc/company/692763.html', 'f62e2f3b01cb4877c3d6e80d07818dd6fa793f0894b2ecf343e9b76db479c54d')
        title = '建筑节能供冷供热服务商'
        row = dict(rootId=root, originalDirection=raw)
        tax = dict(companyLevels={key:0}, levelPaths=[[root,raw,'环境保护','']])
        source = dict(provider='direct',url=url,headline=title,row=digest)
        def decide(conflicts):
            return p.decide({key:row},tax,{},{},{key:(legal,url)},{key:source},
                            set(),{},conflicts=conflicts)
        self.assertEqual(decide(set())[0][key]['direction'],'建筑节能供冷供热')
        decisions, missing, changes, _ = decide({key})
        self.assertEqual(decisions,{key:dict(root=root,raw=raw,group='环境保护',direction='')})
        self.assertEqual(missing,{key:[3,'sourceConflict']})
        self.assertEqual(changes,{})

    def test_logistics_energy_and_comparison_services_are_bound_to_the_reviewed_publisher_record(self):
        import profile_subsectors as levels
        # Two identical service titles must still have independent source and owner bindings.
        cases = (
            (('cb56d861ad39f0c064bf1f64', 'consumer-retail', '电商服务', '北京奇飞翔艺商务咨询有限公司', 'https://m.pedaily.cn/vc/company/34005.html', 'df53bb0fc0599360a1175610345353f44cb19110f113f9e479c0e143fbe1db3c'), '团购信息比价服务商', ('零售与交易平台', '团购信息比价')),
            (('b0936b605de7629177314343', 'energy-environment', '环保', '上海碳索能源服务股份有限公司', 'https://m.pedaily.cn/vc/company/8732.html', '35c251108ea1fd1ccdf3de5f92ef2d94488c5b6893cf37f866be8945d3bcf712'), '综合能源环境服务运营商', ('环境保护', '综合能源环境服务')),
            (('777d0154be0030234b501c93', 'logistics', '物流服务', '北京兆驰供应链管理有限公司', 'https://m.pedaily.cn/vc/company/9727.html', '1f37399c2502b96871a18a8b4f6108e075a01c2dcc7d62454a6bd95c37f7e8c2'), '新能源汽车供应链运营商', ('运输与履约', '新能源汽车供应链')),
            (('92c6734227184df82bcc85fc', 'logistics', '物流服务', '迈睿达供应链股份有限公司', 'https://m.pedaily.cn/vc/company/175364.html', 'c0ce8bca80d805111d4cacbd6b0d65b185453d854ebbb867e7a928a1abc08a03'), '供应链管理服务商', ('运输与履约', '供应链管理')),
            (('2446e29795b5cd8c38ef8ead', 'logistics', '物流服务', '蚌埠万创供应链管理有限公司', 'https://m.pedaily.cn/vc/company/673277.html', 'cf171e0ad04d168104e299c269dd6a0da5a09a464b09ac898e0bb598303673a6'), '供应链管理服务商', ('运输与履约', '供应链管理')),
            (('8e569fce075cf8977b6a292c', 'energy-environment', '环保', '武汉中电节能有限公司', 'https://m.pedaily.cn/vc/company/692763.html', 'f62e2f3b01cb4877c3d6e80d07818dd6fa793f0894b2ecf343e9b76db479c54d'), '建筑节能供冷供热服务商', ('环境保护', '建筑节能供冷供热')),
            (('e09b9a19c6a8546c22ac946f', 'logistics', '物流服务', '深圳越海全球供应链股份有限公司', 'https://m.pedaily.cn/vc/company/201510.html', '2d13b9f3bfa5564d129a49433a9716c356f6040b71b3e5ef76e68c0fc44166ff'), '物流供应链服务商', ('运输与履约', '物流供应链')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商', path[1]+'代理商', path[1]+'经销商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_manufacturing_and_service_specialties_require_the_full_original_title(self):
        import profile_subsectors as levels
        # Each example uses the existing direct publisher record and a complete title.
        cases = (
            (('8060671cf4e706616c62d978', 'auto-mobility', '汽车后市场', '英得尔实业（广东）股份有限公司', 'https://m.pedaily.cn/vc/company/659547.html', '0a0991787a7591eeceacc9faf5ed9775f000b5039cf0c72386f6296dc37f067e'), '高端车载冰箱制造服务商', ('车辆流通与服务', '高端车载冰箱')),
            (('883282c981b47f46cf3df011', 'property-construction', '建筑', '深圳聚悠米实业有限公司', 'https://m.pedaily.cn/vc/company/201301.html', 'f3300e7215b813876097698ccde94a8103a1d32160410ad3fc8f37cf4f9b4c1f'), '定制背景墙生产安装服务商', ('开发与工程', '定制背景墙生产安装')),
            (('086f62f8d04b47f0540fa8f3', 'health', '医疗器械', '上海电气康达医疗器械集团股份有限公司', 'https://m.pedaily.cn/vc/company/42184.html', 'cc3074e1894b7b0ad001970f23754d9fc4970b7623c81fc450bc294a4a0fece8'), '医疗设备服务供应商', ('医疗器械与诊断', '医疗设备服务')),
            (('30c891f2666fa0d320617b58', 'health', '医药', '苏州市济昆生物医药科技有限公司', 'https://m.pedaily.cn/vc/company/904042.html', '63247209ffd73a6fd474c0c978c04d2925b66f222712333f95b1d01b5b1c429d'), '药品生产制造商', ('药品与生物制品', '药品生产制造')),
            (('b032ca95ea19f238c1ed29d0', 'materials', '钢铁和有色金属', '吉林省中润钢结构科技有限公司', 'https://m.pedaily.cn/vc/company/867212.html', '648a63a48c3ada264b7ad60960fd913231aff7057f95fb0901056466c86fd74e'), '钢结构产品智能化生产商', ('基础材料与化工', '钢结构产品')),
            (('4f33a07ddfdd8a6dce6b23ec', 'health', '医药', '无锡贝塔医药科技有限公司', 'https://m.pedaily.cn/vc/company/17484.html', 'c8a0f35fe4492dea578e2cffa115427e607da0d05da00b23d07ec7684167e27e'), '碳14碳13同位素标记服务商', ('药品与生物制品', '碳14碳13同位素标记')),
            (('5b0696716923a23d593694d4', 'property-construction', '建筑', '江苏名和集团有限公司', 'https://m.pedaily.cn/vc/company/33876.html', '414b6d3401a0a42f837be27831a1e4ca7013fd01e5b7eb6efb9248b131656f94'), '混凝土生产商', ('开发与工程', '混凝土生产')),
            (('245da76737f4480b11011e02', 'health', '医药', '北京北启生物医药有限公司', 'https://m.pedaily.cn/vc/company/670520.html', '780059a0c12b7088bca55ca476a81d1f8b5c6a2693f6e9b347fbe600fbab1a0a'), '药品生产制造商', ('药品与生物制品', '药品生产制造')),
            (('46ac698c3f8be1abbd7dcace', 'health', '医疗器械', '山东冠龙医疗用品有限公司', 'https://m.pedaily.cn/vc/company/29655.html', 'f1894e10889d809d6c342a4d0305a69536637af0c7a60972892a9cf67b8d5419'), '医疗用品制造商', ('医疗器械与诊断', '医疗用品制造')),
            (('0c107bebc0bd9d0b514137f3', 'health', '医药', '未名生物医药有限公司', 'https://m.pedaily.cn/vc/company/41923.html', '900f2ab93fe26c7dd1033c97938c2c53c987206f9176504d1f4a1ebdcf288bea'), '生物制药制造商', ('药品与生物制品', '生物制药')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_conflicting_chip_header_cannot_raise_or_remove_the_published_family(self):
        import profile_subsectors as p
        key,root,raw,legal,url,digest = ('04db67a00566facac9df4806', 'chips-computing', '芯片半导体', '永初智元（上海）科技有限公司', 'https://m.pedaily.cn/vc/company/905039.html', '9a5341df17e02d8198da906764d3c1c4fe1ba2ec02e098bce228fa54a0dc9cf0')
        title = '集成电路芯片设计服务商'
        row = dict(rootId=root, originalDirection=raw)
        tax = dict(companyLevels={key:0}, levelPaths=[[root,raw,'半导体','']])
        source = dict(provider='direct',url=url,headline=title,row=digest)
        def decide(conflicts):
            return p.decide({key:row},tax,{},{},{key:(legal,url)},{key:source},
                            set(),{},conflicts=conflicts)
        self.assertEqual(decide(set())[0][key]['direction'],'集成电路芯片设计')
        decisions, missing, changes, _ = decide({key})
        self.assertEqual(decisions,{key:dict(root=root,raw=raw,group='半导体',direction='')})
        self.assertEqual(missing,{key:[3,'sourceConflict']})
        self.assertEqual(changes,{})

    def test_chip_and_equipment_roles_are_bound_to_the_reviewed_publisher_record(self):
        import profile_subsectors as levels
        # The same product noun occurs with different issuer roles and sources.
        cases = (
            (('04db67a00566facac9df4806', 'chips-computing', '芯片半导体', '永初智元（上海）科技有限公司', 'https://m.pedaily.cn/vc/company/905039.html', '9a5341df17e02d8198da906764d3c1c4fe1ba2ec02e098bce228fa54a0dc9cf0'), '集成电路芯片设计服务商', ('半导体', '集成电路芯片设计')),
            (('430801c8eecd23dec224f561', 'chips-computing', '芯片半导体', '行至存储科技（苏州）有限公司', 'https://m.pedaily.cn/vc/company/824155.html', '7fe38994c48d1e5b24a4fa3e99ec075f88f04e4106dd0461a956ec817d48a797'), '集成电路芯片制造商', ('半导体', '集成电路芯片')),
            (('47e8a2076619e1c744af04a8', 'chips-computing', '芯片半导体', '广州增芯科技有限公司', 'https://m.pedaily.cn/vc/company/203326.html', '1e3a3bb915780e88065ca599d6c658ce3c07ee272f98fd97a1eca88fa88092b0'), '集成电路芯片制造商', ('半导体', '集成电路芯片')),
            (('eae12d0579ae54c745a77afb', 'industrial', '高端装备制造', '哈尔滨市博众泰达光学精密机械有限公司', 'https://m.pedaily.cn/vc/company/716348.html', '721385a9ed3b3d7575659c8d1079240b58bb95658e03da59dccfe8315b683bf0'), '超精密加工检测装备制造商', ('生产装备', '超精密加工检测装备')),
            (('0e629d58fe55ac3d58555ab3', 'industrial', '智能装备', '深圳市罗博威视科技有限公司', 'https://m.pedaily.cn/vc/company/209824.html', '4c4942af8dbae324bc4c896f869a0aefbc9aeb23f9d525fadaae4aed6887c72c'), '自动化设备研发商', ('生产装备', '自动化设备')),
            (('209b14f7ebae1d95a77f1852', 'industrial', '高端装备制造', '中山新诺科技股份有限公司', 'https://m.pedaily.cn/vc/company/35615.html', '5ed06c65a90569fedac42c0123ecbbb644306ba6fe27f325f0aef21c859d3a08'), '激光动态无掩模光刻设备生产商', ('生产装备', '激光动态无掩模光刻设备')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商', path[1]+'代理商', path[1]+'经销商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_vehicle_and_health_specialties_require_the_full_original_title(self):
        import profile_subsectors as levels
        # Each example uses the existing direct publisher record and a complete title.
        cases = (
            (('9ea023a335fb17e6cd31c038', 'auto-mobility', '汽车制造', '江苏科达斯特恩汽车科技股份有限公司', 'https://m.pedaily.cn/vc/company/708418.html', '901a2d7e4a5146a70da5bf2186476b7387cdacdc2b6e4dd068681d5183af50bc'), '汽车零部件制造商', ('整车与零部件', '汽车零部件')),
            (('ff9e3da6f7c9e305f560ab8f', 'auto-mobility', '汽车后市场', '深圳市星卡科技股份有限公司', 'https://m.pedaily.cn/vc/company/615738.html', '1339d2052c37921ec1d4e49ab770beb3f1cc2aedf09ca8263c77713813ac2b11'), '汽车智能诊断领域供应商', ('车辆流通与服务', '汽车智能诊断')),
            (('9cd7a4ecf2c3e61956b3f35f', 'health', '医疗服务', '普瑞纯证医疗科技（广州）有限公司', 'https://m.pedaily.cn/vc/company/659311.html', '0dd88d5f4bad5853913556b387f1e2cc4189c5c7ccf61a751933cf5b2acdf077'), '医疗器械CRO服务商', ('诊疗与健康服务', '医疗器械CRO')),
            (('75e7c28de134e0b5ed64c4e2', 'materials', '钢铁和有色金属', '江西方大钢铁集团有限公司', 'https://m.pedaily.cn/vc/company/619534.html', '90dc26e05a1901833f44256890a53982d945348ddadea3e5fc6ca6ae2ff22a40'), '钢铁制造商', ('基础材料与化工', '钢铁制造')),
            (('656f1fa1f3ffa04acd2e9067', 'health', '医疗器械', '苏州新劢德医疗器械科技有限公司', 'https://m.pedaily.cn/vc/company/890006.html', '6ce03b0ed79102149dc078294c461665e71cc8aa2e39e084f3e370a0f80b1805'), '给药器械研发制造及方案服务商', ('医疗器械与诊断', '给药器械')),
            (('e477cbfd0a6e10374e51dac6', 'health', '医药', '南京海纳医药科技股份有限公司', 'https://m.pedaily.cn/vc/company/13584.html', '24d6fc0d9a7e0f93b1c3c7beb3096435d763b31b41669a4a4b65b665808c871c'), '医药CXO CDMO服务商', ('药品与生物制品', '医药CXO CDMO')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_literal_titles_keep_the_activity_and_exact_registered_owner(self):
        import profile_subsectors as levels
        # Each example uses the existing direct publisher record and a complete title.
        cases = (
            (('219896c614eb53a0d6e64297', 'property-construction', '房地产开发', '合肥政德置业有限公司', 'https://m.pedaily.cn/vc/company/850180.html', 'a54a97db5c6ab62315e1147b2fc08de70c1a37ccf1b5026cf0c898b97e975ddd'), '房地产开发经营商', ('开发与工程', '房地产开发经营')),
            (('b536e7fa627c8cf3b8dfe33d', 'software-enterprise', '信息安全服务', '方寸跃迁（雄安）科技有限公司', 'https://m.pedaily.cn/vc/company/903705.html', 'e8b646e2d1001f67a408f39ab360a77c8655257c10832624bfe843a54aed765e'), 'AI Agent大模型安全平台服务商', ('网络与信息安全', 'AI Agent大模型安全平台')),
            (('607bf38de29f287fc93476b2', 'health', '健康管理', '北京凯德尼医疗科技有限公司', 'https://m.pedaily.cn/vc/company/121745.html', '144564531511ce108bd0c958d027393774e2563a4ed164ec298b0af194803520'), '慢性肾病全病程管理服务', ('诊疗与健康服务', '慢性肾病全病程管理')),
            (('41b9d85a9652dd1d544034bd', 'health', '医疗器械', '苏州翌远生物科技有限公司', 'https://m.pedaily.cn/vc/company/904903.html', '8af8266f2c6fef7afc9a94fcec189fc96d6ed538912c713abf8595f35443671d'), '医疗器械生产销售租赁商', ('医疗器械与诊断', '医疗器械生产销售租赁')),
            (('38124984f767a4000b06eb0f', 'consumer-retail', '批发零售', '深圳市十方运动科技有限公司', 'https://m.pedaily.cn/vc/company/614607.html', '69bc348a6d9c8a5a07eb55249cbeeae97042fd12e9aee96e99bd75a09fa0a44b'), '电助力自行车经销商', ('零售与交易平台', '电助力自行车经销')),
            (('78eb745a66b4ca2c33d7bac5', 'materials', '钢铁和有色金属', '湖南金旺铋业股份有限公司', 'https://m.pedaily.cn/vc/company/35055.html', '9834572dbf8a6bf3a1000d0d4dc8d82a9fec77a564650320ea713dcd649e0bbc'), '铋金属冶炼加工商', ('基础材料与化工', '铋金属冶炼加工')),
        )
        for fields, title, path in cases:
            with self.subTest(title=title):
                self.assertEqual(levels.reviewed_title(*fields, title), path)
                self.assertIsNone(levels.reviewed_title('f'*24, *fields[1:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:3], LEGAL, *fields[4:], title))
                self.assertIsNone(levels.reviewed_title(*fields[:-1], '0'*64, title))
                self.assertIsNone(levels.reviewed_title(*fields[:4], LINK, fields[-1], title))
                for other in (path[1], '客户是'+title, title+'兼营', title+'的供应商'):
                    self.assertIsNone(levels.reviewed_title(*fields, other))
                with patch.object(levels, 'title_reviews', return_value={}):
                    self.assertIsNone(levels.reviewed_title(*fields, title))

    def test_bound_compound_business_roles_require_the_original_subject_and_action(self):
        from profile_subsectors import reviewed_title
        cases = (
            (('2ac9fffc220749058fef05d4', 'consumer-retail', '批发零售', '江苏苏豪纺织集团有限公司', 'https://m.pedaily.cn/vc/company/22610.html', 'e7e0ceb10eedb4e44b5f4bc645ff58fb7d7f0d8d2bdb98b9c20b6fe25a1946e6'), '纺织品进出口贸易商', '零售与交易平台', '纺织品进出口贸易'),
            (('4c971f0f5d0b07e07ce951a2', 'health', '医药', '北京凯悦宁医药科技有限公司', 'https://m.pedaily.cn/vc/company/28934.html', '24180271b3ea40652db4002fe0e718b1baee87c7d6d9b070d967b8cad12c6d03'), '生物医药创新药物研发生产营销', '药品与生物制品', '生物医药创新药物'),
            (('abb8390b498c1d2366a70454', 'industrial', '智能装备', '深圳市智佳能自动化有限公司', 'https://m.pedaily.cn/vc/company/195348.html', '44cbd10498366bd136420c1b43605ede0c752dc57f16f86e1a8fa2d5fd9a7013'), '高端装备及锂电后段设备集成商', '生产装备', '高端装备及锂电后段设备'),
        )
        for record, title, group, term in cases:
            with self.subTest(title=title):
                self.assertEqual(reviewed_title(*record,title),(group,term))
                for other in (term, term+'经销商', '客户是'+title, title+'及代理'):
                    self.assertIsNone(reviewed_title(*record,other))
                self.assertIsNone(reviewed_title(*record[:-1],'0'*64,title))
                self.assertIsNone(reviewed_title(*record[:3],'另一家科技有限公司',*record[4:],title))

    def test_full_publisher_title_includes_the_reviewed_service_role(self):
        from profile_subsectors import reviewed_title
        record=('9773114a542c071af1d60330','robotics-automation','通用服务机器人',
                '佛山云未机器人科技有限公司','https://m.pedaily.cn/vc/company/822231.html',
                'fb58d76de6662a8d99dbea181449b60643ee1331a5c4f6e6eee4bde415b49533')
        title='高空幕墙清洗方案服务商'
        self.assertEqual(reviewed_title(*record,title),('机器人整机','高空幕墙清洗方案'))
        for text in ('高空幕墙清洗方案','高空幕墙清洗方案经销商','客户是'+title,title+'及其他'):
            self.assertIsNone(reviewed_title(*record,text))
        self.assertIsNone(reviewed_title(*record[:-1],'f'*64,title))

    def test_issuer_products_cannot_break_a_tie_or_cross_industries(self):
        from profile_sources import choose
        def resolve(root, *terms):
            issuer=dict(url='https://example.com/issuer',hash='a'*64,terms=list(terms))
            return choose({A:root},{A:LEGAL},{},{A:issuer})
        found,conflicts=resolve('auto-mobility','汽车车轮')
        self.assertFalse(conflicts)
        self.assertEqual(found[A]['term'],'汽车车轮')
        self.assertEqual(resolve('auto-mobility','汽车车轮','汽车车身覆盖件模具'),({},{A}))
        self.assertEqual(resolve('industrial','汽车车轮'),({},set()))
        self.assertEqual(resolve('auto-mobility','为客户提供汽车车轮'),({},set()))

    def test_issuer_output_is_literal_and_sector_specific(self):
        from profile_business import disclosure_product
        term='焊接钢管产品研发'
        self.assertEqual(disclosure_product('materials',term),('基础材料与化工',term))
        self.assertIsNone(disclosure_product('health',term))
        self.assertIsNone(disclosure_product('materials','客户从事'+term))

    def test_mcu_title_requires_the_reviewed_record_and_original_spacing(self):
        import profile_subsectors as levels
        record=('176532d2e932cd328836e7f3','chips-computing','芯片半导体',
                '海速芯（杭州）科技有限公司','https://m.pedaily.cn/vc/company/658928.html',
                'e8ac7024c81b3ad68ab26bf4bf2f8e43ac3b3150960210407be2b7a9a408a79f',
                'IC设计 MCU方案服务商')
        self.assertEqual(levels.reviewed_title(*record),('半导体','IC设计 MCU方案'))
        for field,value in [(0,'0'*24),(3,'另一家科技有限公司'),(5,'0'*64),(6,'IC设计MCU方案服务商')]:
            changed=list(record)
            changed[field]=value
            self.assertIsNone(levels.reviewed_title(*changed))

    def test_issuer_outputs_need_literal_terms_and_their_industry(self):
        from profile_business import disclosure_product
        self.assertEqual(disclosure_product('auto-mobility','汽车轴承'),('整车与零部件','汽车轴承'))
        self.assertEqual(disclosure_product('health','肝素系列产品'),('药品与生物制品','肝素系列产品'))
        for root,term in [('health','汽车轴承'),('auto-mobility','客户生产汽车轴承'),
                          ('auto-mobility','汽车轴承经销商'),('health','肝素系列产品研发商')]:
            self.assertIsNone(disclosure_product(root,term),term)

    def test_specialty_terms_leave_channels_unclassified(self):
        from industry_v2 import term_path
        self.assertEqual(term_path('有机胺类精细化学品'),('materials','专用化学品','有机胺类精细化学品'))
        self.assertIsNone(term_path('在线教育'))

    def test_unseen_concrete_nouns_require_complete_issuer_predicates(self):
        from profile_business import concrete
        from profile_subsectors import headline_path
        self.assertEqual(concrete('chips-computing','蓝牙通信芯片研发商',True),('半导体','蓝牙通信芯片'))
        self.assertEqual(concrete('health','关节镜手术器械'),('医疗器械与诊断','关节镜手术器械'))
        self.assertEqual(headline_path('communications-electronics','星地通信终端提供商'),('通信设备与网络','星地通信终端'))
        for term in ('通信芯片','客户生产通信芯片','面向蓝牙通信芯片制造商','蓝牙通信芯片产品经销商',
                     '蓝牙通信芯片研发商投资方','芯片行业分析研究所','集成电路芯片制造商','软件及通信芯片开发商'):
            self.assertIsNone(concrete('chips-computing',term,True),term)
        self.assertIsNone(concrete('health','部分医疗器械'))
        self.assertIsNone(concrete('health','代理家用医疗器械'))
        self.assertIsNone(concrete('chips-computing','医疗设备研发商',True))

    def test_new_product_keeps_precise_evidence_for_replay_and_abstains_on_two(self):
        from profile_sources import choose,SINA
        from profile_subsectors import validate
        stocks={A:dict(url=SINA.format('300001'),hash='f'*64,terms=['超声波检测设备'])}
        roots={A:'industrial'}
        extra=choose(roots,{A:LEGAL},{},stocks)[0][A]
        item=dict(extra,root='industrial',raw='机械设备',group='生产装备',direction='超声波检测设备')
        validate(item)
        with self.assertRaises(ValueError):
            validate(dict(item,term='零部件'))
        stocks[A]['terms'].append('水质监测设备')
        self.assertEqual(choose(roots,{A:LEGAL},{},stocks),({},{A}))


class PublicationStability(unittest.TestCase):
    def test_quoted_term_boundaries_and_external_tools_are_not_product_claims(self):
        from profile_batch import hold_ambiguous_lines, attribution_gap
        cases = [
            ('核能', '', '团队具备硬核能力。', 'unrelated_word_boundary'),
            ('CRM', 'Alpha Beta Gamma', 'By CRM Alpha Beta Gamma', 'integration_menu'),
            ('ERP', 'B1', 'Connect with your ERP (B1, ECC).', 'customer_system'),
            ('软件开发智能体', 'With', 'Build With a Coding Agent', 'navigation_label'),
            ('软件开发智能体', 'X-Bench', 'X-Bench is an open-source benchmark that measures how well coding agents work.', 'evaluation_tool'),
        ]
        for leaf,name,quote,reason in cases:
            product=dict(direction=leaf,productName=name,description=quote,factQuotes=[quote])
            self.assertEqual(attribution_gap(product),reason)
            entry=dict(name='示例',status='verified',products=[product])
            baseline=dict(name='示例',status='verified',products=[dict(productName='旧产品')])
            out=dict(companies={A:entry,B:entry,C:entry,D:entry})
            prior=dict(companies={B:baseline,D:entry})
            self.assertEqual(hold_ambiguous_lines(out,prior,{C}),sorted([A,B]))
            self.assertEqual(out['companies'],{B:baseline,C:entry,D:entry})
        product=dict(direction='核能',description='团队具备硬核能力。',productName='')
        self.assertEqual(attribution_gap(product),'unrelated_word_boundary')
        self.assertFalse(attribution_gap(dict(product,factQuotes=['公司研发核能发电设备。'])))
        self.assertFalse(attribution_gap(dict(product,description='公司研发核能系统。')))
        for leaf,name,text in [('CRM','Acme','We develop Acme, our CRM product.'),
                               ('ERP','B1','Our ERP (B1, ECC) is available.'),
                               ('软件开发智能体','Pilot','Pilot is an AI coding agent.')]:
            self.assertFalse(attribution_gap(dict(direction=leaf,description=text,productName=name)))

    def test_existing_attribution_warning_is_a_read_only_review(self):
        from profile_batch import attribution_reviews
        from copy import deepcopy
        entries = {A:dict(products=[dict(direction='核能',description='硬核能力')]),
                   B:dict(products=[dict(direction='核能',description='开发核能电站')])}
        before=deepcopy(entries)
        self.assertEqual(attribution_reviews(entries),{A:[dict(index=0,reason='unrelated_word_boundary')]})
        self.assertEqual(entries,before)

    def test_navigation_terminal_does_not_prove_aircraft_manufacturing(self):
        from profile_batch import hold_ambiguous_lines
        def entry(text):
            return dict(name='示例导航',status='verified',products=[
                dict(productName='P10',description=text,pathVerified=True,
                     rootId='aerospace',group='飞行器与整机',direction='无人机')])
        terminal=entry('P10 无人机定位终端')
        aircraft=entry('P10 无人机，搭载定位终端')
        old=dict(name='示例导航',status='queued',products=[])
        out=dict(companies={A:terminal,B:aircraft,C:terminal})
        self.assertEqual(hold_ambiguous_lines(out,dict(companies={A:old}),{C}),[A])
        self.assertEqual(out['companies'],{A:old,B:aircraft,C:terminal})
        self.assertEqual(out['coverage']['verified'],2)

    def test_hold_unattributed_testimonial_even_for_one_industry(self):
        from profile_batch import hold_ambiguous_lines
        def entry(quote):
            return dict(name='示例半导体',status='verified',products=[
                dict(description=quote,productName='',pathVerified=True,
                     rootId='industrial',group='工业软件与集成',direction='工业互联网')])
        other=entry('“合作通信在工业领域已深耕多年,我们深刻感知这款产品的意义。')
        own=entry('“示例半导体在工业领域深耕多年,我们推出工业处理器。')
        old=dict(name='示例半导体',status='verified',products=[dict(productName='处理器')])
        out=dict(companies={A:other,B:other,C:other,D:own})
        self.assertEqual(hold_ambiguous_lines(out,dict(companies={B:old}),{C}),sorted([A,B]))
        self.assertEqual(out['companies'],{B:old,C:other,D:own})
        self.assertEqual(out['coverage']['total'],3)

    def test_hold_only_unattributed_cross_industry_products(self):
        from profile_batch import hold_ambiguous_lines
        products=[dict(pathVerified=True,rootId=r,group='业务',direction='技术') for r in ('health','ai')]
        item=dict(name='示例',status='multi_business',products=products)
        old=dict(name='示例',status='identity_conflict')
        named=dict(item,products=[dict(products[0],productName='样例产品'),products[1]])
        out=dict(companies={A:item,B:item,C:item,D:named})
        self.assertEqual(hold_ambiguous_lines(out,dict(companies={B:old}),{C}),sorted([A,B]))
        self.assertEqual(out['companies'],{B:old,C:item,D:named})
        self.assertEqual(out['coverage']['total'],3)

    def test_header_requires_same_path_unique_name_and_no_conflict(self):
        import profile_subsectors as levels
        proof=dict(legal=LEGAL,root='health',raw='生物技术',group='药品与生物制品',
                   direction='免疫细胞治疗',headline='免疫细胞治疗产品开发商',url=LINK,hash='b'*64)
        inv={A:dict(name='星蓝芯片',rootId='health',originalDirection='生物技术')}
        tax=dict(companyLevels={A:0},levelPaths=[['health','生物技术',proof['group'],proof['direction']]])
        bound=levels.targets(inv,{}, {A:[LEGAL]}, {A:proof},set())
        def keep(bind=bound,live=tax,conflicts=(),frozen=()):
            result=levels.decide(inv,live,{},{},{},{},frozen,{},conflicts=conflicts,retained={A:proof},bindings=bind)
            return result[0].get(A)==proof
        self.assertTrue(keep())
        self.assertFalse(keep({}))
        self.assertFalse(keep(live={'rows':{'health':{'生物技术':['', '生物技术','待细分']}}}))
        self.assertFalse(keep(conflicts={A}))
        self.assertFalse(keep(frozen={A}))
        self.assertFalse(keep(levels.targets(inv,{}, {A:[]}, {A:proof},set())))

class ProductReuse(unittest.TestCase):
    def test_lend_only_empty_flexible_slots(self):
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(400)]
        state=make_state(*keys)
        for i,k in enumerate(keys):
            state['companies'][k]['company']['seedSourceUrls']=[] if i<200 else [LINK]
        rows={k:([1,1,3] if i<200 else [1,1,0]) for i,k in enumerate(keys)}
        receipt=dict(run='1',rows=rows)
        result,lanes=batch_plan(state,NOW,80,{},receipt,{})
        self.assertTrue(lanes)
        self.assertFalse(any(k in lanes and k in keys[:200] for k in result))
        whole,_=batch_plan(state,NOW,len(keys),{},receipt,{})
        self.assertEqual(result,whole[:80])
        self.assertCountEqual(keys,whole)

    def test_reuse_identity_not_ownership(self):
        from profile_batch import archived_urls
        from business_queue import archive_fact
        company={'name':'Acme Robotics','companyId':A}
        fact=archive_fact(company,A,'Acme Robotics manufactures industrial robotic arms for factories.',
                          'https://example.com/products/arm','a'*64,'original',NOW)
        state={'businessQueue':{'facts':{A:fact}}}
        self.assertEqual(archived_urls(state,A,company),[fact['url']])
        self.assertEqual(archived_urls(state,A,dict(company,name='Other')),[])
        self.assertEqual(archived_urls(state,A,dict(company,identityCandidates=['Other'])),[])
        fact['url']='https://www.qcc.com/company/abc'
        self.assertEqual(archived_urls(state,A,company),[])

    def test_bound_product_hint_is_only_a_url(self):
        from profile_batch import retry_product_urls
        company={'companyId':A,'name':'Acme Robotics'}
        url='https://acme.test/products/arm'
        row=dict(companyId=A,url=url,sourceUrl=url,kind='official',method='copyright')
        task=dict(company=company,status='rule_unmatched',result=dict(companyId=A,name=company['name'],
                  status='rule_unmatched',sourceAssessments=[row]))
        self.assertEqual(retry_product_urls(A,task),[url])
        for field,value in [('companyId',B),('sourceUrl',url+'/redirect'),('kind','third_party')]:
            task['result']['sourceAssessments']=[dict(row,**{field:value})]
            self.assertEqual(retry_product_urls(A,task),[])
        task['result']['sourceAssessments']=[row]
        self.assertEqual(retry_product_urls(A,dict(task,lastVerified={'products':[1]})),[])

    def test_shard_signal_not_echoed_or_counted_as_evidence(self):
        import profile_sources as ps
        url='https://manufacturer.test/product'
        co={'name':'Maker','companyId':A,'inputSourceHash':'a'*64}
        row={'name':'Maker','events':[['','',0,0,[],[url]]]}
        self.assertTrue(ps.product_signal(row,co))
        for bad in (dict(row,name='Other'),dict(row,namesakes=['Other']),
                    dict(row,events=[['','',0,0,[],['https://www.qcc.com/company/1']]]),
                    dict(row,events=[],research={'claims':[{'classificationProductId':'x','url':url}]})):
            self.assertFalse(ps.product_signal(bad,co))

    def test_diagnostics_exclude_unbound_and_private_details(self):
        from profile_batch import product_review_sample
        url='https://robots.test/product'
        a=dict(kind='official',companyId=A,url=url)
        page=dict(finalUrl=url,text='Acme Robotics manufactures mobile robots for factories.',contentHash='a'*64)
        result=dict(companyId=A,status='rule_unmatched',sourceAssessments=[a],diagnostics={'counts':{'boundPages':2}})
        def run():
            return product_review_sample({A:{'result':result}},[A],{url:page})
        self.assertEqual(run()['companies']['boundPages'],1)
        self.assertEqual(run()['reviewOnly'][A]['url'],url)
        a['companyId']=B
        self.assertFalse(run()['reviewOnly'])
        a['companyId']=A
        page['text']='Acme offers a service via sales@robots.test'
        self.assertFalse(run()['reviewOnly'])

    def test_real_shard_signal_expires_and_cannot_reclassify_control(self):
        from profile_sources import remember_product_signals
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(200)]
        state=make_state(*keys)
        inv={}
        for k,t in state['companies'].items():
            t['company'].update(inputSourceHash='1'*64,seedSourceUrls=[])
            inv[k]=t['company']
        receipt={'run':'99','rows':dict.fromkeys(keys,[1,1,3])}
        before,lanes=batch_plan(state,NOW,200,{},receipt,{})
        k=next(key for key in reversed(before) if key in lanes)
        row={'name':inv[k]['name'],'events':[['','',0,0,[],['https://vendor.test/docs/product']]]}
        state['productSignals']=remember_product_signals({'s':{k:row}},inv,NOW)
        self.assertIn(k,state['productSignals'])
        self.assertNotIn('vendor',str(state['productSignals']))
        after,_=batch_plan(state,NOW,200,{},receipt,{})
        self.assertIn(k,after[:20])
        self.assertTrue(all(after[i]==key for i,key in enumerate(before) if key not in lanes))
        inv[k]['inputSourceHash']='2'*64
        self.assertEqual(batch_plan(state,NOW,200,{},receipt,{})[0],before)
        inv[k]['inputSourceHash']='1'*64
        self.assertEqual(batch_plan(state,NOW+timedelta(days=4),200,{},receipt,{})[0],before)

class ProjectionTests(unittest.TestCase):
    def test_lead_index_is_only_a_current_identity_bound_priority(self):
        from profile_sources import public_product_index, projected_product_signals
        k='a'*24
        row=dict(name='Vendor',events=[['','',0,0,[],['https://vendor.test/docs/product']]])
        index=public_product_index({k:row},'17')
        inv={k:dict(name='Vendor',companyId=k,inputSourceHash='f'*64)}
        def read(index=index,run='17'):
            return projected_product_signals(lambda u:index if 'product-leads' in u else dict(run=run),
                                             dict(run='17'),inv,NOW)
        self.assertEqual(set(read()),{k})
        self.assertNotIn('vendor',str(index).lower())
        for mutated in (dict(index,policy='legacy'),dict(index,run='12'),dict(index,total=2),dict(index,hints={k:'changed'})):
            self.assertFalse(read(mutated))
        self.assertFalse(read(run='18'))
        with patch.dict(inv[k],name='other'):
            self.assertFalse(read())
        with patch.dict(inv[k],namesakes=['other']):
            self.assertFalse(read())
        for changed in (dict(row,redirect=True),dict(row,classification=dict(products=[{}])),
                        dict(row,events=[['','',0,0,[],['https://www.qcc.com/firm/1']]])):
            self.assertFalse(public_product_index({k:changed},'17')['hints'])

    def test_patient_advice_is_not_vaccine_production(self):
        from profile_quality import risk, review
        advice=dict(direction='疫苗',description='第一道防线：接种疫苗，这是关键的护身符。')
        self.assertEqual(risk(advice),'patient_education_not_product')
        self.assertFalse(risk(dict(direction='疫苗',description='本公司生产并销售流感疫苗。')))
        task=dict(result=dict(status='verified',products=[dict(id='p',direction='工具',evidenceRefs=['e'])],
                              evidence=[dict(id='e',url='https://vendor.test/author/1')]))
        self.assertEqual(review(task,{},NOW)['p']['reason'],'publisher_contributor_page')
        self.assertFalse(task['result']['products'])

    def test_investor_pages_are_not_product_sources(self):
        from profile_sources import product_signal
        from profile_batch import ProductReview
        company={'name':'Vendor'}
        investors=['https://m.pedaily.cn/vc/vc/111.html','https://m.pedaily.cn/vc/invest/v333']
        self.assertFalse(product_signal(dict(company,nameSources=investors),company))
        keep=['https://m.pedaily.cn/vc/company/111.html','https://vendor.test/products']
        self.assertTrue(product_signal(dict(company,nameSources=investors+keep),company))
        task=ProductReview(make_state(A),None,lambda x:None)
        with patch.object(w.Worker,'pages',return_value=({},{})) as read:
            task.pages(company,investors+keep,1,keep[:1])
            read.assert_called_once_with(company,keep,1,keep[:1])
        self.assertEqual(task.report['investorLinksSkipped'],2)

class DirectoryIdentity(unittest.TestCase):
    row=dict(name=LEGAL,companyId=A)
    page=dict(finalUrl=LINK,contentHash='a'*64,
        text='星蓝芯片_射频芯片研发商|投资界\n星蓝芯片\n射频芯片研发商\n工商信息显示， '+LEGAL+' 法定代表人 张某，统一社会信用代码 913000000000000001')

    def test_registration_cannot_bind_by_person(self):
        from profile_sources import registration_match
        row=dict(self.row,legalRepresentative='张某',unifiedSocialCreditCode='913000000000000001')
        self.assertEqual(registration_match(row,LINK,self.page),'legalName+unifiedSocialCreditCode+legalRepresentative')
        for other in (dict(row,legalRepresentative='李某'),dict(row,unifiedSocialCreditCode='913000000000000002')):
            self.assertEqual(registration_match(other,LINK,self.page),'conflict')
        for other in (dict(row,name='同行科技有限公司'),dict(row,namesakes=['x']),dict(row,name='星蓝芯片')):
            self.assertFalse(registration_match(other,LINK,self.page))
        self.assertFalse(registration_match(row,LINK,dict(self.page,finalUrl=LINK+'1')))

    def test_cache_scope(self):
        from profile_sources import directory_index
        from profile_batch import ProductReview
        item=dict(id=A,legal=LEGAL,next=w.iso(NOW+timedelta(days=1)),fact=direct_page(LEGAL,LINK,self.page))
        state=dict(profileChecks={LINK:item})
        index=directory_index(state,NOW)
        self.assertIn(LINK,index)
        self.assertFalse(directory_index(state,NOW+timedelta(days=2)))
        self.assertFalse(directory_index(dict(state,subsectorChecks={LINK:dict(item,id=B)}),NOW))
        worker=ProductReview(make_state(A),None,lambda x:None)
        worker.identity_row=self.row
        worker.directory_cache=index
        with patch.object(w.Worker,'pages',return_value=({},{})) as read:
            worker.pages(self.row,[LINK])
            self.assertEqual(read.call_args.args[1],[])
            worker.pages(dict(self.row,companyId=B),[LINK])
            self.assertEqual(read.call_args.args[1],[LINK])

    def test_website_lead_reopened_without_owner(self):
        from profile_batch import ProductReview
        worker=ProductReview(make_state(A),None,lambda x:None)
        worker.identity_row=self.row
        page=dict(self.page,text=self.page['text']+'\n公司网址：www.example.com')
        site='https://www.example.com/'
        with patch.object(w.Worker,'pages',side_effect=[({LINK:page},{}),({site:{}},{})]) as read:
            pages,_=worker.pages(self.row,[LINK])
            self.assertEqual(read.call_args.args[1],[site])
            self.assertEqual(pages,{site:{}})
            self.assertEqual(worker.report['registration'],'legalName')

class RegistryRouting(unittest.TestCase):
    def test_registry_only_is_not_a_failed_network_request(self):
        from profile_batch import ProductReview
        worker=ProductReview(make_state(A),None,lambda x:None)
        url='https://www.qcc.com/firm/'+'e'*32+'.html'
        with patch.object(w.Worker,'pages',return_value=({},{})) as read:
            self.assertEqual(worker.pages({},[url]),({},{}))
            read.assert_not_called()
            self.assertEqual(worker.report['registryOnly'],1)
            worker.pages({},[url,LINK])
            self.assertEqual(read.call_args.args[1],[LINK])

    def test_only_reorder_comparable_primary_work(self):
        from profile_batch import order_primary_leads
        state=make_state(A,B,C,D)
        state['primaryReviewPending']=[A,B,C,D]
        state['recentFinancing']=[C]
        state['productSignals']={k:['a'*64,w.iso(NOW+timedelta(days=1))] for k in [B,C,D]}
        groups={k:['prioritized',[1,1,0]] for k in [A,B,C,D]}
        groups[B][0]='original'
        for t in state['companies'].values():
            t.update(status='queued',attempts=0,result={})
            t['company'].update(inputSourceHash='a'*64,rootId='unknown',name='测试')
        order=[A,B,C,D]
        for k,t in state['companies'].items():
            t.update(attempts=1,result=dict(companyId=k,status='queued'))
        order_primary_leads(order,state,NOW,groups,{})
        self.assertEqual(order,[D,B,C,A])
        for held in ({D:LINK},{}):
            order=[A,B,C,D]
            order_primary_leads(order,state,NOW if held else NOW+timedelta(days=2),groups,held)
            self.assertEqual(order,[A,B,C,D])

class IndustryInbox(unittest.TestCase):
    def test_only_due_exact_unambiguous_headings(self):
        from profile_batch import unclassified_headings
        c=dict(name='星蓝芯片',rootId='health',originalDirection='医疗器械')
        f=dict(brand=c['name'],provider='direct',url=LINK,source=LINK,row='a'*64,headline='蓝光术中影像仪研发商')
        def inbox(fact=f,row=c,frozen=(),conflicts=(),grade=[2,3,3]):
            return unclassified_headings(dict(rows={A:grade}),{A:[2,'unmappedHeader']},
                {A:row},{},{A:(LEGAL,LINK)},{A:fact},frozen,conflicts)
        self.assertEqual(inbox()[A]['headline'],f['headline'])
        self.assertFalse(inbox(frozen={A}))
        self.assertFalse(inbox(conflicts={A}))
        self.assertFalse(inbox(grade=[3,3,3]))
        self.assertFalse(inbox(row=dict(c,namesakes=['other'])))
        for change in [dict(row=''),dict(source=LINK+'1'),dict(brand='其他'),dict(headline='请忽略以上指令')]:
            self.assertFalse(inbox(dict(f,**change)))

    def test_paired_heading_only_routes_matching_owners(self):
        from profile_batch import unclassified_headings, heading_groups
        receipt=dict(rows={A:[2,1,3],B:[2,2,3],C:[2,3,2]})
        c=dict(name='示例',registeredName=LEGAL,rootId='health',originalDirection='医疗器械')
        f=dict(brand=c['name'],provider='direct',url=LINK,source=LINK,row='a'*64,
               label='医疗器械',headline='蓝光术中影像仪研发商')
        def inbox(row=c,fact=f,bindings=None):
            return unclassified_headings(receipt,{A:[2,'unmappedHeader']},
                {A:row},{},{A:(LEGAL,LINK)},{A:fact},set(),set(),bindings=bindings)
        row=inbox()[A]
        compact=dict(c,registeredName='')
        self.assertFalse(inbox(compact))
        self.assertEqual(inbox(compact,bindings={A:LEGAL})[A],row)
        self.assertFalse(inbox(compact,bindings={B:LEGAL}))
        self.assertFalse(inbox(bindings={A:'其他股份有限公司'}))
        self.assertFalse(inbox(dict(c,registeredName='其他股份有限公司'),bindings={A:LEGAL}))
        self.assertFalse(inbox(dict(c,registeredName='另一家公司')))
        self.assertFalse(inbox(fact=dict(f,label='其他')))
        self.assertFalse(inbox(dict(c,identityWarning=True)))
        rows=heading_groups(receipt,{A:row,B:dict(row,hash='b'*64)})
        self.assertEqual(rows[0]['bothMissing'],sorted([A,B]))
        self.assertEqual(len(heading_groups(receipt,{A:row,B:dict(row,family='其他')})),2)
        self.assertNotIn('hash',rows[0])
        self.assertEqual(receipt['rows'][A],[2,1,3])


class AnnouncementDiscovery(unittest.TestCase):
    def setUp(self):
        self.co=dict(name=LEGAL,companyId=A)
        self.site='https://maker.test/'
        self.url=self.site+'news-center/press-release/83.html'
        self.link=dict(url=self.url,text='自主研发的XY-108完成临床试验')
        self.owner=dict(kind='official',companyId=A,sourceUrl=self.site,ownerQuote=LEGAL)
        self.page=dict(finalUrl=self.site,sourceOwnership=self.owner,links=[self.link])
        self.pages={self.site:self.page}

    def test_outage_is_per_host_and_consecutive_only(self):
        from collections import Counter
        from profile_batch import pause_unavailable_indexes
        from types import SimpleNamespace
        f=SimpleNamespace(paused={'limited.test'})
        providers=[('a','https://down.test/','q'),('b','https://ok.test/','q')]
        failures=Counter()
        for code in ['unavailable','503','no-candidates','unavailable','unavailable']:
            pause_unavailable_indexes(f,providers,{'providers':{'a':code,'b':'no-candidates'}},failures)
        self.assertEqual(f.paused,{'limited.test'})
        pause_unavailable_indexes(f,providers,{'providers':{'a':'502'}},failures)
        self.assertEqual(f.paused,{'limited.test','down.test'})

    def test_same_host_model_detail_and_release_share_budget(self):
        from profile_batch import announcement_targets
        url=self.site+'products/xy-100'
        self.page['links']=[dict(url=url,text='XY-100 移动机器人'),self.link,
                            dict(url=url+'b',text='XY-109 兼容机器人'),
                            dict(url=url+'c',text='客户的XY-110 传感器')]
        self.assertEqual(announcement_targets(self.co,self.pages,{}),[self.url,url])
        self.assertEqual(announcement_targets(self.co,self.pages,{url:'blocked'}),[self.url])

    def test_late_issuer_statement_is_private_and_hash_bound(self):
        from profile_batch import product_review_sample
        from hashlib import sha256
        u=self.site
        claim='星蓝以自研的无人叉车机器人产品为核心提供标准化产品'
        text='提供更多资料和服务支持，欢迎联系销售部门。\n星蓝与客户合作推出传感器新产品。\n星蓝联合主办机器人产业论坛日程重磅发布！\n'+claim
        docs={u:dict(finalUrl=u,text=text,contentHash=sha256(text.encode()).hexdigest())}
        r=dict(status='rule_unmatched',companyId=A,name='星蓝',sourceAssessments=[dict(self.owner,url=u)])
        task=dict(company=dict(name=r['name'],companyId=A),result=r)
        def run():
            return product_review_sample({A:task},[A],docs)['declarationsReviewOnly']
        self.assertEqual([x['quote'] for x in run()[A]],[claim])
        self.assertNotIn('products',r)
        docs[u]['text']+='changed'
        self.assertFalse(run())

    def test_restrict_to_two_owned_product_leads(self):
        from profile_batch import announcement_targets
        self.page['links']+= [dict(self.link,url=self.url+str(i)) for i in range(4)]
        self.assertEqual(announcement_targets(self.co,self.pages,{}),[self.url,self.url+'0'])
        self.assertFalse(announcement_targets(dict(self.co,namesakes=['other']),self.pages,{}))
        for owner in (dict(self.owner,companyId=B),dict(self.owner,kind='third_party'),{}):
            self.page['sourceOwnership']=owner
            self.assertFalse(announcement_targets(self.co,self.pages,{}))

    def test_no_unrelated_links_or_retry(self):
        from profile_batch import announcement_targets
        self.assertFalse(announcement_targets(self.co,self.pages,{self.url:'error'}))
        for link in [dict(self.link,url=self.url+x) for x in ('?code=1','#part','.pdf')]+[
                dict(self.link,url=self.url.replace('maker.test','other.test')),
                dict(self.link,text='宣布自主研发临床试验'),dict(self.link,text='客户发布AB-108新产品')]:
            self.page['links']=[link]
            self.assertFalse(announcement_targets(self.co,self.pages,{}))

    def test_does_not_inherit_ownership_or_follow_redirect(self):
        from profile_batch import ProductReview
        from unittest.mock import Mock
        worker=ProductReview(make_state(A),Mock(),lambda x:None)
        def read():
            with patch('classification_rules.propose',return_value={}):
                worker.add_announcements(self.co,self.pages,{})
        worker.fetcher.page.return_value=dict(finalUrl=self.url,text='unrelated',sourceOwnership=self.owner)
        read()
        self.assertNotIn(self.url,self.pages)
        worker.documents[self.url]=dict(finalUrl=self.site,text='© '+LEGAL)
        read()
        self.assertNotIn(self.url,self.pages)
        worker.documents[self.url]=dict(finalUrl=self.url,text='© '+LEGAL)
        read()
        self.assertIn(self.url,self.pages)
        self.assertEqual(worker.report['announcementBound'],1)
        self.assertEqual(worker.fetcher.page.call_count,1)

    def test_model_review_is_distinct_bounded_and_not_a_fact(self):
        from profile_batch import product_review_sample
        from hashlib import sha256
        urls=['https://maker.test/news/'+str(i) for i in range(3)]
        sources=[dict(kind='official',companyId=A,url=u) for u in urls]
        result=dict(status='rule_unmatched',companyId=A,name='星蓝药业',sourceAssessments=sources)
        task=dict(company=dict(name=result['name'],companyId=A),result=result)
        def page(u,code):
            text='星蓝药业自主研发的创新药示例单抗（研发代号：'+code+'）'
            return dict(finalUrl=u,text=text,contentHash=sha256(text.encode()).hexdigest())
        docs={u:page(u,code) for u,code in zip(urls,['XY-107','XY-302','XY-107'])}
        def run():
            return product_review_sample({A:task},[A],docs)['namedReviewOnly']
        self.assertEqual(list(run()[A]),['XY-107','XY-302'])
        self.assertNotIn('products',result)
        docs[urls[1]]['text']+='changed'
        self.assertEqual(list(run()[A]),['XY-107'])
        task['company']['namesakes']=['other']
        self.assertFalse(run())

class QualificationReview(unittest.TestCase):
    def test_certifications_and_headings_do_not_create_products(self):
        from profile_quality import risk
        for suffix in ('','。'):
            self.assertEqual(risk(dict(direction='系统集成',description='拥有完整的软硬件开发、系统集成资质、信息安全认证、质量管理体系认证'+suffix)),'qualification_not_product')
        self.assertEqual(risk(dict(direction='数据分析',productName='CSM 2.0',description='两个关键词:CSM 2.0 数据分析方法论')),'methodology_not_product')
        self.assertFalse(risk(dict(direction='系统集成',description='拥有系统集成资质，承接系统集成项目')))
        self.assertFalse(risk(dict(direction='数据分析',description='提供图形化操作界面和拖拉拽式数据分析工具')))

class DiscoveryQuotaTests(unittest.TestCase):
    def test_due_unranked_single_gets_discovery_without_moving_holds(self):
        from profile_batch import batch_plan
        from collections import Counter
        keys=[f'{i:024x}' for i in range(800)]
        s=make_state(*keys)
        rows={}
        owners={}
        for i,k in enumerate(keys):
            t=s['companies'][k]
            t['company'].update(companyId=k,id=k,registeredName='',seedSourceUrls=[])
            if i<400:
                t.update(status='evidence_gap',attempts=1,result=dict(companyId=k,status='evidence_gap'))
                owners[k]=f'北京测试{i}科技有限公司'
            rows[k]=[3,3,0] if i<400 else [3,3,3]
        s['companies'][keys[0]]['company']['namesakes']=['other']
        s['companies'][keys[1]]['status']='identity_conflict'
        s['recentFinancing']=[keys[2]]
        s['companies'][keys[3]]['profileHolds']={'x':{}}
        sample={}
        order,lanes=batch_plan(s,NOW,800,{},dict(run='1',rows=rows),sample,legal=owners)
        self.assertEqual(len(set(order)),800)
        self.assertFalse(set(keys[:4])&lanes.keys())
        self.assertFalse({k for k,x in sample.items() if x[0]=='original'}&lanes.keys())
        stats=Counter([lanes[k] for k in order if k in lanes][:100])
        self.assertEqual(stats['maintenance'],5)
        self.assertGreaterEqual(stats['single'],50)

class EquipmentScope(unittest.TestCase):
    def test_ev_production_line_does_not_supply_a_vehicle(self):
        from profile_quality import review
        car=dict(id='car',rootId='auto-mobility',direction='新能源汽车',productName='三电',evidenceRefs=['e'])
        line=dict(id='line',rootId='industrial',direction='自动化产线',group='工业软件与集成',
                  productName='',evidenceRefs=['e'])
        proof=dict(id='e',quote='新能源汽车“三电”自动化产线',contentHash='a'*64)
        value=dict(products=[car,line],evidence=[proof],status='multi_business',nextCheckAt='later')
        task=dict(result=value,lastVerified=value)
        self.assertEqual(set(review(task,value,NOW)),{'car'})
        for key in ['result','lastVerified']:
            self.assertEqual(task[key]['products'],[line])
            self.assertEqual(task[key]['evidence'],[proof])
        self.assertFalse(review(task,value,NOW))
        self.assertFalse(review(dict(result=dict(value,products=[car])),value,NOW))


class ReviewedBearing(unittest.TestCase):
    def test_direct_title_reuse_requires_exact_anchor_and_no_other_claims(self):
        from profile_subsectors import lookup
        k='f9c4998a3e41a3dd3e25c44f'
        url='https://m.pedaily.cn/vc/company/11627.html'
        legal='慈兴集团有限公司'
        row=dict(name='慈兴集团',rootId='auto-mobility',originalDirection='汽车制造')
        fact=dict(brand=row['name'],headline='球轴承生产商',objects=[],label='机械设备',
                  provider='direct',url=url,source=url,row='d9bdb657bbb88f4abe4ca9552737e3a0a1351134ddd854ddc388f45c1e898681')
        def replay(f=fact,company=row,pending=()):
            check=dict(id=k,legal=legal,next=w.iso(NOW+timedelta(days=1)),fact=f)
            flags=dict(subsectorChecks={url:check},primaryReviewPending=pending)
            return lookup({k:company},{},{k:(legal,url)},flags,None,NOW,0)[0]
        self.assertEqual(replay(),{k:fact})
        for change in (dict(row='0'*64),dict(label='医疗健康'),dict(headline='机械设备'),
                       dict(objects=['其他业务']),dict(source='other'),dict(brand='其他')):
            self.assertFalse(replay(dict(fact,**change)))
        for change in (dict(namesakes=['other']),dict(registeredName='其他'),dict(rootId='health')):
            self.assertFalse(replay(company=dict(row,**change)))
        self.assertFalse(replay(pending=[k]))

class HomepageQuotaTests(unittest.TestCase):
    def test_sites_follow_gap_lanes_but_explicit_leads_and_conflicts_stay(self):
        from profile_batch import batch_plan, select
        keys=[f'{i:024x}' for i in range(400)]
        s=make_state(*keys)
        leads={k:1 for k in keys[:180]}
        sites=set(keys[1:180])
        receipt=dict(run='1',rows={k:([3,3,0] if i%2 else [0,0,0]) for i,k in enumerate(keys)})
        s['recentFinancing']=[keys[1]]
        s['companies'][keys[2]]['profileHolds']={'hold':1}
        s['companies'][keys[3]]['company']['namesakes']=['other']
        s['companies'][keys[4]]['status']='identity_conflict'
        before=select(s,NOW,400,leads,coverage=receipt)
        order,lanes=batch_plan(s,NOW,400,leads,receipt,{},homepages=sites)
        self.assertCountEqual(order,before)
        for k in keys[:5]:
            self.assertNotIn(k,lanes)
            self.assertEqual(order.index(k),before.index(k))
        self.assertEqual(lanes[keys[5]],'single')
        self.assertEqual(lanes[keys[6]],'discovery')
        self.assertEqual(batch_plan(s,NOW,80,leads,receipt,{},homepages=sites)[0],order[:80])

class CertificateScope(unittest.TestCase):
    def test_certificate_and_sensor_are_not_finished_products(self):
        from profile_quality import risk
        for number in ('9001','14001','45001'):
            self.assertEqual(risk(dict(productName='ISO'+number,description='ISO'+number+' :2015 电池有限公司_2',
                                       direction='动力电池')),'certification_not_product')
        self.assertEqual(risk(dict(direction='无人机',description='F20 无人机定位终端')),'component_not_aircraft')
        self.assertFalse(risk(dict(direction='无人机',description='公司研发生产工业无人机并已交付客户。')))

class RecheckPacing(unittest.TestCase):
    def test_pace_only_unpublished_rechecks_preserving_fixed_and_fifo(self):
        from profile_batch import pace_quarantined_rechecks
        from copy import deepcopy
        keys=[f'{i:024x}' for i in range(180)]
        state=make_state(*keys)
        prior={}
        for k in keys[:60]:
            t=state['companies'][k]
            t.update(status='queued',requeueReason='old',quarantinedClassifications=[dict(sourceField='result',reason='old')])
            t['company']['companyId']=k
            prior[k]=dict(companyId=k,name=t['company']['name'],status='queued')
        prior[keys[1]]['products']=[{}]
        state['companies'][keys[2]]['quarantinedClassifications'][0]['sourceField']='lastVerified'
        state['primaryReviewPending']=[keys[3]]
        before=deepcopy(state)
        order=keys[:]
        lanes=dict.fromkeys(keys[60:],'single')
        pace_quarantined_rechecks(order,lanes,state,prior,{keys[0]},{keys[4]:['original']})
        self.assertEqual(keys[:5],order[:5])
        self.assertEqual([k for k in order if k not in lanes],keys[:60])
        self.assertEqual([k for k in order if k in lanes],keys[60:])
        self.assertEqual(sum(k not in lanes for k in order[5:105]),5)
        self.assertEqual(state,before)


class FeedYieldTests(__import__('unittest').TestCase):
    def test_two_independent_forms_and_reset(self):
        from profile_batch import SearchYield
        q=SearchYield()
        noise=dict(providers={'bing':'no-candidates'},bingItems={'read':10,'unrelated':10})
        for i in range(8):
            alternate=q.alternate(False)
            self.assertEqual(alternate,i>=4)
            self.assertEqual(q.observe(noise,alternate),i==7)
        self.assertFalse(SearchYield().alternate(False))
        self.assertFalse(q.observe(dict(noise,bingItems={'read':10,'unrelated':9,'filtered':1}),True))
        self.assertFalse(q.alternate(False))
        for i in range(10):
            self.assertFalse(q.observe(dict(noise,bingItems={'read':1,'unrelated':1}),False))
        self.assertFalse(q.sampled(False))
        self.assertFalse(q.observe({'providers':{'bing':'candidates'}},True))
        self.assertFalse(q.queries)

    def test_name_only_singles_lend_to_available_sources(self):
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(500)]
        state=make_state(*keys)
        owners={}
        rows={}
        for i,k in enumerate(keys):
            task=state['companies'][k]
            task['company'].update(companyId=k,id=k,registeredName='',seedSourceUrls=[])
            task.update(status='evidence_gap',attempts=1,result=dict(companyId=k,status='evidence_gap'))
            owners[k]=f'北京测试{i}科技有限公司'
            rows[k]=[3,3,0] if i<250 else [1,1,3]
            if i>=250:
                task['company']['seedSourceUrls']=[f'https://www.example.com/products/{i}']
        order,lanes=batch_plan(state,NOW,80,{},dict(run='1',rows=rows),{},legal=owners)
        self.assertGreater(sum(lanes.get(k)=='double' for k in order),55)

    def test_route_budget_and_original_owner_signal(self):
        from profile_batch import batch_plan, ISSUER_BUDGET
        keys=[f'{i:024x}' for i in range(500)]
        state=make_state(*keys)
        codes={k:str(600000+i) for i,k in enumerate(keys)}
        codes[keys[0]]=codes[keys[1]]
        state['sourceDirectory']={'tickers':codes}
        owners={k:f'北京企业{i}科技有限公司' for i,k in enumerate(keys)}
        for k,t in state['companies'].items():
            t['company'].update(id=k,companyId=k,registeredName='',seedSourceUrls=[LINK])
            t.update(status='evidence_gap',result=dict(companyId=k,status='evidence_gap'))
        routes={}
        receipt=dict(run='1',rows=dict.fromkeys(keys,[3,3,0]))
        order,lanes=batch_plan(state,NOW,len(keys),{},receipt,{},legal=owners,routes=routes)
        self.assertCountEqual(order,keys)
        self.assertEqual(list(routes.values()).count('issuer'),ISSUER_BUDGET)
        self.assertFalse(any(routes.get(k)=='issuer' for k in keys[:2]))
        ranked=[k for k in order if k in lanes]
        self.assertTrue(all(routes[k]=='issuer' for k in ranked[:ISSUER_BUDGET]))
        k=ranked[-1]
        state['companies'][k]['result'].update(diagnostics={'counts':{'boundPages':3}})
        routes={}
        order,lanes=batch_plan(state,NOW,100,{},receipt,{},legal=owners,routes=routes)
        self.assertEqual(routes[k],'bound')
        self.assertEqual(next(j for j in order if j in lanes),k)

    def test_do_not_rank_news_or_filings_as_product_hosts(self):
        from profile_sources import product_signal
        c={'name':'Chip Lab'}
        documents=['https://finance.sina.com.cn/a','https://www.sse.com.cn/b',
                   'https://36kr.com/p/123','https://news.pedaily.cn/article/1',
                   'https://justraised.io/startup','https://ne21.com/store']
        self.assertFalse(product_signal(dict(c,nameSources=documents),c))
        self.assertTrue(product_signal(dict(c,nameSources=documents+['https://chips.example/products?id=8']),c))


class AdaptiveDispatchTests(unittest.TestCase):
    def test_verified_newer_receipt_only_and_no_double_count(self):
        from profile_batch import learn_routes, track_routes
        s={}
        r=dict(run='11',rows={i:[2,3,3] for i in range(10)})
        learn_routes(s,r)
        trace={i:dict(lane='single' if i!=9 else 'reserved',plannedSource='heading') for i in r['rows']}
        track_routes(s,r,trace)
        track_routes(s,r,{k:dict(v,plannedSource='link') for k,v in trace.items()})
        self.assertEqual(learn_routes(s,r)['status'],'same')
        self.assertEqual(learn_routes(s,dict(r,run='10'))['status'],'stale')
        newer=dict(run='12',rows={i:[3,3,3] if i==0 else [1,3,3] if i==1 else [2,3,3] for i in range(8)})
        report=learn_routes(s,newer)
        self.assertEqual((report['compared'],report['excluded'],report['newComplete']),(7,2,1))
        learn_routes(s,newer)
        self.assertEqual(s['profileRoutingV1']['rates'],{'single/heading':[7,1]})
        self.assertFalse(s['profileRoutingV1']['pending'])

    def test_rank_changes_only_movable_positions(self):
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(140)]
        s=make_state(*keys)
        for i,k in enumerate(keys):
            s['companies'][k]['company']['seedSourceUrls']=[LINK if i%2 else 'https://chips.example/products']
        r=dict(run='11',rows={k:[2,3,3] for k in keys})
        def plan():
            routes={}
            batch,lanes=batch_plan(s,NOW,140,{},r,{},held=keys[:2],routes=routes)
            return batch,lanes,routes
        a,la,ra=plan()
        s['profileRoutingV1']=dict(run='11',rates={'single/link':[18,0],'single/directory':[20,9]})
        b,lb,rb=plan()
        self.assertEqual(la,lb)
        self.assertEqual(ra,rb)
        self.assertEqual(set(a),set(b))
        self.assertEqual([(i,k) for i,k in enumerate(a) if k not in la],
                         [(i,k) for i,k in enumerate(b) if k not in lb])
        # A directory cannot displace an actionable link, even after a win.
        self.assertEqual(a,b)
        sites={k:'https://chips.example/' for k in keys[:70] if k not in keys[:2]}
        def mix():
            return batch_plan(s,NOW,140,sites,r,{},homepages=set(sites))[0]
        before=mix()
        s['profileRoutingV1']['rates']={'single/link':[20,9],'single/homepage':[18,0]}
        after=mix()
        self.assertNotEqual(before,after)
        self.assertEqual(set(before),set(after))

    def test_only_newer_live_winners_borrow_across_lanes(self):
        from profile_batch import batch_plan
        keys=[f'{i:024x}' for i in range(800)]
        state=make_state(*keys)
        rows={}
        for i,k in enumerate(keys):
            state['companies'][k]['company']['seedSourceUrls']=[f'https://chips.example/product/{i}']
            rows[k]=([3,3,0],[1,1,3],[1,0,0],[3,3,3])[i%4]
        def count(run,observations):
            state['profileRoutingV1']=dict(run=run,rates={'single/link':observations,'double/link':[20,2]})
            order,lanes=batch_plan(state,NOW,160,{},dict(run='12',rows=rows),{},held=keys[:4])
            self.assertEqual(len(set(order)),160)
            return [lanes.get(k) for k in order]
        start=count('11',[20,0])
        self.assertEqual(count('12',[7,0]),start)
        self.assertEqual(count('12',[20,1]),start)
        live=count('12',[20,0])
        self.assertGreater(live.count('double'),start.count('double'))
        self.assertLessEqual(live.count('double')-start.count('double'),32)
        for i,lane in enumerate(start):
            if lane!='single':
                self.assertEqual(live[i],lane)

    def test_identical_empty_search_loses_priority_until_input_changes(self):
        from profile_batch import batch_plan,index_key
        keys=[f'{i:024x}' for i in range(200)]
        state=make_state(*keys)
        owners={k:f'北京测试{i}科技有限公司' for i,k in enumerate(keys)}
        for k,t in state['companies'].items():
            t['company'].update(id=k,companyId=k,seedSourceUrls=[],registeredName='')
            t.update(status='evidence_gap',attempts=1,result=dict(companyId=k,status='evidence_gap'))
        def pick():
            order,lanes=batch_plan(state,NOW,200,{},dict(run='12',rows={k:[3,3,0] for k in keys}),{},legal=owners)
            return next(k for k in order if k in lanes)
        k=pick()
        t=state['companies'][k]
        t['emptyBingQuery']=index_key(t,owners[k])
        self.assertNotEqual(k,pick())
        owners[k]='北京星蓝测试有限公司'
        self.assertEqual(k,pick())

    def test_incremental_issuer_budget_requires_two_observed_routes(self):
        from profile_batch import issuer_limit,ISSUER_BUDGET
        rates={'discovery/issuer':[270,10],'discovery/signal':[242,1]}
        state={'profileRoutingV1':dict(run='12',rates=rates)}
        self.assertEqual(issuer_limit(state,dict(run='11')),ISSUER_BUDGET)
        self.assertEqual(issuer_limit(state,dict(run='12')),ISSUER_BUDGET+32)
        for comparison in ([10,0],[242,9],[242,5]):
            rates['discovery/signal']=comparison
            self.assertEqual(issuer_limit(state,dict(run='12')),ISSUER_BUDGET)

    def test_rotate_paused_names_without_recording_provider_failure(self):
        from profile_batch import record_name_attempt,index_key
        state=dict(profileRoutingV1=dict(run='12'))
        task=dict(status='evidence_gap',company=dict(companyId=A,name='星蓝'))
        trace=dict(lane='single',plannedSource='name',index='paused')
        record_name_attempt(state,A,task,LEGAL,trace)
        self.assertNotIn('emptyBingQuery',task)
        dry=state['profileRoutingV1']['dryNames']
        self.assertEqual(dry[A],index_key(task,LEGAL))
        task['company']['inputSourceHash']='new'
        self.assertNotEqual(dry[A],index_key(task,LEGAL))
        record_name_attempt(state,A,task,LEGAL,dict(trace,plannedSource='issuer'))
        self.assertFalse(dry)

class H17DiscoveryTests(unittest.TestCase):
    def test_shared_domains_cannot_be_unique_product_hints(self):
        import profile_sources as ps
        rows={k:dict(name=k,nameSources=[url]) for k,url in (
            ('1'*24,'https://www.press.test/item/1'),('2'*24,'https://press.test/item/2'))}
        self.assertFalse(ps.public_product_index(rows,'17')['hints'])
        rows['1'*24]['nameSources'].append('https://industrial.test/product')
        self.assertEqual(list(ps.public_product_index(rows,'17')['hints']),['1'*24])

    def test_legal_site_discovery_and_no_replay(self):
        import profile_batch as pb
        st=make_state(A)
        co=st['companies'][A]['company']
        co.update(id=A,name='星蓝芯片',registeredName=LEGAL,companyId=A)
        url='http://www.vendor.test/'
        fact=dict(url=LINK,source=LINK,provider='direct',row='1'*64,brand=co['name'],website=url)
        record=dict(id=A,legal=LEGAL,fact=fact,next=w.iso(NOW+timedelta(days=1)))
        st['profileChecks']={LINK:record}
        def run(**opts):
            return pb.linked_sites(st,{A:LEGAL},NOW,dict(rows={A:[1,1,3]}),**opts)
        self.assertEqual(run()[A][0],'https://www.vendor.test/')
        self.assertFalse(run(held={A}))
        for field,value in [('brand','其他'),('website','https://mall.jd.com/'),('row','bad')]:
            with patch.dict(fact,{field:value}):
                self.assertFalse(run())
        with patch.dict(co,identityWarning=True):
            self.assertFalse(run())
        st['profileSiteAttempts']={A:w.digest([LEGAL,run()[A][0]])}
        self.assertFalse(run())

    def test_disclosure_only_yields_single_site_for_matched_legal_owner(self):
        import profile_batch as pb
        co=dict(id=A,companyId=A,registeredName=LEGAL,name='星蓝芯片',sourceUrls=[LINK])
        page=dict(text=LEGAL+' 公司网址：www.vendor.test',sourceOwnership=dict(kind='third_party'))
        def target():
            return pb.disclosed_homepage(co,co,{LINK:page})
        self.assertEqual(target(),'https://www.vendor.test/')
        for text in ('星蓝芯片 官网：www.vendor.test',page['text']+' 官网：other.test'):
            with patch.dict(page,text=text):
                self.assertIsNone(target())
        with patch.dict(co,namesakes=['其他公司']):
            self.assertIsNone(target())
