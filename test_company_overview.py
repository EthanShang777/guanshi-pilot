import unittest
from company_overview import project

A, B, C = ('institution.html?id='+ch*24 for ch in 'abc')


def event(key, day, *parties):
    return ['deal.html?id='+key, day, 'A轮', '约一亿元', parties]


class CompanyOverviewTests(unittest.TestCase):
    def build(self, second='控制器', group='控制与感知'):
        rows = {
            'x': {'name': '甲', 'events': [event('x1', '2024', ('甲投资', A), ('员工', B)),
                                        event('x2', '2026', ('新投资方', C))]},
            'y': {'name': '乙', 'events': [event('y1', '', ('同名基金', A)),
                                        event('y2', '2025-08', ('员工', B), ('甲投资', C))]},
            'z': {'name': '丙', 'events': []},
        }
        paths = {'x': ['r', '机器人', '控制与感知', '控制器'],
                 'y': ['r', '机器人', group, second],
                 'z': ['unknown', '待归类', '待细分', '']}
        eligible = {'x': {'x1'}, 'y': {'y1', 'y2'}, 'z': set()}
        return dict(project(rows, paths, eligible, {}, {'deal.html?id=x2': '投后约十亿元'}, {}))

    def test_exact_matches_use_ids_and_preserve_amounts(self):
        data = self.build()
        self.assertTrue(data['x']['exact'])
        peer, = data['x']['peers']
        self.assertEqual(peer['common'], ['同名基金'])
        self.assertEqual(peer['last'][1:4], ['2025-08', 'A轮', '约一亿元'])
        self.assertEqual(data['x']['events'], ['x1'])
        self.assertEqual(data['x']['values'], {'deal.html?id=x2': '投后约十亿元'})
        self.assertEqual(data['z'], {'events': []})

    def test_same_product_line_only_is_not_exact(self):
        data = self.build(second='导航')
        self.assertFalse(data['x']['exact'])
        self.assertEqual(data['x']['peers'][0]['direction'], '导航')

    def test_portfolio_does_not_imply_same_product(self):
        data = self.build(group='其他产品线')
        self.assertNotIn('peers', data['x'])
        self.assertNotIn('portfolio', data['x'])  # Shared investment lacks a date.
        self.assertEqual(data['y']['portfolio'][0][2], 'x')

    def test_unknown_groups_never_match(self):
        data = self.build(second='', group='待细分')
        self.assertNotIn('peers', data['y'])
        self.assertNotIn('peers', data['z'])
