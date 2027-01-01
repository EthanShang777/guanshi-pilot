import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recent_company import linkage_differences
from history_worker.linkage_audit import qcc_replay


class LinkageAuditTest(unittest.TestCase):
    def test_read_only_comparison_requires_all_levels_and_totals(self):
        import publication_guard as guard
        from history_worker.linkage_audit import coverage_check
        before=dict(run='1',rows={'id':[3,3,3]},introduced=1,cohort=1,recent=[],window=[])
        after=dict(before,run='2')
        with TemporaryDirectory() as d, patch.dict(os.environ,GITHUB_RUN_ID='2'), \
                patch.object(guard,'baseline',return_value=before), patch.object(guard,'live',return_value={}), \
                patch.object(guard,'snapshot',return_value=after) as check:
            root=Path(d)
            (root/'identity.json').write_text('{"company":{}}')
            (root/'financing-profiles.json').write_text('{}')
            coverage_check(root,{}, {})
            check.assert_called_once_with(root,'2',candidate=True)
            for change in (dict(rows={'id':[3,1,3]}),dict(rows={'id':[3,3,0]}),
                           dict(introduced=0),dict(cohort=0),dict(financing={'errors':['broken']})):
                check.return_value=after|change
                with self.assertRaises(ValueError):
                    coverage_check(root,{}, {})

    def test_diagnostic_preserves_every_link(self):
        parties=[['A','institution.html?id='+'a'*24]]
        row=['a','name',[],'2026-12-26','sector','Seed','250万美元',['A'],'','','','company']
        deal=dict(companyHref='company',parties=parties,investors=['A'],day=row[3],
                  stage=row[5],amount=row[6],sources=['source'])
        event=['url',row[3],row[5],row[6],parties,['source']]
        def errors(d=deal,events=None,overview=True):
            return linkage_differences(row,d,[event] if events is None else events,False,False,
                                       {'events':['a'] if overview else []})
        self.assertEqual(errors(),[])
        for key,tag in [('companyHref','companyHref'),('investors','investors'),('parties','partyNames'),
                        ('amount','indexAmount'),('stage','dayStage'),('day','dayStage')]:
            self.assertIn(tag,errors(deal|{key:[]}))
        for i,tag in [(1,'companyTerms'),(2,'companyTerms'),(3,'companyTerms'),
                      (4,'companyParties'),(5,'companySources')]:
            altered=list(event)
            altered[i]=None
            self.assertEqual(errors(events=[altered]),[tag])
        self.assertEqual(errors(events=[event,event]),['eventCount'])
        self.assertEqual(errors(events=[]),['eventCount'])
        self.assertEqual(errors(overview=False),['overview'])

    def test_replay_is_local_and_refuses_known_or_disputed_events(self):
        with patch.dict(os.environ,ACCOUNT='offline'),patch.object(sys,'path',['history_worker',*sys.path]):
            import qcc_packet as q
            name='Verified Holdings, Inc.'
            day='2020-01-01'
            c,e=q.identity(name,day,'B轮')
            x=dict(company=name,brand='Verified Holdings',cid=c,eid=e,day=day,stage='B轮',amount='',
                   actors=['启明创投'],source='https://www.qcc.com/investor/'+'b'*32+'.html',firm='',page=1,row=1)
            with TemporaryDirectory() as tmp:
                root=Path(tmp)
                dst=root/'preparation/qcc-candidates'/('b'*32+'.json')
                dst.parent.mkdir(parents=True)
                dst.write_text(json.dumps([x,x]))
                self.assertEqual(qcc_replay([],root),{e})
                self.assertFalse(qcc_replay([q.record(x)],root))
                dst.write_text(json.dumps([x,dict(x,amount='100万元')]))
                self.assertFalse(qcc_replay([],root))
                self.assertEqual(list(root.rglob('*.json')),[dst])

    def test_linkage_dispatch_cannot_stage_or_publish(self):
        flow=Path('.github/workflows/history-finance-preflight.yml').read_text()
        probe,other=flow.split('  links:\n')[1].split('\n  verify:\n')
        self.assertIn('inputs.linkage_only && !inputs.enqueue',probe)
        self.assertIn('ref: codex/company-classification-state',probe)
        self.assertIn('sparse-checkout: classification-state.json',probe)
        self.assertIn('!inputs.linkage_only',other.splitlines()[0])
        for forbidden in ('contents: write','git push','publish_master.py','sync_financing.py','enqueue.py'):
            self.assertNotIn(forbidden,probe)


class EventReadbackTest(unittest.TestCase):
    def test_public_review_set_includes_unmatched_alias_and_shared_event(self):
        from history_worker.event_readback import pins, reconcile
        report=reconcile([],pins())
        self.assertEqual(report['counts']['expected'],31)
        self.assertIn('f0d3a59baa04fc43f92b7101',report['events'])
        self.assertTrue(all(r['missing'] for r in report['events'].values()))

    def test_comparison_never_joins_on_signature_or_exposes_raw_keys(self):
        from history_worker.event_readback import reconcile, stable_id, token
        event=stable_id('event','sensitive-key')
        owner=stable_id('company','internal-company')
        member=[owner,event,token([]),0]
        groups=[['2011-01-01','B','1万美元',[member,['other',*member[1:]]]]]
        row=dict(event_id='sensitive-key',company_id='internal-company',date_key='2011-01-01',
                 round='B',amount='1万美元',sources_json='[]',investors_json='[]')
        result=reconcile([row,dict(row,event_id='unrelated')],groups)
        self.assertEqual(result['counts']['exactFields'],1)
        self.assertEqual(result['events'][event]['differed'],[[],['company']])
        self.assertNotIn('internal-company',str(result))
        self.assertNotIn('sensitive-key',str(result))
        wrong=reconcile([dict(row,amount='2万美元',sources_json='["article"]')],groups)
        self.assertEqual(wrong['events'][event]['differed'][0],['amount','sources'])
        with self.assertRaises(ValueError):
            reconcile([row,row],groups)

    def test_blocked_sector_diagnostics_do_not_disclose_fields(self):
        from history_worker.linkage_audit import subsector_mismatch
        decision=dict(root='ai',raw='AI',group='x',direction='y',url='url',legal='internal')
        row=dict(name='private',primaryId='ai',sub='AI',identityWarning=True)
        with patch('profile_subsectors.public_path',return_value=('ai','x','z')):
            flags=subsector_mismatch('a'*24,decision,row,['ai','AI'],{})
        self.assertTrue(flags['disputed'])
        self.assertFalse(flags['legalMatches'])
        self.assertEqual(flags['pathMatches'],[True,True,False])
        self.assertNotIn('private',str(flags))
        self.assertNotIn('internal',str(flags))
        self.assertTrue(subsector_mismatch('a'*24,decision,{},None,{})['missing'])

class CoInvestorAudit(unittest.TestCase):
    def test_no_new_event_from_an_actor_difference(self):
        from history_worker.coinvestors import audit_existing
        from record_identity import stable_id
        from portfolio_review import token
        e=stable_id('event','E')
        terms=[stable_id('company','C'),'样本有限公司','2025-01-02','A轮','1亿元']
        row=dict(company_id='C',company_name=terms[1],event_id='E',round='A轮',amount='1亿元',date_key=terms[2],
                 investors_json=json.dumps([dict(name='甲方资本')]))
        original=dict(row)
        pins={e:dict(terms=token(terms),pe=[token([e,'乙方资本']),token([e,'甲方资本'])])}
        offline=dict(eid='E',cid='C',company=terms[1],day=terms[2],stage=terms[3],amount=terms[4],actors=['甲方资本','乙方资本'])
        out=audit_existing([row],pins,[offline,offline])
        self.assertEqual(out['publicDifferences'],{e:1})
        self.assertEqual(out['counts']['peBackedByDatabase'],1)
        self.assertEqual(out['counts']['offlineReview'],1)
        self.assertEqual(row,original)
        self.assertNotIn('乙方资本',str(out))
        self.assertFalse(audit_existing([dict(row,amount='2亿元')],pins,[offline])['publicDifferences'])
        with self.assertRaises(ValueError):audit_existing([row,row],pins,[])
        combined=dict(row,investors_json=json.dumps(['甲方资本和乙方资本']))
        held=audit_existing([combined],pins,[])
        self.assertEqual(held['counts']['combinedReview'],2)
        self.assertFalse(held['publicDifferences'])
        # Don't split a name like 和创 or guess an unknown second participant.
        partial=dict(row,investors_json=json.dumps(['甲方资本和另一机构']))
        self.assertEqual(audit_existing([partial],pins,[])['publicDifferences'],{e:2})
        first=token([e,'甲方 资本'])
        spaced={e:dict(terms=token(terms),pe=[first],spacing={first:token([e,'甲方资本'])})}
        check=audit_existing([row],spaced,[])
        self.assertEqual(check['counts']['spacingReview'],1)
        self.assertEqual(check['counts']['peBackedByDatabase'],0)
        self.assertFalse(check['publicDifferences'])
