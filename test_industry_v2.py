import unittest
from industry_v2 import LABELS,PATHS,TERMS,SOURCES,resolve,SLUGS
from sector_atlas import PROOFS
from primary_review import audit

class Unified(unittest.TestCase):
    def test_geography_cannot_cancel_or_create_a_reviewed_product(self):
        from industry_v2 import profile_exclusions,classify_population
        key='62c9007ac980d77cf127ee9a'
        proof=dict(direction='锂电池硅基负极材料',group='新材料',raw='新材料',root='materials',
                   headline='锂电池硅基负极材料生产商',legal='宁波物科金硅新材料科技有限责任公司',
                   hash='745453640d125e1f9edfe0cf92f83b7f6539a9b61f53cfe569051f7574aa0f76',
                   url='https://m.pedaily.cn/vc/company/657370.html')
        geo=dict(area='宁波市',city='宁波市',province='浙江',country='中国',basis='主体名称属地',
                 sources=[],legal=proof['legal'],areaEvent='c0854e0d1ad932e7051c767c')
        tax=dict(companyLevels={key:0},levelPaths=[['materials','新材料','新材料',proof['direction']]])
        def result(profile,claim=proof,holds=()):
            ledger=dict(publicationScope={'heldCompanies':holds},subsectorDecisions={key:claim})
            excluded=profile_exclusions({key:profile},ledger)
            return classify_population({key:['materials','新材料','物科金硅']},tax,
                                       details=ledger['subsectorDecisions'],exclude=excluded)[key]
        self.assertEqual(result(geo)[:3],('materials','功能材料',proof['direction']))
        check = dict(officialCheck=dict(event=geo['areaEvent'], day='2026-12-30',
                                        search='empty', pages=3, providers={}, result='unresolved'))
        self.assertEqual(result(check),result(geo))
        self.assertEqual(result(geo|check),result(geo))
        self.assertEqual(result(check,holds=[key])[1],'待细分')
        self.assertEqual(result(check,dict(proof,hash='f'*64))[1],'待细分')
        for other in [dict(result='issuer-card'),dict(pending=True),dict(event='')]:
            self.assertEqual(result(dict(officialCheck=check['officialCheck']|other))[1],'待细分')
        self.assertEqual(result(geo,holds=[key])[1],'待细分')
        self.assertEqual(result(geo,dict(proof,hash='f'*64))[1],'待细分')
        for fields in [dict(pending='有争议'),dict(code='12.01'),dict(legal='另一家公司'),
                       dict(sources=['https://example.org/']),dict(areaEvent=''),dict(business='另一项业务')]:
            self.assertEqual(result(geo|fields)[1],'待细分')
            self.assertEqual(result(check|fields)[1],'待细分')

    def test_reviewed_products_do_not_classify_adjacent_buyers(self):
        from industry_v2 import term_path
        for leaf,code in [('智能驾驶新能源重卡','09.01'),('AR智能眼镜光学模组','03.03'),
                          ('放射治疗系统','13.02'),('器官芯片技术','13.03')]:
            self.assertEqual(term_path(leaf),(*PATHS[code][:2],leaf))
            self.assertIsNone(term_path(leaf+'客户'))

    def test_design_tools_instruments_and_battery_materials_are_distinct(self):
        from industry_v2 import term_path
        for term,code in [('板级EDA软件','01.04'),('微纳米级测控产品','08.02'),
                          ('机床部件','08.03'),('锂电池石墨负极材料','11.02')]:
            self.assertEqual(term_path(term),(*PATHS[code][:2],term))
            self.assertIsNone(term_path(term+'客户'))
        self.assertIsNone(term_path('ASIC'))

    def test_published_specialties_keep_the_exact_output(self):
        from industry_v2 import term_path
        for term,code in [('机器人精密减速器','07.02'),('晶圆级先进封装检测设备','01.03'),
                          ('软件定义卫星','10.02'),('光学工程仿真软件','06.04')]:
            self.assertEqual(term_path(term),(*PATHS[code][:2],term))
        self.assertIsNone(term_path('机器人精密减速器客户'))
        self.assertIsNone(term_path('晶圆级先进封装检测设备代理商'))

    def test_literal_activity_distinguishes_generation_supply_and_recycling(self):
        from industry_v2 import term_path
        for term,code in [('太阳能光伏电站发电','11.01'),('城市集中供热','11.03'),
                          ('新能源汽车废旧电池回收','11.04'),('差压式流量计','08.02')]:
            self.assertEqual(term_path(term),(*PATHS[code][:2],term))
            self.assertIsNone(term_path('拟开展'+term))

    def test_precise_terms_separate_components_from_systems_and_instruments(self):
        from industry_v2 import term_path
        for term,code in [('机器人关节谐波减速器','07.02'),('光学检测仪器设备','08.02'),
                          ('临床研究数据库','13.03'),('倾转涵道翼eVTOL整机','10.01')]:
            self.assertEqual(term_path(term),(*PATHS[code][:2],term))
            self.assertIsNone(term_path('面向'+term+'客户'))
        self.assertIsNone(term_path('机器人核心系统集成方案'))

    def test_direct_product_crosswalk_requires_the_existing_family(self):
        from industry_v2 import documented_product
        for key,parent,leaf,family in [
            ('chips-computing','半导体','半导体AOI设备','半导体设备'),
            ('chips-computing','半导体','半导体EDA软件','IP与设计工具'),
            ('software-enterprise','管理与行业软件','工业制造仿真软件','行业软件'),
            ('industrial','先进制造','金属3D打印机','生产设备'),
            ('materials','新材料','固态电池硅碳负极材料','功能材料'),
            ('materials','新材料','锂电池电解液添加剂','专用化学品'),
            ('health','生物技术','基因治疗创新药物','药物与生物制品'),
            ('health','生物技术','体外诊断器械','医疗器械与诊断'),
            ('energy-environment','新能源','全固态钠离子电池','电池与储能'),
            ('energy-environment','新能源','钙钛矿太阳能电池组件','能源转换设备'),
            ('chips-computing','半导体','射频微波集成电路','芯片设计'),
            ('chips-computing','设备与材料','半导体封装测试设备','半导体设备'),
            ('materials','基础材料与化工','半导体湿电子化学品','专用化学品'),
            ('communications-electronics','电子器件','温度传感器','感知与光电'),
            ('robotics-automation','核心零部件','机器人精密减速器电动关节','执行与传动'),
            ('materials','新材料','半导体清洁材料','专用化学品'),
            ('health','生物技术','工具病毒载体','生命科学工具与服务'),
            ('chips-computing','半导体','晶圆测试MEMS探针','半导体设备'),
            ('agriculture-food','农业科技','农林业自动化设备','农资与农机'),
            ('industrial','先进制造','精密铸造','加工与代工'),
            ('energy-environment','新能源','太阳能光伏电站','能源开发'),
            ('industrial','零部件与材料加工','电梯零部件','通用零部件')]:
            self.assertEqual(documented_product(key,parent,leaf),(key,family,leaf))
            self.assertIsNone(documented_product(key,'待细分',leaf))
            self.assertIsNone(documented_product(key,parent,leaf+'配套'))
            self.assertIsNone(documented_product(key,parent,'用于'+leaf))

    def test_specific_outputs_need_the_right_family_and_an_exact_review(self):
        from industry_v2 import documented_product, approved_product, PATHS
        for family, leaf, code, role in [
            ('半导体', '半导体存储器', '01.01', '研发商'),
            ('半导体', 'RISC-V处理器核IP', '01.04', '研发商'),
            ('新材料', '调光膜原膜', '12.03', '制造商'),
            ('生物技术', '数字PCR诊断系统', '13.02', '研发商'),
            ('设备与材料', '半导体射频电源', '01.03', '制造商'),
            ('生物技术', '生物芯片', '13.03', '研发商'),
            ('零部件与材料加工', '电线电缆', '08.03', '生产商'),
        ]:
            root, group, _ = PATHS[code]
            key, name = 'c'*24, '示例公司'
            decision = dict(root=root, raw='其他', legal='上海示例公司有限公司',
                            url='https://m.pedaily.cn/vc/company/12345.html', hash='f'*64,
                            group=family, direction=leaf, headline=leaf+role)
            mapped = documented_product(root, family, leaf)
            self.assertEqual(mapped, (root, group, leaf))
            self.assertIsNone(documented_product(root, '待细分', leaf))
            self.assertIsNone(documented_product(root, family, leaf+'配套'))
            row = [name, decision['hash'], decision['url'], *mapped]
            def accept(item, reviews):
                return approved_product(key, name, root, '其他', [(family,leaf)], item, reviews)
            self.assertFalse(accept(decision, {}))
            for change in (dict(hash='a'*64), dict(headline=leaf+'经销商'),
                           dict(headline='用于'+leaf+role), dict(url=decision['url']+'1')):
                self.assertFalse(accept(decision | change, {key:row}))
            self.assertFalse(accept(decision, {'d'*24:row}))

    def test_one_parent(self):
        self.assertEqual((22,86),(len(SLUGS),len(PATHS)-len(SLUGS)))
        self.assertEqual(len(set(LABELS.values())),23)
        self.assertTrue(all((s,g,'') in PATHS.values() for s,g,d in TERMS.values()))
    def test_cross_industry(self):
        for raw,expected in [('手术机器人','health'),('工业软件','software-enterprise'),
                ('电池材料','materials'),('电芯','energy-environment'),('智能门锁','devices'),
                ('机器人关节模组','robotics-automation'),('云计算','cloud-infra'),
                ('具身智能模型','ai'),('无人机','aerospace'),('招聘服务','professional-services')]:
            for old in ['ai','health','unknown','industrial']:
                self.assertEqual(resolve('k','示例',old,raw)[0],expected)
    def test_roles(self):
        for label in ('区块链','解决方案','物联网','机器人客户','芯片行业投资','具身智能'):
            self.assertEqual(resolve('k','人形机器人科技','unknown',label)[0],'unknown')
        self.assertEqual(resolve('k','示例','ai','',[('机器人整机','人形机器人'),('数据与评测','模型评测')])[-1],'多业务待核')
    def test_reviewed_medical_device_company_can_have_two_robotics_paths(self):
        key='1b0e76cb21cdcecacd81e4c6'
        paths=[('机器人整机','外骨骼机器人'),('机器人整机','康复机器人')]
        def result(k,name):
            return resolve(k,name,'health','医疗器械',paths)
        self.assertEqual(result(key,'迈步机器人'),('health','医疗器械与诊断','医疗器械','产品依据'))
        self.assertEqual(result('different','迈步机器人')[-1],'多业务待核')
        self.assertEqual(result(key,'同名公司')[-1],'多业务待核')

    def test_ids(self):
        for k,(name,code,leaf,url) in SOURCES.items():
            self.assertEqual(resolve(k,name,'unknown','')[:3],(*PATHS[code][:2],leaf))
            self.assertEqual(resolve(k,name+'甲','unknown','')[0],'unknown')
            self.assertTrue(url.startswith('https://'))
        self.assertEqual(resolve('d2d61d982935e7c0ff19f757','宇树科技','industrial','先进制造',[],PROOFS)[0],'robotics-automation')

    def test_refine_only_one_compatible_documented_product(self):
        def result(leaf,group='半导体',root='chips-computing',raw='芯片半导体',other=()):
            return resolve('k','例子',root,raw,[(group,leaf),*other],translate=True)
        self.assertEqual(result('毫米波雷达芯片')[:3],('chips-computing','芯片设计','毫米波雷达芯片'))
        self.assertEqual(result('半导体薄膜沉积设备','设备与材料')[:3],
                         ('chips-computing','半导体设备','半导体薄膜沉积设备'))
        self.assertEqual(result('汽车智能底盘','整车与零部件','auto-mobility','汽车出行')[:3],
                         ('auto-mobility','车辆系统与零部件','汽车智能底盘'))
        for bad in ('芯片','半导体芯片','存储芯片生产设备','芯片代工','芯片制造设备','专注射频芯片',
                    '芯片封装','芯片制造与测试芯片','用于通信的芯片','传感器芯片客户','智能芯片','通用芯片'):
            self.assertEqual(result(bad)[1],'待细分',bad)
        self.assertEqual(result('毫米波雷达芯片','设备与材料')[1],'待细分')
        self.assertEqual(result('毫米波雷达芯片',other=[('半导体','传感器芯片')])[-1],'多业务待核')
        self.assertNotEqual(result('毫米波雷达芯片','半导体','industrial','其他传统制造')[1],'芯片设计')
        self.assertEqual(resolve('k','例子','chips-computing','芯片半导体',[('半导体','毫米波雷达芯片')])[1],'待细分')
    def test_live_review(self):
        company=dict(name='甲',rootId='unknown',originalDirection='')
        rows,s=audit({'k':company},{},{},{})
        self.assertEqual(rows['k'][3],'needs_evidence')
        self.assertEqual(audit({'k':company},{},{},{},{'k'})[0]['k'][3],'hold')
        self.assertEqual(s['total'],1)

    def test_chip_role_needs_the_same_exact_term_and_reviewed_title(self):
        from industry_v2 import approved_product, documented_product
        from profile_subsectors import title_binding
        key, name = 'a'*24, '示例科技'
        root, raw, family, leaf = 'chips-computing', '芯片半导体', '半导体', 'WiFi通信芯片'
        d = dict(legal='上海示例科技有限公司', url='https://m.pedaily.cn/vc/company/12345.html',
                 hash='b'*64, root=root, raw=raw, group=family, direction=leaf, term=leaf, method='intro')
        def bind(title):
            pin = title_binding(key,root,raw,d['legal'],d['url'],d['hash'],title,family,leaf)
            return [name,d['hash'],d['url'],*documented_product(root,family,leaf),title,pin]
        entry = bind(leaf+'研发商')
        def approved(claim=d, row=entry, owner=key, label=name, paths=((family,leaf),)):
            return approved_product(owner,label,root,raw,paths,claim,{owner:row})
        self.assertTrue(approved())
        self.assertTrue(approved(row=bind(leaf+'设计商')))
        combined = bind(leaf+'设计研发商')
        self.assertTrue(approved(row=combined))
        self.assertFalse(approved(row=combined[:-1]+[entry[-1]]))
        self.assertFalse(approved(row=bind(leaf+'设计研发服务商')))
        self.assertFalse(approved(row=entry[:6]))
        self.assertFalse(approved(row=entry[:-1]+['0'*64]))
        self.assertFalse(approved(owner='c'*24))
        self.assertFalse(approved(label='同名企业'))
        self.assertFalse(approved(paths=[(family,leaf),(family,'其他芯片')]))
        for change in [dict(legal='上海另一企业有限公司'),dict(url=d['url']+'x'),dict(hash='f'*64),
                       dict(method='press'),dict(term='通信芯片'),dict(headline=leaf+'研发商'),
                       dict(raw='其他'),dict(group='其他'),dict(direction='芯片')]:
            self.assertFalse(approved(claim=d|change),change)
        for title in [leaf+'制造商',leaf+'服务商',leaf+'销售商','用于'+leaf+'研发商',
                      leaf+'及设备研发商',leaf+'设计服务商',leaf+'研发制造商','通信芯片研发商']:
            self.assertFalse(approved(row=bind(title)),title)

    def test_review_requires_approved_claim_and_still_projected_source(self):
        from unittest.mock import patch
        from industry_v2 import classify_population
        root,raw,name='chips-computing','芯片半导体','示例科技'
        key='a'*24
        d=dict(legal='上海示例科技有限公司',url='https://m.pedaily.cn/vc/company/12345.html',
               hash='b'*64,root=root,raw=raw,group='半导体',direction='毫米波雷达芯片',
               headline='毫米波雷达芯片研发商')
        entry=[name,d['hash'],d['url'],root,'芯片设计',d['direction']]
        def project(claim=d,approved=entry,exclude=(),status='queued'):
            tax=dict(companyClassifications={key:dict(status=status,products=[])},
                     companyLevels={key:0},levelPaths=[[root,raw,d['group'],d['direction']]])
            with patch('industry_v2.approved_product_index',return_value={key:approved}):
                return classify_population({key:[root,raw,name]},tax,details={key:claim},exclude=exclude)[key]
        self.assertEqual(project()[:3],tuple(entry[3:]))
        for row in (project(exclude={key}),project(approved=None),project(status='identity_conflict'),
                    project(dict(d,hash='a'*64)),project(dict(d,headline='毫米波雷达芯片销售商')),
                    project(dict(d,url=d['url'].replace('12345','12346'))),
                    project(dict(d,direction='芯片')),project(dict(d,headline='客户毫米波雷达芯片研发商'))):
            self.assertEqual(row[1],'待细分')
    def test_keep_only_an_exact_supported_business_under_one_parent(self):
        paths=[('药品与生物制品','创新药'),('药品与生物制品','医药')]
        def result(values, name='医药', root='health'):
            return resolve('k','示例',root,name,values)
        self.assertEqual(result(paths),('health','药物与生物制品','医药','档案业务'))
        self.assertEqual(result(paths[::-1]),result(paths))
        self.assertEqual(result(paths,root='ai')[-1],'多业务待核')
        self.assertEqual(result(paths,name='')[-1],'多业务待核')
        for other in [('机器人整机','人形机器人'),('药品与生物制品','手术机器人'),
                      ('未知','医药'),('药品与生物制品','待核')]:
            self.assertEqual(result(paths+[other])[-1],'多业务待核')

    def test_pharmaceutical_product_lines_can_keep_only_the_archived_sector(self):
        paths = [('药品与生物制品', '中药'), ('药品与生物制品', '医药')]
        def classify(pairs, root='health', raw='生物医药'):
            return resolve('k', '示例', root, raw, pairs)
        self.assertEqual(classify(paths), ('health', '药物与生物制品', '生物医药', '档案业务'))
        self.assertEqual(classify(paths[::-1]), classify(paths))
        self.assertEqual(classify(paths, root='unknown')[-1], '多业务待核')
        self.assertEqual(classify(paths, raw='')[-1], '多业务待核')
        self.assertEqual(classify(paths, raw='创新药')[-1], '多业务待核')
        for other in [('未知', '中药'), ('医疗器械与诊断', '手术机器人'), ('药品与生物制品', '待核')]:
            self.assertEqual(classify(paths + [other])[-1], '多业务待核')
