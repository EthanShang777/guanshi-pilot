"""Run the coordinator against synthetic job artifacts and real local batch gates."""
import json
from unittest.mock import patch

import history_queue as queue
import publication_guard as guard
import safe_batch
import synced_recovery as sr
from test_safe_batch import BatchFixture, get, A, B, C
from test_synced_recovery import RecoveryFixture


class LinkedFixture(RecoveryFixture, BatchFixture):
    def setUp(self):
        RecoveryFixture.setUp(self)
        self.ledger = self.saved = b'{"events":[]}'
        BatchFixture.setUp(self)
        self.changed = ''
        self.store = self.tmp/'issuer-recovery'
        self.bundle = self.store/'batches'/'100'
        for name in ('company-coverage','classification-levels','recent-financing-company-audit'):
            self.change(self.new,name,lambda obj:obj.update(run='100'))
        self.inputs_dir = self.old.parent
        self.env.update(ISSUER_BATCH_INPUTS=str(self.inputs_dir),ISSUER_BASELINE_PIN=self.pin)
        self.old=self.old.rename(self.inputs_dir/'published')
        self.new=self.new.rename(self.inputs_dir/'candidate')
        self.seal()

    def seal(self):
        statefile=self.inputs_dir/'company-input.json'
        queue.save(statefile,self.state)
        after=guard.snapshot(self.new/'records','100',candidate=True)
        report=guard.compare(get(self.old,'publication-coverage'),after,{})
        report['financing']=after['financing']
        self.report=json.loads(json.dumps(report))
        guard.bind_batch_inputs(self.report,self.new,statefile,get(self.old,'company-coverage'))

    def assert_pending(self):
        review,=(self.store/'reviews').glob('*.json')
        self.assertEqual(queue.load(review)['financing']['issuerAudit']['quarantine'],
                         self.report['financing']['issuerAudit']['quarantine'])
        self.assertFalse((self.tmp/'synced-recovery.json').exists())
        self.assertFalse((self.tmp/'output').exists())
        self.send.assert_not_called()


class Linked(LinkedFixture):
    def test_conflict_before_business_fix_and_repeat(self):
        self.assertEqual(self.phase(),'batch_staged')
        self.assert_pending()
        receipt=queue.load(self.bundle/'receipt.json')
        self.assertEqual(receipt['updated'],[C])
        self.assertEqual(receipt['held'],[A,B])
        self.assertEqual(receipt['output'],safe_batch.fingerprint(self.bundle/'site'))
        self.assertEqual(get(self.bundle/'site','company-overview-aa')[A],
                         get(self.old,'company-overview-aa')[A])
        self.env['GITHUB_RUN_ID']='201'
        with patch.object(safe_batch,'stage',side_effect=AssertionError):
            self.assertEqual(self.phase(),'batch_already_staged')
        self.assert_pending()

    def test_missing_inputs_then_resume(self):
        with patch.dict(self.env,ISSUER_BATCH_INPUTS=''):
            self.assertEqual(self.phase(),'batch_waiting_inputs')
        self.assert_pending()
        self.assertEqual(self.phase(),'batch_staged')
        self.assert_pending()

    def test_missing_seal(self):
        self.report.pop('batchInputs')
        self.assertEqual(self.phase(),'batch_waiting_inputs')
        self.assert_pending()

    def test_mixed_error(self):
        self.report['financing']['errors'].append(['issuer_amount','event'])
        self.assertEqual(self.phase(),'manual_review')
        self.assert_pending()

    def test_no_independent_update(self):
        self.state['profileChecks'].clear()
        self.seal()
        self.assertEqual(self.phase(),'batch_blocked')
        self.assertFalse(self.bundle.exists())
        self.assert_pending()

    def test_wrong_report_revision(self):
        self.report['financing']['issuerAudit']['quarantine'][0]['revision']='f'*64
        self.assertEqual(self.phase(),'batch_blocked')
        self.assert_pending()

    def test_stale_queue_keeps_review(self):
        self.pending.side_effect=[self.entries,[]]
        with self.assertRaises(ValueError):
            self.phase()
        self.assert_pending()

    def test_input_drift(self):
        for path in (self.new/'index.html', self.old/'index.html', self.inputs_dir/'company-input.json'):
            original=path.read_bytes()
            path.write_text('{}')
            self.assertEqual(self.phase(),'batch_blocked')
            path.write_bytes(original)
            self.assertFalse(self.bundle.exists())
            self.assert_pending()

    def test_superseded_mid_build(self):
        original=safe_batch.stage
        def advance(*args,**kwargs):
            result=original(*args,**kwargs)
            self.runs.append(dict(self.run,id=101,run_number=8,status='queued'))
            return result
        with patch.object(safe_batch,'stage',advance):
            self.assertEqual(self.phase(),'batch_blocked')
        self.assertFalse(self.bundle.exists())
        self.assert_pending()

    def test_changed_receipt_never_reused(self):
        self.assertEqual(self.phase(),'batch_staged')
        (self.bundle/'site'/'index.html').write_text('modified')
        self.assertEqual(self.phase(),'batch_blocked')
        self.assert_pending()

    def test_not_business_dispatch_even_after_reservation(self):
        self.changed='company_enrichment.py'
        queue.save(self.tmp/'synced-recovery.json',dict(source=100,head=self.head,inputs=self.inputs))
        self.artifacts.append(dict(name='synced-recovery-100-1',expired=False,workflow_run={'id':200}))
        self.assertEqual(self.phase('send'),'manual_review')
        self.send.assert_not_called()
        self.assertFalse(self.bundle.exists())

    def test_real_failed_gate_handoff(self):
        import os
        from pathlib import Path
        def local(name):
            return self.new/'records' if name=='public/records' else Path(name)
        with patch.object(guard,'Path',side_effect=local), patch.dict(os.environ,GITHUB_RUN_ID='100',
                RUNNER_TEMP=str(self.inputs_dir),ASSETS_ONLY='false'), \
                patch.object(guard,'live',return_value=get(self.old,'company-coverage')), \
                patch.object(guard,'baseline',return_value=get(self.old,'publication-coverage')), \
                self.assertRaisesRegex(SystemExit,'Financing integrity errors'):
            guard.main()
        self.report=queue.load(self.inputs_dir/'coverage-preflight.json')
        self.assertEqual(self.phase(),'batch_staged')
        self.assert_pending()
        review,=(self.store/'reviews').glob('*.json')
        self.assertEqual(queue.load(review)['status'],'pending')
        self.assertNotIn('profileChecks',review.read_text())
        self.assertNotIn('losses',queue.load(review))

    def test_separate_revisions_are_preserved(self):
        self.env['ISSUER_BATCH_INPUTS']=''
        self.assertEqual(self.phase(),'batch_waiting_inputs')
        self.report['financing']['issuerAudit']['quarantine'][0]['revision']='e'*64
        self.assertEqual(self.phase(),'batch_waiting_inputs')
        self.assertEqual(len(list((self.store/'reviews').glob('*.json'))),2)
        self.send.assert_not_called()

    def test_unrelated_coverage_loss(self):
        from test_safe_batch import put, D
        self.change(self.old,'company-overview-aa',lambda rows:rows[D].update(
            intro=dict(title='原有资料',url='https://example.org/other')))
        put(self.old,'publication-coverage',guard.snapshot(self.old/'records','1'))
        self.env['ISSUER_BASELINE_PIN']=safe_batch.fingerprint(self.old)
        self.seal()
        self.assertEqual(self.phase(),'batch_blocked')
        self.assert_pending()

    def test_unsafe_boundary(self):
        self.steps['Deploy published pages']='success'
        with self.assertRaises(ValueError):
            self.phase()
        self.assertFalse(self.store.exists())
        self.send.assert_not_called()

    def test_review_artifact_scope(self):
        from pathlib import Path
        text=Path(sr.WORKFLOW).read_text()
        step=text.split('Preserve pending issuer reviews')[1].split('      - name:')[0]
        self.assertIn("if: always()",step)
        self.assertIn("issuer-recovery/reviews/*.json",step)
        self.assertNotIn('batches',step)
