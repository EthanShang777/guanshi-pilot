import json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
from unittest import TestCase
from recent_company import project, statement, write, read, allowed

A='a'*24; D='b'*24; I='c'*24
URL='https://m.pedaily.cn/first/123.shtml'
BODY='甲乙科技有限公司近日完成融资。该公司专注于机器人控制系统研发，为工业客户提供自动化设备。'

class RecentCompany(TestCase):
    def test_replay_restores_reviewed_seed_without_overwriting_live_evidence(self):
        from unittest.mock import patch
        from recent_company import reviewed_previous
        key='e5ddec702c001e66a87a5d77'
        with patch('recent_company.previous',return_value={}):
            seeded=reviewed_previous()['facts'][key]
            self.assertEqual(seeded['eventId'],'5ab9a63d79819ffb0aaa3d62')
        newer={'facts':{key:{'eventId':'later'}},'attempts':{URL:'2026-12-27'}}
        with patch('recent_company.previous',return_value=newer):
            merged=reviewed_previous()
            self.assertEqual(merged['facts'][key],newer['facts'][key])
            self.assertEqual(merged['attempts'][URL],'2026-12-27')

    def fixture(self,root,identity=False,amount='1亿元',index_amount='1亿元'):
        row=[D,'甲乙科技',[], '2026-12-17','待归类','A轮',index_amount,['真格基金'],'','','','company.html?id='+A]
        parties=[['真格基金','institution.html?id='+I]]
        event=['deal.html?id='+D,row[3],row[5],amount,parties,[URL],'待归类','']
        write(root,'search-2026',[row])
        write(root,'company-aa',{A:dict(name='甲乙科技',events=[event],classification={'status':'identity_conflict'} if identity else {})})
        write(root,'company-overview-aa',{A:dict(events=[D])})
        write(root,'primary-a',{A:['unknown','待归类','待细分','','待核']})
        write(root,'deal-bb',{D:dict(companyHref=row[11],day=row[3],stage=row[5],amount=amount,parties=parties,sources=[URL])})
        write(root,'institution-cc',{I:dict(events=[[event[0],row[1],row[3],row[5],amount,'待归类','',row[11],[]]])})
        write(root,'answer-briefs',{})
    def test_official_intro_requires_original_directory_and_matching_path(self):
        from unittest.mock import patch
        from industry_v2 import PATHS
        slug, group, _=PATHS['07.01']
        old=dict(title='船舶制造商',terms=['无人船'],url=URL)
        edit=dict(prior=old['title'],priorIntro=old,title='制造智能无人船。',url='https://example.org/about/')
        profile=dict(code='07.01',leaf='智能无人船',business=edit['title'],businessEvent=D,
                     businessSource=edit['url'],sources=[edit['url']],introReview=edit)
        for actual,leaf,replace in [(old,'智能无人船',True),(old,'其他船舶',False),
                                    (dict(old,url=URL+'?new'),'智能无人船',False),
                                    (dict(old,terms=['已更新']),'智能无人船',False)]:
            with self.subTest(actual=actual,leaf=leaf),TemporaryDirectory() as t:
                root=Path(t)
                self.fixture(root)
                write(root,'primary-a',{A:[slug,'机器人与自动化',group,leaf,'已核']})
                write(root,'company-overview-aa',{A:dict(events=[D],intro=actual)})
                write(root,'financing-profiles',{A:profile})
                with patch('daily_profile.audit',return_value={}):
                    project(root,date(2026,12,18),limit=0)
                row=read(root,'company-overview-aa')[A]
                self.assertEqual(row['intro'],dict(title=edit['title'],url=edit['url']) if replace else actual)
                self.assertEqual(row['financingProfile']['introReview']['priorIntro'],old)

    def test_canonical_links_and_event_scope(self):
        for identity in [False,True]:
            with TemporaryDirectory() as t:
                root=Path(t);self.fixture(root,identity)
                summary=project(root,date(2026,12,18),fetch=lambda _:(BODY,'a'*64))
                self.assertEqual(summary['status'],{'event-only' if identity else 'verified':1})
                self.assertEqual(summary['institutionBacklinks'],1)
                e=read(root,'company-overview-aa')[A]['recentBusiness'];self.assertEqual(e['eventOnly'],identity)
                self.assertEqual(e['eventId'],D)
                self.assertEqual(e['declaredName'],'甲乙科技有限公司')
                prior=read(root,'recent-company-evidence')
                def nofetch(_):self.fail('reuse required')
                again=project(root,date(2026,12,19),fetch=nofetch,prior=prior)
                self.assertEqual(again['sourceRequests'],0)
                # No loss when an already verified financing leaves the rolling window.
                project(root,date(2026,12,31),fetch=nofetch,prior=prior)
                self.assertIn('recentBusiness',read(root,'company-overview-aa')[A])
                project(root,date(2026,12,31),fetch=nofetch,prior=prior)
    def test_reviewed_business_receipt_uses_rendered_event(self):
        from unittest.mock import patch
        with TemporaryDirectory() as t:
            root=Path(t);self.fixture(root)
            profile=dict(business='研发机器人控制系统。',businessEvent=D,sources=[URL])
            write(root,'financing-profiles',{A:profile})
            # The fixture covers only the company, deal and institution shards.
            with patch('daily_profile.audit',return_value={}):
                summary=project(root,date(2026,12,18),limit=0)
                proof=read(root,'company-overview-aa')[A]['recentBusiness']
                self.assertEqual(summary['items'][A]['evidenceEvent'],D)
                self.assertEqual(proof['eventId'],D)
                self.assertEqual(proof['text'],profile['business'])
                write(root,'financing-profiles',{A:dict(profile,businessEvent=I)})
                with self.assertRaisesRegex(ValueError,'Business evidence linkage'):
                    project(root,date(2026,12,18),limit=0)

    def test_amount_scope_and_broken_backlink(self):
        with TemporaryDirectory() as t:
            root=Path(t);self.fixture(root,amount='数亿元（两轮合计）',index_amount='')
            self.assertEqual(project(root,date(2026,12,18),limit=0)['scopeNotes'],[[D,'combined amount']])
            write(root,'institution-cc',{I:dict(events=[])})
            with self.assertRaisesRegex(ValueError,'institution backlink'):
                project(root,date(2026,12,18),limit=0)
    def test_no_other_company_and_source_guard(self):
        self.assertFalse(allowed('https://www.qcc.com/firm/123.html'))
        self.assertFalse(allowed('http://m.pedaily.cn/first/123.shtml'))
        self.assertIsNone(statement('甲乙科技','','另一家公司研发工业机器人。'))
        self.assertIsNone(statement('甲乙科技','','甲乙科技完成融资。某资本宣布投资。该公司研发机器人。'))

    def test_source_quality_regressions(self):
        self.assertIsNone(statement('HearWell','','HearWell创始人王先生拥有多年智能音频产品研发经验。'))
        self.assertIsNone(statement('甲乙科技','','甲乙科技曾从事智能机器人研究。'))
        fact=statement('明思医疗','','中国神经介入腔内影像企业深圳明思医疗科技有限公司（简称：明思医疗）完成融资。')
        self.assertEqual(fact['declaredName'],'深圳明思医疗科技有限公司')
        fact=statement('柘飞航空','','12 月 7 日，航空核心机载系统厂商柘飞航空宣布完成融资。')
        self.assertEqual(fact['text'],'航空核心机载系统厂商')

    def test_html_body_scope(self):
        from recent_company import Article
        p=Article()
        p.feed('<div class><p>noise</p></div><article><script>irrelevant</script><p>甲乙科技研发机器人。</p></article>')
        self.assertIn('甲乙科技', ''.join(p.parts))
        self.assertNotIn('irrelevant',''.join(p.parts))

    def test_implicit_head_cache_tag(self):
        with TemporaryDirectory() as t:
            root=Path(t)/'records';root.mkdir()
            self.fixture(root)
            page=root.parent/'deal.html'
            page.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>详情</title><header>内容</header>')
            project(root,date(2026,12,18),limit=0)
            first=page.read_text()
            self.assertIn('<meta charset="utf-8"><meta name="guanshi-release"',first)
            project(root,date(2026,12,18),limit=0)
            self.assertEqual(page.read_text().count('name="guanshi-release"'),1)

class ReviewedProductGap(TestCase):
    def test_reviewed_event_business_survives_product_only_gap(self):
        from recent_company import company_business_eligible
        fact={'text':'提供遥感数据服务','declaredName':'甲乙科技有限公司','eventId':D}
        company={'name':'甲乙科技','classification':{'name':'甲乙科技','status':'identity_conflict',
            'reason':'当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。'}}
        self.assertTrue(company_business_eligible(company,fact,dict(fact)))
        self.assertFalse(company_business_eligible(company,fact,{}))
        self.assertFalse(company_business_eligible(dict(company,namesakes=['other']),fact,fact))
        company['classification']['diagnostics']={'counts':{'ambiguousMatches':1}}
        self.assertFalse(company_business_eligible(company,fact,fact))
