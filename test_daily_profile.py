import json
from pathlib import Path
from unittest import TestCase
from daily_profile import legal_area, extract, review_hint, location, allowed_source
from industry_v2 import PATHS
from update import apply

class DailyProfileTests(TestCase):
    def test_live_discovery_preserves_held_company_and_reads_independent_peer(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import daily_source_profiles as cards
        keys=['a'*24,'b'*24]
        rows=[]
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/'company-lookup.json').write_text('[]')
            (root/'financing-profiles.json').write_text('{}')
            for index,k in enumerate(keys):
                legal=['通源量智（上海）量子科技有限公司','上海样本信息科技有限公司'][index]
                eid=str(index+1)*24
                rows.append([eid,legal,None,'2026-12-24']+[None]*7+['company.html?id='+k])
                co=dict(name=legal,events=[['deal.html?id='+eid,rows[-1][3],None,None,[],['https://example.org/']]])
                (root/('company-'+k[:2]+'.json')).write_text(json.dumps({k:co}))
            with patch.dict(cards.os.environ,GITHUB_ACTIONS='true',RESUME_PAGES='',ACCOUNT='test',GITHUB_RUN_ATTEMPT='1'), \
                    patch.object(cards,'recent_rows',return_value=rows),patch.object(cards,'held_companies',return_value={keys[0]},create=True), \
                    patch('company_names.reviewed_names',return_value={}),patch('official_discovery.discover',side_effect=lambda *args:args[-1].update(search='unavailable')) as discover:
                cards.prepare(root,{}, {})
                self.assertEqual([call.args[1] for call in discover.call_args_list],[keys[1]])

    def test_signed_product_is_not_a_fresh_name_search(self):
        from unittest.mock import patch
        import daily_source_profiles as cards
        key='1e4096a02254d0a0599854bd'
        reviewed=cards.read(Path('reviewed-company-sectors.json'))
        proof=reviewed[key]['decision']
        for claim, expected in [(proof,True),(dict(proof,hash='f'*64),False)]:
            ledger=dict(subsectorDecisions={key:claim},publicationScope=dict(heldCompanies=['held']))
            with patch.object(cards,'read',side_effect=[ledger,reviewed]):
                held=cards.held_companies()
                self.assertIn('held',held)
                self.assertEqual(key in held,expected)

    def test_names_and_scope(self):
        self.assertEqual(legal_area('浙江甲乙机器人有限公司'),'浙江省')
        self.assertEqual(legal_area('甲乙（成都）科技有限公司'),'成都市')
        self.assertEqual(location('成都市','主体名称属地')['province'],'四川')
        for text in ('深圳基金','甲乙科技','ABC Inc.','甲乙科技有限公司',''):
            self.assertFalse(legal_area(text))

    def test_claims_belong_to_company(self):
        company='甲乙科技'
        self.assertEqual(extract(company,'','甲乙科技总部位于南京市。甲乙科技专注于运载火箭研发。'),
                         {'code':'10.02','leaf':'运载火箭','area':'南京市','basis':'披露总部'})
        for text in ('投资方总部位于深圳市。','甲乙科技的客户专注于储能电池。','甲乙科技为人形机器人提供芯片。',
                     '甲乙科技专注于创新药和固态电池。','甲乙科技完成融资，投资方研发创新药。',
                     '甲乙科技专注于为医疗器械厂商提供零部件。'):
            self.assertEqual(extract(company,'',text),{})

    def test_replay_no_extra_events(self):
        state={'events':[]}
        report=('/flash/20261201-99.html','2026-12-01','甲乙科技连续完成融资',
                '北京甲乙科技有限公司（简称“甲乙科技”）完成融资。甲乙科技专注于灵巧手研发。')
        apply(state,[report])
        apply(state,[report])
        item,=state['events']
        self.assertEqual(item['company'],'甲乙科技')
        self.assertEqual(item['profileHints'][item['sources'][0]]['code'],'07.02')
        self.assertEqual(item['registered_name'],'北京甲乙科技有限公司')

    def test_identity_and_conflicts(self):
        row=['eid','甲乙科技',[],'2026-12-01']+['']*7+['company.html?id=cid']
        company=dict(name=row[1],events=[['deal.html?id=eid',row[3],'','','',[]]])
        self.assertIn('pending',review_hint(row,company,{'company':'other','name':row[1]},{}))
        company['classification']={'status':'identity_conflict'}
        self.assertIn('pending',review_hint(row,company,{},{}))

    def test_review(self):
        review=json.loads(Path(__file__).with_name('daily-profile-review.json').read_bytes())
        from profile_subsectors import REVIEWED_BUSINESS
        from urllib.parse import urlsplit
        additions = {
            'd0f0045d3dc617013b2b185a': ('bb62a66baaa74b6222689cf0', '2026-12-24', 'https://aquahelpers.com/about/', '07.01'),
            '6a6a91fc901c3e340090f181': ('c4abe2b14779c2c6c571fc3c', '2026-12-26', 'https://tradomate.one/about-us/', '17.04'),
        }
        self.assertEqual(len(review), 276)
        self.assertEqual(len(review.keys() - additions.keys()), 274)
        for eid, (cid, day, url, code) in additions.items():
            evidence, item = REVIEWED_BUSINESS[cid], review[eid]
            self.assertEqual((item['company'], item['day'], item['linkedSource'], item['code']), (cid, day, url, code))
            self.assertEqual((item['name'], item['leaf']), (evidence['legal'], evidence['direction']))
            self.assertEqual(evidence['url'], url)
            self.assertEqual(item['sources'][0], url)
            self.assertIn(item['website'], item['sources'])
            self.assertEqual(urlsplit(item['website']).hostname, urlsplit(url).hostname)
            self.assertTrue(item['business'])
        labels=json.loads(Path('company-display-names.json').read_bytes())
        for eid,cid in [('c026f2419933fd8bad770d3c','5a368a9e6541ac7add9fe2de'),
                        ('65537c710bdfd8788867efb9','ba372d7c9135256338400e4e'),
                        ('9ee6f262addd8739d5c21ce6','e6703bb9ca75b95854ef0f6c'),
                        ('cddad227e5b5fd347a1c285d','6e1cf2fbd8c4994d4ecfb9e3')]:
            self.assertEqual(review[eid]['company'],cid)
            self.assertEqual(review[eid]['disclosedLegal'],labels[cid]['registeredName'])
            self.assertTrue(review[eid]['business'])
        self.assertNotEqual(labels['6889ca554fc1616a622b2dcc']['registeredName'],
                            labels['6e1cf2fbd8c4994d4ecfb9e3']['registeredName'])
        self.assertNotIn('55343ed1b0e29fdd525c2240',review)
        self.assertEqual(review['aa4170601b5430b07a9539e6']['company'],'6f3d166982d79bb49f4bf97c')
        for eid,item in review.items():
            self.assertRegex(eid,'^[a-f0-9]{24}$')
            self.assertRegex(item['company'],'^[a-f0-9]{24}$')
            if 'code' in item:
                self.assertIn(item['code'],PATHS)
                if item.get('leaf'):
                    self.assertNotEqual(PATHS[item['code']][1],'待细分')
            if any(field in item for field in ('area','code','business')):
                self.assertTrue(item['sources'])
                self.assertTrue(all(allowed_source(u) for u in item['sources']))

    def test_known_location_cannot_be_lost_under_net_growth(self):
        from publication_guard import compare
        before=dict(run='old',rows={},window=[],recent=[],introduced=2,cohort=3,
                    recentLocations={'a':True,'b':False,'expired':True})
        after=dict(before,run='new',recentLocations={'a':False,'b':True,'c':True})
        self.assertEqual(compare(before,after,{})['losses'],[{'id':'a','fields':['financingLocation']}])

    def test_product_status_is_independent_from_daily_disclosures(self):
        url='https://example.com/filing'
        day='2026-12-21'
        row=['eid','甲乙科技',[],day]+['']*7+['company.html?id=cid']
        company=dict(name=row[1],events=[['deal.html?id=eid',day,'','',[],[url]]],
                     classification={'status':'identity_conflict','reason':'已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。'})
        report=dict(company='cid',name=row[1],day=day,area='北京市',code='13.01',sources=[url])
        self.assertEqual(review_hint(row,company,report,{})['area'],'北京市')
        self.assertIn('pending',review_hint(row,company,dict(report,day='2026-12-20'),{}))
        self.assertIn('pending',review_hint(row,company,dict(report,hold=True,reason='不同公司'),{}))

    def test_cue_requires_exact_name_and_url(self):
        url='https://example.com/filing'
        row=['eid','甲乙科技',[],'2026-12-01']+['']*7+['company.html?id=cid']
        company=dict(name=row[1],events=[['deal.html?id=eid',row[3],'','',[],[url]]])
        item=dict(company=row[1],registered_name='北京甲乙科技有限公司',profileHints={url:{'code':'13.01'}})
        self.assertEqual(review_hint(row,company,{}, {url:item})['code'],'13.01')
        self.assertNotIn('code',review_hint(row,company,{}, {url:dict(item,company='其他科技')}))
        self.assertNotIn('area',review_hint(row,company,{}, {'other':item}))
        self.assertNotIn('area',review_hint(row,dict(company,namesakes=['b']),{}, {url:item}))

    def test_daily_refinement(self):
        from industry_v2 import refine
        root='robotics-automation'
        old=(root,'待细分','','原行业保留')
        info=dict(code='07.02',leaf='灵巧手',sources=['https://example.org/news'])
        expected=(root,'执行与传动','灵巧手','融资公司资料')
        self.assertEqual(refine(old,info,{}),expected)
        self.assertEqual(refine((root,'执行与传动','','档案产品线'),info,{}),expected)
        for orig in [(root,'机器人整机','','档案产品线'),('health','待细分','','原行业保留'),
                     (root,'执行与传动','机器人关节','产品依据'),(root,'待细分','','多业务待核')]:
            self.assertEqual(refine(orig,info,{}),orig)
        for leaf in ('执行与传动','待细分','机器人与自动化','待核'):
            with self.assertRaises(ValueError):
                refine(old,dict(info,leaf=leaf),{})

    def test_new_disclosure_leaf_bounds(self):
        c='甲乙科技'
        self.assertEqual(extract(c,'',c+'专注于视触觉传感器研发。'),dict(code='07.03',leaf='视触觉传感器'))
        self.assertEqual(extract(c,'',c+'主营半导体设备。'),dict(code='01.03'))
        for x in ['专注于灵巧手零部件','研发储能电池生产设备','主营人形机器人配套软件',
                  '计划研发量子计算机','为客户开发机器人关节','的投资人研发模拟芯片','主营电池工厂物流方案']:
            self.assertFalse(extract(c,'',c+x+'。'))
        self.assertEqual(extract(c,'',c+'研发机器人关节。'+c+'研发灵巧手。'),dict(code='07.02'))
        self.assertFalse(extract(c,'',c+'研发手术机器人。'+c+'研发灵巧手。'))

    def test_checked_root_corrections_only_for_bare_legacy_industry(self):
        from industry_v2 import refine
        info=dict(code='05.03',leaf='训练数据',sources=['a','b'],
                  reviewedRoot='robotics-automation',sectorSources=['a','b'])
        old=('robotics-automation','待细分','','原行业保留')
        self.assertEqual(refine(old,info,{})[:3],('ai','数据与评测','训练数据'))
        self.assertEqual(refine(old,dict(info,sectorSources=['a','a']),{}),old)
        self.assertEqual(refine(old,dict(info,reviewedRoot='industrial'),{}),old)
        product=dict(rootId=old[0],group='机器人整机',direction='移动机器人',pathVerified=True)
        self.assertEqual(refine(old,info,dict(products=[product])),old)
        known=(old[0],'机器人整机','','档案产品线')
        self.assertEqual(refine(known,info,{}),known)

    def test_deferred_alias_retains_only_the_exact_reviewed_event_path(self):
        from industry_v2 import EVENT_PATHS, refine
        reviews=json.loads(Path('daily-profile-review.json').read_bytes())
        for key,(eid,legal,alias,broad,code,leaf,url) in EVENT_PATHS.items():
            with self.subTest(company=key):
                row=reviews[eid]
                self.assertEqual((row['company'],row['name'],row['code'],row['leaf']),(key,legal,code,leaf))
                self.assertIn(url,row['sources'])
                current=(*broad,'档案产品线')
                info=dict(row,codeEvent=eid,businessEvent=eid)
                task=dict(companyId=key,name=legal,products=[])
                def apply(p=info,t=task,c=current,ident=key,n=alias):
                    return refine(c,p,t,key=ident,name=n)
                self.assertEqual(apply(),(*PATHS[code][:2],leaf,'融资公司资料'))
                for field in ('businessEvent','codeEvent','sources','pending'):
                    self.assertEqual(apply(dict(info,**{field:['changed']})),current)
                self.assertEqual(apply(ident='0'*24),current)
                self.assertEqual(apply(n='其他名称'),current)
                self.assertEqual(apply(t=dict(task,name='同名不同主体')),current)
                self.assertEqual(apply(t=dict(task,products=[{'pathVerified':True}])),current)
                self.assertEqual(apply(t=dict(task,diagnostics={'counts':{'ambiguousMatches':1}})),current)
                specific=(broad[0], '其他分类','具体产品','档案产品线')
                self.assertEqual(apply(c=specific),specific)

    def test_preserve_reviewed_leaf_on_identity_redirect(self):
        from industry_v2 import refine
        eid='464452a9aac0c264af417759'
        info=json.loads(Path('daily-profile-review.json').read_bytes())[eid]
        current=('health','药物与生物制品','生物医药','档案业务')
        profile=dict(info,codeEvent=eid,businessEvent=eid)
        def apply(p=profile,c=current,entry=None,key=info['company']):
            return refine(c,p,entry or {},key=key,name=info['name'])
        self.assertEqual(apply(),(*current[:2],'自身免疫疾病药物','融资公司资料'))
        self.assertEqual(apply(key='0'*24),current)
        self.assertEqual(apply(entry={'products':[{}]}),current)
        self.assertEqual(apply(dict(profile,sources=['other'])),current)
        self.assertEqual(apply(dict(profile,businessEvent='other')),current)
        specific=(*current[:2],'肿瘤药物',current[-1])
        self.assertEqual(apply(c=specific),specific)

    def test_event_source_consensus(self):
        a,b='https://example.org/1','https://example.org/2'
        row=['eid','甲乙科技',[],'2026-12-01']+['']*7+['company.html?id=cid']
        company=dict(name=row[1],events=[['deal.html?id=eid',row[3],'','',[],[a,b]]])
        def hint(url,code,leaf):
            return dict(company=row[1],profileHints={url:dict(code=code,leaf=leaf)})
        signals={a:hint(a,'07.02','灵巧手')}
        self.assertEqual(review_hint(row,company,{},signals)['leaf'],'灵巧手')
        signals[b]=hint(b,'07.02','机器人关节')
        self.assertNotIn('leaf',review_hint(row,company,{},signals))
        signals[b]=hint(b,'13.02','手术机器人')
        self.assertNotIn('code',review_hint(row,company,{},signals))
        self.assertNotIn('leaf',review_hint(row,company,{}, {a:hint(a,'07.02','手术机器人')}))

    def test_rolling_receipt_covers_missing_parents_and_unique_queue(self):
        from publication_guard import verify_recent_levels
        gaps=['secondary','tertiary']
        item=dict(company='x',levels=['ai'],missing=gaps)
        complete=dict(items={'a':item,'b':item.copy()},missing={'industry':0,'secondary':2,'tertiary':2},queue=['x'])
        args=({'x':('ai','待细分','')},{'x':[3,1,0]})
        verify_recent_levels(complete,*args)
        for bad in (dict(complete,queue=['x','x']),dict(complete,missing={}),
                    dict(complete,items={'a':dict(item,levels=['ai','待细分'])})):
            with self.assertRaises(ValueError):
                verify_recent_levels(bad,*args)

    def test_daily_replay_with_identical_evidence(self):
        state={'events':[]}
        report=('/flash/20261201-99.html','2026-12-01','甲乙科技连续完成融资',
                '北京甲乙科技有限公司（简称“甲乙科技”）完成融资。甲乙科技专注于灵巧手研发。')
        apply(state,[report])
        before=json.dumps(state,sort_keys=True)
        apply(state,[report])
        self.assertEqual(json.dumps(state,sort_keys=True),before)
        event,=state['events']
        self.assertEqual(event['profileHints'][event['sources'][0]]['leaf'],'灵巧手')

    def test_subject_descriptors_and_adjacent_business(self):
        self.assertEqual(extract('毅富能源','','近日，全钒液流电池企业毅富能源完成Pre-A轮融资。')['code'],'11.02')
        self.assertEqual(extract('华翊量子','','国内离子阱量子计算领军企业华翊博奥（北京）量子科技有限公司（以下简称“华翊量子”）宣布完成增资。')['code'],'02.01')
        self.assertEqual(extract('索拉智能','','惠州市索拉智能科技有限公司12月21日完成数千万元Pre-A轮融资，由甲投资。该公司2024年4月成立，主营精密执行机构，产品配套车企。')['leaf'],'精密执行机构')
        for bad in ('全钒液流电池企业甲公司投资毅富能源。','毅富能源供应商完成融资。该公司主营精密执行机构。',
                    '毅富能源完成融资。另一家公司主营精密执行机构。','全钒液流电池企业毅富能源的供应商完成融资。',
                    '毅富能源完成融资。该公司主营精密执行机构配件。'):
            self.assertFalse(extract('毅富能源','',bad))

    def test_card_requires_exact_registration_and_header(self):
        from daily_source_profiles import profile_card
        url='https://m.pedaily.cn/vc/company/909912.html'
        legal='北京悠智航宇科技有限公司'
        title='航天被动热控材料研发商'
        text=f'悠智航宇_{title}|投资界\n悠智航宇\n{title}\n工商信息显示，{legal} 法定代表人为某某'
        def check(s):
            return profile_card(legal,url,dict(finalUrl=url,text=s,contentHash='b'*64))
        fact=check(text)
        self.assertEqual((fact['displayName'],fact['code'],fact['leaf']),('悠智航宇','10.03','航天被动热控材料'))
        self.assertFalse(check(text.replace('北京','南京')))
        self.assertFalse(check(text.replace(title,'其他',1)))
        self.assertFalse(check(text.replace('工商','AI市场洞察 工商')))
        self.assertFalse(check(text.replace('悠智航宇_','其他公司_')))

    def test_matched_second_source_enriches_one_event(self):
        from datetime import date
        from disclosure_feeds import observation
        from disclosure_merge import merge
        url='https://m.pedaily.cn/first/201574.shtml'
        day='2026-12-21'
        report=observation('pedaily',day,url,'索拉智能完成Pre-A轮融资',
                           '惠州市索拉智能科技有限公司完成Pre-A轮融资，由明月资本投资。该公司主营精密执行机构。')
        self.assertEqual(report['profileHint']['code'],'08.03')
        item=dict(id='1234',company=report['company'],round=report['stage'],day=day,sources=[url])
        state=dict(events=[item])
        for _ in range(2):
            merge(state,[],[{'pedaily':{'rows':[report]}}],date.fromisoformat(day))
        self.assertEqual(item['profileHints'],{url:report['profileHint']})
        self.assertEqual(len(state['events']),1)
        self.assertEqual(item['sources'],[url])

    def test_extra_evidence_must_still_be_linked(self):
        url='https://m.pedaily.cn/vc/company/909912.html'
        r=['e','测试公司',[],'2026-12-21']+['']*7+['company.html?id=c']
        evidence=dict(company='c',name=r[1],day=r[3],linkedSource=url,sources=[url],code='10.03')
        c=dict(name=r[1],events=[['deal.html?id=e',r[3],'','',[],['https://example.org/other']]])
        self.assertIn('pending',review_hint(r,c,evidence,{}))
