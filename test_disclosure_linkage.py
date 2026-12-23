import csv
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from disclosure_linkage import candidates, check_reviewed
from financing_history import reconcile_history
from record_identity import snapshot_revision, compatible_snapshot
from record_identity import event_decision, normalize_rows, reviewed_rules, stable_id
with patch.dict(os.environ, ACCOUNT='offline'):
    from sync_financing import daily_row, match_status, sync_reviewed_observation


class Linkage(unittest.TestCase):
    def test_classification_waits_before_writing_or_dispatching(self):
        import classification_publish as delivery
        with TemporaryDirectory() as folder, patch.object(delivery,'command') as git, \
                patch.object(delivery,'api') as api, patch('classification_deferred.active_ledger',return_value={}), \
                patch('release_order.blocked',return_value=None), patch.object(delivery,'DATA',str(Path(folder)/'unused')), \
                patch('classification_scope.live_records') as live, patch('classification_scope.queue_scope') as scope:
            output=Path(folder)/'classification.json'
            output.write_text('{"schemaVersion":1,"companies":{}}')
            live.return_value={'version':reviewed_rules()['version']-1}
            delivery.publish(output,'EthanShang777/guanshi-pilot')
            receipt=json.loads((Path(folder)/'publication-report.json').read_text())
            self.assertEqual(receipt['status'],'checkpointed')
            self.assertNotEqual(receipt['publicIdentity'],receipt['requiredIdentity'])
            self.assertFalse(Path(delivery.DATA).exists())
            scope.assert_not_called()
            api.assert_not_called()
            self.assertEqual([c.args[1] for c in git.call_args_list],['fetch','checkout'])
            revision=snapshot_revision(reviewed_rules())
            for stale in ({'version':revision['version']},dict(revision,reviewHash='0'*64)):
                live.return_value=stale
                delivery.publish(output,'EthanShang777/guanshi-pilot')
                receipt=json.loads((Path(folder)/'publication-report.json').read_text())
                self.assertEqual(receipt['status'],'checkpointed')
                scope.assert_not_called()
                api.assert_not_called()
            live.return_value=revision
            scope.side_effect=RuntimeError('entered normal scope check')
            with self.assertRaisesRegex(RuntimeError,'normal scope check'):
                delivery.publish(output,'EthanShang777/guanshi-pilot')
            api.assert_not_called()

    def test_rule_content_and_version_both_must_match(self):
        rules=reviewed_rules()
        marker=snapshot_revision(rules)
        reordered=dict(reversed(list(rules.items())))
        self.assertTrue(compatible_snapshot(marker,reordered))
        self.assertFalse(compatible_snapshot(marker,dict(rules,scopeReviews=rules['scopeReviews'][1:])))
        self.assertFalse(compatible_snapshot(dict(marker,version=rules['version']-1),rules))

    def test_research_only_uses_a_verified_compatible_snapshot(self):
        import research_cycle
        revision=snapshot_revision(reviewed_rules())
        with patch('classification_publish.api',return_value={'workflow_runs':[]}), \
                patch('classification_publish.accepted_snapshot',return_value='123') as accept, \
                patch('research_cycle.live_reader') as read:
            for stale in ({'version':revision['version']},dict(revision,reviewHash='0'*64)):
                read.return_value.return_value=json.dumps(stale)
                with self.assertRaisesRegex(ValueError,'identity version differs'):
                    research_cycle.publication_base()
                accept.assert_not_called()
            read.return_value.return_value=json.dumps(revision)
            self.assertEqual(research_cycle.publication_base(),'123')

    def setUp(self):
        self.primary='public:historical-disclosure:f4efe1b6085cb2634a81db'
        self.member='cv:flash:90346'
        self.event=dict(id='90346',company='潞晨科技（HPC-AI Tech）',day='2026-12-09',
                        sector='待归类',title='潞晨科技（HPC-AI Tech）完成新一轮融资',round='',
                        investors=['OPPO','光环新网','中文在线'],
                        sources=['https://www.chinaventure.com.cn/flash/20261209-90346.html'])
        self.flash=daily_row(self.event | {'investors':[]})
        with Path('historical-financing/2026-12-12-mixed-verified-1471.csv').open() as f:
            self.history=next(r for r in csv.DictReader(f) if r['event_id']==self.primary)
        self.rule=event_decision(self.history)

    def test_real_disclosures_keep_both_sources_and_one_event(self):
        projected,_=reconcile_history([self.flash,self.history],[self.event])
        self.assertEqual(self.flash['investors_json'],'[]')
        self.assertEqual(projected,reconcile_history(projected,[self.event])[0])
        self.assertEqual(len(json.loads(projected[0]['investors_json'])),3)
        result=normalize_rows(projected)
        self.assertEqual(normalize_rows(reversed(projected)),result)
        active,companies,deals=result
        self.assertEqual(list(active),[self.primary])
        self.assertEqual(companies,{'912b67d15b655120954b6042':'9acabbc46e011ac020cef70a'})
        self.assertEqual(deals,{'2d93139f92bdad3746bada37':'bdcefacb4d5cc3c0ebbb238e'})
        owner=active[self.primary]
        self.assertEqual((owner['date_key'],owner['round'],owner['amount']),('2026-12-08','B+轮','未披露'))
        self.assertEqual(len(owner['observations']),2)
        self.assertIn(self.event['sources'][0],json.loads(owner['sources_json']))

    def test_unknown_stage_and_multi_round_safety(self):
        self.assertEqual(event_decision(self.flash | dict(company_id=None,round=None,amount=None)),self.rule)
        for change in [dict(first_close=True),dict(title='连续完成两轮融资'),dict(title='拟融资'),
                       dict(day='2026-12-10'),dict(sources=['https://example.org/other'])]:
            rows,_=reconcile_history([self.flash],[self.event|change])
            self.assertEqual(rows[0],self.flash)
        for row in [self.history,self.flash]:
            for change in [dict(company_id='other'),dict(date_key='2026-12-10'),
                           dict(round='A轮'),dict(amount='71亿元'),dict(sources_json='[]'),
                           dict(investors_json='[{"name":"其他机构"}]')]:
                with self.assertRaises(ValueError):event_decision(row|change)

    def test_replayed_flash_has_zero_writes(self):
        with patch('sync_financing.query') as query:
            query.side_effect=[[self.history],[],[self.flash],[]]
            self.assertEqual(sync_reviewed_observation('offline',daily_row(self.event),self.rule),0)
        with patch('sync_financing.query',return_value=[]) as query:
            self.assertIsNone(sync_reviewed_observation('offline',self.flash,self.rule))
            query.assert_called_once()

    def test_alternate_spelling_never_auto_merges(self):
        incoming=daily_row(self.event|dict(id='88888',company='甲乙丙（ABC Robot）',
                           sources=['https://www.chinaventure.com.cn/flash/20261209-88888.html']))
        existing=self.history|dict(event_id='other',company_id='issuer',company_name='北京甲乙丙有限公司',
                                   raw_company_key='北京甲乙丙有限公司')
        self.assertEqual(match_status(incoming,existing,set()),'uncertain')
        self.assertEqual(match_status(incoming|dict(investors_json='[]'),existing,set()),'different')
        self.assertIsNone(event_decision(incoming))

    def test_candidates_and_links(self):
        cid=stable_id('company',self.history['company_id'])
        old=stable_id('company',self.member)
        key=stable_id('event',self.primary)
        flash=stable_id('event',self.member)
        actors=self.event['investors']
        current=[key,'潞晨科技',[],'2026-12-08','','B+轮','未披露',actors,'','','','company.html?id='+cid]
        other=[flash,self.event['company'],[],'2026-12-09','','','',[],'','','','company.html?id='+old]
        self.assertEqual(len(candidates([other,current],[self.event])),1)
        for field,value in [(3,'2026-11-30'),(5,'B轮'),(1,'潞晨科技（深圳）'),(11,current[11])]:
            changed=list(other)
            changed[field]=value
            self.assertFalse(candidates([changed,current],[self.event]))
        redirect={'deal':{flash:key},'company':{old:cid}}
        records={key:dict(sources=self.rule['primarySources']),old:dict(redirect=cid),flash:dict(redirect=key)}
        def check(rows):return check_reviewed(rows,redirect,reviewed_rules()['events'],lambda _,k:records[k])
        self.assertEqual(check([current]),[dict(report=flash,deal=key,company=cid)])
        with self.assertRaises(ValueError):
            check_reviewed([],redirect,[self.rule],None,window=('2026-12-05','2026-12-15'))
        with self.assertRaises(ValueError):check([current,other])
        with self.assertRaises(ValueError):check([[*current[:7],actors[:2],*current[8:]]])
        records[old]={}
        with self.assertRaises(ValueError):check([current])
