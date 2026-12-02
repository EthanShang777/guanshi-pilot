import unittest
from industry_stages import derive_stage


class StageHistoryTests(unittest.TestCase):
    def test_bounded_and_unordered_events_preserve_latest_disclosure(self):
        latest=derive_stage([('db2670168a47e75cdec56ee6','','天使轮'),('unknown','','B轮'),
                             ('dated','2026-02-10','A轮'),('strategic','2026-06-18','战略投资')])
        self.assertEqual(latest[:2], ['2026-06-18','战略投资'])
        self.assertEqual(latest[2]['known'], ['2026-02-10','A轮',['dated']])
        self.assertEqual(latest[2]['unordered'], ['unknown'])
        self.assertIn('source',latest[2]['bounds']['db2670168a47e75cdec56ee6'])

    def test_overlapping_periods_can_tie_without_a_source_conflict(self):
        events=[('month','2026-06','B轮'),('day','2026-06-18','A轮')]
        result=derive_stage(events)
        self.assertEqual(result,derive_stage(reversed(events)))
        self.assertEqual(result[:2],['','未披露'])
        self.assertEqual(result[2]['status'],'tie')
        self.assertEqual(derive_stage(events+[('later','2026-07','Pre-A轮')])[:2],['2026-07','Pre-A轮'])

    def test_unknown_is_not_backfilled_and_absence_is_distinct(self):
        r=derive_stage([('a','2025-08-02','A轮'),('b','2026-01-01','')])
        self.assertEqual(r[1],'未披露')
        self.assertEqual(r[2]['known'][2],['a'])
        self.assertIsNone(derive_stage([]))
        self.assertEqual(derive_stage([('u','','A轮')])[2]['status'],'undated')

    def test_different_reports_of_one_round_have_a_distinct_status(self):
        events=[('previous','2025-03-01','天使轮'),('recent','2026-05-01','B轮')]
        day,stage,meta=derive_stage(events,{'recent':['A轮','B轮']})
        self.assertEqual((day,stage,meta['status']),('2026-05-01','未披露','conflict'))
        self.assertEqual(meta['known'][1],'天使轮')
