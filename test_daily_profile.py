import json
from pathlib import Path
from unittest import TestCase
from daily_profile import legal_area, extract, review_hint, location, allowed_source
from industry_v2 import PATHS
from update import apply

class DailyProfileTests(TestCase):
    def test_names_and_scope(self):
        self.assertEqual(legal_area('浙江甲乙机器人有限公司'),'浙江省')
        self.assertEqual(legal_area('甲乙（成都）科技有限公司'),'成都市')
        self.assertEqual(location('成都市','主体名称属地')['province'],'四川')
        for text in ('深圳基金','甲乙科技','ABC Inc.','甲乙科技有限公司',''):
            self.assertFalse(legal_area(text))

    def test_claims_belong_to_company(self):
        company='甲乙科技'
        self.assertEqual(extract(company,'','甲乙科技总部位于南京市。甲乙科技专注于运载火箭研发。'),
                         {'code':'10.02','area':'南京市','basis':'披露总部'})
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
        self.assertEqual(len(review),244)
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
