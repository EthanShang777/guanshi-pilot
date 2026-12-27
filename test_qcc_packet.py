import unittest,sys,os
from pathlib import Path
from tempfile import TemporaryDirectory
os.environ.setdefault('ACCOUNT','offline')
sys.path.insert(0,'history_worker')
import qcc_packet as q,finance_batch as fb
class TestQCC(unittest.TestCase):
    def setUp(self):
        name='Example Holdings, Inc.'
        day='2020-01-01'
        c,e=q.identity(name,day,'B轮')
        self.x=dict(company=name,brand='Example Holdings',cid=c,eid=e,day=day,stage='B轮',amount='',actors=['启明创投'],source='https://www.qcc.com/investor/'+'a'*32+'.html',firm='',page=1,row=1)
    def test_reject(self):
        x=self.x
        self.assertTrue(q.valid(x))
        for v in (dict(source='https://other.com'),dict(eid='wrong'),dict(day='2024-01'),dict(company='-'),dict(stage='股权转让'),dict(actors=['未披露']),dict(actors=['甲，乙']),dict(actors=[]),dict(cookie='x')):
            self.assertFalse(q.valid(x|v))
    def test_replay(self):
        x=self.x
        db=fb.database([])
        self.assertEqual(q.choose([x,x|dict(amount='100万元')],[],8,db),[])
        rows=q.choose([x,x],[],8,db)
        self.assertEqual(len(rows),1)
        self.assertEqual(q.choose([x],rows,8,db),[])
        with TemporaryDirectory() as t:fb.replay([],rows,Path(t)/'dry.csv')
        db.close()
    def test_stage_without_production(self):
        from unittest.mock import patch
        with TemporaryDirectory() as tmp,patch.dict(os.environ,GITHUB_SHA='c'*40),patch.object(fb,'web_scope',return_value=({'records/deal-aa.json:'+'a'*24:'b'*64},[dict(path='deal.html?id=aa',labels=[],links=[])])):
            root=Path(tmp)
            rows=[q.record(self.x)]
            entry,data=fb.packet(root,[],[],rows,[],999999,lambda *a:None)
            self.assertIn('qcc-verified',next(iter(entry['files'])))
            with self.assertRaises(ValueError):fb.stage(root,entry,data,lambda c,p:[])
            fb.stage(root,entry,data,lambda c,p:[i|dict(rows=0) for i in c],commit=False)
            self.assertFalse(list(root.iterdir()))
            fb.stage(root,entry,data,lambda c,p:[i|dict(rows=0) for i in c])
            self.assertEqual(fb.outstanding(root,fb.q.pending(root)),rows)
    def test_ambiguous(self):
        x=self.x
        old=q.record(x)|dict(company_id='existing',event_id='existing')
        db=fb.database([old])
        self.assertFalse(q.choose([x],[old],1,db))
        db.close()
    def test_shadow_has_no_enqueue(self):
        from unittest.mock import patch
        with patch.object(fb,'enqueue',side_effect=AssertionError('Shadow wrote queue')):
            self.assertEqual(len(fb.shadow_qcc([],[self.x])),1)
            self.assertEqual(fb.shadow_qcc([q.record(self.x)],[self.x]),[])
    def test_offline_portfolio_subject_is_checked_before_simulating_insert(self):
        from unittest.mock import patch
        from record_identity import stable_id
        x=self.x
        key=stable_id('company',x['cid'])
        other=stable_id('company','co:other')
        for label in (x['company'],x['brand']):
            with patch.object(q,'disclosed_subjects',return_value={q.short(label):{other}}), \
                 patch.object(q.sync,'sync_rows',side_effect=AssertionError('Conflicting issuer reached replay')):
                self.assertFalse(fb.shadow_qcc([],[x]))
        with patch.object(q,'disclosed_subjects',return_value={q.short(x['company']):{key}}):
            self.assertEqual(len(fb.shadow_qcc([],[x])),1)
        with patch.object(q,'disclosed_subjects',return_value={q.short(x['company']):{key,other}}):
            self.assertFalse(fb.shadow_qcc([],[x]))

    def test_reviewed_disclosure_identity_does_not_require_a_published_round(self):
        ids=q.disclosed_subjects()
        for name,key in [('沈阳精合数控科技开发有限公司','3d597a9a1159600b588a8bb1'),
                         ('万众一芯（苏州）生物科技集团股份有限公司','3cb02e0f1c81c86c39917ce4')]:
            self.assertIn(key,ids[q.short(name)])
