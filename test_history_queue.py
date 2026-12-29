import json
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest

import history_queue as queue


class HistoryQueueTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.queue = self.root / 'queue'
        self.queue.mkdir()
        self.work = self.root / 'main'
        self.work.mkdir()
        self.raw_key = 'public:historical-disclosure:aaaaaaaaaaaaaaaaaaaaaa'
        self.deal_id = 'aaaaaaaaaaaaaaaaaaaaaaaa'
        self.data_path = 'historical-financing/fixture.csv'
        self.public_path = 'records/deal-aa.json'
        self.d1_row = {field: field for field in queue.FIELDS['event_key'].split()}
        self.d1_row['event_id'] = self.raw_key

    def register(self, version, prior=None):
        raw = f'fixed event version {version}'.encode()
        checksum = queue.digest_bytes(raw)
        blob = self.queue / 'blobs' / checksum
        blob.parent.mkdir(exist_ok=True)
        blob.write_bytes(raw)
        record = queue.digest(self.d1_row)
        entry = dict(schema=1, batches=[860], files={self.data_path: [prior, checksum]},
                     checks=[dict(template='event_key', key=self.raw_key,
                                  before={}, after={self.raw_key: record})],
                     web={f'{self.public_path}:{self.deal_id}': queue.digest({'stage': '种子轮'})},
                     replay={'sameInputWrites': 0},
                     browser=[dict(path='deal.html?id=' + self.deal_id, labels=['种子轮'], links=[])],
                     perBatch={'860': dict(eventKeys=[self.raw_key], fundKeys=[], institutionKeys=[],
                                           journalDigests=[], records=[f'{self.public_path}:{self.deal_id}'])},
                     perBatchProof={'860': {}})
        manifest = self.queue / 'ready/000860.json'
        queue.save(manifest, entry)
        return manifest, checksum

    def test_requires_complete_scope_and_applies_exact_version(self):
        manifest, checksum = self.register(1)
        files, checks, web, browser = queue.compile_plan(queue.pending(self.queue), self.work, self.queue)
        self.assertEqual((len(files), len(checks), len(web), len(browser)), (1, 1, 1, 1))
        queue.apply_files(files, self.queue, self.work)
        target = self.work / self.data_path
        self.assertEqual(queue.digest_bytes(target.read_bytes()), checksum)
        queue.compile_plan(queue.pending(self.queue), self.work, self.queue)
        content = queue.load(manifest)
        content['checks'][0]['after'].clear()
        queue.save(manifest, content)
        with self.assertRaisesRegex(ValueError, 'Incomplete fixed event'):
            queue.compile_plan(queue.pending(self.queue), self.work, self.queue)

    def test_partial_d1_requires_recognized_rows_and_zero_write_metrics(self):
        first = self.d1_row
        second = first | {'event_id': self.raw_key + 'b'}
        check = dict(template='company_date_window', key={'day': '2014-10-09', 'company_id': 'company'},
                     states=[{}, {row['event_id']: queue.digest(row) for row in (first, second)}])

        def read(rows, writes=0):
            return lambda *_: dict(success=True, results=rows,
                                   meta=dict(changed_db=False, rows_written=writes, rows_read=len(rows)))

        self.assertFalse(queue.read_database([check], 'pre', read([first]))[0]['final'])
        with self.assertRaisesRegex(ValueError, 'reviewed post scope'):
            queue.read_database([check], 'post', read([first]))
        with self.assertRaisesRegex(ValueError, 'reviewed pre scope'):
            queue.read_database([check], 'pre', read([first | {'amount': 'unexpected'}]))
        with self.assertRaisesRegex(ValueError, 'zero-write'):
            queue.read_database([check], 'post', read([first, second], writes=1))
        self.assertTrue(queue.read_database([check], 'post', read([first, second]))[0]['final'])

    def test_remote_d1_checks_are_batched_and_each_result_is_validated(self):
        rows = [self.d1_row | {'event_id': f'event-{number}'} for number in range(19)]
        entries = [dict(template='event_key', key=row['event_id'],
                        states=[{}, {row['event_id']: queue.digest(row)}]) for row in rows]
        by_id = {row['event_id']: row for row in rows}
        calls = []

        def reply(path, payload):
            self.assertEqual(path, '/database/query')
            statements = payload['batch']
            self.assertTrue(all(query['sql'].startswith('SELECT ') for query in statements))
            calls.append(len(statements))
            return [dict(success=True, results=[by_id[q['params'][0]]],
                         meta=dict(changed_db=False, rows_written=0, rows_read=1)) for q in statements]

        d1 = SimpleNamespace(database=lambda: '/database', api=reply)
        with patch.dict(sys.modules, {'d1': d1}):
            proof = queue.read_database(entries, 'post')
            self.assertEqual(calls, [16, 3])
            self.assertEqual([entry['key'] for entry in proof], list(by_id))
            self.assertTrue(all(entry['final'] and not entry['writes'] for entry in proof))
            d1.api = lambda *args: reply(*args)[:-1]
            with self.assertRaisesRegex(ValueError, 'incomplete readback'):
                queue.read_database(entries, 'post')

            def writes(*args):
                response = reply(*args)
                response[-1]['meta']['rows_written'] = 1
                return response

            d1.api = writes
            with self.assertRaisesRegex(ValueError, 'zero-write'):
                queue.read_database(entries, 'post')

    def test_journal_records_only_rows_missing_after_partial_write(self):
        other = self.d1_row | {'event_id': self.raw_key + 'b'}
        key = 'a' * 64
        journal = dict(digest=key, filename='fixture.csv', sources_linked=0, rows_held=0)
        plans = [dict(template='batch_digest', key=key, states=[{}, {key: queue.digest(journal)}],
                      newEventIds=[self.raw_key, other['event_id']]),
                 dict(template='company_date_window', key={'company_id': 'company', 'day': '2014-10-09'},
                      states=[{}, {row['event_id']: queue.digest(row) for row in (self.d1_row, other)}])]

        def select(events, receipt):
            def read(sql, _):
                rows = receipt if 'historical_financing_batches' in sql else events
                return dict(success=True, results=rows, meta=dict(changed_db=False, rows_written=0))
            return read

        crashed = queue.read_database(plans, 'pre', select([self.d1_row], []))
        self.assertEqual(crashed[0]['missingEventIds'], [other['event_id']])
        saved = journal | {'rows_added': 1, 'processed_at': '2026-12-08 00:00:20'}
        passed = queue.read_database(plans, 'post', select([self.d1_row, other], [saved]), pre=crashed)
        self.assertTrue(all(row['final'] for row in passed))
        with self.assertRaisesRegex(ValueError, 'missing fixed event IDs'):
            queue.read_database(plans, 'pre', select([self.d1_row], [saved]))
        with self.assertRaisesRegex(ValueError, 'preflight missing event IDs'):
            queue.read_database(plans, 'post', select([self.d1_row, other], [saved | {'rows_added': 2}]), pre=crashed)
        finished = queue.read_database(plans, 'pre', select([self.d1_row, other], [saved]))
        again = queue.read_database(plans, 'post', select([self.d1_row, other], [saved]), pre=finished)
        self.assertEqual(again[0]['journal'], finished[0]['journal'])

    def test_old_ack_survives_a_new_version_during_run(self):
        def git(*args):
            return queue.git(*args, cwd=self.queue)

        remote = self.root / 'remote'
        queue.git('init', '--quiet', '--bare', str(remote))
        git('init', '--quiet', '-b', queue.BRANCH)
        git('config', 'user.name', 'test')
        git('config', 'user.email', 'test@example.com')
        git('remote', 'add', 'origin', str(remote))
        _, checksum = self.register(1)
        git('add', '.')
        git('commit', '--quiet', '-m', 'queue old')
        git('push', '--quiet', 'origin', f'HEAD:refs/heads/{queue.BRANCH}')
        frozen = dict(snapshot=git('rev-parse', 'HEAD'), entries=queue.pending(self.queue))
        self.register(2, checksum)
        git('add', '.')
        git('commit', '--quiet', '-m', 'queue revision while daily runs')
        git('push', '--quiet', 'origin', f'HEAD:refs/heads/{queue.BRANCH}')
        current, = queue.pending(self.queue)
        verified = dict(acceptedAt='2026-12-08T00:00:00+00:00', run=1, attempt=1, main='main', manifestSha256='manifest')
        self.assertEqual(queue.push_receipts(self.queue, frozen, verified), 1)
        self.assertEqual(queue.pending(self.queue), [current])
        self.assertEqual(queue.push_receipts(self.queue, dict(snapshot='another', entries=[current]), verified), 0)
        self.assertFalse((self.queue / 'ready/000860.json').exists())
        self.assertEqual(len(list((self.queue / 'receipts').glob('*.json'))), 2)
        self.assertEqual(queue.push_receipts(self.queue, frozen, verified), 0)

    def test_public_manifest_and_exact_records_prevent_ack(self):
        manifest_path = self.work / 'records/manifest.json'
        queue.save(manifest_path, {'events': 58715})
        manifest = manifest_path.read_bytes()
        live_rows = {self.deal_id: {'stage': '种子轮'}}
        web = {f'{self.public_path}:{self.deal_id}': queue.digest(live_rows[self.deal_id]),
               f'{self.public_path}:bbbbbbbbbbbbbbbbbbbbbbbb': None}

        def read(path):
            return manifest if path.endswith('manifest.json') else json.dumps(live_rows).encode()

        self.assertEqual(queue.verify_public(web, 'fixture', self.work, read)[::2], (2, 58715))
        live_rows[self.deal_id]['stage'] = '天使轮'
        with self.assertRaisesRegex(ValueError, 'fixed records differ'):
            queue.verify_public(web, 'fixture', self.work, read)


if __name__ == '__main__':
    unittest.main()

class DisplayProjectionTest(__import__('unittest').TestCase):
    def test_only_the_exact_reviewed_pair_and_queue_version_pass(self):
        import history_projection_guard as guard
        from unittest.mock import patch
        item={'name':'简称','events':[['event','A轮']]}
        after=guard.digest(item)
        with patch.dict(guard._REVIEWED_DISPLAY,{'target':['version','old',after]}):
            check=lambda row,old='old',version='version':guard.reviewed_display('target',dict(version=version),old,row)
            self.assertEqual(check(item),after)
            self.assertIsNone(check(item,'changed'))
            self.assertIsNone(check(item,version='changed'))
            self.assertIsNone(check(dict(item,events=[])))
            self.assertIsNone(check(dict(item,name='别名')))
