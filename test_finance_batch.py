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
            f.stage(queue,entry,payload,lambda c,p:[i|dict(rows=0) for i in c],commit=False)
            self.assertFalse(list(queue.iterdir()))
            outputs=f.stage(queue,entry,payload,lambda c,p:[i|dict(rows=0) for i in c])
            self.assertEqual(outputs, {str(path.relative_to(queue)):f.q.digest_bytes(path.read_bytes())
                                       for path in queue.glob('*/*') if path.is_file()})
            self.assertEqual(len(f.q.pending(queue)),1)
            entries=f.q.pending(queue)
            self.assertEqual(f.outstanding(queue,entries),chosen)
            self.assertFalse(f.pilot_accepted(queue))
            ack=queue/'receipts'/('001382-'+f.PILOT+'.json')
            data=dict(entry='001382',version=f.PILOT,batches=[1382])
            f.q.save(ack,data|dict(status='pending'))
            self.assertFalse(f.pilot_accepted(queue))
            f.q.save(ack,data|dict(status='accepted'))
            self.assertTrue(f.pilot_accepted(queue))
            entries[0]['checks'][0]['newEventIds']=[]
            with self.assertRaises(ValueError):f.outstanding(queue,entries)

    def test_retired_investor(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            row=dict(action='candidate',company='示例有限公司',companyLinks=[dict(url='https://m.pedaily.cn/vc/company/1.html')],
                     raw=dict(sourceRow='1'),date='2021-03-01',round='A轮',amount='未披露',
                     sourceActors=[dict(text='盈趣科技',url=''),dict(text='甲创投',url='')])
            f.q.save(root/'preparation/observations/a.json',dict(profile='p',institution='x',rows=[row]))
            with patch('builtins.print') as log:
                self.assertEqual(f.candidates(root),[])
                self.assertEqual(log.call_args.args[-1],{'retired institution ID':1})

    def test_hold_unstable_actor_labels_without_rewriting_sources(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            actors=[dict(text=name,url=f'https://m.pedaily.cn/vc/vc/{i}.html')
                    for i,name in enumerate(['甲创投','乙创投'],1)]
            for label in ('Addition领投','甲机构以及乙机构等跟投','Addition'):
                names=[*actors,dict(text=label,url='')]
                files={}
                for i,actor in enumerate(actors,1):
                    row=dict(action='candidate',company='示例有限公司',date='2021-03-01',
                             round='A轮',amount='未披露',source=actor['url'],sourceActors=names,
                             companyLinks=[dict(url='https://m.pedaily.cn/vc/company/1.html')],
                             raw=dict(sourceRow='1',text='示例有限公司 2021-03-01 A轮 未披露 甲创投 乙创投 '+label))
                    path=root/f'preparation/observations/{i}.json'
                    f.q.save(path,dict(profile='pedaily:'+str(i),institution=actor['text'],rows=[row]))
                    files[path]=path.read_bytes()
                with patch('builtins.print') as log:
                    result=f.candidates(root)
                self.assertEqual({p:p.read_bytes() for p in files},files)
                if label=='Addition':
                    self.assertEqual(len(result),1)
                    self.assertIn('Addition',result[0][2])
                else:
                    self.assertEqual(result,[])
                    self.assertEqual(log.call_args.args[-1],{'investor display mismatch':1})
