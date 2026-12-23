import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from history_worker import preflight_base as base


class ReplayBase(unittest.TestCase):
    def git(self, repo, *args):
        return base.git(repo, '-c', 'user.name=local', '-c', 'user.email=local@example.com', *args)

    def commit(self, repo, name, text):
        path = repo/name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)
        self.git(repo, 'add', name)
        self.git(repo, 'commit', '-qm', 'test')
        return self.git(repo, 'rev-parse', 'HEAD')

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.remote = self.path/'remote'
        self.root = self.path/'workspace'
        self.git(self.path, 'init', '-q', '-b', 'main', 'remote')
        self.script = Path(base.__file__).resolve()
        self.workflow = self.script.parents[1]/base.WORKFLOW
        self.original = self.commit(self.remote, base.WORKFLOW, self.workflow.read_text())
        self.git(self.remote, 'checkout', '-qb', base.QUEUE[11:])
        self.queue = self.commit(self.remote, 'ready/base', 'keep')
        self.git(self.remote, 'checkout', '-q', 'main')
        self.git(self.path, 'clone', '-q', '--depth=1', self.remote.as_uri(), 'workspace')
        self.git(self.root, 'clone', '-q', '--depth=1', '-b', base.QUEUE[11:], self.remote.as_uri(), 'queue')

    def move(self, name='page.css'):
        self.current = self.commit(self.remote, name, 'new')
        self.git(self.root, 'clone', '-q', '--depth=16', self.remote.as_uri(), 'replay')
        return self.current

    def test_no_change_and_no_spurious_replay(self):
        self.assertEqual(base.select(self.root, self.original), (self.original, self.queue, False))
        base.verify(self.root, self.original, self.queue)
        with self.assertRaises(ValueError):
            base.select(self.root, '0'*40)

    def test_append_script_isolated_and_checked(self):
        for retry in (False, True):
            with self.subTest(retry=retry):
                if retry:
                    (self.root/'queue/ready/obsolete').write_text('discard')
                    self.move()
                main, queue, second = base.select(self.root, self.original)
                self.assertEqual(second, retry)
                dest = self.root
                if retry:
                    base.isolate(self.root, self.original, main, queue)
                    dest = self.root/'replay'
                self.assertFalse((dest/'queue/ready/obsolete').exists())
                (dest/'queue/blobs').mkdir()
                (dest/'queue/ready/current').write_text(main)
                for folder in {self.root, dest}:
                    (folder/'history_worker').mkdir(exist_ok=True)
                    for name in ('push_checkpoint.py','preflight_base.py'):
                        shutil.copy(self.script.with_name(name), folder/'history_worker')
                command = self.workflow.read_text().split('- name: Append only to daily queue')[1].split('run: |')[1]
                env = dict(os.environ, PYTHONPATH=str(self.script.parents[1]), GITHUB_WORKSPACE=str(self.root), CHECKED_MAIN=main, CHECKED_QUEUE=queue,
                           RETRY=str(retry).lower(), GITHUB_SHA=self.original)
                subprocess.run(['bash','-eo','pipefail','-c',command],cwd=self.root,env=env,check=True)
                self.assertEqual(self.git(self.remote,'show',base.QUEUE+':ready/current'),main)
                self.assertEqual(self.git(self.remote,'rev-parse',base.QUEUE+'^'),queue)
                self.assertNotIn('obsolete',self.git(self.remote,'ls-tree','-r',base.QUEUE))
                if not retry:
                    self.git(self.root/'queue','fetch','origin',base.QUEUE)
                    self.queue = self.git(self.root/'queue','rev-parse','HEAD')

    def test_second_change_is_blocking(self):
        new = self.move()
        base.isolate(self.root,self.original,new,self.queue)
        self.commit(self.remote,'page.css','changed again')
        with self.assertRaisesRegex(ValueError,'again'):
            base.verify(self.root/'replay', new, self.queue)

    def test_second_replacement_has_clean_queue_and_exact_base(self):
        first = self.move()
        base.isolate(self.root, self.original, first, self.queue)
        (self.root/'replay/queue/ready/obsolete').write_text('discard')
        latest = self.commit(self.remote, 'paper.css', 'second change')
        self.git(self.root, 'clone', '-q', '--depth=64', self.remote.as_uri(), 'replacement')
        self.assertEqual(base.select(self.root/'replay', first), (latest, self.queue, True))
        dest = self.root/'replacement'
        base.isolate(self.root, first, latest, self.queue, dest)
        self.assertFalse((dest/'queue/ready/obsolete').exists())
        base.verify(dest, latest, self.queue)
        self.commit(self.remote, 'paper.css', 'third change')
        with self.assertRaisesRegex(ValueError,'again'):
            base.verify(dest, latest, self.queue)

    def test_queue_change_is_blocking(self):
        self.git(self.remote,'checkout','-q',base.QUEUE[11:])
        self.commit(self.remote,'ready/other','another producer')
        with self.assertRaisesRegex(ValueError,'Queue changed'):
            base.select(self.root,self.original)

    def test_workflow_change_is_blocking(self):
        new = self.move(base.WORKFLOW)
        with self.assertRaisesRegex(ValueError,'workflow changed'):
            base.isolate(self.root,self.original,new,self.queue)

    def test_repeated_non_finance_advancement_preserves_tested_packet(self):
        for path in ('papers/reader.js','papers/edition.py','research-index.json','innovation/catalog.json'):
            self.commit(self.remote,path,'content')
            self.assertEqual(base.select(self.root,self.original),(self.original,self.queue,False))
            base.verify(self.root,self.original,self.queue)
        self.commit(self.root/'queue','ready/test','payload')
        base.verify(self.root,self.original,self.queue,committed=True)
        self.commit(self.remote,'ledger.json','changed')
        with self.assertRaisesRegex(ValueError,'again'):
            base.verify(self.root,self.original,self.queue,committed=True)
