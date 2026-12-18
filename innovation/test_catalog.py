import unittest,json
from collect import CAT, merge,row,ces_page,CES,URLS
class Discovery(unittest.TestCase):
    def test_snapshot(self):
        d=json.loads(CAT.read_text())
        ps=d['products']
        self.assertEqual(len(ps),len(set(p['id'] for p in ps)))
        signals=[s for p in ps for s in p['signals']]
        self.assertEqual(len(signals),len(set(s['url'] for s in signals)))
        for src in URLS:
            self.assertEqual(sum(s['source']==src for s in signals),d['sources'][src]['count'])
        for s in signals:
            self.assertTrue(s['url'].startswith('https://'))
            if s['source']=='CES':
                self.assertTrue(s['awards'] and s['tags'] and s['company'])
                self.assertTrue(s['url'].startswith(CES))
        self.assertEqual(d['sources']['CES']['count'],d['sources']['CES']['total'])
    def test_merge(self):
        a=row('CES','New device',CES+'a/','Studio')
        b=row('CES','New device',CES+'b/','Studio')
        c=row('CES','New device',CES+'c/','Other')
        products=merge([a,a,b,c],[])
        self.assertEqual([len(p['signals']) for p in products],[2,1])
        self.assertEqual(merge([a,b,c],products),products)
    def test_bad_source(self):
        with self.assertRaises(ValueError):row('CES','Test','javascript:alert(1)')
        with self.assertRaises(ValueError):ces_page('1 - 16 of 353 items<p data-pagination-pages="23"></p>')
