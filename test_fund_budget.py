import copy
import json
import tempfile
import unittest
from pathlib import Path
from capital_cash import BUDGET_ITEMS, fund_budget, project_budget
from capital_work import publish

MILLION=1_000_000

def fixture():
    rows=[]
    def add(role,n,**extra):
        rows.append(dict(role=role,economicId=role,amount=n*MILLION,source='agreement',**extra))
    add('unrestricted',20)
    eligible=dict(newInvestmentEligible=True,availableBy='2026-11-15')
    add('callable',60,trancheId='uncalled',**eligible)
    add('receivable',10,trancheId='called',low=0,high=10*MILLION,assumption='本期可回收零至全部已调用款',**eligible)
    for role,n in [('investmentPayable',25),('followOn',15),('futureCosts',10),('debtService',5),('principalPaid',40),('feePaid',2),('distributionReceived',3)]:add(role,n)
    return dict(kind='fund',id='fixture',currency='CNY',asOf='2026-10-31',budgetThrough='2026-12-31',
        sources=[dict(id='agreement',url='https://example.invalid/isolated')],entries=rows,completeRoles=list(BUDGET_ITEMS),
        clearances=dict(investmentPeriod='agreement',purpose='agreement',callRestrictions='agreement'))

class TestBudget(unittest.TestCase):
    def test_requested_range_and_reimport(self):
        s=fixture();s['entries'].append(copy.deepcopy(s['entries'][2]))
        b=project_budget('fixture',s)
        self.assertEqual((b['low'],b['high'],b['status']),(25*MILLION*100,35*MILLION*100,'range'))
        s['entries']=[r for r in s['entries'] if r['role']!='debtService']
        b=project_budget('fixture',s);self.assertIsNone(b['high']);self.assertIn('偿付计划',' '.join(b['missing']))

    def test_scope_conflicts_and_negative(self):
        for change in [dict(currency='USD'),dict(id='other'),dict(asOf='2026-10-30'),dict(budgetThrough='2027-12-31')]:
            s=fixture();s['entries'][0].update(change)
            self.assertEqual(project_budget('fixture',s)['status'],'conflict')
        s=fixture();s['entries'][3]['amount']=100*MILLION
        self.assertLess(project_budget('fixture',s)['high'],0)
        s=fixture();s['entries'][2]['trancheId']='uncalled'
        self.assertEqual(project_budget('fixture',s)['status'],'conflict')

    def test_overlap_and_recovery_limit(self):
        s=fixture();s['entries'][4]['coveredBy']='investmentPayable'
        self.assertEqual(project_budget('fixture',s)['low'],40*MILLION*100)
        s['entries'][4]['overlapAmount']=5*MILLION
        self.assertEqual(project_budget('fixture',s)['low'],30*MILLION*100)
        s=fixture();s['entries'][2]['high']=11*MILLION
        self.assertEqual(project_budget('fixture',s)['status'],'conflict')
        s=fixture();s['entries'][2]['availableBy']='2027-01-01'
        self.assertIsNone(project_budget('fixture',s)['high'])

    def test_engine_enters_published_fund_path(self):
        v=dict(sizeCny=None,capitalBasis='目标规模',source={'date':'2026-10-31','url':'https://example.invalid/s'})
        b=fund_budget('fixture',dict(versions=[v],statusFacts=[]),dict(budget=fixture()))
        self.assertEqual(b['low'],25*MILLION*100)

    def test_real_fund_and_roles_share_chronology(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);index=publish(out);root=out/'records'
            coverage=json.loads((root/'capital-budget-coverage.json').read_text())
            self.assertEqual(coverage['funds'],sum(r['kind']=='fund' for r in index))
            fid='3bf505e036211f6573c0f638'
            fund=json.loads((root/'capital-fund-3b.json').read_text())[fid]
            status=fund['statusFacts'][0]
            self.assertEqual((status['date'],status['asOf'],status['amount']),('2026-08-31','2026-10-29',10000000))
            self.assertIsNone(fund['budget']['high'])
            self.assertNotIn('example.invalid',json.dumps(fund))
