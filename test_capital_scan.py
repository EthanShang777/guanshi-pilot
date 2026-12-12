import unittest
import capital_scan as c

TEXT="""企业名称：甲乙创业投资合伙企业（有限合伙）
执行事务合伙人：甲乙创业投资有限公司
合伙人名称 合伙人类型 认缴出资额 认缴出资比例
（万元） （%）
甲乙创业投资有限公司 普通合伙人 100 10.00
甲乙产业有限公司 有限合伙人 900 90.00
合计 1,000 100"""

class CapitalTest(unittest.TestCase):
    def test_role(self):
        d=c.parse(TEXT)
        self.assertEqual(d['managers'],[])
        self.assertEqual([x['role'] for x in d['partners']],['普通合伙人','有限合伙人'])
        self.assertEqual(d['partners'][1]['committedCny'],9000000)
    def test_holds(self):
        for t in (TEXT+'暂定名',TEXT.replace('1,000','2,000'),TEXT.replace('万元','元'),TEXT.replace('90.00','98.00'),TEXT+'\n基金名称：另一家合伙企业（有限合伙）'):
            self.assertFalse(c.parse(t)['partners'])
    def test_flash(self):
        one='<li data-url="/first/12.shtml" data-time="2026-12-12" data-id="12" data-title="甲融资"><div class="desc"><div class="txt">乙</div></div></li>'
        self.assertEqual(list(c.flash(one*2)),['12'])
    def test_reverse(self):
        funds=[dict(fundId=k,managerId='m',managerName='管理公司',fundName=k,partners=[dict(name='甲乙产业有限公司')]) for k in ['a','b']]
        self.assertEqual(c.exact_index(funds)[1]['甲乙产业有限公司'],{'a','b'})
    def test_queue_and_repeat(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        news=b'<li data-id="2" data-time="2026-12-12" data-url="/first/2.shtml" data-title="&#34701;&#36164;"><div class="desc"><div class="txt">abc</div></div><a href="/vc/company/2.html">c</a></li>'
        company=b'<div class="financing-history"><div class="introduce"><div class="group"><a href="/vc/vc/432.html">Investor</a></div></div></div>'
        with TemporaryDirectory() as tmp,patch("backscan.pages"),patch("backscan.reconcile"),patch.object(c,'search',return_value=[]),patch.object(c,'get',side_effect=[b'',news,company]) as read:
            root=c.Path(tmp)
            c.run(root,'2026-12-12T10')
            c.run(root,'2026-12-12T10')
            self.assertEqual(read.call_count,3)
            self.assertEqual(c.load(root/'preparation/investor-profiles.json')['pedaily:432']['name'],'Investor')
            self.assertFalse((root/'ready').exists())
