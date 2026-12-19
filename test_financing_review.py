import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from financing_review import audit, money, nearby, project_reviews, signals
from record_identity import stable_id


class FinancingReviewTests(unittest.TestCase):
    def test_exact_prices_do_not_mix_units_or_currencies(self):
        self.assertEqual(money('2亿人民币'),money('20,000万元'))
        self.assertEqual(money('1,000万美元'),('USD',1000000000))
        self.assertNotEqual(money('1万美元'),money('1万人民币'))
        for label in ['数千万元','约1000万元','超1亿','1200万欧元','2000元（多轮）',None]:
            self.assertIsNone(money(label))

    def test_one_party_and_total_are_not_automatically_interchangeable(self):
        d = dict(stage='B轮', investors=['管理人','载体'],amount='100万元',
                 partyAllocations=[dict(amountFen=100000000,basis='实际出资')])
        self.assertIn('single_party_total',set(signals(d)))
        self.assertFalse(set(signals(dict(d,investors=['载体']))))
        self.assertFalse(set(signals(dict(d,amount='100万美元'))))
        d['partyAllocations'].append(dict(amountFen=2300,basis='认购金额'))
        self.assertIn('allocations_exceed_total',set(signals(d)))

    def test_mixed_rounds_and_conflicting_investors_are_leads_only(self):
        a=('a','甲','2022-01-01','A轮','一千万',['基金'],'c',True)
        b=('b','甲','2022-01-01','B轮','一千万',['基金'],'c',True)
        c=('c','甲','2022-01-01','A轮','未披露',['另一家'],'c',True)
        result=set(nearby([a,b,c]))
        self.assertIn(('round_conflict','a','b'),result)
        self.assertIn(('investor_conflict','a','c'),result)
        self.assertEqual(result,set(nearby([c,b,a])))

    def test_projection_rejects_drift_without_changing_input(self):
        rows={k:dict(event_id=k, company_id='c',date='2020-01-01',round='B轮',
                     amount='1亿元',investors_json='[{"name":"甲"}]',sources_json='[]') for k in 'ab'}
        pins=[dict(id=stable_id('event',k),signature=['2020-01-01','B轮','1亿元'],investors=['甲']) for k in 'ab']
        rule=dict(owner=stable_id('company','c'), reports=pins, reason='公告', sources=['https://example.com/a'],
                  fields=dict(round='股权转让'))
        for bad in [dict(amount='2亿元'),dict(company_id='different'),dict(investors_json='[]'),dict(round='A轮')]:
            candidate=dict(rows,b=dict(rows['b'],**bad))
            with self.assertRaises(ValueError):
                project_reviews(candidate,[rule])
            self.assertEqual(len(candidate),2)
        with self.assertRaises(ValueError):
            project_reviews(dict(rows),[rule,rule])
        with self.assertRaises(ValueError):
            project_reviews({'a':rows['a']},[rule])
        candidate=dict(rows)
        self.assertEqual(project_reviews(candidate,[rule]),{pins[1]['id']:pins[0]['id']})
        self.assertEqual(candidate['a']['observations'],list(rows.values()))
        self.assertEqual(rows['a']['round'],'B轮')

    def test_publication_rejects_old_stock_as_new_funding(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            def save(stem,data):
                (root/(stem+'.json')).write_text(json.dumps(data))
            save('manifest',dict(years=['2024']))
            save('identity',dict(deal={}))
            row=['ab','甲',[],'2024-01-01','','B轮','100万元',['甲基金'],'','','','company.html?id=c']
            save('search-2024',[row])
            d=dict(key='ab',company='甲',day=row[3],stage=row[5],amount=row[6],investors=row[7],
                   parties=[['甲基金','x']],companyHref=row[11],
                   partyAllocations=[dict(basis='转让对价',amountFen=100000000)])
            save('deal-ab',{'ab':d})
            self.assertIn(('transfer_as_funding','ab'),audit(root,{})['errors'])
            for stage in ('股权转让','多轮汇总','资产作价'):
                d['stage']=stage
                save('deal-ab',{'ab':d})
                self.assertIn(('wrong_scope','ab'),audit(root,{})['errors'])
            save('search-2024',[])
            self.assertFalse(audit(root,{})['errors'])
            self.assertEqual(audit(root,{})['indexed'],0)
