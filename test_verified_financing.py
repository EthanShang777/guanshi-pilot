import unittest,json,sys
from tempfile import TemporaryDirectory
from pathlib import Path
sys.path.insert(0,'history_worker')
import qcc_packet as q
from verified_financing import eligible,blocked
class Verified(unittest.TestCase):
    def sample(self,company,investor):
        day='2020-09-27'
        cid,eid=q.identity(company,day,'B轮')
        return dict(company=company,cid=cid,eid=eid,brand='某品牌',day=day,stage='B轮',amount='3亿元',actors=['某某创投','某某资本'],firm='https://www.qcc.com/firm/'+'f'*32+'.html',source='https://www.qcc.com/investor/'+investor+'.html',page=1,row=1)
    def test_priority(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'preparation/qcc-candidates';p.mkdir(parents=True)
            for char in 'ab':
                (p/(char*32+'.json')).write_text(json.dumps([self.sample(n+'有限公司',char*32) for n in ('深圳一号','深圳二号')]))
            self.assertEqual([x['source'].split('/')[-1][0] for x in q.inbox(root)],list('abab'))
    def test_evidence(self):
        x=self.sample('某某科技有限公司','b'*32)
        y=x|dict(day='2020-09-29',stage='股权融资',amount='',eid='other')
        self.assertEqual(list(eligible([x,y],set())),[])
        self.assertEqual(list(eligible([x,y],{x['eid']})),[x])
        for patch in [dict(brand='其他'),dict(firm=''),dict(amount='1亿'),dict(stage='B+轮')]:
            self.assertEqual(list(eligible([x,y|patch],{x['eid']})),[])
    def test_blocks(self):
        x=self.sample('上海梅斯医药科技有限公司','b'*32)
        self.assertTrue(blocked(x))
        self.assertTrue(blocked(x|dict(day='2020-09-30')))
        self.assertTrue(blocked(x|dict(company='其他公司',amount='累计3亿元')))
        self.assertTrue(blocked(x|dict(company='Umoja Biopharma, Inc.',brand='Umoja Biopharma',actors=['启明创投'])))
    def test_shared_event(self):
        import finance_batch as fb
        x=self.sample('某某科技有限公司','a'*32)
        y=x|dict(actors=x['actors'][::-1],source=x['source'].replace('a'*32,'b'*32),row=9)
        db=fb.database([])
        try:
            self.assertFalse(q.choose([x,y|dict(brand='另一品牌')],[],5,db))
            rows=q.choose([x,y],[],5,db)
            self.assertEqual(len(rows),1)
            self.assertEqual(json.loads(rows[0]['sources_json']),[x['source'],y['source'],x['firm']])
            with TemporaryDirectory() as tmp:fb.replay([],rows,Path(tmp)/'dry.csv')
        finally:db.close()
