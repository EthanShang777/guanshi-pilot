import unittest
from datetime import datetime
import daily_guard as dg
import backscan
import fund_packet as fp
import capital_scan as cs

class Automation(unittest.TestCase):
    def test_daily(self):
        now=datetime(2026,12,13,8,12,tzinfo=dg.ZONE)
        run=dict(id=1,event='schedule',status='completed',conclusion='success',created_at='2026-12-13T00:00:00Z')
        self.assertFalse(dg.allowed(now,[run],'2','guard'))
        self.assertFalse(dg.allowed(now,[run|dict(conclusion='failure')],'2','wake'))
        self.assertFalse(dg.allowed(now,[run|dict(status='queued')],'2','wake'))
        self.assertTrue(dg.allowed(now,[run],'1','guard'))
        self.assertTrue(dg.allowed(now,[],'1','wake'))
        self.assertFalse(dg.allowed(now.replace(minute=5),[],'1','wake'))
        self.assertFalse(dg.allowed(now,[],'1','guard','2026-12-12'))
        self.assertFalse(dg.allowed(now,[run|dict(event='workflow_dispatch',display_title=dg.LABEL)],'2','guard'))
    def test_pages(self):
        state=dict(news={})
        errors={}
        body='<li data-time="2026-12-12" data-url="/first/10.shtml" data-id="10" data-title="甲公司完成融资"><div class="desc"><div class="txt">融资</div></div></li>'
        backscan.pages(state,lambda _:body,cs.flash,'',errors)
        self.assertEqual(state['history']['next'],3)
        self.assertIn('first/p3',errors)
        state['cvCheck']={}
        backscan.reconcile(state,lambda _:[['a','甲公司',[],'2026-12-11','','','']],errors)
        self.assertEqual(state['matches']['10']['nearby'],['a'])
    def test_fund(self):
        doc=dict(source='https://static.cninfo.com.cn/finalpage/2026-12-12/1.PDF',title='某公司：进展',date='2026-12-12')
        from test_capital_scan import TEXT
        parsed=cs.parse('已完成工商变更登记\n截至本公告披露日合伙人出资比例\n'+TEXT)
        seed=fp.convert(doc,parsed,{})
        self.assertEqual(seed['managerName'],'')
        self.assertEqual(len(fp.replay([],[seed])),2)
        self.assertIsNone(fp.convert(doc,parsed,{seed['fundId']:1}))
        self.assertIsNone(fp.convert(doc,cs.parse(TEXT),{}))
        self.assertIsNone(fp.convert(doc,parsed|dict(status='review'),{}))
