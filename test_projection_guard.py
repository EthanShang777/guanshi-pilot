import unittest
from history_projection_guard import backlinks,registry_fields
class ProjectionTests(unittest.TestCase):
    def test_backlinks(self):
        links={'deal.html?id=one','deal.html?id=two'}
        a=['deal.html?id=one','公司','2024-01-01','B轮','2亿']
        b=['deal.html?id=other','公司','2019-01-01','A轮','1亿']
        base=dict(name='某资本',events=[a,b])
        pin=backlinks(base,links)
        self.assertTrue(pin)
        self.assertEqual(pin,backlinks(dict(base,events=[a]),links))
        for changes in [dict(name='另一家'),dict(redirect=True),dict(events=[b]),dict(events=[a,a]),dict(events=[a[:-1]+['3亿']])]:
            self.assertNotEqual(pin,backlinks(base|changes,links))
    def test_registry(self):
        r=dict(country='中国',location='中国',amount='3亿')
        self.assertEqual(registry_fields(r,'deal','中国'),dict(country='',location='',amount='3亿'))
        self.assertFalse(registry_fields(r|dict(location='苏州'),'deal','中国'))
        self.assertFalse(registry_fields(r|dict(country='美国'),'deal','中国'))

    def test_classification_requires_exact_source_and_unchanged_base(self):
        from history_projection_guard import classification_delta, digest
        base = dict(name='甲', events=[['deal', 'A轮']], portfolioDisclosures=[])
        status = dict(companyId='a', name='甲', status='identity_conflict', products=[], evidence=[])
        row = dict(base, classification=status)
        check = lambda item, source: classification_delta(item,'a',digest(base),{'a':source})
        self.assertTrue(check(row,status))
        self.assertFalse(check(row,dict(status,attempts=2)))
        for fields in [dict(events=[]), dict(portfolioDisclosures=['new']),dict(name='乙'),dict(redirect='b')]:
            self.assertFalse(check(row|fields,status))
        for fields in [dict(companyId='b'),dict(verifiedAt='today'),dict(products=['x']),
                       dict(evidence=['x']),dict(status='verified'),dict(usingLastVerified=True)]:
            self.assertFalse(check(dict(row,classification=status|fields),status|fields))
