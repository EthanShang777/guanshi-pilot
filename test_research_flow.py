import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from answer_work import recent_examples, peer_rows, company_suggestions, company_terms, classification_input_fingerprint
from investor_today import publish, roles_for


class ResearchFlow(unittest.TestCase):
    def test_current_activity_before_latest_per_direction(self):
        from answer_catalog import publish_activity
        with TemporaryDirectory() as tmp:
            records = Path(tmp)
            paths = [['aerospace','航空航天','动力与专用部件','航天被动热控材料'],
                     ['aerospace','航空航天','航空器','消防无人机']]
            events = [['deal.html?id='+k,'同名',date,'天使轮','','待归类','','company.html?id='+k,[]]
                      for k,date in [('a','2026-12-17'),('b','2026-12-18')]]
            (records/'primary-index.json').write_text(json.dumps(dict(paths=paths,lookup={'a':0,'b':1})))
            shard = records/'institution-c1.json'
            shard.write_text(json.dumps({'i':dict(name='机构',events=events)}))
            saved = {}
            labels = publish_activity(records,saved.__setitem__)
            self.assertIn('航天被动热控材料',labels['aerospace'])
            self.assertEqual([e[3] for e in saved['activity-aerospace']], [p[3] for p in paths])
            self.assertEqual(json.loads(shard.read_text())['i']['events'],events)

    def test_partial_names_keep_separate_years_and_ids(self):
        rows = [['a','甲科技',['星云科技','Ａ B C'], '', ''], ['b','上海星云科技有限公司',[], '', '']]
        archive = {'a': {'甲科技': {'2026'}, '旧称星云': {'2021','2020'}},
                   'b': {'上海星云科技有限公司': {'未列明'}}}
        shards = company_terms(rows, archive)
        def matches(pair):
            return shards[(ord(pair[0])*31+ord(pair[1]))%256]
        for pair in ['星云','云科','科技']:
            self.assertIn(['b',rows[1][1],'',['未列明']],matches(pair))
            self.assertIn(['a','甲科技','星云科技',[]],matches(pair))
        self.assertIn(['a','甲科技','旧称星云',['2020','2021']],matches('星云'))
        self.assertIn(['a','甲科技','Ａ B C',[]],matches('bc'))
        self.assertEqual(shards,company_terms(rows,archive))

    def test_new_source_requeues_classification_but_generated_facts_do_not(self):
        row = {'name': 'Example', 'research': {'fields': {'business': [
            {'text': '原产品', 'sources': ['https://example.com/product']}]}}}
        initial = classification_input_fingerprint(row)
        row['classification'] = {'status': 'verified', 'checkedAt': '2026-12-13'}
        row['research']['fields']['business'].append({'text': '自动核准产品', 'classificationProductId': 'p1'})
        self.assertEqual(classification_input_fingerprint(row), initial)
        row['research']['fields']['business'][0]['sources'].append('https://example.com/new-product')
        self.assertNotEqual(classification_input_fingerprint(row), initial)

    def test_search_evidence_only_for_shared_names(self):
        rows = [(key,name,[], '', '工业') for key,name in [('a','ＡＢ'),('b','ab'),('c','唯一')]]
        options = list(company_suggestions(rows, {'a':('2020-01-01','A轮'), 'c':('2022','B轮')}, {'b':'乙公司'}))
        self.assertEqual([r[4] for r in options], ['2020-01-01 · A轮 · 工业','乙公司 · 工业','工业'])
        self.assertEqual([r[3] for r in options], ['a','b','c'])

    def test_peer_rows_keep_distinct_records(self):
        players = [(key, '同名', '行业', '', '', '') for key in ('a','b')]
        events = [('', '', day, stage, '', '', '', '', key) for key, day, stage in
                  [('a','2025-01-01','B'), ('b','2023-01-01','种子'), ('a','2024-01-01','A')]]
        rows = peer_rows(players, events)
        self.assertEqual([r[6:] for r in rows], [['','2025-01-01','B'], ['','2023-01-01','种子']])
        self.assertEqual(len(players[0]), 6)

    def test_role_evidence_preserves_only_named_roles(self):
        row = {'participation': [
            {'status': '具名', 'roles': ['领投', '领投'], 'name': '甲基金'},
            {'status': '未具名', 'roles': ['跟投'], 'name': None},
            {'status': '非投资参与方', 'roles': ['财务顾问'], 'name': '乙'}]}
        self.assertEqual(roles_for(row), {'甲基金': ['领投']})

    def test_recent_examples_exclude_transfers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'institution-aa.json').write_text(json.dumps({'aa1': {'events': [
                ['1','甲公司','2026-10-01','天使轮'], ['2','乙公司','2026-11-02','股权转让']]}}))
            self.assertEqual(recent_examples(root,[['同名资本','aa1'],['同名资本基金','aa2'],['单独公司','bb3']]),
                             {'aa1':'2026-10-01 · 甲公司'})

    def test_weekly_bundle_and_daily_fallback(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root/'records'
            data.mkdir()
            (data/'investor-evidence.json').write_text(json.dumps({'coverage':{'through':'2031-01-10'}}))
            deal = dict(day='2031-01-10', company='甲', companyHref='company.html?id=aa',
                        href='deal.html?id=bb', investors=['乙'], parties=[['乙','institution.html?id=cc']])
            for size in (1,850000):
                (data/'deal-bb.json').write_text(json.dumps({'bb':deal | {'amount':'1'*size}}))
                publish(root)
                daily = json.loads((data/'today-2031-01-10.json').read_bytes())
                week = json.loads((data/'today.json').read_bytes())['week']
                self.assertEqual(daily[0]['objectHref'],deal['companyHref'])
                self.assertEqual(daily[0]['parties'],deal['parties'])
                self.assertEqual(week, {'2031-01-10':daily} if size==1 else {})

    def test_rolling_window_crosses_monday_and_preserves_calendar_fallback(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root/'records'
            data.mkdir()
            (data/'investor-evidence.json').write_text(json.dumps({'coverage':{'through':'2031-01-06'}}))
            for size in (1, 810000):
                deals = {key:dict(day=day, company='甲', companyHref='company.html?id=aa',
                                  href='deal.html?id='+key, investors=[], parties=[],
                                  amount='1'*(size if key=='bb2' else 1))
                         for key, day in [('bb1','2031-01-06'),('bb2','2030-12-31'),('bb3','2030-12-30')]}
                (data/'deal-bb.json').write_text(json.dumps(deals))
                publish(root)
                bundle = json.loads((data/'today.json').read_bytes())['week']
                self.assertEqual(set(bundle), {'2031-01-06','2030-12-31'} if size==1 else {'2031-01-06'})
                for day in bundle:
                    self.assertEqual(bundle[day], json.loads((data/f'today-{day}.json').read_bytes()))
                self.assertTrue((data/'today-2030-12-31.json').exists())


class ScopedTaxonomy(unittest.TestCase):
    def test_topic_map_preserves_both_bases_and_drops_unrelated_evidence(self):
        from answer_work import topic_map
        tax = dict(roots={},sourceRoots={}, companyLevels={'a':1,'b':0},levelPaths=[['unrelated'],['ok']],
                   companyClassifications={'a':{'status':'verified'},'b':{'status':'queued'}},
                   rows={'ai':{'current':1,'old':2,'also':3,'other':4}})
        example = dict(players=[['a','Company','current']],
                       events=[[None]*5+['old']], currentEvents=[[None]*5+['also']])
        scoped = topic_map(tax, example)
        self.assertEqual(scoped['companyLevels'], {'a':1})
        self.assertEqual(scoped['levelPaths'], {1:['ok']})
        self.assertEqual(set(scoped['companyClassifications']), {'a'})
        self.assertEqual(scoped['rows']['ai'], {'current':1,'old':2,'also':3})
