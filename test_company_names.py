from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from company_names import refresh_snapshot


class NameProjectionTests(unittest.TestCase):
    def test_portfolio_source_survives_refresh_without_touching_frozen_deal(self):
        key = 'ab' * 12
        label = dict(name='品牌', registeredName='法人全称', aliases=[], sources=['exchange'])
        row = dict(name='品牌', registeredName='法人全称', aliases=[], formerNames=[],
                   nameSources=['exchange','filing'], portfolioDisclosures=[{'source':'filing'}])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for file, value in {'company-ab':{key:row},'manifest':{'years':[]},'company-lookup':[],
                                'deal-cd':{'deal':dict(companyHref='company.html?id='+key,company='品牌')}}.items():
                (root/(file+'.json')).write_text(json.dumps(value))
            before = {f:f.read_bytes() for f in root.glob('*-??.json')}
            refresh_snapshot(root,{key:label})
            self.assertEqual(before,{f:f.read_bytes() for f in before})

    def test_evidence_only_update_and_legacy_financing_alias(self):
        key = 'ab' * 12
        href = 'company.html?id=' + key
        label = dict(name='品牌', registeredName='法人全称', aliases=[], sources=['https://issuer.example/brand'])
        row = dict(name='品牌', registeredName='法人全称', aliases=[], formerNames=[], nameSources=[])
        event = ['event', '品牌', [], '', '', '', '', [], '', '', '', href, []]
        with tempfile.TemporaryDirectory() as folder, patch('company_names.reviewed_names', return_value={key: label}):
            records = Path(folder)
            for filename, data in {
                'company-ab': {key: row}, 'manifest': {'years': ['2026']},
                'company-lookup': [], 'search-2026': [event],
            }.items():
                (records / (filename + '.json')).write_text(json.dumps(data))
            refresh_snapshot(records)
            self.assertEqual(json.loads((records / 'company-ab.json').read_bytes())[key]['nameSources'], label['sources'])
            index = records / 'search-2026.json'
            self.assertEqual(json.loads(index.read_bytes())[0][2], ['法人全称'])
            saved = index.read_bytes()
            refresh_snapshot(records)
            self.assertEqual(index.read_bytes(), saved)

    def test_structured_former_names_project_without_rewriting_identity_evidence(self):
        key = 'ab' * 12
        href = 'company.html?id=' + key
        source = 'https://www.sec.gov/Archives/edgar/data/1616019/000161601917000001/primary_doc.xml'
        former = [{'name': 'Framebridge, LLC', 'source': source},
                  {'name': 'FrameRule, LLC', 'source': source}]
        label = dict(name='Framebridge', registeredName='Framebridge, Inc.', aliases=[],
                     formerNames=former, sources=[source])
        row = dict(name=label['name'], registeredName=label['registeredName'], aliases=[],
                   formerNames=deepcopy(former), nameSources=[source], events=[['original-event']])
        event = ['event', label['name'], [], '', '', '', '', [], '', '', '', href, []]
        with tempfile.TemporaryDirectory() as folder, patch('company_names.reviewed_names', return_value={key: label}):
            records = Path(folder)
            for filename, data in {
                'company-ab': {key: row}, 'manifest': {'years': ['2026']},
                'company-lookup': [], 'search-2026': [event],
            }.items():
                (records / (filename + '.json')).write_text(json.dumps(data))
            company_before = (records / 'company-ab.json').read_bytes()
            refresh_snapshot(records)
            self.assertEqual((records / 'company-ab.json').read_bytes(), company_before)
            result = json.loads((records / 'search-2026.json').read_bytes())[0]
            self.assertEqual(result[2], ['Framebridge, Inc.', 'Framebridge, LLC', 'FrameRule, LLC'])
            self.assertEqual(result[11], href)
            self.assertEqual(label['formerNames'], former)

    def test_only_name_strings_reach_each_alias_index_and_refresh_is_idempotent(self):
        key = 'ab' * 12
        href = 'company.html?id=' + key
        source = 'https://issuer.example/identity'
        invalid = [None, 7, ['not-a-name'], {'source': source}, {'name': {'name': 'nested'}},
                   {'name': ['nested']}, {'name': 8}, {'name': '   '}]
        former = [{'name': '旧法人', 'source': source}]
        label = dict(name='品牌', registeredName='法人全称',
                     aliases=[{'name': '审定别名', 'source': source}, '审定别名', *invalid],
                     formerNames=former, sources=[source])
        original_label = deepcopy(label)
        row = dict(name='旧显示名', registeredName='旧法人',
                   aliases=[{'name': '既有别名', 'source': source}, *invalid],
                   events=[['event', '2026-01-01', 'A轮', '100万', ['投资方'], [source]]])
        event = ['event', '旧显示名', [{'name': '搜索别名'}, *invalid], 'A轮', '100万', '', '',
                 [], '', '', '', href, []]
        institution_event = ['event', '旧显示名', '2026-01-01', 'A轮', '100万', '', '', href]
        deal = dict(company='旧显示名', companyHref=href,
                    aliases=[{'name': '披露别名'}, *invalid], amount='100万', eventId='unchanged-event')
        with tempfile.TemporaryDirectory() as folder, patch('company_names.reviewed_names', return_value={key: label}):
            records = Path(folder)
            fixtures = {
                'company-ab': {key: row}, 'manifest': {'years': ['2026']},
                'company-lookup': [['旧显示名', [{'name': '目录别名'}, *invalid]]],
                'company-summary-0': [[key, '旧显示名']], 'search-2026': [event],
                'deal-aa': {'deal-id': deal}, 'institution-aa': {'institution-id': {'events': [institution_event]}},
            }
            for filename, data in fixtures.items():
                (records / (filename + '.json')).write_text(json.dumps(data))
            read = lambda filename: json.loads((records / (filename + '.json')).read_bytes())
            refresh_snapshot(records)
            self.assertEqual(read('company-ab')[key]['aliases'], ['既有别名', '审定别名'])
            self.assertEqual(read('company-ab')[key]['formerNames'], former)
            self.assertEqual(read('company-ab')[key]['events'], row['events'])
            self.assertEqual(read('search-2026')[0][2], ['搜索别名', '旧显示名', '法人全称', '审定别名', '旧法人'])
            self.assertEqual(read('search-2026')[0][11], href)
            self.assertEqual(read('deal-aa')['deal-id'], {
                **deal, 'company': '品牌', 'aliases': ['旧显示名', '审定别名', '披露别名']})
            self.assertEqual(read('company-lookup'), [['品牌', ['旧显示名', '法人全称', '审定别名', '目录别名']]])
            self.assertEqual(read('company-summary-0'), [[key, '品牌']])
            self.assertEqual(read('institution-aa')['institution-id']['events'][0],
                             [institution_event[0], '品牌', *institution_event[2:]])
            self.assertEqual(label, original_label)
            saved = {path.name: path.read_bytes() for path in records.iterdir()}
            refresh_snapshot(records)
            self.assertEqual({path.name: path.read_bytes() for path in records.iterdir()}, saved)
