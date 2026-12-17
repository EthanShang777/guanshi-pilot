import unittest
from company_enrichment import evidence, relations, clean


class Projection(unittest.TestCase):
    def setUp(self):
        self.url='https://m.pedaily.cn/vc/company/706042.html'
        self.row={'name':'泽攸仪器','registeredName':'测试仪器有限公司'}
        self.fact=dict(url=self.url,headline='台式扫描电子显微镜制造商',objects=['设计','制造'],row='b'*64)
        self.check=dict(id='k',legal=self.row['registeredName'],fact=self.fact)
        self.state=dict(companies={},primaryReviewPending=[],profileChecks={self.url:self.check},
                        subsectorChecks={},issuerChecks={})

    def result(self):
        return list(evidence(self.state,{'k':self.row}))

    def test_legal_and_source(self):
        self.assertEqual(self.result()[0][1],'headline')
        self.assertFalse(self.result()[0][2]['terms'])
        self.check['legal']='另一主体'
        self.assertEqual(self.result(),[])
        self.check['legal']=self.row['registeredName']
        self.fact['url']='https://example.org/'
        self.assertEqual(self.result(),[])

    def test_withhold(self):
        self.state['primaryReviewPending']=['k']
        self.assertEqual(self.result()[0][1: ],('pending',None))
        self.row['classification']={'status':'identity_conflict'}
        self.assertEqual(self.result()[0][1: ],('identity',None))

    def test_fragments(self):
        for term in ['销售','制造','销售业务的中国公司','销售服务等于一体的专业通用飞机制造业务','联系电话13000000000','打造*影响力的读书自媒体平台']:
            self.assertFalse(clean(term))
        self.assertTrue(clean('线性驱动系统'))

    def test_reverse_and_multiple(self):
        a,b=['institution.html?id='+x*24 for x in 'ab']
        data={a:dict(name='主体',relatedInstitutions=[['机构',b,'来源','管理或品牌关系']]),b:dict(name='机构')}
        self.assertFalse(relations(data)[0])
        data[b]['relatedInstitutions']=[['主体',a,'来源','关联投资主体']]
        self.assertEqual(relations(data)[0],{a:['主体','机构',b]})
        data[a]['relatedInstitutions'].append(['另一机构','other','来源','管理或品牌关系'])
        self.assertEqual(relations(data),({},{a}))
