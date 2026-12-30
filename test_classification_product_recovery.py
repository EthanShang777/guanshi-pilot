"""Offline contract tests, synthetic data only."""
import hashlib
import unittest
from unittest.mock import patch
import classification_product_recovery as r

HOST='https://example.org/'
URL=HOST+'product/database/info?p=101'
CO=dict(name='示例企业',registeredName='示例企业有限公司',rootId='software-enterprise')
TITLE='分布式缓存数据库软件 DemoCache'
BODY=TITLE+'\n一款高性能存储数据库，提供分布式存储功能，面向企业级场景。\n申请体验'

def page(u,text,links=()):
    return dict(finalUrl=u,text=text,contentHash=hashlib.sha256(text.encode()).hexdigest(),links=links)

def home(*urls):
    return {HOST:page(HOST,'示例企业有限公司',[dict(url=u,text=TITLE)for u in urls])}

class Recovery(unittest.TestCase):
    def setUp(self):
        for m,name,v in [(r.cw,'source_ownership',dict(kind='official')),(r.cc,'_legal_binding',True),(r.cc,'_official_kind','official')]:
            p=patch.object(m,name,return_value=v)
            p.start()
            self.addCleanup(p.stop)

    def test_detail(self):
        self.assertEqual([p['productName']for p in r.recover(CO,home(URL),{URL:page(URL,BODY)})],['DemoCache'])

    def test_model_explicit(self):
        self.assertEqual(len(list(r.claims(CO,HOST,'示例企业首款基因治疗药物ABC012正式进入临床阶段。'))),1)
        self.assertFalse(list(r.claims(CO,HOST,'关联企业首款基因治疗药物ABC012正式进入临床阶段。')))

    def test_same_product(self):
        s='产品简介\n商标（示例牌胶囊）是示例企业自主研发的产品。示例牌胶囊是获批上市的国产创新药物。'
        self.assertEqual(len(list(r.claims(CO,HOST,s))),1)
        self.assertFalse(list(r.claims(CO,HOST,s.replace('示例牌胶囊是','他牌胶囊是'))))

    def test_origin_and_budget(self):
        other=HOST+'product/cloud'
        self.assertEqual(r.detail_targets(CO,home(HOST+'../product/a',HOST+'product/a#x',URL,other)),[HOST+'product/a',URL])
        self.assertFalse(r.detail_targets(CO,home(URL),{'example.org'}))
        for u in [URL.replace('org','org.test'),URL.replace('https:','http:'),URL+'&redirect=evil',HOST+'product/a/../x']:
            self.assertFalse(r.detail_targets(CO,home(u)))

    def test_no_nav_and_no_external_claims(self):
        for s in [TITLE,TITLE+'\n公司简介',BODY.replace('一款','代理销售一款'),BODY.replace('申请体验','')]:
            self.assertFalse(list(r.recover(CO,home(URL),{URL:page(URL,s)})))
        self.assertFalse(list(r.recover(CO,home(),{URL:page(URL,BODY)})))

    def test_integrity(self):
        p=page(URL,BODY)
        for delta in [dict(contentHash='a'*64),dict(finalUrl=HOST),dict(error='403')]:
            self.assertFalse(list(r.recover(CO,{URL:p|delta},{})))
        for delta in [dict(namesakes=['x']),dict(rootId='health'),dict(registeredName='')]:
            self.assertFalse(list(r.recover(CO|delta,{URL:p},{})))
        with patch.object(r.cc,'_legal_binding',return_value=False):
            self.assertFalse(list(r.recover(CO,{URL:p},{})))

    def test_dedup(self):
        other=HOST+'product/other'
        self.assertEqual(len(list(r.recover(CO,{URL:page(URL,BODY),other:page(other,BODY)},{}))),1)

    def test_kit_requires_detail_and_same_company(self):
        n='TEST自动驾驶开发套件'
        u=HOST+'Product/info_itemid_23.html'
        x=n+'-示例企业\n'+n+'\n获取报价\n软硬件一体化服务\n支持两个平台\n高精地图定位\n自主避障'
        c=CO|dict(rootId='auto-mobility')
        original={HOST:page(HOST,n,[dict(text=n,url=u)])}
        self.assertEqual([p['productName'] for p in r.recover(c,original,{u:page(u,x)})],[n])
        for v in [n,x.replace('示例企业','其他单位'),x.replace('自主避障',''),x.replace('获取报价','客户产品')]:
            self.assertFalse(list(r.recover(c,original,{u:page(u,v)})))

class ReviewOnly(unittest.TestCase):
    def test_candidates_are_private_and_quarantines_excluded(self):
        from profile_batch import recovery_candidates
        import copy
        k='a'*24
        c=dict(CO,companyId=k)
        url=HOST+'products/demo'
        result=dict(status='rule_unmatched',companyId=k,name=c['name'],
                    sourceAssessments=[dict(companyId=k,kind='official',url=url)])
        tasks={k:dict(company=c,status='rule_unmatched',result=result)}
        prior=copy.deepcopy(tasks)
        docs={url:page(url,BODY)}
        with patch.object(r,'owned',return_value=True):
            self.assertEqual(recovery_candidates(tasks,[k],docs)[k][0]['productName'],'DemoCache')
            self.assertEqual(tasks,prior)
            tasks[k]['profileHolds']=['held']
            self.assertFalse(recovery_candidates(tasks,[k],docs))
