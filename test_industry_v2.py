import unittest
from industry_v2 import LABELS,PATHS,TERMS,SOURCES,resolve,SLUGS
from sector_atlas import PROOFS
from primary_review import audit

class Unified(unittest.TestCase):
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
    def test_live_review(self):
        company=dict(name='甲',rootId='unknown',originalDirection='')
        rows,s=audit({'k':company},{},{},{})
        self.assertEqual(rows['k'][3],'needs_evidence')
        self.assertEqual(audit({'k':company},{},{},{},{'k'})[0]['k'][3],'hold')
        self.assertEqual(s['total'],1)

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
