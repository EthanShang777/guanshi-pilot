"""Isolated D1 budget and continuation tests. No network or deployment."""
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
from urllib.error import HTTPError

import d1_budget as budget
import history_queue as queue
import ledger_resume
with patch.dict(os.environ, ACCOUNT='offline'):
    import d1
    from history_worker import finance_batch


class Budget(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,ACCOUNT='test-account',CF_TOKEN='fiction',
            GITHUB_ACTIONS='true',GITHUB_RUN_ID='1',GITHUB_RUN_ATTEMPT='1',RUNNER_TEMP=str(self.root),
            GITHUB_STEP_SUMMARY=str(self.root/'summary')))
        self.clock=self.enterContext(patch.object(budget.time,'time',return_value=1798243200))
        self.fetch=self.enterContext(patch.object(budget.urllib.request,'urlopen',side_effect=AssertionError('network')))

    def test_graphql_and_local_usage(self):
        self.fetch.side_effect=None
        self.fetch.return_value=io.BytesIO(json.dumps(dict(data=dict(viewer=dict(accounts=[
            dict(d1AnalyticsAdaptiveGroups=[dict(sum=dict(rowsRead=3749999,rowsWritten=0))])])))).encode())
        budget.before(True)
        budget.record({'rows_read':1})
        with self.assertRaisesRegex(RuntimeError,'reserve'):budget.before(True)
        budget.before(False)
        self.fetch.assert_called_once()
        req=self.fetch.call_args.args[0]
        self.assertEqual(req.full_url,'https://api.cloudflare.com/client/v4/graphql')
        self.assertNotIn('databaseId',req.data.decode())
        self.assertNotIn('fiction',(self.root/'summary').read_text())

    def test_unknown_is_not_zero(self):
        self.fetch.side_effect=TimeoutError()
        budget.before(False)
        self.assertIsNone(json.loads(budget.job_file().read_text())['used'])
        self.assertIn('unknown',(self.root/'summary').read_text())

    def test_midnight_utc_and_write_reserve(self):
        with patch.object(budget,'observe',side_effect=[[5,80000],[3,0]]) as observe:
            with self.assertRaisesRegex(RuntimeError,'reserve'):budget.before(True)
            budget.before(False)
            budget.record(exhausted=True)
            with self.assertRaisesRegex(RuntimeError,'exhausted'):budget.before()
            self.clock.return_value+=86400
            budget.before(True)
            self.assertEqual(observe.call_count,2)

    def test_query_error_and_quota_are_distinct(self):
        with self.assertRaisesRegex(RuntimeError,'7500'):
            budget.check_errors({'errors':[{'code':7500,'message':'SQL syntax'}]})
        self.assertFalse(budget.job_file().exists())
        body=json.dumps({'errors':[{'code':7500,'message':'daily row read limit reached'}]}).encode()
        self.fetch.side_effect=HTTPError('http://example.invalid',429,'error',{},io.BytesIO(body))
        with patch.object(d1.time,'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError,'quota'):d1.api('/query',{'sql':'SELECT 1'})
            sleep.assert_not_called()
        self.fetch.assert_called_once()
        with self.assertRaisesRegex(RuntimeError,'exhausted'):d1.database()

    def test_no_replay_of_mutations(self):
        body={'sql':'UPDATE example SET name=?'}
        self.fetch.side_effect=HTTPError('http://example.invalid',429,'error',{},io.BytesIO(b'{}'))
        with patch.object(d1.time,'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError,'429'):d1.api('/query',body)
            sleep.assert_not_called()
        self.fetch.assert_called_once()

    def test_optional_stops_before_sql(self):
        with patch.object(budget,'observe',return_value=[4010000,0]):
            with self.assertRaisesRegex(RuntimeError,'reserve'):d1.database(optional=True)
        self.fetch.assert_not_called()

    def test_indexed_probe_only_defers(self):
        mock=Mock(return_value=[dict(event_id='a')])
        self.assertFalse(finance_batch.awaiting_acceptance('db',[],mock))
        mock.assert_not_called()
        self.assertTrue(finance_batch.awaiting_acceptance('db',[{'event_id':'a'}]*2,mock))
        self.assertEqual(mock.call_args.args[-1],['["a"]'])
        self.assertTrue(mock.call_args.args[1].startswith('SELECT event_id'))
        mock.return_value=[]
        self.assertFalse(finance_batch.awaiting_acceptance('db',[{'event_id':'a'}],mock))

    def test_no_full_scan_when_already_synchronized(self):
        with (patch.object(queue,'pending',return_value=[]),patch.object(queue,'compile_plan'),
              patch.object(finance_batch,'outstanding',return_value=[{'event_id':'a'}]),
              patch.object(finance_batch,'candidates',return_value=[('id',{'company':'test'})]),
              patch.object(finance_batch,'evidence_keys',return_value={}),
              patch('qcc_packet.inbox',return_value=[]),patch.object(d1,'database',return_value='db'),
              patch.object(d1,'query',return_value=[{'event_id':'a'}]),
              patch('publish_master.cloud_rows',side_effect=AssertionError('full scan'))):
            finance_batch.main(self.root,1000)


class Resume(TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(TemporaryDirectory()))
        self.state=self.tmp/'history-receipt'
        self.env=self.tmp/'env'
        self.enterContext(patch.dict(os.environ,GITHUB_ENV=str(self.env),RUNNER_TEMP=str(self.tmp),
                                        GITHUB_RUN_ID='30',GITHUB_RUN_ATTEMPT='1'))
        self.row={field:'a' for field in queue.FIELDS['event_key'].split()}
        check=dict(template='event_key',key='a',states=[{}, {'a':queue.digest(self.row)}])
        self.plan=dict(snapshot='a'*40,files={},entries=[{}],checks=[check],web={})
        queue.save(self.tmp/'synchronized-history/snapshot.json',self.plan | {'d1Pre':[]})
        self.result=dict(success=True,results=[self.row],meta=dict(rows_written=0,changed_db=False,rows_read=1))
        self.read=self.enterContext(patch.object(queue,'fixed_results',side_effect=lambda *_:iter([self.result])))

    def prepare(self):
        self.plan['d1Pre']=queue.prepare_database(self.plan,self.state)
        queue.save(self.state/'snapshot.json',self.plan)
        os.environ['D1_SYNCED_PRECHECK']=self.env.read_text().strip().split('=')[1]

    def test_one_precheck_independent_post(self):
        self.prepare()
        ledger_resume.verify_synced()
        self.assertEqual(self.read.call_count,1)
        self.result['results']=[]
        with self.assertRaisesRegex(ValueError,'differs'):
            queue.read_database(self.plan['checks'],'post',pre=self.plan['d1Pre'])
        self.assertEqual(self.read.call_count,2)

    def test_attempt_and_metrics_bound(self):
        self.prepare()
        with patch.dict(os.environ,GITHUB_RUN_ATTEMPT='2'):
            with self.assertRaisesRegex(ValueError,'Changed D1'):ledger_resume.verify_synced()
        self.plan['d1Pre'][0]['writes']=1
        queue.save(self.state/'snapshot.json',self.plan)
        with self.assertRaisesRegex(ValueError,'Changed D1'):ledger_resume.verify_synced()

    def test_partial_or_mutated_stops_before_binding(self):
        self.result['results']=[]
        with self.assertRaisesRegex(ValueError,'differs'):self.prepare()
        self.assertFalse(self.env.exists())
        self.result['meta']['changed_db']=True
        with self.assertRaisesRegex(ValueError,'zero-write'):self.prepare()

    def test_fresh_precheck_remains_flexible(self):
        self.result['results']=[]
        pre=queue.prepare_database(self.plan,self.tmp/'different')
        self.assertFalse(pre[0]['final'])
        self.assertFalse(self.env.exists())
