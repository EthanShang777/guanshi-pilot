import json
import unittest

from institution_identity import participant
from record_identity import flatten, normalize_rows, reviewed_rules, stable_id


class RecordIdentityTests(unittest.TestCase):
    def test_event_lookup_keeps_disclosure_order_and_explicit_overrides(self):
        from record_identity import _event_lookup, event_decision
        row=dict(event_id='member',company_id='company',date_key='2020-02-03',date_kind='news',
                 company_name='Issuer',round='A',amount='1',sources_json='["url"]')
        early=dict(id='early',members=[],disclosure=dict(round='A',dateKinds=['news'],
                   reportingFrom='2020-01-01',reportingThrough='2020-12-31',companyIds=['company'],
                   companyNames=['Issuer'],urls=['url'],amounts=['1']))
        direct=dict(id='direct',members=['member'])
        for events in ([early,direct],[direct,early],[early],[direct],[]):
            rules=dict(events=events)
            lookup=_event_lookup(rules)
            for change in ({},dict(amount='2'),dict(event_id='other'),dict(event_id='direct')):
                self.assertEqual(lookup(row|change),event_decision(row|change,rules))

    def test_indexed_events_never_cache_the_result_of_a_row_check(self):
        from record_identity import _event_lookup
        rule=dict(id='event',members=[],namedInvestors=['机构'],
                  reportPins={'event':dict(companyId='co',name='公司',day='2020-01-01',round='A',url='u')})
        lookup=_event_lookup(dict(events=[rule]))
        row=dict(event_id='event',company_id='co',company_name='公司',date_key='2020-01-01',round='A',
                 amount='',sources_json='["u"]',investors_json='[{"name":"机构"}]')
        self.assertIs(lookup(row),rule)
        for field in ('sources_json','investors_json'):
            with self.assertRaisesRegex(ValueError,'Reviewed disclosure changed'):
                lookup(row|{field:'[]'})

    def test_noematrix_reviewed_disclosures_replay_in_either_order(self):
        rules = reviewed_rules()
        group = next(g for g in rules['companies'] if g['name'] == '穹彻智能')
        decisions = [d for d in rules['events'] if d.get('companyId') == group['id']]
        rows = []
        for decision in decisions:
            for key in [decision['id'], *decision['members']]:
                rows.append(dict(event_id=key, company_id='' if key in group['memberIds'] else group['id'],
                                 company_name=group['name'], round='', date_kind='', date_key='',
                                 amount='', sources_json=json.dumps([decision['sources'][0]])))
        active, companies, events = normalize_rows(rows)
        self.assertEqual((active, companies, events), normalize_rows(reversed(rows)))
        self.assertEqual((len(rows), len(active), len(companies), len(events)), (9, 7, 2, 2))
        for record in active.values():
            self.assertTrue(record['observations'])
            self.assertTrue(set(record['identityDecision']['primarySources']).issubset(json.loads(record['sources_json'])))
        round_a = next(d for d in decisions if stable_id('event', d['id']) == '1b072dc560ee90c30f6f919a')
        self.assertEqual(round_a['participants']['投中资本']['role'], '独家财务顾问')
        self.assertEqual(round_a['participationRoles']['C资本'], '领投')

    def test_roles_and_unidentified_participants(self):
        p = participant("红杉中国（老股东跟投）")
        self.assertEqual((p.name, p.roles), ("红杉中国", ("老股东跟投",)))
        self.assertEqual(participant("云启资本(投资方)").name, "云启资本")
        self.assertIsNone(participant("某具身智能领域头部产业战略投资方").name)
        self.assertEqual(participant("甲资本（财务顾问）").status, "非投资参与方")
        self.assertEqual(participant("甲基金（有限合伙）").name, "甲基金（有限合伙）")

    def test_typed_redirects_flatten_and_validate(self):
        a,b,c = [stable_id("company", s) for s in "abc"]
        self.assertEqual(flatten({a:b,b:c}, {c}), {a:c,b:c})
        for invalid in ({a:b,b:a}, {a:b}, {c:b}):
            with self.assertRaises(ValueError):
                flatten(invalid, {c})

    def test_reviewed_groups_preserve_raw_and_do_not_merge_other_scopes(self):
        def row(e, co, name, stage, amount="", urls=()):
            return dict(event_id=e, company_id=co, company_name=name, raw_company_key=name,
                        round=stage, date="2026-10", date_key="2026-10-01",
                        amount=amount, valuation="", date_kind="月",
                        sources_json=json.dumps(urls), investors_json="[]")
        source = "https://example.org/disclosure"
        rows = [row("a", "parent", "甲", "A轮", "亿元", [source]),
                row("b", "alias", "甲科技", "A轮", "亿级", [source]),
                row("child", "child", "甲", "A轮", urls=[source]),
                row("follow", "parent", "甲", "A轮追加", urls=[source]),
                row("sale", "parent", "甲", "股权转让", urls=[source]),
                row("combined", "parent", "甲", "A轮及B轮", urls=[source]),
                row("closing", "parent", "甲", "A轮", "亿元", [source])]
        rules = {"companies":[{"id":"parent", "name":"甲", "registeredName":"甲有限公司",
                               "aliases":["甲科技"], "sources":[source], "memberIds":["alias"]}],
                 "events":[{"id":"a","members":["b"],"sources":[source],"reason":"同一协议"}]}
        result = normalize_rows(rows, rules)
        self.assertEqual(result, normalize_rows(list(reversed(rows)), rules))
        active, company, deal = result
        self.assertEqual(set(active), {"a","child","follow","sale","combined","closing"})
        self.assertEqual(active["a"]["date"], "2026-10")
        self.assertEqual(active["a"]["observations"], rows[:2])
        self.assertEqual(active["child"]["company_id"], "child")
        self.assertEqual(deal[stable_id("event", "b")],stable_id("event", "a"))

    def test_first_name_only_financing_reuses_a_reviewed_company_and_keeps_explicit_ids(self):
        name = '火光摇曳教育科技（深圳）有限公司'
        key = 'co:full_legal_name:c4bda193c892d2a7b8dc860731c2c7b9'
        events = [
            dict(event_id='first', company_id='', company_name='火光摇曳教育科技(深圳)有限公司'),
            dict(event_id='other', company_id='co:explicit', company_name=name),
            dict(event_id='unmatched', company_id='', company_name='火光摇曳教育'),
        ]
        rules = {'companies': [], 'events': []}
        active, company_redirects, deal_redirects = normalize_rows(
            events, rules, sourced_company_keys={name: key})
        self.assertEqual(active['first']['company_id'], key)
        self.assertEqual(active['other']['company_id'], 'co:explicit')
        self.assertEqual(active['unmatched']['company_id'], '')
        self.assertEqual(company_redirects, {stable_id('company', 'first'): stable_id('company', key)})
        self.assertFalse(deal_redirects)
        self.assertEqual(events[0]['company_id'], '')

    def test_archived_robotics_companies_retain_event_ids_and_disclosures(self):
        from record_identity import reviewed_rules
        groups={r['name']:r for r in reviewed_rules()['companies']}
        keys={'星尘智能':'883b621e7c90c61582978a51','Agility Robotics':'4bf3e6e060fc07e104c70b0f',
              '松延动力':'f0c14f88d954fb99909988f8'}
        for name,cid in keys.items():
            group=groups[name]
            self.assertEqual(stable_id('company',group['id']),cid)
            rows=[dict(event_id='tx-'+str(i),company_id=key,company_name=name,round='独立轮次',
                       amount='',date_kind='披露',date_key='2026-01-01',sources_json=json.dumps(group['sources'][:1]))
                  for i,key in enumerate([group['id'],*group['memberIds']])]
            active,redirects,transactions=normalize_rows(rows)
            self.assertEqual(set(active),{r['event_id'] for r in rows})
            self.assertEqual({r['company_id'] for r in active.values()},{group['id']})
            self.assertEqual(len(redirects),len(rows)-1)
            self.assertFalse(transactions)
            self.assertEqual([r['sources_json'] for r in active.values()],[r['sources_json'] for r in rows])

    def test_csdn_linear_round_preserves_both_observations_and_old_links(self):
        legal = 'co:full_legal_name:4e9ab9be3a10e9d2402d147003af5841'
        brand = 'co:disclosed_subject:61eb3f9f54b87bc7c6c603a204d5885d'
        rows = [dict(company_id=company, event_id=event, company_name='CSDN', round=stage,
                     date_kind='公开', date_key=date, amount='', sources_json=json.dumps(urls))
                for company, event, stage, date, urls in [
                    (legal, 'financing_event:ef38d516ab10b5ef54ff663aa011101d1f1c19d2ec29fcb4bb7cbbe21c45ebc2',
                     'A+轮', '2014-12-01', []),
                    (brand, 'financing_event:39f31973d02736f41e81d9699a2b0892339f6249c5316a244b497b04136860a1',
                     'A+轮', '2014-12-01', ['https://vc.pedaily.cn/company/615751.html']),
                    (legal, 'financing_event:adb78e090287f2b79fbd3eb75ec3f8f399a0355b4f247aee169e2a3b810e013a',
                     'B轮', '2021-06-04', [])]]
        active, companies, deals = normalize_rows(rows)
        self.assertEqual(companies['f974babe8bd79d675a469d2d'], '94d0aec855ccd36b944101fa')
        self.assertEqual(deals['919ff62d9ea602ae181366d5'], '7a4d7e89616d5c3dcd85c92e')
        combined = next(r for r in active.values() if 'observations' in r)
        self.assertEqual(len(combined['observations']), 2)
        self.assertIn('https://vc.pedaily.cn/company/615751.html', json.loads(combined['sources_json']))
        self.assertEqual(len(active), len(rows) - 1)

    def test_homonym_needs_issuer_evidence_and_explicit_child_is_preserved(self):
        from record_identity import reviewed_company_id
        base=dict(event_id='future-issuer',company_id='',company_name='星尘智能',round='C轮',amount='',
                  date_kind='披露',date_key='2026-12-02',sources_json='[]')
        self.assertFalse(reviewed_company_id(base))
        official=base|{'sources_json':'["https://www.astribot.com/about/"]'}
        self.assertEqual(stable_id('company',reviewed_company_id(official)),'883b621e7c90c61582978a51')
        self.assertEqual(reviewed_company_id(official|{'company_id':'co:other:explicit'}),'co:other:explicit')
        self.assertNotEqual(reviewed_company_id(official|{'company_name':'北京星尘纪元智能科技有限公司'}),reviewed_company_id(official))


class ArchiveReviewTests(unittest.TestCase):
    def test_only_reviewed_ids_move_and_fallback_target_is_stable(self):
        from record_identity import reconcile_archives
        rows = {e: dict(company_id='',company_name='同名',event_id=e) for e in ('a','b','c')}
        a,b = [stable_id('company',e) for e in ('a','b')]
        group = dict(name='同名',canonical=a,sources=['https://example.org'],
                     archives={a:stable_id('event','a'),b:stable_id('event','b')})
        merged, redirects = reconcile_archives(rows,[group])
        self.assertEqual(redirects,{b:a})
        self.assertEqual(list(merged),list(rows))
        self.assertEqual(merged['b']['company_id'],'a')
        self.assertEqual(merged['c']['company_id'],'')
        self.assertEqual(rows['b']['company_id'],'')
        with self.assertRaises(ValueError):
            reconcile_archives(rows,[group,group])
        with self.assertRaises(ValueError):
            reconcile_archives({'b':rows['b']},[group])
        with self.assertRaises(ValueError):
            reconcile_archives(rows,[dict(group,name='其他')])

    def test_reviewed_variant_applies_only_to_pinned_member(self):
        from record_identity import reconcile_archives
        rows = {k: dict(company_id='',company_name=n,event_id=k)
                for k,n in [('a','公司全称'), ('b','简称'), ('c','简称')]}
        a,b = [stable_id('company',k) for k in ('a','b')]
        group = dict(name='公司全称',canonical=a,archiveNames={b:'简称'},
                     archives={a:stable_id('event','a'),b:stable_id('event','b')},
                     sources=['https://example.org/issuer'])
        merged, links = reconcile_archives(rows,[group])
        self.assertEqual(links, {b:a})
        self.assertEqual(merged['c']['company_id'], '')
        for changed in ({b:'名称已变'}, {a:'简称'}, {'unknown':'简称'}):
            with self.assertRaises(ValueError):
                reconcile_archives(rows,[group | {'archiveNames':changed}])

    def test_full_name_pinned_to_exact_event_and_owner(self):
        from record_identity import reconcile_archives
        rows = {k:dict(company_id='issuer',company_name=n,event_id=k)
                for k,n in [('a','Example'),('b','Example Inc.')]}
        owner = stable_id('company','issuer')
        group = dict(name='Example',canonical=owner,sources=['https://example.org'],
                     archives={owner:stable_id('event','a')},
                     eventNames={owner:{stable_id('event','b'):'Example Inc.'}})
        self.assertEqual(reconcile_archives(rows,[group])[0], rows)
        with self.assertRaises(ValueError):
            reconcile_archives(rows|{'c':dict(rows['b'],event_id='c')},[group])
        with self.assertRaises(ValueError):
            reconcile_archives(rows|{'b':dict(rows['b'],company_name='Example Ltd.')},[group])

    def test_registered_pair_requires_shared_evidence(self):
        from record_identity import reconcile_archives, reconcile_disclosures
        source = 'https://example.org/same'
        rows = {k:dict(event_id=k,company_id='',company_name=k,sources_json=json.dumps([source])) for k in ('x','y')}
        x,y = [stable_id('company',k) for k in rows]
        a,b = [stable_id('event',k) for k in rows]
        group = dict(canonical=x,name='简称',registeredName='甲企业',sources=[source],archives={x:a,y:b},
                     sameDisclosure=dict(primary=a,other=b,source=source,reason='同一披露'))
        with self.assertRaises(ValueError):
            reconcile_archives(rows,[group],{})
        active,_ = reconcile_archives(rows,[group],{k:dict(registeredName='甲企业') for k in (x,y)})
        with self.assertRaises(ValueError):
            reconcile_disclosures({**active,'y':{**active['y'],'sources_json':'[]'}},[group])
        self.assertEqual(reconcile_disclosures(active,[group]),{b:a})
        self.assertEqual(list(active),['x'])
        self.assertEqual(len(active['x']['observations']),2)

    def test_partner_whitespace_preserves_raw_and_explicit_links(self):
        from fund_master import clean_partner_identity
        name = ' 甲 乙有限公司　'
        raw = dict(name=name, existingInstitution=stable_id('institution', name))
        cleaned = clean_partner_identity(raw)
        self.assertEqual(cleaned['name'], '甲 乙有限公司')
        self.assertEqual(cleaned['existingInstitution'], stable_id('institution','甲 乙有限公司'))
        self.assertEqual(raw['name'], name)
        for explicit in (None,'other'):
            partner = dict(raw,existingInstitution=explicit)
            self.assertIs(clean_partner_identity(partner),partner)

    def test_pinned_archive_pairs_retain_both_reports_and_fail_on_drift(self):
        from record_identity import reconcile_disclosures
        rows = {k:dict(event_id=k,company_id='c',company_name='公司',date='2020-04-01',
                       round='A轮',amount='800万美元',sources_json='[]') for k in ('a','b','other')}
        first, second = (stable_id('event',k) for k in ('a','b'))
        group = dict(canonical=stable_id('company','c'),matchingRecords=[
            dict(primary=first,other=second,signature=['2020-04-01','A轮','800万美元'],reason='原档复核')])
        with self.assertRaises(ValueError):
            reconcile_disclosures(rows|{'b':rows['b']|{'round':'B轮'}},[group])
        group['matchingRecords'][0]['otherSignature'] = ['', 'A轮', '800万美元']
        with self.assertRaises(ValueError):
            reconcile_disclosures(rows,[group])
        rows['b']['date'] = ''
        self.assertEqual(reconcile_disclosures(rows,[group]),{second:first})
        self.assertEqual(set(rows),{'a','other'})
        self.assertEqual(len(rows['a']['observations']),2)

    def test_undisclosed_round_needs_pinned_date_and_amount(self):
        from record_identity import reconcile_disclosures
        rows = {k:dict(event_id=k,company_id='c',company_name='公司',date='2020-04-01',
                       round='A轮' if k=='a' else '',amount='800万美元',sources_json='[]') for k in ('a','b')}
        first,second = [stable_id('event',k) for k in ('a','b')]
        pair = dict(primary=first,other=second,signature=['2020-04-01','A轮','800万美元'],
                    otherSignature=['2020-04-01','','800万美元'],reason='原档复核')
        group = dict(canonical=stable_id('company','c'),matchingRecords=[pair])
        for field, idx in [('date',0),('amount',2)]:
            signature = pair['otherSignature'].copy()
            signature[idx] = ''
            with self.assertRaises(ValueError):
                reconcile_disclosures(rows|{'b':rows['b']|{field:''}},
                    [group|{'matchingRecords':[pair|{'otherSignature':signature}]}])
        self.assertEqual(reconcile_disclosures(rows,[group]),{second:first})

    def test_all_pair_conflicts_are_reported_before_any_merge(self):
        from record_identity import reconcile_disclosures
        rows = {k:dict(event_id=k, company_id='c',company_name='公司',date='2020-04-01',
                       round='A轮',amount='800万美元',sources_json='[]') for k in 'abcdef'}
        ids = {k:stable_id('event',k) for k in rows}
        pairs = [dict(primary=ids[x],other=ids[y],signature=['2020-04-01','A轮','800万美元'],
                      reason='原档复核') for x,y in ['ab','cd','ef']]
        rows['d']['round']='B轮'
        rows['e']['company_id']='other'
        group = dict(canonical=stable_id('company','c'),matchingRecords=pairs)
        with self.assertRaises(ValueError) as error:
            reconcile_disclosures(rows,[group])
        self.assertIn(ids['d'],str(error.exception))
        self.assertIn(ids['e'],str(error.exception))
        self.assertEqual(set(rows),set('abcdef'))

    def test_namesakes_link_only_distinct_live_records(self):
        from publish_master import link_namesakes
        rows = {'a':dict(name='甲',events=[]),'b':dict(name='甲',registeredName='甲公司'),
                'c':dict(name='甲',redirect='b'),'d':dict(name='乙')}
        link_namesakes({'00':rows})
        self.assertEqual(rows['a']['namesakes'][0][:2],['b','甲公司'])
        self.assertEqual(len(rows['a']['namesakes']),1)
        self.assertNotIn('namesakes',rows['c'])
        self.assertNotIn('namesakes',rows['d'])

    def test_registered_history_is_pinned_to_both_labels(self):
        from record_identity import reconcile_archives
        a, b = [stable_id('company', k) for k in 'ab']
        url = 'https://example.org/history'
        group = dict(name='甲', canonical=a, sources=[url],
                     archives={a:stable_id('event','a'), b:stable_id('event','b')},
                     registrationEvidence={b:dict(previous='原名', current='现名', source=url)})
        labels = {a:dict(registeredName='现名'), b:dict(registeredName='原名')}
        rows = {k:dict(company_id=k, company_name='甲') for k in 'ab'}
        self.assertEqual(reconcile_archives(rows, [group], labels)[1], {b:a})
        for key in (a, b):
            with self.assertRaises(ValueError):
                reconcile_archives(rows, [group], {**labels, key:dict(registeredName='另一家')})

    def test_three_reports_keep_raw_amounts_and_reject_drift(self):
        from record_identity import reconcile_disclosures
        a, b, c = [stable_id('event', k) for k in 'abc']
        url = 'https://example.org/series-a'
        signature = ['2020-01-01','A','15']
        pair = dict(primary=a, other=b, signature=signature, reason='公告',
                    additionalReports=[dict(id=c, signature=signature)],
                    reviewedAmount=dict(value='10',source=url))
        group = dict(canonical=stable_id('company','x'), sources=[url], matchingRecords=[pair])
        rows = {k:dict(company_id='x',company_name='甲',event_id=k,date=signature[0],
                       round='A',amount='15',sources_json=json.dumps([url])) for k in 'abc'}
        for bad in (dict(amount='12'),dict(company_id='y')):
            with self.assertRaises(ValueError):
                reconcile_disclosures({**rows,'c':{**rows['c'],**bad}}, [group])
        with self.assertRaises(ValueError):
            reconcile_disclosures(rows, [{**group,'sources':[]}])
        self.assertEqual(reconcile_disclosures(rows,[group]), {b:a,c:a})
        self.assertEqual(rows['a']['identityDecision']['fields'], {'amount':'10'})
        self.assertEqual([r['amount'] for r in rows['a']['observations']], ['15']*3)

class SeparateIssuerRounds(unittest.TestCase):
    def test_toll_biotech_joins_the_issuer_only(self):
        import csv
        from pathlib import Path
        group=next(g for g in reviewed_rules()['companies'] if g['name']=='拓领博泰')
        rows=[]
        for n in (45,797):
            with next(Path('historical-financing').glob('*-'+str(n)+'.csv')).open() as f:
                rows.extend(r for r in csv.DictReader(f) if r['company_name']==group['registeredName'])
        rows.append(dict(event_id='cv:flash:90378',company_id='',date_key='2026-12-18',round='B轮',
                         company_name='拓领博泰',date_kind='报道日期',amount='数亿元',
                         sources_json=json.dumps(group['issuerEvidence'])))
        self.assertEqual(len(rows),4)
        active,redirects,deals=normalize_rows(rows)
        self.assertEqual(redirects,{'3bff9aa2c5b28cd1fb7b93c4':'389ac181c964e07e52fe4021'})
        self.assertFalse(deals)
        self.assertEqual(set(active),{r['event_id'] for r in rows})
        self.assertEqual({r['company_id'] for r in active.values()},{group['id']})
        self.assertEqual({r['date_key'] for r in active.values() if r['date_key'].startswith('2026')},
                         {'2026-04-17','2026-12-18'})
        other=dict(rows[-1],event_id='cv:flash:other',sources_json='[]')
        self.assertFalse(normalize_rows([other])[0][other['event_id']]['company_id'])

class RecentIssuerBinding(unittest.TestCase):
    def test_chituo_source_binding_preserves_prior_round(self):
        from record_identity import normalize_rows, stable_id
        owner='co:full_legal_name:ea622a3d9e5d2e164ab6c0f1b3578100'
        old=dict(event_id='historical-round',company_id=owner,company_name='浙江驰拓科技有限公司',
                 date_key='2026-06-26',round='C轮',date_kind='历史披露',amount='未披露',sources_json='[]')
        new=dict(old,event_id='cv:flash:90391',company_id='',company_name='驰拓科技',
                 date_key='2026-12-23',date_kind='投中网报道日期',amount='超10亿元',
                 sources_json=json.dumps(['https://www.chinaventure.com.cn/flash/20261223-90391.html']))
        merged, redirects, event_redirects=normalize_rows([old,new])
        self.assertEqual(set(merged),{old['event_id'],new['event_id']})
        self.assertEqual(merged[new['event_id']]['company_id'],owner)
        self.assertEqual(redirects[stable_id('company',new['event_id'])],stable_id('company',owner))
        self.assertFalse(event_redirects)
        unrelated=dict(new,event_id='other',sources_json='[]')
        self.assertEqual(normalize_rows([unrelated])[0]['other']['company_id'],'')
