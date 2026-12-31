import json
import unittest
from hashlib import sha256

from original_audit import audit


class ExcerptAudit(unittest.TestCase):
    def setUp(self):
        self.parts = [{'page':3,'context':'甲科技有限公司主营设备维修'},
                      {'page':5,'context':'自动化设备'}]
        self.doc = {'companies':['id'], 'digest':'a'*64,'reviews':{'id':self.parts}}
        self.page = 'https://example.org/filing.pdf'
        self.ref = {'url':self.page,'pages':[3,5],'digest':'a'*64,
                    'context':sha256(json.dumps(self.parts,ensure_ascii=False,sort_keys=True).encode()).hexdigest()}
        self.input = {'1':{'requested':['id'],'documents':{self.page:self.doc}}}
        self.item = {'legal':'甲科技有限公司','references':[self.ref],'run':'1','pin':'b'*64}
        self.data = {'originalReviews':{'id':self.item}}

    def test_same_pdf_wrong_page_other_entity_or_mutated_context(self):
        self.assertEqual(audit(self.data,self.input)['id']['references'],1)
        self.ref['pages'] = [3]
        with self.assertRaises(ValueError):
            audit(self.data,self.input)
        self.ref['pages'] = [3,5]
        self.item['legal'] = '乙科技有限公司'
        with self.assertRaises(ValueError):
            audit(self.data,self.input)
        self.item['legal'] = '甲科技有限公司'
        self.parts[1]['context'] = '其他产品'
        with self.assertRaises(ValueError):
            audit(self.data,self.input)

    def test_issuer_binding_field_revision_and_product_direction(self):
        row = {'field':'精密设备研发及生产','products':'精密机床'}
        self.doc['reviews']['id'] = row
        self.input['1']['documents'] = {'https://basic.10jqka.com.cn/600001/company.html':self.doc}
        item = dict(code='600001',digest=self.doc['digest'],run='1',title='研发生产精密机床',
                    direction='精密机床',pin='c'*64,
                    fieldPin=sha256(json.dumps(list(row.values()),ensure_ascii=False).encode()).hexdigest())
        data = {'pairedReviews':{'id':item}}
        self.assertIn('id',audit(data,self.input))
        item['direction'] = '机器人'
        with self.assertRaises(ValueError):
            audit(data,self.input)
        item['direction'] = '精密机床'
        row['field'] += '及销售'
        with self.assertRaises(ValueError):
            audit(data,self.input)
        row['field'] = '精密设备研发及生产'
        self.doc['companies'] = ['other']
        with self.assertRaises(ValueError):
            audit(data,self.input)
