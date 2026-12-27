"""Synthetic observer fixtures only. No API, production snapshots or dispatch."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

# Keep the observer's own financing_scope.py out of later publisher imports.
with patch.object(sys, 'path', [str(Path(__file__).parent / 'cloud-watch'), *sys.path]):
    import daily_status as status
    import page_recovery as pages
    import routine
import publish_research as research


class DailyStatus(unittest.TestCase):
    def setUp(self):
        self.run = dict(id=101, run_attempt=1, conclusion='success')
        self.steps = dict.fromkeys((
            status.FREEZE, status.PREPARE, status.SYNC, status.HISTORY, status.SNAPSHOT,
            pages.COVERAGE_GATE, pages.UPLOAD, pages.DEPLOY, 'Save ledger and pages',
            *status.HISTORY_READBACK, *status.PAGE_READBACK), 'success')
        self.steps[pages.RETRY] = 'skipped'
        self.jobs = {'automatic': ['success', {}], 'update': ['success', self.steps]}
        self.cache = {'101-1': self.jobs, '102-1': {'automatic': ['success', {}],
                                                 'update': ['skipped', {}]}}
        self.guard = dict(self.run, id=102)

    def summary(self, *runs, gates=None, synced=None):
        return status.summarize('2026-12-26', runs, self.cache, gates or {}, synced or {})

    def block(self):
        self.run['conclusion'] = self.jobs['update'][0] = 'failure'
        self.steps[pages.COVERAGE_GATE] = 'failure'
        self.steps.update(dict.fromkeys((*status.HISTORY_READBACK, *status.PAGE_READBACK, pages.DEPLOY, pages.UPLOAD), 'skipped'))

    def test_split_categories_do_not_log_identifiers(self):
        errors = [['issuer_credit_split','private'],['issuer_legal_split','private'],['issuer_amount']]
        report = dict(financing=dict(errors=errors),losses=[],reducedTotals=[])
        self.assertEqual(status.gate_reasons(report),
                         ['issuer_legal_split','issuer_credit_split','financing_integrity'])

    def test_unstarted_running_and_unknown(self):
        self.assertEqual(self.summary()['status'], 'not_started')
        self.assertEqual(self.summary(dict(self.run, conclusion=None))['status'], 'running')
        self.assertEqual(self.summary(dict(self.run, run_attempt=2))['status'], 'unknown')

    def test_guard_without_real_update(self):
        self.assertEqual(self.summary(self.guard)['status'], 'guard_only')
        self.assertFalse(self.summary(self.guard)['complete'])

    def test_guard_after_verified_update(self):
        result = self.summary(self.guard, self.run)
        self.assertTrue(result['complete'])
        self.assertEqual(result['skipped'], [102])
        self.assertEqual(result['status'], 'verified')

    def test_missing_steps_fail_closed(self):
        for key in tuple(self.steps):
            with self.subTest(step=key):
                value = self.steps.pop(key)
                self.assertFalse(self.summary(self.run)['complete'])
                self.steps[key] = value

    def test_valid_empty_history(self):
        self.steps.update(dict.fromkeys(status.HISTORY_READBACK, 'skipped'))
        self.assertTrue(self.summary(self.run)['complete'])
        self.steps[status.HISTORY_READBACK[0]] = 'success'
        self.assertEqual(self.summary(self.run)['status'], 'history_incomplete')

    def test_retry_overrides_first_deploy(self):
        self.steps[pages.RETRY] = 'failure'
        self.assertFalse(self.summary(self.run)['complete'])
        self.steps[pages.DEPLOY] = 'failure'
        self.steps[pages.RETRY] = 'success'
        self.assertTrue(self.summary(self.run)['complete'])

    def test_six_blocked_batches_and_late_guards(self):
        self.block()
        for day, losses, splits in [(21,6,0),(22,1,0),(23,0,2),(24,3,0),(25,0,1),(26,0,1)]:
            with self.subTest(day=day):
                report = dict(run='101', checked=12, baseline='90', reducedTotals={},
                              losses=[{'fields': ['business']}] * losses,
                              financing={'errors': [['issuer_legal_split','private']] * splits})
                gates = {}
                with patch.object(routine, 'artifact', return_value={'coverage-preflight':report}), \
                     patch.object(routine, 'save') as save, patch.object(Path,'exists',return_value=False):
                    routine.coverage_gate_receipt({}, self.run, self.steps, {}, gates)
                    save.assert_called_once()
                out = self.summary(self.guard, self.run, gates=gates)
                self.assertEqual(out['status'], 'synced_blocked')
                self.assertFalse(out['complete'])
                self.assertEqual(out['attempts'][0]['reasons'],
                                 ['business_regression' if losses else 'issuer_legal_split'])
                self.assertNotIn('private', json.dumps(out))

    def test_verified_continuation_bound_to_original(self):
        self.block()
        release = {'id': 103}
        self.assertFalse(self.summary(self.run, synced={99:release})['complete'])
        result = self.summary(self.run, self.guard, synced={101:release})
        self.assertEqual(result['status'], 'recovered')
        self.assertEqual(result['attempts'][0]['release'], 103)
        self.steps[status.SYNC] = 'failure'
        self.assertFalse(self.summary(self.run, synced={101:release})['complete'])

    def test_prior_day_recovery_cannot_satisfy_today(self):
        result = self.summary(self.guard, synced={99:{'id':103}})
        self.assertFalse(result['complete'])
        self.assertEqual(result['otherRecoveries'], [{'run':99,'release':103}])

    def test_guard_skips_are_not_recovery(self):
        self.block()
        state = self.summary(self.run, self.guard)
        self.assertFalse(state['complete'])
        self.assertEqual(state['attempts'][0]['reasons'], ['gate_unclassified'])

    def test_malformed_or_mixed_evidence(self):
        report = dict(losses=[dict(fields=['business'])], reducedTotals={'cohort':[3,2]})
        self.assertEqual(status.gate_reasons(dict(report, financing=None)), ['gate_unclassified'])
        self.assertEqual(status.gate_reasons(report), ['business_regression','coverage_regression'])

    def test_multiple_real_updates(self):
        self.cache['103-1'] = self.jobs
        self.assertFalse(self.summary(self.run, dict(self.run,id=103))['complete'])

    def test_unknown_sync_and_pre_sync_failure(self):
        self.run['conclusion'] = self.jobs['update'][0] = 'failure'
        self.steps.update(dict.fromkeys(self.steps, 'skipped'))
        self.assertEqual(self.summary(self.run)['status'], 'before_sync_failed')
        self.steps[status.SYNC] = 'failure'
        self.assertEqual(self.summary(self.run)['status'], 'sync_uncertain')


class ResearchStatus(unittest.TestCase):
    def test_specific_categories_without_payload(self):
        for message, code in [('public index mismatch','index'), ('stale homepage','edition'),
                              ('missing daily evidence ','evidence'), ('updates mismatch','update'),
                              ('wrong financing link ','relation'), ('missing article or anchor ','article'),
                              ('unexpected ','unclassified')]:
            with self.subTest(message=message), patch.object(research,'live_reader',return_value=None), \
                 patch.object(research,'verify',side_effect=ValueError(message+'private')), \
                 contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertFalse(research.live({},{}))
                self.assertEqual(out.getvalue().strip(), 'Waiting for public match: ValueError '+code)

    def test_transport_and_invalid_response(self):
        self.assertEqual(research.readback_reason(OSError('private')), 'transport')
        self.assertEqual(research.readback_reason(json.JSONDecodeError('x','x',0)), 'invalid_response')
