import json
import subprocess
import unittest
from unittest.mock import Mock

import guanshi_cloud_check as g


class Probe(unittest.TestCase):
    def setUp(self):
        self.raw = json.dumps(dict(companies={'k':{}},primaryReviewPending=[],
                                   batchObservation={'run':'12'})).encode()
        self.row = dict(id=40,status='completed',repository={'id':1469661406})
        self.page = dict(workflow_runs=[self.row],total_count=1)
        self.repo = dict(full_name=g.REPO,id=1469661406,archived=False,default_branch='main')
        self.branch = 'a'*40
        self.blob = dict(type='blob',path=g.FILE)
        self.bind()

    def bind(self):
        self.blob.update(size=len(self.raw),sha=subprocess.check_output(
            ['git','hash-object','--stdin'],input=self.raw).decode().strip())

    def get(self,path):
        if path==g.BASE:
            return self.repo
        if '/git/ref/heads/' in path:
            return dict(ref='refs/heads/'+path.split('/heads/')[1],object=dict(type='commit',sha=self.branch))
        if '/actions/' in path:
            return self.page
        if path.endswith('/git/trees/'+g.QUEUE):
            return dict(tree=[dict(path='receipts')],truncated=False)
        if path.endswith('/git/trees/'+self.branch):
            return dict(tree=[self.blob],truncated=False)
        self.fail(path)

    def check(self):
        return g.probe(get=self.get,read=lambda *_:self.raw)

    def test_observation_never_grants_lock(self):
        result=self.check()
        self.assertFalse(result['lockAcquired'])
        self.assertTrue(result['readOnly'])
        self.assertEqual(result['state']['selectionInput'],'12')
        self.assertNotIn('published',result)

    def test_missing_sample_is_not_a_stale_run_or_write_authority(self):
        state=json.loads(self.raw)
        del state['batchObservation']
        self.raw=json.dumps(state).encode()
        self.bind()
        result=self.check()
        self.assertIsNone(result['state']['selectionInput'])
        self.assertFalse(result['lockAcquired'])
        self.assertTrue(result['readOnly'])

    def test_empty_history_not_idle(self):
        self.page.update(total_count=0,workflow_runs=[])
        with self.assertRaisesRegex(ValueError,'Missing Actions'):
            self.check()

    def test_queued_or_running(self):
        for status in ('waiting','queued','in_progress','requested','pending'):
            self.row['status']=status
            with self.assertRaisesRegex(ValueError,'Active runs'):
                self.check()

    def test_wrong_repo(self):
        self.repo['id']=1
        with self.assertRaisesRegex(ValueError,'Wrong'):
            self.check()

    def test_mutated_same_size(self):
        self.raw=self.raw.replace(b'12',b'13')
        with self.assertRaisesRegex(ValueError,'remote object'):
            self.check()

    def test_unfinished_delivery(self):
        self.raw=json.dumps(dict(json.loads(self.raw),pendingClassificationDelivery={'run':1})).encode()
        self.bind()
        with self.assertRaisesRegex(ValueError,'Pending'):
            self.check()

    def test_ref_drift(self):
        def read(*_):
            self.branch='b'*40
            return self.raw
        with self.assertRaisesRegex(ValueError,'advanced'):
            g.probe(get=self.get,read=read)

    def test_transport_failure_not_idle(self):
        with self.assertRaises(ConnectionError):
            g.probe(get=self.get,read=Mock(side_effect=ConnectionError('Transport closed')))
