import unittest

from industry_taxonomy import (
    AI_APPLICATION, AI_DATA, AI_DELIVERY_PENDING, AI_ENGINEERING,
    AI_MODEL, LEGACY_GROUPS, classify,
)


class IndustryTaxonomyTests(unittest.TestCase):
    def test_synonyms_share_three_level_path(self):
        for raw in ['灵巧手','机器人灵巧手']:
            path=classify('robotics-automation',raw)
            self.assertEqual((path['root'],path['group'],path['direction']),('机器人与自动化','核心零部件','灵巧手'))

    def test_tags_can_exist_without_a_business_assignment(self):
        path=classify('ai','临床多模态与其他方向')
        self.assertEqual(path['group'],'待细分')
        self.assertEqual(path['direction'],'')
        self.assertIn('多模态',path['technology'])
        self.assertIn('临床',path['scenarios'])

    def test_historical_unknown_independent_of_current_product(self):
        self.assertEqual(classify('robotics-automation','')['group'],'待细分')
        self.assertEqual(classify('robotics-automation','具身智能模型')['group'],'模型与数据系统')

    def test_disclosure_labels_have_supported_groups(self):
        for root,label in [('aerospace','航空发动机'),('chips-computing','高速互联芯片'),('industrial','能源管理软件'),('ai','端侧模型部署平台'),('ai','自主实验室系统')]:
            self.assertNotEqual(classify(root,label)['group'],'待细分')

    def test_legacy_root_still_resolves(self):
        self.assertEqual(classify('consumer-services','生活服务')['root'],classify('consumer-retail','生活服务')['root'])

    def test_video_task_model_and_agent_are_different_roles(self):
        examples = {
            'AI视频生成': (AI_DELIVERY_PENDING, '视频生成'),
            '视频生成模型': (AI_MODEL, '视频生成模型'),
            '视频创作智能体': (AI_APPLICATION, '视频创作智能体'),
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                path = classify('ai', raw)
                self.assertEqual((path['group'], path['direction']), expected)

    def test_a_platform_is_not_automatically_a_developer_product(self):
        self.assertEqual(classify('ai', '企业智能体平台')['group'], AI_DELIVERY_PENDING)
        self.assertEqual(classify('ai', '通用智能体平台')['direction'], '通用智能体平台')
        self.assertEqual(classify('ai', '智能体开发平台')['group'], AI_ENGINEERING)
        self.assertEqual(classify('ai', '端侧模型部署平台')['group'], AI_ENGINEERING)
        self.assertEqual(classify('ai', '自主实验室系统')['group'], AI_DELIVERY_PENDING)

    def test_clear_tools_data_and_workflows_get_separate_directions(self):
        for raw in ['AI 编程工具', 'AI编程工具', 'AI编码工具']:
            with self.subTest(raw=raw):
                path = classify('ai', raw)
                self.assertEqual((path['group'], path['direction']), (AI_APPLICATION, '编程工具'))
        self.assertEqual(classify('ai', 'AI训练数据服务')['group'], AI_DATA)
        self.assertEqual(classify('ai', '多模态基础模型')['group'], AI_MODEL)
        self.assertEqual(classify('ai', '通用基础模型')['direction'], '通用基础模型')
        self.assertEqual(classify('ai', '大模型推理优化')['group'], AI_ENGINEERING)
        self.assertEqual(classify('ai', '离散制造生产调度智能体')['direction'], '生产运营与调度智能体')
        self.assertEqual(classify('ai', 'AI编程')['group'], AI_DELIVERY_PENDING)
        self.assertEqual(classify('ai', 'AI材料研发')['group'], AI_DELIVERY_PENDING)
        self.assertEqual(classify('ai', 'AI药物研发软件')['group'], AI_APPLICATION)
        self.assertEqual(classify('ai', 'AI智能体')['direction'], '智能体（任务待核）')
        self.assertEqual(classify('ai', 'AI智能体应用')['direction'], '智能体（任务待核）')
        self.assertEqual(classify('ai', '通用AI智能体')['direction'], '通用智能体')
        self.assertEqual(classify('ai', '计算机使用智能体')['direction'], '计算机使用智能体')

    def test_generic_and_mixed_roles_do_not_acquire_a_primary_product(self):
        for raw in ['', '人工智能', '计算机视觉', '自然语言处理', 'AI应用',
                    '具身智能', '基础模型与 AI 科研工具', '视频基础模型与视频创作应用',
                    '端侧模型与企业智能体软件', '某公司模型平台']:
            with self.subTest(raw=raw):
                path = classify('ai', raw)
                self.assertEqual((path['group'], path['direction']), ('待细分', ''))

    def test_product_classification_does_not_invent_technical_or_customer_facts(self):
        path = classify('ai', 'AI药物研发软件')
        self.assertEqual(path['technology'], [])
        self.assertEqual(path['scenarios'], [])
        pending = classify('ai', 'AI视频生成')
        self.assertIn('交付形态待核', pending['basis'])
        self.assertEqual(pending['technology'], [])
        self.assertEqual(pending['scenarios'], [])

    def test_old_ai_filters_keep_every_original_source_label(self):
        frozen = {
            '模型与计算平台': '基础大模型|具身智能模型|世界模型|多模态大模型|大语言模型|通用大模型|推理平台|企业智能体平台|AI开发平台|端侧模型部署平台',
            '视觉与内容工具': '计算机视觉|工业机器视觉|AI视频生成|多模态视觉生成|AI图像生成|智能语音|自然语言处理',
            '行业应用软件': '自主实验室系统|AI营销|AI编程|AI材料研发|气候风险 AI|AI客服|智能客服|AI制药|AI教育|AI法律',
        }
        expected = {raw: group for group, raw_labels in frozen.items() for raw in raw_labels.split('|')}
        self.assertEqual(LEGACY_GROUPS, {'ai': expected})
        # These memberships remain available even when the new classification is pending.
        self.assertEqual(LEGACY_GROUPS['ai']['计算机视觉'], '视觉与内容工具')
        self.assertEqual(classify('ai', '计算机视觉')['group'], '待细分')

    def test_existing_specific_robot_products_gain_leaves_without_new_roles(self):
        for raw in ['水下作业机器人', '仓储搬运机器人', '无人叉车', '家用清洁机器人']:
            with self.subTest(raw=raw):
                path = classify('robotics-automation', raw)
                self.assertEqual((path['group'], path['direction']), ('机器人整机', raw))
        self.assertEqual(classify('robotics-automation', '具身智能')['group'], '待细分')


class CompanyBasisTests(unittest.TestCase):
    def test_company_basis_is_tied_to_both_events_and_sector(self):
        import copy
        from industry_disclosures import reviewed_company_basis
        for key,name,legal,root,sub,new_id,day,stage,url,old_id,old_day,old_stage in [
                ('3ca65ca2c2a0ddfdd0bc562a', '灵童机器人', '灵童机器人（杭州）有限公司', 'robotics-automation', '桌面人形机器人', 'b5e34ba089eb727c7dc515a7', '2026-12-28', 'Pre-A轮', 'https://www.zhangtongshe.com/article/detail?id=105182', '859d7958069599f717d84ccf', '2026-05-14', 'B轮'),
                ('f90001d57ac0ddde69439311', '质禾科技', '杭州质禾科技有限公司', 'chips-computing', '芯片半导体', 'a827dbc5933ad5e28df4f2fa', '2026-12-28', 'A轮', 'https://www.zhangtongshe.com/article/detail?id=105198', 'a28806e1a308d3f5f10c1743', '2026-09-04', 'A+轮'),
                ('7f149f03cb36b4d05204fcf7', '易如精智', '北京易如精智医学技术有限公司', 'health', '医疗器械', '0259fba44abf9fcc896bb32b', '2026-12-28', 'Pre-A轮', 'https://news.pedaily.cn/202612/573762.shtml', '2039f87f3c9d2e6a04418a44', '2025-12-19', 'Pre-A轮'),
                ('63840b2d8fabed7299e0d779','电科星拓','成都星拓微电子科技股份有限公司','chips-computing','芯片半导体',
                 'ce4999774b405583cd53126b','2026-12-22','Pre-IPO轮','https://www.cls.cn/detail/2573759',
                 '689bc2c273cf56f36943b1bc','2026-01-12','C轮'),
                ('80ab71b396c7ce48e274fdd7','荷声科技','杭州荷声科技有限公司','chips-computing','芯片半导体',
                 'bc65f55f481b2adeff8f1664','2026-12-23','A1轮','https://news.pedaily.cn/202612/573566.shtml',
                 '985d89ac4184fb4b5ffb0557','2025-12-10','Pre-A轮'),
                ('7f542bbd5086e945b6619aa4','蜻蜓翼行','蜻蜓翼行（杭州）科技有限公司','aerospace','电动垂直起降飞行器',
                 '32d30c0295b9ee19ec6f7467','2026-12-27','Pre-A+轮','https://www.puhuacapital.com/mobile/index.php/news/info/308',
                 'b28406943540ec0a5734edc6','2026-06-04','Pre-A轮')]:
            identity = dict(name=name,registeredName=legal)
            common = dict(companyHref='company.html?id='+key,sectorId=root)
            recent = dict(common,key=new_id,day=day,stage=stage,sub='',sources=[url],company=name)
            old = dict(common,key=old_id,day=old_day,stage=old_stage,sub=sub,sources=[])
            rows = [recent,old]
            snapshot = copy.deepcopy(rows)
            for alias in (name,legal):
                self.assertIs(reviewed_company_basis(key,alias,identity,recent,rows),old)
            self.assertEqual(rows,snapshot)
            for changed in [dict(key='other'),dict(day='2026-12-21'),dict(sub='存储器'),
                            dict(companyHref='company.html?id=x'),dict(stage='changed'),dict(sectorId='ai'),dict(identityAdjusted=True)]:
                event = recent | changed
                self.assertIs(reviewed_company_basis(key,name,identity,event,[event,old]),event)
                self.assertIs(reviewed_company_basis(key,name,identity,recent,[recent,old|changed]),recent)
            for changed in [dict(sources=[]),dict(company='同名公司')]:
                event = recent | changed
                self.assertIs(reviewed_company_basis(key,name,identity,event,[event,old]),event)
            for other in [[old],[recent],[recent,old,old],[recent,old,dict(old,key='x',sub='其他芯片')]]:
                self.assertIs(reviewed_company_basis(key,name,identity,recent,other),recent)
            for changed in [dict(name='另一家'),dict(registeredName='其他有限公司'),dict(legalCandidates=['分歧'])]:
                self.assertIs(reviewed_company_basis(key,name,identity|changed,recent,rows),recent)
            self.assertIs(reviewed_company_basis(key,'其他',identity,recent,rows),recent)
            self.assertIs(reviewed_company_basis('other',name,identity,recent,rows),recent)

    def test_adjusted_medical_archive_requires_matching_row_and_alias(self):
        from industry_disclosures import reviewed_company_basis, _REVIEWED_EVENT_PAIRS
        key='7f149f03cb36b4d05204fcf7'
        name,legal,root,sub,new,url,prior=_REVIEWED_EVENT_PAIRS[key]
        archive=dict(dataset='history_full',section='② 企业库',row=5768)
        identity=dict(name=name,registeredName=legal,archiveEvidence=archive)
        def make(event):
            return dict(company=name,key=event[0],day=event[1],stage=event[2],sectorId=root,
                        companyHref='company.html?id='+key)
        recent=dict(make(new),sub='',sources=[url])
        basis=dict(primary='医疗健康',secondary=sub,label=sub,source='② 企业库 第5768行')
        old=dict(make(prior),sub=sub,identityAdjusted=True,aliases=[legal],sectorEvidence=basis,sources=[])
        def pick(row,issuer=identity):
            return reviewed_company_basis(key,name,issuer,recent,[recent,row])
        self.assertIs(pick(old),old)
        for change in [dict(aliases=[]),dict(company='其他'),dict(sectorEvidence=dict(basis,source='other')),
                       dict(key='other'),dict(sources=[url]),dict(sub=''),dict(day='2026-01-01')]:
            self.assertIs(pick(dict(old,**change)),recent)
        self.assertIs(pick(old,dict(identity,archiveEvidence=dict(archive,row=5769))),recent)

    def test_same_subject_keeps_prior_business_without_changing_disclosures(self):
        from industry_disclosures import reviewed_company_basis
        import copy
        old = dict(key='697aa451d9c3b86bac5dbd03', day='2025-07-28', sectorId='materials',
                   sub='新材料', sources=['https://m.pedaily.cn/vc/company/657370.html'])
        recent = dict(key='c0854e0d1ad932e7051c767c', day='2026-12-25', sectorId='materials', sub='')
        args = ['62c9007ac980d77cf127ee9a', '物科金硅', dict(name='物科金硅', registeredName='宁波物科金硅新材料科技有限责任公司')]
        visible = [recent, old]
        before = copy.deepcopy(visible)
        self.assertIs(reviewed_company_basis(*args, recent, visible), old)
        args[1] = args[2]['registeredName']
        self.assertIs(reviewed_company_basis(*args, recent, visible), old)
        self.assertEqual(before, visible)
        for changed in [dict(key='other'),dict(day='2026-12-26'),dict(sub='生物材料'),dict(sectorId='energy')]:
            event = dict(recent, **changed)
            self.assertIs(reviewed_company_basis(*args, event, [event,old]),event)
        for rows in [[recent], [recent,dict(old,sources=[])], [recent,old,old]]:
            self.assertIs(reviewed_company_basis(*args,recent,rows),recent)
        self.assertIs(reviewed_company_basis(*args[:2],{},recent,visible),recent)


class AgriculturalDisclosure(unittest.TestCase):
    def test_agriculture_requires_both_sources_same_owner_and_unchanged_prior_event(self):
        from industry_disclosures import agricultural_profile_basis as basis
        key='ae68a5530d90b229bfaad7f3'
        legal='北京麦麦趣耕科技有限公司'
        approval=dict(legal=legal,root='agriculture-food',label='农业科技')
        a=dict(key='7aad21f71a81c5734c8ed7c8',day='2025-09-17',sectorId='unknown')
        b=dict(key='c93100fce01fe73296b18be1',company=legal,day='2026-12-29',stage='A轮',sectorId='ai',
               sources=['https://www.thepaper.cn/newsDetail_forward_34807055',
                        'https://kfqgw.beijing.gov.cn/cxyzkfq/cxcg/202612/t20261207_4973524.html'])
        self.assertIs(basis(key,legal,b,[b,a],approval),a)
        self.assertEqual(b['sectorId'],'ai')
        for change in (dict(company='other'),dict(sources=b['sources'][:1]),dict(key='other'),dict(sub='other')):
            other=b|change
            self.assertIs(basis(key,legal,other,[other,a],approval),other)
        for rows in ([b],[b,a,a],[b,a|dict(sectorId='ai')]):
            self.assertIs(basis(key,legal,b,rows,approval),b)
        self.assertIs(basis(key,legal,b,[b,a],{}),b)

    def test_biotech_preserves_four_matched_disclosures(self):
        from industry_disclosures import biotechnology_profile_basis as choose
        k='4233040e652009c0925901f1'
        base=dict(companyHref='company.html?id='+k,company='陕西量维生物工程有限公司')
        event=dict(base,key='61d710c7a0764ad21a2654a3',day='2026-12-29',stage='战略融资',sectorId='materials',
                   sources=['https://news.pedaily.cn/202612/573841.shtml'])
        prior=[dict(base,key=i,day=d,sectorId='health',sub='生物技术')for i,d in
               [('75a9ec999c0585a4f46847dd','2024-06-25'),('9521fca9279e4087f09d9f4f','2023-12-19'),
                ('fd95bc597c670ac3c0c9d87f','2022-07-04'),('2a21ff9b5773daa2540f0ca2','2021-11-01')]]
        self.assertIs(choose(k,'量维生物',event,[event,*prior]),prior[0])
        for change in (dict(company='other'),dict(key='other'),dict(sources=[]),dict(stage='other')):
            x=event|change
            self.assertIs(choose(k,'量维生物',x,[x,*prior]),x)
        self.assertIs(choose(k,'量维生物',event,[event,*prior[:3]]),event)
