import unittest
from io import BytesIO
import json
from classification_publish import already_published, dispatch_payload, snapshot_run, source_hash, wait_for_publication


class ClassificationPublication(unittest.TestCase):
    def test_publication_requires_a_nonempty_snapshot_and_cannot_request_financing(self):
        for value in ['', None, '0', 'latest', '-1']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                dispatch_payload(value)
        self.assertEqual(dispatch_payload(123), {'ref': 'main', 'inputs': {'published_run': '123'}})

    def test_preflight_and_expired_artifacts_are_not_publication_snapshots(self):
        def get(path):
            if '/workflows/' in path:
                return {'workflow_runs': [
                    {'id': 4, 'head_branch': 'main', 'status': 'completed', 'conclusion': 'success'},
                    {'id': 3, 'head_branch': 'main', 'status': 'completed', 'conclusion': 'success'},
                    {'id': 2, 'head_branch': 'main', 'status': 'completed', 'conclusion': 'success'}]}
            if '/jobs?' in path:
                return {'jobs': [{'steps': [{'name': 'Deploy published pages', 'conclusion': 'success',
                                              'completed_at': '2026-12-13T13:00:0' + path.split('/runs/')[1][0] + 'Z'}]}]}
            if '/4/' in path:
                return {'artifacts': [{'name': 'preflight-proof', 'expired': False}]}
            return {'artifacts': [{'name': 'github-pages', 'expired': '/3/' in path}]}
        self.assertEqual(snapshot_run('owner/repo', get), '2')

    def test_deploy_completion_order_wins_over_run_id_and_run_finish_order(self):
        def get(path):
            if '/workflows/' in path:
                return {'workflow_runs': [
                    {'id': 8, 'head_branch': 'main', 'status': 'completed', 'conclusion': 'success',
                     'updated_at': '2026-12-13T13:09:00Z'},
                    {'id': 7, 'head_branch': 'main', 'status': 'completed', 'conclusion': 'success',
                     'updated_at': '2026-12-13T13:07:00Z'}]}
            if '/jobs?' in path:
                minute = '04' if '/8/' in path else '06'
                return {'jobs': [{'steps': [
                    {'name': 'Deploy published pages', 'conclusion': 'success',
                     'completed_at': f'2026-12-13T13:{minute}:00Z'},
                    {'name': 'Retry Pages deployment', 'conclusion': 'skipped',
                     'completed_at': '2026-12-13T13:09:00Z'}]}]}
            return {'artifacts': [{'name': 'github-pages', 'expired': False}]}
        self.assertEqual(snapshot_run('owner/repo', get), '7')

    def test_no_artifact_never_falls_back_to_financing_update(self):
        with self.assertRaises(RuntimeError):
            snapshot_run('owner/repo', lambda _: {'workflow_runs': []})

    def test_a_saved_result_is_not_mistaken_for_a_published_result(self):
        value = {'schemaVersion': 1, 'companies': {'a': {'status': 'queued'}}}
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': 'old'}).encode())
        self.assertFalse(already_published(value, fetch))
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': source_hash(value)}).encode())
        self.assertTrue(already_published(value, fetch))

    def test_publication_waits_for_exact_live_data_without_re_dispatching(self):
        value = {'schemaVersion': 1, 'companies': {}}
        clock, reads = [0], []
        def check(output):
            reads.append(output)
            if len(reads) == 1:
                raise OSError('temporary source read failure')
            return len(reads) == 3
        def pause(seconds):
            clock[0] += seconds
        result = wait_for_publication(value, timeout=30, interval=5, check=check,
                                      monotonic=lambda: clock[0], pause=pause)
        self.assertEqual(result, source_hash(value))
        self.assertEqual(len(reads), 3)
        self.assertEqual(clock[0], 10)

    def test_dispatch_or_an_older_live_result_does_not_pass_publication(self):
        clock = [0]
        def pause(seconds):
            clock[0] += seconds
        with self.assertRaisesRegex(RuntimeError, 'saved.*not confirmed'):
            wait_for_publication({'companies': {}}, timeout=10, interval=6,
                                 check=lambda value: False, monotonic=lambda: clock[0], pause=pause)
        self.assertEqual(clock[0], 10)
