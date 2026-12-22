from contextlib import closing, contextmanager
from functools import partial
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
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


@contextmanager
def fixture_classifications(folder):
    """These miniature snapshots contain no companies from the live classification dataset."""
    import company_classification as products
    import profile_projection as profiles
    import profile_subsectors as levels
    fixture = Path(folder) / 'fixture-classifications.json'
    fixture.write_text(json.dumps(dict(schemaVersion=products.SCHEMA_VERSION, companies={},
                                       profileDecisions={}, subsectorDecisions={})))
    with (patch.object(profiles, 'apply', partial(profiles.apply, source=fixture)),
          patch.object(levels, 'project', partial(levels.project, source=fixture)),
          patch.object(products, 'apply_to_records', partial(products.apply_to_records, result_path=fixture))):
        yield


class InstitutionEvidenceTests(unittest.TestCase):
    def test_standalone_company_registration_publishes_without_fabricating_a_round(self):
        import publish_master
        from record_identity import stable_id

        credit_code = '91310115MA1K3EPG1M'
        company_name = '登记核对样本公司'
        keys = ('co:cn_uscc:' + credit_code, 'co:full_legal_name:' + sha256(company_name.encode()).hexdigest()[:32])
        source = 'https://example.com/registry.pdf#page=4'
        record = {'registeredName': company_name, 'creditCode': credit_code,
                  'source': source, 'archiveOnly': True}
        rules = {'version': 1, 'events': [], 'companies': [], 'relationships': []}
        is_file = Path.is_file
        for key in keys:
            company_key = stable_id('company', key)
            with (TemporaryDirectory() as folder, patch.object(publish_master, 'OUT', Path(folder)),
                  patch.object(publish_master, 'research_pages'),
                  patch('investor_publication.publish_workspace'),
                  patch('innovation.subpage.build'),
                  patch.object(Path, 'is_file', lambda path: path.name != 'reviewed-redirects.json' and is_file(path)),
                  patch.object(publish_master, 'reviewed_company_registrations', return_value={company_key: record})):
                publish_master.build([], identity_rules=rules)
                records = Path(folder) / 'records'
                company = json.loads((records / f'company-{company_key[:2]}.json').read_text())[company_key]
                manifest = json.loads((records / 'manifest.json').read_text())
                self.assertEqual(company['name'], company_name)
                self.assertEqual(company['events'], [])
                self.assertEqual(company['registration']['source'], source)
                self.assertEqual(company['registration']['creditCode'], credit_code)
                self.assertEqual((manifest['events'], manifest['institutions']), (0, 0))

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

    def test_registry_observation_does_not_become_a_founding_date(self):
        observed = REGISTER | {'asOf': '', 'observedOn': '2026-12-03'}
        regs, _, _ = project(compile_evidence([REGISTER, observed]), {}, {INSTITUTION: {'name': NAME}})
        current, founding = regs[INSTITUTION]
        self.assertEqual(current['observedOn'], '2026-12-03')
        self.assertNotIn('date', current)
        self.assertEqual(founding['date'], REGISTER['asOf'])
        with self.assertRaises(ValueError):
            compile_evidence([REGISTER | {'observedOn': observed['observedOn']}])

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

    def test_publishes_relationship_for_a_documented_holder_without_a_financing_role(self):
        import publish_master

        company_key = 'co:full_legal_name:' + 'a' * 32
        company_id = token('company' + company_key)
        holder = '示例持股载体'
        sponsor = '示例管理机构'
        holder_id, sponsor_id = [token('institution' + name) for name in (holder, sponsor)]
        review = HOLDING | {'institution': holder, 'companyId': company_id}
        relationship = {'participant': holder, 'affiliate': sponsor, 'source': review['source'],
                        'role': '最终控制方'}
        rules = {'version': 1, 'events': [], 'companies': [], 'relationships': [relationship]}
        row = dict(event_id='fixture', company_id=company_key, company_name='某科技有限公司',
                   raw_company_key='某科技有限公司', date='2026-10-21', date_key='2026-10-21',
                   date_kind='披露日', round='A轮', primary_sector='软件与企业服务',
                   secondary_sector='数据库', amount='', valuation='', sources_json='[]', investors_json='[]')
        is_file = Path.is_file
        with (TemporaryDirectory() as folder, patch.object(publish_master, 'OUT', Path(folder)),
              fixture_classifications(folder),
              patch.object(publish_master, 'reviewed_company_registrations', return_value={}),
              patch.object(Path, 'is_file', lambda path: path.name != 'reviewed-redirects.json' and is_file(path))):
            publish_master.build([row], institution_facts=compile_evidence([review]), identity_rules=rules)
            records = Path(folder) / 'records'
            def institution(identity):
                return json.loads((records / f'institution-{identity[:2]}.json').read_text())[identity]
            carrier, controller = institution(holder_id), institution(sponsor_id)
            self.assertEqual(carrier['relatedInstitutions'][0],
                             [sponsor, 'institution.html?id=' + sponsor_id, review['source'], '最终控制方'])
            self.assertEqual(controller['relatedInstitutions'][0][1], 'institution.html?id=' + holder_id)
            self.assertFalse(carrier['events'] or controller['events'])

    def test_legacy_transfer_publishes_seller_only_with_reviewed_primary_source(self):
        import publish_master

        source = 'https://exchange.example/issuer-disclosure.pdf#page=4'
        other = 'https://exchange.example/other-disclosure.pdf'
        seller_name = '示例股份转让方'
        seller_id = token('institution' + seller_name)
        event_id = 'financing_event:' + 'a' * 64
        company_key = 'co:full_legal_name:' + 'b' * 32
        public_event_id = token('event' + event_id)
        party = {'name': seller_name, 'role': '出让方', 'side': 'seller', 'source': source, 'amount': '2,000元'}
        row = dict(event_id=event_id, company_id=company_key, company_name='示例股份有限公司',
                   raw_company_key='示例股份有限公司', date='2022-12', date_key='2022-12-01',
                   date_kind='协议签署月份', round='股权转让', primary_sector='工业制造',
                   secondary_sector='3D打印', amount='2,000元', valuation='未披露',
                   sources_json=json.dumps([source]), investors_json=json.dumps([party]))
        financing = row | {'event_id': 'fixture-financing', 'round': 'A轮', 'investors_json': '[]',
                           'date': '2026-10-21', 'date_key': '2026-10-21', 'date_kind': '披露日'}
        rows = [row, financing]
        no_review = {'version': 1, 'events': [], 'companies': [], 'relationships': []}
        decision = {'id': event_id, 'members': [], 'companyId': company_key, 'sources': [source],
                    'reason': '发行人列明卖方及对价'}
        is_file = Path.is_file
        with (TemporaryDirectory() as folder, patch.object(publish_master, 'OUT', Path(folder)),
              fixture_classifications(folder),
              patch.object(publish_master, 'reviewed_company_registrations', return_value={}),
              patch.object(Path, 'is_file', lambda path: path.name != 'reviewed-redirects.json' and is_file(path))):
            with self.assertRaisesRegex(ValueError, 'verified transfer context'):
                publish_master.build(rows, identity_rules=no_review)
            with self.assertRaisesRegex(ValueError, 'verified transfer context'):
                publish_master.build(rows, identity_rules=no_review | {'events': [decision | {'primarySources': [other]}]})
            publish_master.build(rows, identity_rules=no_review | {'events': [decision | {'primarySources': [source]}]})
            records = Path(folder) / 'records'
            deal = json.loads((records / f'deal-{public_event_id[:2]}.json').read_text())[public_event_id]
            institution = json.loads((records / f'institution-{seller_id[:2]}.json').read_text())[seller_id]
            self.assertEqual(deal['sellers'][0]['href'], 'institution.html?id=' + seller_id)
            self.assertEqual(institution['saleEvents'][0]['href'], 'deal.html?id=' + public_event_id)
            self.assertFalse(deal['parties'] or institution['events'])

    def test_manager_exit_requires_named_role_and_linked_exit_source(self):
        import publish_master

        manager = 'https://www.qcc.com/privatefund_manager/' + 'a' * 32 + '.html'
        exit_source = manager + '#exitprojects'
        seller = '示例股权投资有限公司'
        seller_id = token('institution' + seller)
        document = {'version': 1, 'events': [], 'companies': [], 'relationships': []}
        row = dict(company_id='co:full_legal_name:' + 'b' * 32, company_name='示例项目有限公司',
                   raw_company_key='示例项目有限公司', date='2026-08-01', date_key='2026-08-01',
                   date_kind='日期', primary_sector='工业制造', secondary_sector='3D打印',
                   amount='未披露', valuation='未披露')
        cases = [
            ('股权转让', '出让方', exit_source, exit_source, True),
            ('股权转让', '列名，转让方向未披露', exit_source, exit_source, False),
            ('股权转让', '出让方', manager + '#investEvent', manager + '#investEvent', False),
            ('股权转让', '出让方', exit_source, manager, False),
            ('A轮', '出让方', exit_source, exit_source, False),
        ]
        events = []
        for number, (stage, role, actor_source, recorded_source, _) in enumerate(cases):
            event_id = 'public:historical-disclosure:' + f'{number:022x}'
            actor = {'name': seller, 'role': role, 'source': actor_source}
            events.append(row | dict(event_id=event_id, round=stage, investors_json=json.dumps([actor]),
                                     sources_json=json.dumps([recorded_source])))
        is_file = Path.is_file
        with (TemporaryDirectory() as folder, patch.object(publish_master, 'OUT', Path(folder)),
              fixture_classifications(folder),
              patch.object(publish_master, 'reviewed_company_registrations', return_value={}),
              patch.object(Path, 'is_file', lambda path: path.name != 'reviewed-redirects.json' and is_file(path))):
            publish_master.build(events, identity_rules=document)
            records = Path(folder) / 'records'
            expected_links = []
            for event, (*_, expected) in zip(events, cases, strict=True):
                event_id = token('event' + event['event_id'])
                deal = json.loads((records / f'deal-{event_id[:2]}.json').read_text())[event_id]
                self.assertEqual(bool(deal.get('sellers')), expected)
                if expected:
                    self.assertEqual(deal['sellers'][0]['href'], 'institution.html?id=' + seller_id)
                    self.assertEqual(deal['sellers'][0]['source'], exit_source)
                    expected_links.append('deal.html?id=' + event_id)
            profile = json.loads((records / f'institution-{seller_id[:2]}.json').read_text())[seller_id]
            self.assertEqual([sale['href'] for sale in profile['saleEvents']], expected_links)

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
