"""Exercise the public projection on synthetic isolated releases."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sector_atlas import PARTS, PROOFS, eligible, embodied_paths, publish_data


class SectorAtlas(unittest.TestCase):
    def test_product_paths(self):
        for label, group in (('机器人运动控制','control'), ('机器人关节模组','parts'),
                             ('机器人大脑','brain'), ('机器人本体','body'),
                             ('具身世界模型','world'), ('工业机械臂','arm')):
            self.assertEqual(embodied_paths('x',label,{}, {},[])[0][0],group)
        self.assertEqual(embodied_paths('x','具身智能',{}, {},[])[0][0],'pending')
        self.assertEqual(embodied_paths('x','',{}, {},[('x','具身智能')])[0][0],'pending')
        self.assertEqual(embodied_paths('x','具身智能',{}, {},[('b'*24,'力控机械臂')])[0][0],'arm')
        self.assertFalse(embodied_paths('x','通用大模型',{}, {},[]))
        entry={'products':[{'pathVerified':False,'direction':'机器人关节模组'}]}
        self.assertFalse(embodied_paths('x','通用软件',{},entry,[]))
        entry['products'][0]['pathVerified']=True
        self.assertEqual(embodied_paths('x','通用软件',{},entry,[])[0][0],'parts')
        for key,(source,description,paths) in PROOFS.items():
            self.assertRegex(key,'^[0-9a-f]{24}$')
            self.assertTrue(source.startswith('https://') and description)
            self.assertTrue(all(group in PARTS and sub for group,sub in paths))

    def test_financing_scope(self):
        for name in ('IPO上市','定向增发','新三板定增','股权转让','并购','员工持股'):
            self.assertFalse(eligible(name))
        for name in ('Pre-A轮','天使+轮','战略融资','Pre-IPO'):
            self.assertTrue(eligible(name))

    def test_publish_again_projects_new_round_without_duplicate_company_or_event(self):
        with TemporaryDirectory() as d:
            folder=Path(d)
            def write(name,obj):
                (folder/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False))
            def current():
                return json.loads((folder/'sector-view-embodied.json').read_bytes())
            write('today',{'through':'2026-12-15'})
            write('answer-concept-embodied-intelligence',{'classifications':{}})
            write('industry-taxonomy',{'sourceRoots':['ai'],'roots':{'ai':'人工智能'},
                'rows':{'ai':{'机器人关节与控制器':[0,'机器人','机器人关节与控制器'],
                              '基础软件':[0,'应用软件','基础软件'],'机器人灵巧手':[0,'机器人','机器人灵巧手']}}})
            company='1'*24
            first=['a'*24,'甲公司','2026-12-10','天使轮','约一千万元','机器人关节与控制器','','',company]
            companies={company:['ai',first[5],first[1]],'2'*24:['ai','基础软件','名称含具身智能的无关公司']}
            write('industry-company-1',companies)
            events=[first,first,['c'*24,'甲公司','2026-12-12','定向增发','五千万元','','','',company],
                    ['d'*24,'甲公司','2026-12-16','A轮','未披露','','','',company]]
            write('industry-current-events-ai',events)
            initial=publish_data(folder)
            self.assertEqual(len(current()),1)
            self.assertEqual({p[0] for p in current()[0][2]},{'parts','control'})
            self.assertEqual(len(current()[0][3]),1)
            write('today',{'through':'2026-12-16'})
            companies['3'*24]=['ai','机器人灵巧手','乙公司']
            write('industry-company-1',companies)
            events.append(['e'*24,'乙公司','2026-12-16','种子轮','近千万美元','机器人灵巧手','','','3'*24])
            write('industry-current-events-ai',events)
            final=publish_data(folder)
            self.assertNotEqual(initial['roots'][0][-1],final['roots'][0][-1])
            self.assertEqual(final,publish_data(folder))
            self.assertEqual(len(current()),2)
            self.assertEqual(current()[0][3][0],['2026-12-16','A轮','未披露','d'*24])
            self.assertEqual(current()[1][2][0][0],'hand')
            self.assertEqual(sum(len(r[3]) for r in current()),3)
            self.assertEqual(len(json.loads((folder/'sector-view-ai.json').read_bytes())),3)
            write('deal-aa',{'a'*24:{'sources':[]},'d'*24:{'sources':['https://example.org/']}})
            publish_data(folder)
            self.assertEqual([e[4] for e in current()[0][3]],[1,0])
