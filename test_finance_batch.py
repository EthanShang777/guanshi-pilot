import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import history_worker.finance_batch as f

class Guard(unittest.TestCase):
    def test_queue(self):
        name='深圳示例科技有限公司'
        cid='co:full_legal_name:'+f.fingerprint(f.normalized_name(name),32)
        eid='public:historical-disclosure:'+f.fingerprint(cid+'|2020-01-01|A轮',22)
        r=dict(company=name,companyId=cid,result=eid,date='2020-01-01',round='A轮',amount='未披露',
               companyLinks=[dict(url='https://m.pedaily.cn/vc/company/42.html')])
        item=('source42',r,['甲创投','乙创投'],['https://m.pedaily.cn/vc/vc/42.html'])
        chosen=f.choose([item,item],[],5)
        self.assertEqual(len(chosen),1)
        self.assertEqual(f.choose([item],chosen,5),[])
        key='records/deal-aa.json:'+'a'*24
        with TemporaryDirectory() as tmp,patch.dict(f.os.environ,GITHUB_SHA='b'*40),patch.object(f,'web_scope',return_value=({key:'a'*64},[dict(path='deal.html?id=aa',labels=[],links=[])])):
            queue=Path(tmp)
            entry,payload=f.packet(queue,[],[],chosen,[],999999,lambda *a:None)
            for response in (lambda c,p:[],lambda c,p:[c[0]|dict(rows=0)]*len(c),lambda c,p:[i|dict(rows=1) for i in c]):
                with self.assertRaises(ValueError):f.stage(queue,entry,payload,response)
                self.assertFalse(list(queue.iterdir()))
            f.stage(queue,entry,payload,lambda c,p:[i|dict(rows=0) for i in c])
            self.assertEqual(len(f.q.pending(queue)),1)
