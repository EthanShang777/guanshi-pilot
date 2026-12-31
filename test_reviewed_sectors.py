import json
import unittest
from pathlib import Path
from unittest.mock import patch

import profile_evidence as pe
from profile_projection import validate


class TestReviewedArchive(unittest.TestCase):
    def setUp(self):
        self.key = "a"*24
        self.name = "云谷微控"
        self.legal = "杭州云谷微控科技有限公司"
        self.co = dict(name=self.name,rootId='unknown',originalDirection='')
        self.p = dict(provider="qcc",source="https://www.qcc.com/investor/"+"a"*32+".html",
                      url="https://www.qcc.com/firm/"+"1"*32+".html",row="1.1")
        self.old = dict(name=self.name,legal=self.legal,proof=[self.p])
        self.row = dict(self.p,brand=self.name,label='')
        self.h = "f"*64
        self.ref = ['https://static.cninfo.com.cn/report.pdf', '第12页', '芯片设计']
        pin = pe.sector_review_key(self.key,self.name,self.legal,'芯片设计',self.p,self.h,self.ref)
        self.map = {self.key:['芯片设计',self.h,self.ref,pin]}

    def run_case(self, *, co=None, old=None, rows=None, reviews=None, frozen=(), aliases=None):
        with patch.object(Path, "read_bytes", return_value=json.dumps(
                self.map if reviews is None else reviews).encode()):
            inventory = {self.key:co or self.co, "other": dict(name="星云", rootId="unknown")}
            result,_=pe.resolve(inventory,aliases or {},{},frozen,
                                {self.key:rows or [self.row]}, {}, {},
                                {self.key:self.old if old is None else old})
        return result.get(self.key,{})

    def test_same_entity_and_capture(self):
        d=self.run_case()
        self.assertEqual((d['root'],d['label'],d['proof']),('chips-computing','芯片设计',[self.p]))
        validate(self.key,d)

    def test_other_entity_or_conflict(self):
        for kwargs in [dict(reviews={}),dict(frozen={self.key}),dict(old={}),
                       dict(aliases={'other':[self.legal]}),
                       dict(old=dict(self.old,proof=[])),dict(old=dict(self.old,root='health')),
                       dict(co=dict(self.co,rootId='health')),dict(co=dict(self.co,originalDirection='医疗器械')),
                       dict(co=dict(self.co,registeredName='上海云谷控股有限公司')),
                       dict(co=dict(self.co,identityCandidates=['other'])),
                       dict(rows=[self.row,dict(self.row,url=self.p['url'].replace('1','2'))]),
                       dict(rows=[self.row,dict(self.row,brand='另一主体')]),
                       dict(rows=[self.row,dict(self.row,label='未核实')])]:
            with self.subTest(kwargs=kwargs):
                self.assertNotIn('root',self.run_case(**kwargs))

    def test_stale_reference_or_changed_review(self):
        for field in ('row','source','url'):
            proof=dict(self.p,**{field:self.p[field].replace('1','2').replace('aa','ab')})
            self.assertNotIn('root',self.run_case(old=dict(self.old,proof=[proof]),
                                                  rows=[dict(self.row,**proof)]))
        for i,changed in enumerate(['医疗器械','3'*64,self.ref[:2]+['更改'],'1'*64]):
            v=self.map[self.key].copy()
            v[i]=changed
            self.assertNotIn('root',self.run_case(reviews={self.key:v}))

    def test_missing_or_invalid_public_reference(self):
        for ref in [None, [], ['', 'page', 'topic'], [self.p['url'], 'page', 'topic']]:
            pin = pe.sector_review_key(self.key,self.name,self.legal,'芯片设计',self.p,self.h,ref)
            mapping = {self.key:['芯片设计',self.h,ref,pin]}
            self.assertNotIn('root',self.run_case(reviews=mapping))

    def test_current_label_takes_precedence(self):
        d=self.run_case(rows=[self.row,dict(self.row,provider='direct',label='医疗器械')])
        self.assertEqual(d['root'],'health')

    def test_public_statement_requires_exact_sector_proof(self):
        import company_enrichment as m
        k=self.key
        d=self.run_case()
        entry=dict(name=self.name,legal=self.legal,url=self.ref[0],hash='a'*64,
                   sectorPin=self.map[k][-1],title='模拟与嵌入式芯片设计企业')
        c=dict(companyId=k,id=k,name=self.name,rootId='unknown',status='fetch_error')
        task=dict(active=True,company=c,result=c,status='fetch_error')
        row=dict(name=self.name,registeredName=self.legal,classification=c,primaryId=d['root'],profileEvidence=d)
        with patch.object(m,'public_statements',return_value={k:entry}),patch.object(Path,'read_bytes',return_value=json.dumps(self.map).encode()):
            check=lambda r,t,v:m.bound_public_statement(k,r,t,v)
            self.assertEqual(check(row,task,d)['title'],entry['title'])
            for field in ('name','legal','root','label','proof'):
                self.assertIsNone(check(row,task,dict(d,**{field:None})))
            for change in [dict(primaryId='other'),dict(registeredName='其他有限公司'),dict(namesakes=True),
                           dict(classification=dict(c,rootId='other')),dict(classification=dict(c,status='source_conflict'))]:
                self.assertIsNone(check(row|change,task,d))
            self.assertIsNone(check(row,task|dict(profileHolds=['conflict']),d))
            self.assertIsNone(check(row,task|dict(result=c|dict(products=['x'])),d))
            entry['sectorPin']='b'*64
            self.assertIsNone(check(row,task,d))

    def test_queued_only_after_exact_projection(self):
        import company_enrichment as m
        k=self.key
        d=self.run_case()
        e=dict(name=self.name,legal=self.legal,url=self.ref[0],hash='c'*64,
               sectorPin=self.map[k][-1],title='模拟与嵌入式芯片设计企业')
        c=dict(companyId=k,id=k,name=self.name,rootId=d['root'])
        q=dict(c,status='queued',reason='资料或分类规则更新，等待核查')
        task=dict(active=True,company=c,result=q,status='queued')
        row=dict(name=self.name,registeredName=self.legal,classification=q,primaryId=d['root'],profileEvidence=d)
        with patch.object(m,'public_statements',return_value={k:e}),patch.object(Path,'read_bytes',return_value=json.dumps(self.map).encode()):
            self.assertTrue(m.bound_public_statement(k,row,task,d))
            for change in [dict(reason='其他'),dict(rootId='unknown'),dict(evidence=['new']),dict(products=['x'])]:
                self.assertIsNone(m.bound_public_statement(k,row,task|dict(result=q|change),d))

    def test_empty_unassigned_product_requires_exact_archive_and_support(self):
        import company_enrichment as m
        import hashlib
        k=self.key
        d=self.run_case()
        title=self.ref[2]='模拟与嵌入式芯片设计企业'
        self.ref[1]='公开原文 SHA256 '+'a'*64
        pin=pe.sector_review_key(k,self.name,self.legal,'芯片设计',self.p,self.h,self.ref)
        self.map[k][-1]=pin
        url=self.ref[0]
        e=dict(name=self.name,legal=self.legal,url=url,hash=hashlib.sha256(title.encode()).hexdigest(),
               sectorPin=pin,title=title,originalHash='a'*64,support=[dict(url=url,sha256='a'*64)])
        c=dict(companyId=k,id=k,name=self.name,rootId='unknown')
        q=dict(c,status='queued',reason='资料或分类规则更新，等待核查')
        task=dict(active=True,company=c,result=q,status='queued')
        current=dict(q,inputFingerprint='',reason='资料或分类规则更新，等待本地规则核查。')
        row=dict(name=self.name,registeredName=self.legal,classification=current,primaryId=d['root'],profileEvidence=d)
        with patch.object(m,'public_statements',return_value={k:e}),patch.object(Path,'read_bytes',return_value=json.dumps(self.map).encode()):
            self.assertTrue(m.bound_public_statement(k,row,task,d))
            for field in ['identityWarning','legalCandidates','namesakes','redirect','sourceAssessments','verifiedAt','inputFingerprint','products','evidence']:
                self.assertFalse(m.bound_public_statement(k,dict(row,classification=current|{field:'x'}),task,d))
            e['support']=[]
            self.assertFalse(m.bound_public_statement(k,row,task,d))
