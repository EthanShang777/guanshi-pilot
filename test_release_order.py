import unittest
from release_order import gate, blocked, deployment

class Order(unittest.TestCase):
    def setUp(self):
        self.meta=dict(head_branch='main',path='.github/workflows/daily.yml',conclusion='success',
                       event='workflow_dispatch',display_title='Guanshi automatic daily')
        self.job=dict(name='update',conclusion='success',steps=[dict(name=n,conclusion='success') for n in
            ['Deploy published pages','Fetch ChinaVenture disclosures','Sync changed disclosures to financing master',
             'Freeze the scheduled history queue','Precheck frozen history and stage reviewed data',
             'Publish full D1 financing snapshot','Read back frozen history from D1 and Pages',
             'Read back frozen history in Chrome','Acknowledge verified history versions']])
    def test_current_daily_fetch(self):
        from pathlib import Path
        fetch = self.job['steps'][1]
        fetch['name'] = 'Fetch ChinaVenture and supplemental disclosures'
        self.assertIn('- name: ' + fetch['name'], (Path(__file__).parent/'.github/workflows/daily.yml').read_text())
        self.assertTrue(deployment([self.job], True))
        fetch['conclusion'] = 'skipped'
        self.assertFalse(deployment([self.job], True))
        fetch.update(name='other', conclusion='success')
        self.assertFalse(deployment([self.job], True))

    def test_sources(self):
        def get(p):return {'jobs':[self.job]} if '/jobs?' in p else self.meta
        self.assertTrue(gate('repo',1,True,get))
        self.meta['event']='schedule'
        self.assertTrue(gate('repo',1,True,get))
        self.meta.update(event='workflow_dispatch',display_title='Daily financing update')
        self.assertFalse(gate('repo',1,True,get))
        self.assertTrue(gate('repo',1,False,get))
        self.job['conclusion']='skipped'
        self.assertFalse(gate('repo',1,False,get))
    def test_partial(self):
        self.assertFalse(deployment([],True))
        for step in self.job['steps']:
            step['conclusion']='skipped'
            self.assertFalse(deployment([self.job],True))
            step['conclusion']='success'
        for step in self.job['steps'][-3:]:step['conclusion']='skipped'
        self.assertTrue(deployment([self.job],True))
    def test_pending(self):
        tree=[dict(path='receipts')]
        runs=[]
        def get(p):return dict(tree=tree,workflow_runs=runs)
        self.assertFalse(blocked('repo',get))
        tree.append(dict(path='ready'))
        self.assertTrue(blocked('repo',get))
        self.assertFalse(blocked('repo',get,scoped=True))
        tree.clear()
        with self.assertRaises(ValueError):blocked('repo',get)
        runs.append(dict(status='queued'))
        self.assertTrue(blocked('repo',get))

    def test_recovered_artifact(self):
        from classification_publish import snapshot_run
        recovered=dict(id=2,head_branch='main',status='completed',conclusion='failure',updated_at='02')
        def get(p):
            if 'workflows/' in p:return dict(workflow_runs=[])
            if '/jobs?' in p:return dict(jobs=[dict(steps=[dict(name='Deploy published pages',conclusion='success',completed_at='01')])])
            return dict(artifacts=[dict(name='github-pages',expired=False)])
        self.assertEqual(snapshot_run('owner/repo',get,recovered),'2')
        with self.assertRaises(RuntimeError):snapshot_run('owner/repo',get)

class DeploymentChecks(unittest.TestCase):
    def test_retry_and_readback(self):
        def accepted(**steps):
            steps={'Deploy published pages':'success',**steps}
            return deployment([dict(name='update',conclusion='success',
                steps=[dict(name=n,conclusion=v) for n,v in steps.items()])])
        for step in ('Retry Pages deployment','Verify the deployed website at three widths',
                     'Verify company enrichment on Pages','Verify recent company financing receipt on Pages'):
            self.assertFalse(accepted(**{step:'failure'}))
        self.assertFalse(accepted(**{'Allow time for artifact indexing':'success'}))
        self.assertTrue(accepted(**{'Deploy published pages':'failure','Retry Pages deployment':'success'}))


class ExtraScanTests(unittest.TestCase):
    def test_only_idle_after_success(self):
        from datetime import datetime
        from unittest.mock import patch
        from release_order import extra_scan
        now=datetime.fromisoformat('2026-12-27T03:55:00+00:00')
        job=dict(name='classify',conclusion='success',completed_at='2026-12-27T03:42:00Z')
        def fetch(path):
            if '/jobs?' in path:
                return dict(jobs=[job])
            return dict(workflow_runs=[dict(id=2,conclusion=None,status='in_progress'),
                                       dict(id=1,conclusion='success',status='completed')])
        with patch('release_order.blocked',return_value='') as busy:
            self.assertTrue(extra_scan('repo','2',fetch,now))
            self.assertFalse(extra_scan('repo','3',fetch,now))
            busy.return_value='daily.yml is busy'
            self.assertFalse(extra_scan('repo','2',fetch,now))
            busy.return_value=''
            job['conclusion']='failure'
            self.assertFalse(extra_scan('repo','2',fetch,now))
            job.update(conclusion='success',completed_at='2026-12-27T03:54:00Z')
            self.assertFalse(extra_scan('repo','2',fetch,now))
