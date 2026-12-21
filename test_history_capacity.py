"""Offline equivalence checks for high-volume historical packets."""
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

with patch.dict(os.environ, ACCOUNT='offline'):
    import d1
    import sync_financing as sync
    from history_worker import finance_batch as batch
    from history_projection_guard import selected_records


def event(number, day='2024-01-15'):
    return dict.fromkeys(sync.FIELDS, '') | dict(
        company_name=f'Issuer {number:05}', company_id=f'co:{number}',
        event_id=f'public:historical-disclosure:{number:022x}',
        date=day, date_key=day, round='A轮', investors_json='[]',
        sources_json='["https://example.org/a"]')


class Capacity(TestCase):
    def compare(self, existing, rows):
        def run(fast):
            db = batch.database(existing)
            self.addCleanup(db.close)
            calls = []
            def execute(_, sql, params):
                calls.append(sql)
                return sync.query(db, sql, params)
            with patch.object(sync, 'd1_query', execute), redirect_stdout(io.StringIO()):
                if fast:
                    totals = sync.sync_rows('offline', rows, reviewed=True)
                else:
                    with patch.object(sync.financing_windows, 'preload', return_value=None):
                        totals = sync.sync_rows('offline', rows, reviewed=True)
            return (totals, list(db.execute('SELECT * FROM financing_events ORDER BY event_id'))), calls
        old, before = run(False)
        new, after = run(True)
        self.assertEqual(new, old)
        return new[0], len(before), len(after)

    def test_pagination_inclusive_edges_and_in_batch_collisions(self):
        base = [event(i) for i in range(805)]
        rows = [event(i) for i in range(1000, 1100)]
        base += [event(900, '2024-01-01') | dict(company_id='co:1000'),
                 event(901, '2024-01-29') | dict(company_id='co:1001'),
                 event(902, '2024-01-30') | dict(company_id='co:1002'),
                 event(903) | dict(company_id='co:1003', round='拟增资')]
        rows[-1]['company_id'] = 'co:1004'
        totals, before, after = self.compare(base, rows)
        self.assertEqual(totals, (97, 0, 3))
        self.assertLess(after, before // 2)

    def test_partial_replay_merges_sources_even_outside_window(self):
        rows = [event(i) for i in range(101)]
        old = rows[-1] | dict(date_key='2019-01-01', sources_json='["https://example.org/b"]')
        self.assertEqual(self.compare([old], rows)[0], (100, 1, 0))

    def test_hold_is_reported_and_mutable_sibling_is_rechecked(self):
        row = event(3)
        db = batch.database([row])
        self.addCleanup(db.close)
        item = dict(event_id=row['event_id'], company_id=row['company_id'], round='A轮',
                    expected=['X','Y'], remove=['X'], source='https://example.org/a')
        batches = [(sync.sync_investor_corrections, [item])]
        holds = {}
        self.assertEqual(sync.pending_historical_corrections(db,batches,holds=holds),set())
        self.assertEqual(holds[sync.sync_investor_corrections],[(row['event_id'],'investor')])
        db.execute("""UPDATE financing_events SET investors_json='[{"name":"X"},{"name":"Y"}]'""")
        batches = [(sync.sync_investor_corrections,[item | dict(round='B轮'),item])]
        self.assertEqual(sync.pending_historical_corrections(db,batches,holds={}),{row['event_id']})
        self.assertEqual(db.total_changes,2)

    def test_only_selected_rows_retained_and_no_cross_build_cache(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            file = root/'a.json'
            file.write_text('[["a",1],["b",2]]')
            get = selected_records(root, ['a.json:a'])
            self.assertEqual(get(file.name), {'a':['a',1]})
            file.write_text('{"a":3}')
            self.assertEqual(get(file.name), {'a':['a',1]})
            self.assertEqual(selected_records(root,['a.json:a'])(file.name),{'a':3})

    def test_fixed_checks_account_for_every_statement(self):
        results = [dict(meta=dict(rows_read=v,rows_written=0)) for v in (3,4)]
        data = io.BytesIO(json.dumps(dict(success=True,result=results)).encode())
        with (patch.dict(os.environ,CF_TOKEN='offline',GITHUB_ACTIONS='true'),
              patch.object(d1,'_query_usage',{}),patch.object(d1.atexit,'register'),
              patch.object(d1.urllib.request,'urlopen',return_value=data)):
            d1.api('/fake/query', {'batch':[{'sql':'SELECT 1'}]*2})
            self.assertEqual(d1._query_usage,dict(queries=2,rows_read=7,rows_written=0))

    def test_shared_limit_counts_pending_and_full_queue_never_reads_d1(self):
        import pipeline
        self.assertEqual(pipeline.DAILY_LIMIT, batch.DAILY_LIMIT)
        pending = [event(i) for i in range(batch.DAILY_LIMIT)]
        with (TemporaryDirectory() as folder, patch.object(pipeline, 'pilot_accepted', return_value=True),
              patch.object(pipeline, 'record', side_effect=lambda row: row),
              patch.object(pipeline, 'outstanding', return_value=pending[:-1]) as prior,
              patch.object(d1, 'database', side_effect=AssertionError('unexpected D1 read'))):
            root = Path(folder)
            self.assertTrue(pipeline.prepare(root, ([pending[-1]],{})))
            prior.return_value = pending
            self.assertFalse(pipeline.prepare(root, ([event(len(pending))],{})))
            with patch.object(batch,'outstanding',return_value=pending):
                batch.main(root,batch.DAILY_LIMIT)
