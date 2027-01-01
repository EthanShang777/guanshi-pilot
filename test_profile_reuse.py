from collections import Counter
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch

from business_queue import published_profile_gaps
from profile_batch import portfolio_projects
import profile_subsectors as paths


class ProductEvidence(TestCase):
    def test_exact_financing_event_only(self):
        key, event = '2'*24, '3'*24
        url='https://example.org/products'
        row=dict(name='示例医疗', primaryId='health', events=[['deal.html?id='+event,'2026-11-12']])
        fields=dict(business='研发辅助超声检查的机器人。', code='13.02', leaf='超声检查机器人', sources=[url])
        review=dict(company=key, name=row['name'], day='2026-11-12', **fields)
        profile=dict(**fields, businessEvent=event, codeEvent=event, businessSource=url)
        def apply(r=row, p=profile, review=review):
            return paths.financing_specialty(key, r, p, {event:review})
        self.assertEqual(apply(),dict(group='医疗器械与诊断',direction=fields['leaf'],url=url))
        for change in (dict(pending=True),dict(businessEvent='4'*24),dict(sources=[]),dict(leaf='机器人')):
            self.assertIsNone(apply(p=profile|change))
        for change in (dict(primaryId='ai'), dict(sub='制药'), dict(events=[]), dict(redirect='1'),
                       dict(classification=dict(status='identity_conflict')),
                       dict(classification=dict(products=[dict(pathVerified=True,group='设备',direction='监护仪')]))):
            self.assertIsNone(apply(r=row|change))
        for change in (dict(day='2026-11-01'),dict(company='5'*24),dict(name='母公司')):
            self.assertIsNone(apply(review=review|change))
        for text in ['计划代理超声检查的机器人。','为医院供应软件。','子公司生产超声检查的机器人。']:
            change=dict(business=text)
            self.assertIsNone(apply(p=profile|change, review=review|change))

    def test_grammar_does_not_approve_or_transfer_a_title(self):
        key='a'*24
        title='一家VR游戏开发商'
        group='内容制作与发行'
        fields=(key,'media','游戏','上海示例游戏有限公司',
                'https://m.pedaily.cn/vc/company/1234.html','b'*64)
        pin=paths.title_binding(*fields,title,group,'VR游戏')
        self.assertIsNone(paths.reviewed_title(*fields,title))
        with patch.object(paths,'title_reviews',return_value={key:[group,'VR游戏',pin]}):
            self.assertEqual(paths.reviewed_title(*fields,title),(group,'VR游戏'))
            self.assertIsNone(paths.reviewed_title(*fields,title+'兼营广告'))
            self.assertIsNone(paths.reviewed_title(*fields[:-1],'c'*64,title))
        self.assertIsNone(paths.review_specialty('media',group,'为一家VR游戏开发商服务'))
        self.assertIsNone(paths.review_specialty('health',group,title))

    def test_new_project_is_only_a_lead(self):
        k='a'*24
        u='https://m.pedaily.cn/vc/company/441232.html'
        legal='深圳示例机器人有限公司'
        name='示例机器人'
        inventory={k:dict(name=name)}
        state=dict(companies={k:dict(active=True,nextCheckAt='2035-01-01T00:00:00Z')},businessQueue={})
        record=dict(provider='pedaily',url=u,brand=name)
        def discover(row=record):
            return portfolio_projects({k:[row]},{k:(legal,u)},inventory,state)
        leads=discover()
        self.assertEqual(leads,{k:(name,legal,u)})
        for edit in (dict(provider='qcc'), dict(url=u+'x'), dict(brand='关联公司')):
            self.assertEqual(discover(record|edit),{})
        def gap(owner=legal, frozen=()):
            return published_profile_gaps(state,inventory,{k:dict(name=name,registeredName=owner)},
                    None,datetime(2026,12,1,tzinfo=timezone.utc),set(frozen),
                    dict(rows={k:[3,3,0]}),Counter(),projects=leads)
        self.assertEqual(gap(),{k:u})
        self.assertEqual(gap(owner='北京示例机器人有限公司'),{})
        self.assertEqual(gap(frozen=[k]),{})
        self.assertFalse(state['businessQueue'].get('facts'))
        state['profileChecks']={u:dict(id=k)}
        self.assertEqual(discover(),{})
        self.assertEqual(gap(),{})

    def test_literal_archive_crosswalk_is_not_a_headline_rule(self):
        from industry_v2 import term_path, resolve
        for (root,term),group in paths.ARCHIVE_PRODUCTS.items():
            self.assertEqual(paths.source_path(root,term),(group,term))
            self.assertEqual(term_path(term)[2],term)
            self.assertNotEqual(paths.source_path(root,'为客户提供'+term),(group,term))
            self.assertNotEqual(paths.source_path(root,term,False),(group,term))
        self.assertEqual(resolve('a'*24,'测试','software-enterprise','身份与密码管理')[:3],
                         ('software-enterprise','安全与网络软件','身份与密码管理'))
        self.assertNotEqual(paths.source_path('health','身份与密码管理'),('网络与信息安全','身份与密码管理'))
        self.assertNotEqual(term_path('使用AI进行企业管理'),('ai','基础与专用模型','语言模型'))

    def test_issuer_fields_are_private_and_deduplicated(self):
        from business_queue import recover_issuer_fields, SINA, identity
        from unittest.mock import Mock
        k='d'*24
        name='示例制造'
        legal='深圳示例制造股份有限公司'
        code='600123'
        company=dict(companyId=k,name=name,registeredName=legal)
        fact=dict(url=SINA.format(code),terms=['汽车零部件'],hash='4'*64)
        state=dict(businessQueue={},companies={k:dict(active=True,company=company)},
                   issuerChecks={k:dict(code=code,fact=fact,identity=identity(legal))},
                   sourceDirectory=dict(tickers={k:code}))
        fetch=Mock(paused=set())
        def collect():
            return recover_issuer_fields(state,dict(rows={k:[3,3,2]}),{k:company},{k:company},fetch,None,set())
        with patch('business_queue.issuer',return_value=fact), \
             patch('business_queue.issuer_statement',return_value='汽车零部件的研发和制造'), \
             patch('profile_business.objects',return_value=fact['terms']):
            self.assertEqual(collect()[k]['reason'],'review')
            self.assertEqual(collect()[k]['reason'],'review')
            fetch.page.assert_called_once()
        self.assertNotIn('facts',state['businessQueue'])
        self.assertNotIn('businessCandidate',fact)
        with patch('business_queue.issuer',return_value=fact|dict(hash='5'*64)):
            state['businessQueue']={}
            self.assertNotIn('text',collect()[k])


class PortfolioReadPriority(TestCase):
    def test_unseen_investor_pages_share_the_same_bounded_reads_with_ordinary_gaps(self):
        from unittest.mock import Mock
        keys = [format(i, '02x') + '0'*22 for i in range(40)]
        inventory = {k: dict(name='示例'+k[:2]) for k in keys}
        tasks = {k: dict(active=True,nextCheckAt='2025-01-01T00:00:00Z') for k in keys}
        state = dict(companies=tasks,businessQueue={})
        projects = {k:(inventory[k]['name'],'深圳示例科技有限公司',
                       'https://m.pedaily.cn/vc/company/4412'+str(int(k[:2],16))+'.html') for k in keys[-12:]}
        loader = Mock()
        loader.json.return_value = {}
        def load():
            loader.reset_mock()
            published_profile_gaps(state,inventory,{},loader,datetime(2026,12,1,tzinfo=timezone.utc),
                    set(),dict(rows={k:[3,3,0] for k in keys}),Counter(),projects=projects)
            self.assertEqual(loader.json.call_count,16)
            return {call.args[0].split('-')[-1][:2] for call in loader.json.call_args_list}
        first = load()
        hot = {k[:2] for k in projects}
        self.assertEqual(len(first & hot),8)
        second = load()
        self.assertTrue(hot <= (first|second))
        self.assertEqual(len((first|second)-hot),16)
