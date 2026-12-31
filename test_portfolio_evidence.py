import json
import sqlite3
import unittest
from portfolio_evidence import entries, page, refresh


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.key='b'*24
        self.urls=['https://source.example/products?id='+str(i) for i in range(2)]

    def record(self,h='1',name='company',legal='owner',warning=False):
        row=dict(name=name,registeredName=legal,nameSources=self.urls*2+['https://qcc.com/item'])
        fact=dict(url=self.urls[0],contentHash=h*64)
        task=dict(result=dict(companyId=self.key,name=name,evidence=[fact],identityWarning=warning))
        flags,pages=entries(self.key,row,{},None,{},dict(companies={self.key:task}),[])
        return self.key,name,legal,flags,pages

    def test_pages_and_changed_inputs(self):
        def update(x,v=1):
            stats=refresh(self.db,'123',[x],v)
            self.assertEqual(stats['pages'],2)
            row=json.loads(self.db.execute('SELECT result FROM inventory').fetchone()[0])
            self.assertEqual(sum(not f['cacheKey'] for f in row['facts']),2)
            return next(f['cacheKey'] for f in row['facts'] if f['cacheKey'])
        key=update(self.record())
        self.assertEqual(refresh(self.db,'124',[self.record()])['unchanged'],1)
        for fields in (dict(h='2'),dict(name='alias'),dict(legal='another'),dict(warning=True)):
            self.assertNotEqual(update(self.record(**fields)),key)
        self.assertNotEqual(update(self.record(),2),key)
        with self.assertRaises(ValueError):
            refresh(self.db,'125',[self.record(),self.record()])
        self.assertEqual(self.db.execute('SELECT version FROM receipt').fetchone(),(2,))

    def test_registry_and_credential_links_do_not_enter_inventory(self):
        for url in ['https://qccdata.qichacha.com/r.pdf','https://qcc.cn/a',
                    'https://m.shuidi.cn/','https://a:b@example.com','https://site.test/?token=1']:
            self.assertIsNone(page(url))
        self.assertEqual(page(self.urls[0]),self.urls[0])
