import copy
import unittest

from profile_batch import offering_pin, refine_offerings, offering_path
from industry_v2 import resolve


class OfferingTest(unittest.TestCase):
    def setUp(self):
        quote='定制复合酱料包: 从风味研发到定制化酱料包、物流运输配送'
        legal='测试调味食品股份有限公司'
        self.names={'id':dict(name='测试',registeredName=legal,sources=['https://example.org/stock'])}
        self.raw='酱油及复合调味品'
        self.inv={'id':dict(name='测试',rootId='agriculture-food',originalDirection=self.raw)}
        product=dict(id='p',rootId='logistics',group='运输与履约',direction='物流运输',
                     factsVerified=True,pathVerified=True,scenarios=['物流'],description=quote,
                     evidenceRefs=['e'],factQuotes=[quote])
        doc=dict(id='e',sourceKind='official_product',subjectQuote=legal,quote=quote,
                 contentHash='a'*64,url='https://example.org/product')
        self.row=dict(companyId='id',name='测试',rootId='agriculture-food',status='verified',
                      evidence=[doc],products=[product],inputFingerprint='b'*64)
        self.pins={'id':offering_pin('id',self.row,legal,self.raw)}

    def project(self,blocked=()):
        value={'companies':{'id':self.row}}
        refine_offerings(value,self.inv,blocked,self.pins,self.names)
        return value['companies']['id']

    def test_delivery_is_not_the_offering(self):
        old=copy.deepcopy(self.row)
        self.assertIs(self.project({'id'}),self.row)
        r=self.project()
        self.assertEqual(old,self.row)
        self.assertEqual(old['evidence'],r['evidence'])
        p=r['products'][0]
        self.assertEqual((p['id'],p['direction'],p['scenarios']),('p','复合调味品',[]))
        self.assertEqual(resolve('id','测试',r['rootId'],self.raw,[(p['group'],p['direction'])])[:3],
                         ('agriculture-food','食品加工与原料','复合调味品'))

    def test_no_upgrade_after_changes_or_uncertainty(self):
        for f,x in [('usingLastVerified',True),('status','identity_conflict'),('inputFingerprint','z')]:
            with self.subTest(f=f):
                old = self.row.copy()
                self.row[f]=x
                self.assertIs(self.project(),self.row)
                self.row=old
        self.row['evidence'][0]['contentHash']='c'*64
        self.assertIs(self.project(),self.row)

    def test_named_power_device_vs_generic_material(self):
        p=dict(rootId='chips-computing',group='设备与材料',direction='半导体材料',
               description='SiC MOSFETs 第三代半导体材料功率器件是高性能功率器件',
               productName='SiC MOSFETs')
        self.assertEqual(offering_path(p,'chips-computing','芯片半导体')[-1],'功率器件')
        p['productName']=''
        self.assertIsNone(offering_path(p,'chips-computing','芯片半导体'))
