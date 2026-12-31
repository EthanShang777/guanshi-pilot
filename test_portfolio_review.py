import unittest
from copy import deepcopy
from portfolio_review import review


class Reconcile(unittest.TestCase):
    def setUp(self):
        self.rows = {key: dict(name=name, events=[['deal.html?id='+key*24, '2011-12-01',
                    'B轮', '3250万欧元', [], []]]) for key,name in
                    [('a','arGEN-X'), ('b','Argenx'), ('c','ARGENX SE')]}

    def test_find_all_without_merging(self):
        rows = deepcopy(self.rows)
        result = review(rows, {}, {'i': ('investor', ['a','b','c'])})
        self.assertEqual(self.rows, rows)
        self.assertEqual(result['exactPairs'], 1)
        self.assertEqual(result['pairs'][0]['sharedInvestors'], ['i'])
        self.assertEqual(len(result['financing'][0]['members']), 3)
        self.assertEqual(result['financing'][0]['status'], 'review_only')
        p = result['financing'][0]['members'][0]['pin']
        for field in (4,5,6):
            rows = deepcopy(self.rows)
            rows['a']['events'][0].insert(field, ['changed'])
            self.assertNotEqual(p, review(rows, {}, {})['financing'][0]['members'][0]['pin'])

    def test_distinguish_missing_amount_and_shared_event(self):
        a,b = [self.rows[k]['events'][0] for k in 'ab']
        a[3] = b[3] = '未披露'
        self.assertFalse(review(self.rows, {}, {})['financing'])
        a[3] = b[3] = '数百万人民币'
        self.assertEqual(review(self.rows, {}, {})['exactPairs'], 1)
        b[0] = a[0]
        self.assertFalse(review(self.rows, {}, {})['financing'])
