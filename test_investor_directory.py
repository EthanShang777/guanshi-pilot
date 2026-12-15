from datetime import date
import json
from pathlib import Path
import unittest
from investor_directory import phase, cases, labels, currencies, pulse


class DirectoryTests(unittest.TestCase):
    def test_priced_round_variants(self):
        for group, variants in enumerate([
            ['战略轮', '股权转让', '未披露', 'IPO', '新一轮融资', '债权融资', 'A轮及B轮', '战略融资', None],
            ['Seed', 'pre-seed轮', '种子前轮', '种子轮', '天使++轮', 'Pre-A+轮', 'Series A', 'Ａ1轮'],
            ['Pre-B轮', 'B+轮', 'Series C2', 'C++轮'],
            ['Pre-D轮', 'E轮', 'Series H', 'pre IPO'],
        ]):
            for name in variants:
                self.assertEqual(phase(name),group,name)

    def test_only_direct_unique_participations(self):
        e=['deal.html?id=1','样例','2026-10-11','天使轮','美元','医疗','','company.html?id=a',[]]
        e2=['deal.html?id=2',*e[1:]]
        self.assertEqual(cases([e,e,e2,e[:3]+['股权转让']+e[4:]]),[e,e2])
        self.assertEqual(cases([e[:3]+['股权转让']+e[4:]]),[])

    def test_fund_currencies_and_lp_boundaries(self):
        index=[dict(kind='fund',id=k,currency=c,name='基金'+k,managerId='m',href='capital.html?id='+k)
               for k,c in [('a','USD'),('b','CNY'),('c','')]]
        index.append(dict(kind='lp',id='l',currency='USD',managerId='m'))
        mapping=currencies(index)
        self.assertEqual(set(mapping),{'a','b','m'})
        self.assertEqual(set(mapping['m']),{'rmb','usd'})
        self.assertEqual(set(mapping['b']),{'rmb'})
        self.assertEqual(labels('飞驰资本',4,[],{})[0],[])
        self.assertEqual(labels('美元机构',4,[],{})[0],[])
        self.assertEqual(labels('某超一线美元基金',4,[],{})[0],[])
        self.assertEqual(labels('某中国资本',4,[],{})[0],[])
        for name in ('某国际战投','头部互联网战投','知名产业战投','未具名国有资本','多家国资'):
            self.assertEqual(labels(name,4,[],{})[0],[])
        self.assertEqual(labels('测试产投',4,[['state','公开资料','https://example.org/']],mapping['m'])[0],
                         ['industrial','rmb','state','usd'])
        self.assertEqual(labels('上汽美元基金',4,[],{})[0],['usd'])

    def test_adjacent_periods_with_no_overlap(self):
        def row(id,d,c='a'):
            return [id,'样本',d,'天使轮','未披露','',[],[],c,'topic']
        data=pulse([row('1','2026-12-15'),row('1','2026-12-15'),row('2','2026-11-16'),
                    row('3','2026-11-15'),row('4','2026-10-17'),row('5','2026-10-16'),
                    row('6','2026-12'),row('7','2026-12-16')],date(2026,12,15))
        self.assertEqual((data['count'],data['previous'],data['companies']),(2,2,1))
        self.assertEqual([d[0] for d in data['latest']],['1','2'])

    def test_editorial_sources(self):
        records=json.loads(Path('institution-sources.json').read_bytes())
        for name,entries in records.items():
            tags,evidence=labels(name,4,entries,{})
            self.assertTrue(tags and evidence)
            self.assertTrue(all(label and (not url or url.startswith('https://')) for label,url in evidence))
        with self.assertRaises(ValueError):
            labels('误配',4,[['usd','错误','javascript:bad']],{})

    def test_refresh_removes_all_prior_versions_only(self):
        from institution_views import remove_view_assets
        keep='<link rel="stylesheet" href="investor-directory.css?v=a3">'
        html=keep+'<link rel="stylesheet" href="institution-views.css">'
        html+='<link rel="stylesheet" href="institution-views.css?v=home22">'*6
        html+='<script defer src="institution-views.js?v=abc"></script><script src="sector-filter.js?v=1"></script>'
        self.assertEqual(remove_view_assets(html),keep)
        self.assertEqual(remove_view_assets(keep),keep)
