import unittest
from io import BytesIO
import json
from classification_publish import already_published, dispatch_payload, snapshot_run, source_hash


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
            if '/4/' in path:
                return {'artifacts': [{'name': 'preflight-proof', 'expired': False}]}
            return {'artifacts': [{'name': 'github-pages', 'expired': '/3/' in path}]}
        self.assertEqual(snapshot_run('owner/repo', get), '2')

    def test_no_artifact_never_falls_back_to_financing_update(self):
        with self.assertRaises(RuntimeError):
            snapshot_run('owner/repo', lambda _: {'workflow_runs': []})

    def test_a_saved_result_is_not_mistaken_for_a_published_result(self):
        value = {'schemaVersion': 1, 'companies': {'a': {'status': 'queued'}}}
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': 'old'}).encode())
        self.assertFalse(already_published(value, fetch))
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': source_hash(value)}).encode())
        self.assertTrue(already_published(value, fetch))
