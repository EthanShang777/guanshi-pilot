import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from investment_currency import round_currency, payments, signals, fund_evidence
from investor_directory import catalogue, currencies


class InvestmentCurrencyTests(unittest.TestCase):
    def test_money_units(self):
        for code, values in {
            'r': ['人民币1.5亿元', '1.5亿元人民币', '数千万人民币', 'CNY 3,000万元', 'ＲＭＢ 1000万'],
            'u': ['1.5亿美元', '2千万美金', 'USD 20M', 'US$ 3m', 'ＵＳＤ 30,000'],
            'y': ['5000万元', '数亿元', '3,000.50元'],
            '-': ['未披露', '', '数千万', '$3M', '1亿港元', '20万欧元', '5亿日元', '300万加元',
                  '5.2亿韩元（约合400万美元）', '2.83亿美元或等值人民币', '等值人民币100万元的美元',
                  '100万美元及60万元', '1.1亿美元及500万元人民币', '每股1美元', '估值2亿美元',
                  '1亿欧元（1.2亿美元）', '1.5美元/股', '等值600万元人民币', '￥3,000', None],
        }.items():
            for amount in values:
                self.assertEqual(round_currency(amount,'中国'), code, amount)
        for country in ['美国', '中国香港', '']:
            self.assertEqual(round_currency('3000万元',country),'-')

    def test_single_party_only(self):
        source='https://example.org/filing'
        cny=dict(institutionId='one',amountFen=150,basis='认购金额',source=source)
        usd=dict(institutionId='two',amountUsdCents=200,basis='实际出资',source=source)
        rows=payments(dict(partyAllocations=[cny,cny,usd]))
        self.assertEqual(rows,dict(one=('r',150,'认购金额',source),two=('u',200,'实际出资',source)))
        for bad in [dict(cny,basis='转让对价'),dict(usd,amountFen=1),dict(usd,source=''),
                    dict(usd,amountUsdCents=0),dict(cny,amountFen=-1)]:
            self.assertEqual(payments(dict(partyAllocations=[bad])),{})
        self.assertEqual(payments(dict(partyAllocations=[usd,dict(usd,amountUsdCents=3)])),{})
        self.assertEqual(payments(dict(partyAllocations=[usd],allocationConflicts=True)),{})

    def test_do_not_impute_from_round_or_other_parties(self):
        events=[[key,'a','2026-12-01','A轮',amount] for key,amount in
                [('a','100万美元'),('b','1亿元'),('c',''),('d','币种待核')]]
        amounts={'a':('100万美元','u'),'b':('1亿元','y'),'d':('10万美元','u')}
        outlays={('k','a'):('r',111,'实际出资','https://example.org/a'),
                 ('other','b'):('u',77,'认购金额','https://example.org/b')}
        rounds,paid,links=signals(events,'k','合格样例',amounts,outlays)
        self.assertEqual((rounds,paid),('uy--','r---'))
        self.assertEqual(links,{0:['a',*outlays['k','a']]})
        self.assertEqual(signals(events,'other','员工',amounts,outlays),('','',{}))
        self.assertEqual(signals(events,'empty','未具名投资者',amounts,outlays),('','',{}))

    def test_sourced_paid_capital_no_propagation_to_lp_or_prior_manager(self):
        version=dict(fundId='fund',managerId='m',partners=[{'id':'lp'}],
                     publishedStatistics=[dict(paidInCny=500,source='https://example.org/filing',asOf='2025-11-30')])
        index=[dict(kind='fund',id='fund',name='样本',currency='',managerId='m')]
        with TemporaryDirectory() as d:
            path=Path(d)/'capital-fund-00.json'
            def check(item):
                path.write_text(json.dumps(dict(fund=dict(versions=[item]))))
                result=currencies(index)
                fund_evidence(Path(d),index,result)
                return result
            funded=check(version)
            self.assertEqual(set(funded),{'fund','m'})
            self.assertEqual(funded['m']['rmb'][-1],'https://example.org/filing')
            self.assertEqual(set(check(dict(version,managerId='former'))),{'fund'})
            for stats in [dict(paidInCny=1000),dict(managedCny=1000,grossAssetsUsd=3000,source='https://example.org/')]:
                self.assertEqual(check(dict(version,publishedStatistics=[stats])),{})
            self.assertEqual(check(dict(version,sizeUsd=50000)),{})

    def test_catalogue_identity_guard(self):
        source=json.loads(Path('institution-catalogue.json').read_bytes())
        fixtures={k:[name] for _,_,_,entries in source for k,name in entries.items()}
        self.assertEqual(set(catalogue(fixtures)),set(fixtures))
        self.assertFalse(catalogue({k:['同名近似机构'] for k in fixtures}))
        self.assertFalse(catalogue({'unrelated':[next(iter(fixtures.values()))[0]]}))
