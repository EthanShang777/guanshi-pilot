import unittest
from unittest.mock import Mock
from fund_master import replace_derived
from record_identity import reconcile_disclosures, stable_id


class DailyRecovery(unittest.TestCase):
    def test_unchanged_snapshot_avoids_second_scan(self):
        rows = [(str(i), 'coverage', 'fund', '', '', '', '{}') for i in range(2000)]
        query = Mock()
        self.assertEqual(replace_derived(None, query, rows, rows), (0, 0))
        query.assert_not_called()

    def test_deletion_still_checks_saved_state(self):
        row = ('a', 'coverage', 'fund', '', '', '', '{}')
        query = Mock(side_effect=[[], []])
        self.assertEqual(replace_derived(None, query, [], [row]), (0, 1))
        self.assertIn('SELECT', query.call_args.args[1])

    def test_dispute_preserves_originals_and_independent_merge(self):
        def key(k):
            return stable_id('event', k)
        rows = {k: dict(event_id=k, company_id='c', company_name='公司', date='2020-04-01',
                        round='A轮', amount='800万美元', sources_json='[]') for k in 'abcd'}
        rows['b']['amount'] = ''
        group = dict(canonical=stable_id('company', 'c'), matchingRecords=[
            dict(primary=key(a), other=key(b), signature=['2020-04-01','A轮','800万美元'],
                 reason='原档复核') for a, b in [('a','b'), ('c','d')]])
        review = []
        self.assertEqual(reconcile_disclosures(rows, [group], review=review), {key('d'):key('c')})
        self.assertEqual(set(rows), set('abc'))
        self.assertEqual(rows['b']['amount'], '')
        self.assertEqual(review[0]['events'], [key('a'),key('b')])
        rows['b']['company_id'] = 'other'
        with self.assertRaises(ValueError):
            reconcile_disclosures(rows, [group], review=[])
