from contextlib import closing
from copy import deepcopy
import sqlite3
import unittest

from fund_master import token
from institution_evidence import compile_evidence, prepare_cloud, project


def query(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


NAME = 'Capricornus Investment HK Limited'
COMPANY = '9c06c2571771736d86fa03db'
INSTITUTION = token('institution' + NAME)
REGISTER = {'kind': 'registration', 'institution': NAME, 'jurisdiction': '中国香港',
            'registrationNumber': '3106125', 'asOf': '2021-11-25',
            'source': 'https://www.cr.gov.hk/register.pdf#page=6'}
HOLDING = {'kind': 'holding', 'institution': NAME, 'companyId': COMPANY,
           'asOf': '', 'publishedOn': '2026-05-19', 'percent': '23.62',
           'source': 'https://reportdocs.static.szse.cn/issuer.pdf#page=64'}


class InstitutionEvidenceTests(unittest.TestCase):
    def test_evidence_has_separate_ids_and_a_stable_replay(self):
        evidence = compile_evidence([HOLDING, REGISTER])
        self.assertEqual(evidence, compile_evidence([REGISTER, HOLDING]))
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(prepare_cloud(db, query, [HOLDING, REGISTER]), evidence)
            changes = db.total_changes
            self.assertEqual(changes, 2)
            self.assertEqual(prepare_cloud(db, query, [REGISTER, HOLDING]), evidence)
            self.assertEqual(db.total_changes, changes)
            corrected = HOLDING | {'percent': '23.63'}
            self.assertEqual(prepare_cloud(db, query, [REGISTER, corrected]), compile_evidence([REGISTER, corrected]))
            self.assertEqual(db.total_changes, changes + 1)

    def test_reads_only_seeded_facts_and_retains_the_other_snapshot(self):
        later = HOLDING | {'asOf': '2026-09-14', 'publishedOn': '2026-09-23', 'percent': '14.41'}
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            expected = prepare_cloud(db, query, [REGISTER, HOLDING, later])
            self.assertEqual(prepare_cloud(db, query, [later]), expected)

    def test_projects_two_directions_without_creating_a_deal(self):
        companies = {COMPANY: {'name': '刻行时空', 'href': 'company.html?id='+COMPANY, 'events': []}}
        institutions = {INSTITUTION: {'name': NAME, 'href': 'institution.html?id='+INSTITUTION, 'events': []}}
        regs, held, shareholders = project(compile_evidence([REGISTER, HOLDING]), companies, institutions)
        self.assertEqual(regs[INSTITUTION][0]['registrationNumber'], '3106125')
        self.assertEqual(held[INSTITUTION][0]['href'], 'company.html?id='+COMPANY)
        self.assertEqual(shareholders[COMPANY][0]['href'], 'institution.html?id='+INSTITUTION)
        self.assertEqual(held[INSTITUTION][0]['percent'], '23.62')
        self.assertEqual(held[INSTITUTION][0]['asOf'], '')
        self.assertEqual(held[INSTITUTION][0]['publishedOn'], '2026-05-19')
        self.assertFalse(companies[COMPANY]['events'] or institutions[INSTITUTION]['events'])
        with self.assertRaisesRegex(ValueError, 'company'):
            project(compile_evidence([HOLDING]), {}, institutions)
        redirects = {'a'*24: COMPANY}
        _, resolved, reverse = project(compile_evidence([HOLDING | {'companyId': 'a'*24}]), companies, institutions, redirects)
        self.assertEqual(resolved[INSTITUTION][0]['href'], 'company.html?id='+COMPANY)
        self.assertIn(COMPANY, reverse)

    def test_separates_undated_registry_observations_from_publication(self):
        observed = {key: value for key, value in HOLDING.items() if key != 'publishedOn'} | {
            'observedOn': '2026-12-01',
        }
        next_read = observed | {'observedOn': '2026-12-03', 'percent': '23.60'}
        companies = {COMPANY: {'name': '刻行时空', 'href': 'company.html?id='+COMPANY}}
        institutions = {INSTITUTION: {'name': NAME, 'href': 'institution.html?id='+INSTITUTION}}
        facts = compile_evidence([HOLDING, observed, next_read])
        _, held, reverse = project(facts, companies, institutions)
        self.assertEqual(reverse[COMPANY][0]['observedOn'], '2026-12-03')
        self.assertNotIn('publishedOn', held[INSTITUTION][0])
        self.assertEqual(held[INSTITUTION][-1]['publishedOn'], HOLDING['publishedOn'])
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(prepare_cloud(db, query, [HOLDING, observed, next_read]), facts)
            writes = db.total_changes
            self.assertEqual(prepare_cloud(db, query, [HOLDING, next_read, observed]), facts)
            self.assertEqual(db.total_changes, writes)
        for invalid in (observed | {'publishedOn': '2026-11-30'},
                        observed | {'asOf': '2026-12-02'}, observed | {'observedOn': ''}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                compile_evidence([invalid])

    def test_fails_closed_for_duplicate_structural_or_invalid_data(self):
        for entries in ([HOLDING, deepcopy(HOLDING)], [HOLDING | {'percent': '100.01'}],
                        [HOLDING | {'percent': 'NaN'}], [HOLDING | {'percent': '2e1'}],
                        [HOLDING | {'source': 'http://example.com/a.pdf'}],
                        [HOLDING | {'asOf': '2026-05-20'}],
                        [REGISTER | {'registrationNumber': ''}], [HOLDING | {'cny': 3}]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                compile_evidence(entries)

    def test_accepts_sourced_portfolio_case_without_implying_a_stake_or_deal(self):
        case = {'kind': 'portfolio', 'institution': NAME, 'companyId': COMPANY, 'asOf': '',
                'publishedOn': '2026-05-19', 'source': 'https://example.com/portfolio.pdf#page=3'}
        companies = {COMPANY: {'name': '刻行时空', 'href': 'company.html?id='+COMPANY, 'events': []}}
        institutions = {INSTITUTION: {'name': NAME, 'href': 'institution.html?id='+INSTITUTION, 'events': []}}
        _, published, reverse = project(compile_evidence([case]), companies, institutions)
        self.assertEqual(published[INSTITUTION][0]['kind'], 'portfolio')
        self.assertNotIn('percent', published[INSTITUTION][0])
        self.assertEqual(reverse[COMPANY][0]['href'], 'institution.html?id='+INSTITUTION)
        self.assertFalse(companies[COMPANY]['events'] or institutions[INSTITUTION]['events'])

    def test_retains_investment_amount_basis_and_requires_an_exact_company_key(self):
        from record_identity import stable_id
        company_name = '某某科技有限公司'
        key = 'co:full_legal_name:' + stable_id('', company_name) + 'a'*8
        item = HOLDING | {
            'companyId': stable_id('company', key), 'companyKey': key, 'companyName': company_name,
            'reportedAmount': '5580000', 'reportedCurrency': 'CNY', 'amountBasis': '原披露投资金额',
        }
        picked, = compile_evidence([item])
        self.assertEqual(picked[3], item['companyId'])
        institutions = {INSTITUTION: {'name': NAME, 'href': 'institution.html?id='+INSTITUTION}}
        companies = {item['companyId']: {'name': company_name, 'href': 'company.html?id='+item['companyId']}}
        _, published, reverse = project([picked], companies, institutions)
        self.assertEqual(published[INSTITUTION][0]['amountBasis'], '原披露投资金额')
        self.assertEqual(reverse[item['companyId']][0]['reportedAmount'], '5580000')
        for field, bad in [('companyKey', 'fake'), ('companyId', 'b'*24), ('companyName', ''),
                           ('reportedCurrency', '人'), ('reportedAmount', '-5'), ('amountBasis', '')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                compile_evidence([item | {field: bad}])
        with self.assertRaises(ValueError):
            compile_evidence([HOLDING | {'reportedAmount': '1'}])
