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
                (dest/'queue/blobs').mkdir(exist_ok=True)
                name = 'ready/000002.json' if retry else 'ready/000001.json'
                digest = base.sha256(main.encode()).hexdigest()
                blob = 'blobs/'+digest
                (dest/'queue'/name).write_text(main)
                (dest/'queue'/blob).write_text(main)
                (dest/'.finance-outputs.json').write_text(base.json.dumps({name:digest, blob:digest}))
                (dest/'.fund-outputs.json').write_text('null')
                for folder in {self.root, dest}:
                    (folder/'history_worker').mkdir(exist_ok=True)
                    for script in ('push_checkpoint.py','preflight_base.py'):
                        shutil.copy(self.script.with_name(script), folder/'history_worker')
                command = self.workflow.read_text().split('- name: Append only to daily queue')[1].split('run: |')[1]
                env = dict(os.environ, PYTHONPATH=str(self.script.parents[1]), GITHUB_WORKSPACE=str(self.root), CHECKED_MAIN=main, CHECKED_QUEUE=queue,
                           RETRY=str(retry).lower(), GITHUB_SHA=self.original)
                subprocess.run(['bash','-eo','pipefail','-c',command],cwd=self.root,env=env,check=True)
                self.assertEqual(self.git(self.remote,'show',base.QUEUE+':'+name),main)
                self.assertEqual(self.git(self.remote,'rev-parse',base.QUEUE+'^'),queue)
                self.assertNotIn('obsolete',self.git(self.remote,'ls-tree','-r',base.QUEUE))
                if not retry:
                    self.git(self.root/'queue','fetch','origin',base.QUEUE)
                    self.queue = self.git(self.root/'queue','rev-parse','HEAD')

    def test_empty_queue_proof_only_then_noop(self):
        queue = self.root/'queue'
        self.git(self.remote,'checkout','-q',base.QUEUE[11:])
        self.git(self.remote,'rm','ready/base')
        self.commit(self.remote,'preparation/preflight-plan.json','{"signature":"sample"}')
        self.git(self.remote,'checkout','-q','main')
        self.git(queue,'pull','--ff-only','origin',base.QUEUE)
        tip = self.git(queue,'rev-parse','HEAD')
        for kind in ('finance','fund'):
            (self.root/f'.{kind}-outputs.json').write_text('null')
        (self.root/'history_worker').mkdir()
        shutil.copy(self.script.with_name('push_checkpoint.py'),self.root/'history_worker')
        command = self.workflow.read_text().split('- name: Append only to daily queue')[1].split('run: |')[1]
        for attempt in range(2):
            env = dict(os.environ, PYTHONPATH=str(self.script.parents[1]), GITHUB_WORKSPACE=str(self.script.parents[1]),
                       CHECKED_MAIN=self.original, CHECKED_QUEUE=tip, RETRY='false', GITHUB_SHA=self.original)
            subprocess.run(['bash','-eo','pipefail','-c',command],cwd=self.root,env=env,check=True)
            current = self.git(self.remote,'rev-parse',base.QUEUE)
            if attempt:
                self.assertEqual(current,tip)
            else:
                self.assertEqual(self.git(self.remote,'diff','--name-only',tip,current),'preparation/preflight-proof.json')
                tip = current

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


class PacketOutputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.queue = self.root/'queue'
        self.queue.mkdir()
        base.git(self.queue, 'init', '-q')
        for kind in ('finance', 'fund'):
            (self.root/f'.{kind}-outputs.json').write_text('null')

    def packet(self, kind, batch):
        payload = kind.encode()
        digest = base.sha256(payload).hexdigest()
        files = {f'ready/{batch:06}.json':b'{}', 'blobs/'+digest:payload}
        for name, data in files.items():
            path = self.queue/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
        (self.root/f'.{kind}-outputs.json').write_text(base.json.dumps(
            {k:base.sha256(v).hexdigest() for k,v in files.items()}))
        return set(files)

    def test_no_packet_or_directories(self):
        base.stage_outputs(self.root)
        self.assertEqual(base.git(self.queue,'diff','--cached','--name-only'),'')

    def test_two_packets(self):
        expected = self.packet('finance',1) | self.packet('fund',2)
        base.stage_outputs(self.root)
        self.assertEqual(set(base.git(self.queue,'diff','--cached','--name-only').splitlines()),expected)

    def test_missing_receipt(self):
        (self.root/'.finance-outputs.json').unlink()
        with self.assertRaises(FileNotFoundError):
            base.stage_outputs(self.root)

    def test_missing_packet_or_blob(self):
        for name in self.packet('finance',1):
            path = self.queue/name
            data = path.read_bytes()
            path.unlink()
            with self.assertRaisesRegex(ValueError,'Missing'):
                base.stage_outputs(self.root)
            path.write_bytes(data)
        self.assertEqual(base.git(self.queue,'diff','--cached','--name-only'),'')

    def test_changed_payload(self):
        self.packet('fund',2)
        next((self.queue/'blobs').iterdir()).write_bytes(b'altered')
        with self.assertRaisesRegex(ValueError,'altered'):
            base.stage_outputs(self.root)

    def test_unreported_packet(self):
        self.packet('finance',1)
        (self.root/'.finance-outputs.json').write_text('null')
        with self.assertRaisesRegex(ValueError,'Unexpected'):
            base.stage_outputs(self.root)
