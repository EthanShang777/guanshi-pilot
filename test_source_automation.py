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

    def test_inline_units(self):
        from test_capital_scan import TEXT
        other=TEXT.replace('认缴出资额 认缴出资比例\n（万元） （%）','认缴出资额（万元） 认缴出资比例（%）').replace('10.00','10.00%').replace('90.00','90.00%')
        self.assertEqual(cs.parse(TEXT),cs.parse(other))
        self.assertEqual(cs.parse(other.replace('万元','元'))['status'],'review')
    def test_planning(self):
        import pipeline,finance_batch as fb
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from pathlib import Path
        with TemporaryDirectory() as tmp,patch.object(pipeline,'candidates',return_value=list(range(203))),patch.object(pipeline,'record',side_effect=lambda i:dict(event_id=str(i))):
            queue=Path(tmp)
            self.assertTrue(pipeline.prepare(queue))
            p=queue/'preparation'
            (p/'preflight-proof.json').write_bytes((p/'preflight-plan.json').read_bytes())
            self.assertFalse(pipeline.prepare(queue))
            with patch.object(pipeline,'pilot_accepted',return_value=True):
                self.assertTrue(pipeline.prepare(queue))
            self.assertEqual(fb.outstanding(queue,[dict(files={'institution-fund-lps.json':['a','b']})]),[])
            self.assertIsNone(fb.outstanding(queue,[dict(files={'unknown':['a','b']})]))


class SourceResume(unittest.TestCase):
    def test_dependency_change_restarts_only_once_without_sending_stale_preflight(self):
        import os
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory
        workflow = Path('.github/workflows/history-source-worker.yml').read_text()
        check = workflow.split('          check_base() {', 1)[1].split('          check_base\n', 1)[0]
        command = 'set -eu\npython3() { return "$rc_test"; }\ncheck_base() {' + check + 'check_base\necho current\n'
        with TemporaryDirectory() as folder:
            report = Path(folder) / 'report'
            for return_code, retried, expected in [(0,'false',[]), (1,'false',[]),
                    (3,'false',['preflight=no','resume=changed']), (3,'true',['preflight=no'])]:
                report.write_text('')
                run = subprocess.run(['bash','-c',command],capture_output=True,text=True,
                                     env=dict(os.environ,rc_test=str(return_code),RECOMPUTE=retried,
                                              GITHUB_OUTPUT=str(report)))
                self.assertEqual(run.returncode, int(return_code==1), run.stderr)
                self.assertEqual('current' in run.stdout,return_code==0)
                self.assertEqual(report.read_text().splitlines(),expected)
        self.assertIn("needs.prepare.outputs.resume == 'changed'", workflow)
        self.assertIn('if [[ "$pending" != 0 ]]; then exit 0; fi',workflow)
