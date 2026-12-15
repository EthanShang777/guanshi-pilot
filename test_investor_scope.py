import json
import shutil
import subprocess
import unittest

from investor_scope import event_group, placement, policy_tag, role_only, scope_script


class InvestorScopeTests(unittest.TestCase):
    def test_roles_are_not_cross_company_investors(self):
        for label in ['员工','在册员工','核心员工','管理层','在册股东及员工','员工持股计划','老股东','其他投资者',
                      '未具名产业投资人','某大型机构','不公开的投资者','职工持股会','原控股股东','个人投资者']:
            self.assertTrue(role_only(label),label)
        for label in ['爱员工','中金绿控传动1号员工参与战略配售集合资产管理计划',
                      '西安员工创业投资有限公司','王某某','天使投资人李某','员工持股合伙企业','战略投资管理有限公司',
                      '中国国有企业结构调整基金股份有限公司','新天投资','管理层投资基金']:
            self.assertFalse(role_only(label),label)

    def test_placement_is_an_event_property(self):
        for stage in ['定向增发','新三板定增','董监高及核心员工定向发行','定向增发,混合认购']:
            self.assertEqual(event_group(stage),'1')
        self.assertEqual(event_group('员工持股增资'),'s')
        for stage in ['F轮','种子轮','天使轮','股权融资','未披露',None]:
            self.assertEqual(event_group(stage),'0')

    def test_guidance_is_independent_of_legal_form(self):
        for kind in [0,2,4,5]:
            self.assertEqual(policy_tag('甲市产业投资引导基金',kind),'产业引导基金')
            self.assertEqual(policy_tag('乙市产业引导基金合伙企业（有限合伙）',kind),'产业引导基金')
            self.assertEqual(policy_tag('甲市天使投资引导基金',kind),'引导基金')
            self.assertEqual(policy_tag('政府母基金',kind),'政府母基金')
            self.assertEqual(policy_tag('科技创业引导基金管理有限公司',kind),'')
            self.assertEqual(policy_tag('产业引导基金投资管理有限公司',kind),'')
        self.assertEqual(policy_tag('甲市产业投资集团',4),'')
        self.assertEqual(policy_tag('云端天使基金',0),'')

    @unittest.skipUnless(shutil.which('node'),'requires Node')
    def test_browser_predicates_match_projections(self):
        strings=['员工','某企业','在册员工','知名企业',' 个人投资者 ','原股东','员工合伙企业','爱员工','某某基金会',
                 '老股东','核心员工定向发行','定增','增资','天使轮','新三板定增','定向增发','员工持股增资']
        script=scope_script().removeprefix('<script>').removesuffix('</script>')
        code=script+'console.log(JSON.stringify('+json.dumps(strings)+'.map(s=>[isInvestorRole(s),isPlacement(s)])));'
        self.assertEqual(json.loads(subprocess.check_output(['node','-e',code])),
                         [[role_only(s),placement(s)] for s in strings])

    def test_archive_subsets_keep_original_order_and_named_substring_hits(self):
        import tempfile
        from pathlib import Path
        from investor_scope import search_slices
        def row(key, stage, investor):
            return [key, '企业', [], '2026', '', stage, '', [investor]]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def write(key,obj):
                (p/(key+'.json')).write_text(json.dumps(obj))
            a=row('1','定向增发','员工')
            b=row('2','股权融资','爱员工')
            c=row('3','新三板定向发行','投资企业')
            d=row('4','天使轮','投资机构甲')
            write('manifest',dict(years=['2026','2025'],institutionAliases={'投资企业':['首期员工参与战略配售资管计划']}))
            write('institution-directory',dict(rows=[['员工'],['爱员工']]))
            write('search-2026',[a,b])
            write('search-2025',[c,d])
            result=search_slices(p)
            self.assertEqual(result['terms'],['员工'])
            self.assertEqual(json.loads((p/'archive-placements.json').read_bytes()),[a,c])
            self.assertEqual(json.loads((p/'archive-roles.json').read_bytes()),[a,b,c])
            self.assertEqual(result,search_slices(p))
            write('search-2025',[d])
            self.assertNotEqual(result['versions'],search_slices(p)['versions'])
