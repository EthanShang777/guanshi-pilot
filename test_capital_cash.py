import json
import tempfile
import unittest
from pathlib import Path
from capital_cash import calculate, publish_cash


def entry(role, amount, key=None, **other):
    return dict(role=role, amount=amount, economicId=key or role, label=role, source='fixture', **other)


def fixture(*rows, **other):
    return dict(kind='fund', id='isolated-fixture', currency='CNY', asOf='2026-06-30', name='隔离单元测试',
                sources=[dict(id='fixture',url='https://example.invalid/illustrative')],entries=list(rows),**other)


class CashTest(unittest.TestCase):
    def test_cash_and_difference_are_distinct(self):
        base=fixture(entry('capitalReceived',100),entry('capitalPaid',110))
        self.assertEqual(calculate(base)['label'],'公开记录差额')
        self.assertEqual(calculate(base)['value'],-1000)
        base['cumulativeComplete']=True
        self.assertEqual(calculate(base)['label'],'实到账减实付差额')
        base['entries']+= [entry('opening',10),entry('operating',-5),entry('investing',-105),entry('financing',105),entry('fx',1)]
        base.update(periodStart='2026-01-01',flowsComplete=True,reportedClosing='6')
        self.assertEqual(calculate(base)['value'],600)
        self.assertEqual(calculate(base)['level'],'cash')
        base['reportedClosing']=7
        with self.assertRaises(ValueError):calculate(base)

    def test_equivalent_overlapping_commitments_and_included_costs_only_once(self):
        base=fixture(entry('unrestricted',80),entry('uncalledCommitment',65,'capital-call'),
                     entry('payable',65,'capital-call'),entry('reserve',20),entry('payable',10,'debt'),
                     obligationsComplete=True,clearances={'purpose':'限定项目','budget':'已批','authority':'授权书'})
        self.assertEqual(calculate(base)['value'],-1500)
        base['clearances'].pop('budget')
        self.assertEqual(calculate(base)['level'],'unknown')
        inputs=fixture(entry('opening',100),entry('operating',0),entry('investing',-60,'investment'),
                       entry('investing',-5,'fee',coveredBy='investment'),entry('financing',0),entry('fx',0),
                       flowsComplete=True,periodStart='2026-01-01')
        self.assertEqual(calculate(inputs)['value'],4000)
        inputs['entries'][3]['amount']=-65
        with self.assertRaises(ValueError):calculate(inputs)

    def test_real_source_boundaries_and_publication(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)
            publish_cash(Path(__file__).parent,out)
            records=json.loads((out/'records/capital-cash.json').read_text())
        by_id={r['id']:r for r in records}
        self.assertNotIn('isolated-fixture',by_id)
        keli=by_id['4229f74b388c52f11eb53879']
        self.assertEqual((keli['level'],keli['currency'],keli['value']),('cash','CNY',718868298))
        self.assertEqual(by_id['226c19cb0200e58250143238']['value'],131316000000)
        self.assertIsNone(by_id['75c7f6e9f01640f3ccbb4724']['value'])

    def test_scope_unknown_and_unrealized_items(self):
        for wrong in [{'currency':'USD'},{'asOf':'2026-06-29'},{'id':'another'},{'kind':'institution'}]:
            with self.assertRaises(ValueError):calculate(fixture(entry('capitalReceived',100),entry('capitalPaid',1,**wrong)))
        for bad in [entry('capitalPaid',None),entry('target',100),entry('budget',100),entry('planned',100)]:
            self.assertIsNone(calculate(fixture(entry('capitalReceived',20),bad))['value'])
        empty=fixture(entry('opening',0),entry('operating',None),entry('investing',0),entry('fx',0),entry('financing',0),
                      flowsComplete=True,periodStart='2026-01-01')
        self.assertIsNone(calculate(empty)['value'])


if __name__=='__main__':
    unittest.main()
