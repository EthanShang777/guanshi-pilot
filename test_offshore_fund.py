from contextlib import closing
from copy import deepcopy
import sqlite3
import unittest

from fund_master import contribution, coverage_facts, ensure_schema, read_facts, register_coverage, save_facts, seed_facts, snapshot, token
from fa_publication import fund_index


def institution_id(name):
    return token('institution'+name)


def query(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


NAME = 'Linear Venture, L.P.'
ADVISER = 'Linear Venture, Ltd.'
LP = 'S.F. Express (Overseas) Limited'
ADV = 'https://reports.adviserinfo.sec.gov/reports/ADV/318471/PDF/318471.pdf'
PUBLIC = 'https://www.sec.gov/filing'
FUND = {'fundId':institution_id(NAME),'fundName':NAME,'managerId':'','managerName':'','sizeCny':None,
        'capitalBasis':'目标规模','otherLpCount':None,
        'source':{'date':'2026-04-20','url':ADV,'issuer':'Form ADV','dateKind':'申报日'},
        'adviser':{'name':ADVISER,'id':institution_id(ADVISER),'filedOn':'2026-04-20','source':ADV,
                   'crd':'318471','secNumber':'802-123480'},
        'regulatoryReferences':[{'authority':'CIMA 私募基金登记','number':'1655345','registeredOn':'2020-07-03',
                                 'publishedOn':'2022-09-30','source':'https://www.cima.ky/funds.pdf#page=142'}],
        'partners':[{'name':LP,'existingInstitution':institution_id(LP),'disclosedContributionCny':None,'disclosedPercent':None,
                     'disclosedCommitmentUsd':10000000,'signedOn':'2026-04-19','source':PUBLIC}],
        'publishedStatistics':[
            {'asOf':'2026-04-20','dateKind':'Form ADV 申报日','source':ADV,'grossAssetsUsd':169700000,'approximateBeneficialOwners':18},
            {'asOf':'2026-04-18','dateKind':'Form D 申报日','source':PUBLIC,'offeredUsd':250000000,
             'soldUsd':0,'offeringRemainingUsd':250000000,'investorCount':0},
        ]}


class OffshoreFundTests(unittest.TestCase):
    def test_yen_fund_scale_and_target_keep_distinct_original_amounts(self):
        statement = {'asOf': '2026-04-20', 'source': ADV, 'initialCapitalJpy': 13_500_000_000,
                     'targetJpy': 50_000_000_000}
        seed = FUND | {'capitalBasis': '期末运用额', 'sizeJpy': 36_700_000_000,
                       'publishedStatistics': [statement]}
        fund, = snapshot(seed_facts([seed]))[0]
        self.assertEqual(fund['sizeJpy'], 36_700_000_000)
        self.assertEqual(fund['publishedStatistics'], [statement])
        self.assertIsNone(fund['sizeCny'])
        self.assertEqual(register_coverage([fund], {})[fund['fundId']]['sizeStatus'], '已核验')
        with self.assertRaisesRegex(ValueError, 'Expected one positively stated fund size'):
            seed_facts([seed | {'sizeUsd': 1}])

    def test_explicit_zero_transfer_is_known_without_counting_as_paid_capital(self):
        price = {'amountFen': 0, 'basis': '转让对价', 'source': PUBLIC}
        self.assertEqual(contribution(price, [PUBLIC]), price)
        self.assertIsNone(contribution(price | {'basis': '实际出资'}, [PUBLIC]))
        self.assertIsNone(contribution(price | {'amountIsApproximate': True}, [PUBLIC]))
        self.assertIsNone(contribution(price, [ADV]))
        deal = {'key': 'zero-transfer', 'company': 'Issuer', 'day': '2021-07-24',
                'href': 'deal.html?id=zero-transfer', 'stage': '股权转让',
                'partyAllocations': [price | {'institutionId': FUND['fundId']}]}
        fund, = snapshot(seed_facts([FUND]))[0]
        coverage = register_coverage([fund], {fund['fundId']: {'events': [deal]}})[fund['fundId']]
        self.assertEqual(coverage['disclosedEvents'], 1)
        self.assertEqual(coverage['missingEventIds'], [])
        self.assertEqual(coverage['totalsFen']['实际出资'], 0)
        self.assertEqual(coverage['cases'][0]['amountFen'], 0)

    def test_dollar_contributions_keep_currency_and_paid_precision_in_fund_coverage(self):
        payment = {'amountUsdCents':60000000,'basis':'实际出资','source':PUBLIC,'amountIsApproximate':True}
        self.assertEqual(contribution(payment, [PUBLIC]), payment)
        self.assertIsNone(contribution(payment | {'amountFen':60000000}, [PUBLIC]))
        self.assertIsNone(contribution(payment, [ADV]))
        self.assertIsNone(contribution(payment | {'amountUsdCents':True}, [PUBLIC]))
        deal = {'key':'deal-key','company':'Issuer','day':'2014-06-26','href':'deal.html?id=deal-key','stage':'A-1轮',
                'partyAllocations':[payment | {'institutionId':FUND['fundId']}]}
        fund, = snapshot(seed_facts([FUND]))[0]
        covered = register_coverage([fund], {fund['fundId']:{'events':[deal]}})
        coverage = covered[fund['fundId']]
        self.assertEqual(coverage['disclosedEvents'], 1)
        self.assertEqual(coverage['missingEventIds'], [])
        self.assertEqual(coverage['totalsFen']['实际出资'], 0)
        self.assertNotIn('amountFen', coverage['cases'][0])
        self.assertEqual(coverage['cases'][0]['amountUsdCents'], 60000000)
        self.assertIn('"amountIsApproximate":true', coverage_facts(covered)[1][-1])

    def test_preserves_dollar_claims_on_exact_basis_and_replays(self):
        rows = seed_facts([FUND])
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            ensure_schema(db,query)
            self.assertEqual(save_facts(db,query,rows,[]),4)
            current=read_facts(db,query)
            self.assertEqual(save_facts(db,query,rows,current),0)
            funds,_=snapshot(current)
        fund,=funds
        self.assertEqual(fund['advisers'],[FUND['adviser']])
        self.assertEqual(fund['regulatoryReferences'],FUND['regulatoryReferences'])
        self.assertEqual(fund['partners'][0]['disclosedCommitmentUsd'],10000000)
        self.assertEqual(fund['partners'][0]['source'],PUBLIC)
        self.assertEqual(fund['publishedStatistics'],FUND['publishedStatistics'])
        self.assertIsNone(fund['sizeCny'])
        self.assertNotIn('reportedBalance',fund)
        self.assertEqual(register_coverage(funds,{})[fund['fundId']]['sizeStatus'],'待核验')
        self.assertEqual(fund_index(funds)[fund['fundId']]['managerId'],'')

    def test_newer_statement_keeps_dated_registration_and_advisory_evidence(self):
        second = {'fundId':FUND['fundId'],'fundName':NAME,'managerId':'','managerName':'','sizeCny':None,
                  'sizeUsd':250000000,'capitalBasis':'目标规模','otherLpCount':None,'partners':[],
                  'source':{'date':'2026-06-01','url':PUBLIC,'dateKind':'公告日'}}
        funds,_=snapshot(seed_facts([FUND,second]))
        fund,=funds
        self.assertEqual(fund['sizeUsd'],250000000)
        self.assertEqual(fund['advisers'],[FUND['adviser']])
        self.assertEqual(fund['regulatoryReferences'],FUND['regulatoryReferences'])
        self.assertEqual(register_coverage(funds,{})[fund['fundId']]['sizeStatus'],'已核验')

    def test_partner_with_unknown_role_and_paid_in_amount_keep_their_basis(self):
        fund = deepcopy(FUND)
        member = {'name': 'A disclosed participant', 'role': '合伙人类别待核',
                  'disclosedContributionCny': 30000000, 'disclosedPercent': 6, 'source': PUBLIC}
        fund['partners'] = [member]
        stat = {'asOf': '2026-04-20', 'source': PUBLIC, 'paidInCny': 500000000}
        fund['publishedStatistics'] = [stat]
        rows = seed_facts([fund])
        self.assertEqual([r[1] for r in rows if r[1] in ('partner', 'lp')], ['partner'])
        published, = snapshot(rows)[0]
        self.assertEqual(published['partners'], [member])
        self.assertEqual(published['publishedStatistics'], [stat])
        self.assertEqual(register_coverage([published], {})[fund['fundId']]['lpStatus'],
                         '已披露合伙人，LP待核')
        fund['publishedStatistics'][0]['paidInCny'] = -1
        with self.assertRaises(ValueError):
            seed_facts([fund])

    def test_historical_partner_cash_keeps_amount_source_and_cents(self):
        fund = deepcopy(FUND)
        member = {'name': LP, 'role': '有限合伙人', 'disclosedContributionCny': 400_000_000,
                  'disclosedPercent': 99.75, 'source': PUBLIC, 'disclosedPaidCny': 224_266_695.20,
                  'paidKnownBy': '2015-05-31', 'paidEvidence': PUBLIC}
        fund['partners'] = [member]
        observed, = snapshot(seed_facts([fund]))[0]
        self.assertEqual(observed['partners'], [member])
        for invalid in ({'paidEvidence': 'http://invalid.example'},
                        {'disclosedPaidCny': True}, {'disclosedPaidCny': -1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                seed_facts([fund | {'partners': [member | invalid]}])

    def test_rejects_misidentified_adviser_and_invalid_usd_values(self):
        bad_identity = deepcopy(FUND)
        bad_identity['adviser']['id']='a'*24
        negative = deepcopy(FUND)
        negative['publishedStatistics'][0]['grossAssetsUsd']=-1
        ambiguous = deepcopy(FUND)
        ambiguous['partners'][0]['disclosedCommitmentUsd']=True
        for fund in (bad_identity,negative,ambiguous):
            with self.subTest(fund=fund),self.assertRaises(ValueError):
                seed_facts([fund])
