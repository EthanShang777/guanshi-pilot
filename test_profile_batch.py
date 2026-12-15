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

    def test_website_lead_precedes_rechecking_other_holds(self):
        state=make_state(A,B)
        state['companies'][A]['quarantinedClassifications']=[{}]
        self.assertEqual(select(state,NOW,1,{B:'https://example.org/'}),[B])


class SubsectorTests(unittest.TestCase):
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
