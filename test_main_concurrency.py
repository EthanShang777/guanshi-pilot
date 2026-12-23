"""Run the production transaction in independent clones. Never contact a hosted remote."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from classification_checkpoint import BRANCH
import main_publish as submit
import main_scope
from papers import release

ROOT = Path(__file__).resolve().parent
WF = ROOT/'.github/workflows'


class Race(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.remote = self.root/'bare'
        self.env = dict(os.environ, GIT_ALLOW_PROTOCOL='file', PYTHONPATH=str(ROOT),
                        GIT_AUTHOR_NAME='test',GIT_COMMITTER_NAME='test',
                        GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_EMAIL='test@example.invalid')
        self.git(self.root,'init','-b','main','seed')
        self.seed = self.root/'seed'
        # The production join validates combined paper inputs in its own temporary index.
        (self.seed/'test_papers.py').write_text("import unittest, pathlib\nclass Check(unittest.TestCase):\n"
            "    def test_overlay(self):\n"
            "        assert len(list(pathlib.Path('papers').rglob('*.json'))) >= 2\n"
            "        assert not pathlib.Path('untracked').exists()\n")
        self.git(self.seed,'add','test_papers.py')
        self.commit(self.seed,'base','original')
        self.git(self.root,'clone','--bare','seed','bare')
        self.git(self.remote,'branch',BRANCH,'main')

    def git(self,repo,*args):
        return subprocess.check_output(['git',*args],cwd=repo,env=self.env,
                                       text=True,stderr=subprocess.PIPE).strip()

    def commit(self,repo,path,value):
        p=repo/path
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(value)
        self.git(repo,'add','--',path)
        self.git(repo,'commit','-m',repo.name+' [skip ci]')
        return self.git(repo,'rev-parse','HEAD')

    def race(self,items):
        clients=[]
        for i,(kind,path,value) in enumerate(items):
            repo=self.root/('client'+str(i))
            self.git(self.root,'clone','-q','--depth=1',self.remote.as_uri(),repo.name)
            state=None
            if kind=='classification':
                state=self.commit(repo,'classification-state.json','paired')
                self.git(repo,'switch','--detach','origin/main')
            self.commit(repo,path,value)
            (repo/'untracked').write_text('private')
            clients.append((repo,kind,state))
        barrier=Barrier(len(items))
        def run(row):
            repo,kind,state=row
            barrier.wait(timeout=30)
            code='from main_publish import publish;print(publish('+repr(kind)+','+repr(state)+'))'
            return subprocess.run([sys.executable,'-B','-c',code],cwd=repo,env=self.env,
                                  capture_output=True,text=True,timeout=90)
        with ThreadPoolExecutor(max_workers=len(items)) as pool:
            result=list(pool.map(run,clients))
        self.assertEqual(self.git(self.remote,'show','main:base'),'original')
        self.assertNotIn('untracked',self.git(self.remote,'ls-tree','-r','--name-only','main'))
        self.assertEqual(self.git(self.remote,'rev-list','--merges','main'),'')
        return result

    def test_parallel_writers_and_same_result(self):
        rows=[('research','research-index.json','dots'),('innovation','innovation/catalog.json','catalog'),
              ('paper-people','papers/signals.json','people'),('paper-practice','papers/practice-updates.json','practice'),
              ('paper-weekly','papers/editions/2026-12-23-123.json','weekly'),
              ('paper-archive','papers/archive.json','archive'),('ledger','ledger.json','ledger')]
        runs=self.race(rows+[rows[3]])
        for r in runs:
            self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(sum(r.stdout.strip()=='True' for r in runs),len(rows))
        self.assertEqual(self.git(self.remote,'rev-list','--count','main'),str(1+len(rows)))
        for kind,path,value in rows:
            self.assertEqual(self.git(self.remote,'show','main:'+path),value)

    def test_repeated_exact_classification_only_one_dispatch(self):
        runs=self.race([('classification','company-classifications.json','approved')]*2)
        for r in runs:
            self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(sum(r.stdout.strip()=='True' for r in runs),1)
        self.assertEqual(self.git(self.remote,'rev-list','--count','main'),'2')
        self.assertEqual(self.git(self.remote,'rev-list','--count',BRANCH),'2')
        self.assertEqual(self.git(self.remote,'show','main:company-classifications.json'),'approved')
        self.assertEqual(self.git(self.remote,'show',BRANCH+':classification-state.json'),'paired')

    def test_lost_response_after_merge_grants_once(self):
        from contextlib import chdir
        self.git(self.seed,'remote','add','origin',str(self.remote))
        self.git(self.root,'clone',self.remote.as_uri(),'other')
        self.commit(self.root/'other','research-updates.json','dots')
        self.git(self.root/'other','push','origin','main')
        self.commit(self.seed,'company-classifications.json','approved')
        real=submit.git
        writes=[]
        def drop(*args,**kwargs):
            result=real(*args,**kwargs)
            if 'push' in args:
                writes.append(args)
                self.assertEqual(result.returncode,0)
                return subprocess.CompletedProcess(args,128,'','connection reset')
            return result
        with chdir(self.seed),patch.dict(os.environ,self.env),patch.object(submit,'git',drop):
            self.assertTrue(submit.publish('classification'))
            self.assertFalse(submit.publish('classification'))
            self.assertEqual(self.git(self.seed,'rev-parse','HEAD'),self.git(self.remote,'rev-parse','main'))
        self.assertEqual(len(writes),1)
        self.assertEqual(self.git(self.remote,'show','main:research-updates.json'),'dots')

    def test_overlapping_content_is_not_merged(self):
        runs=self.race([('ledger','ledger.json',v) for v in ('first','second')])
        self.assertEqual(sum(r.returncode==0 for r in runs),1)
        self.assertIn('require review',''.join(r.stderr for r in runs))
        self.assertIn(self.git(self.remote,'show','main:ledger.json'),('first','second'))
        self.assertEqual(self.git(self.remote,'rev-list','--count','main'),'2')

    def test_paired_classification_with_independent_changes(self):
        rows=[('classification','company-classifications.json','reviewed'),
              ('research','research-updates.json','reports'),('innovation','innovation/catalog.json','catalog')]
        for r in self.race(rows):
            self.assertEqual(r.returncode,0,r.stderr)
        for kind,path,value in rows:
            self.assertEqual(self.git(self.remote,'show','main:'+path),value)
        self.assertEqual(self.git(self.remote,'show',BRANCH+':classification-state.json'),'paired')

    def test_conflicting_finance_dependencies_never_partial(self):
        runs=self.race([('classification','company-classifications.json','reviewed'),
                        ('history','historical-financing/input.csv','archive')])
        self.assertEqual(sum(r.returncode==0 for r in runs),1)
        self.assertIn('require review',''.join(r.stderr for r in runs))
        self.assertEqual(self.git(self.remote,'rev-list','--count',BRANCH),'1' if runs[0].returncode else '2')
        self.assertEqual(self.git(self.remote,'rev-list','--count','main'),'2')

    def test_recovery_and_research(self):
        rows=[('recovery','history-recovery.json','proof'),('research','research-daily.json','daily')]
        for r in self.race(rows):
            self.assertEqual(r.returncode,0,r.stderr)
        for _,path,value in rows:
            self.assertEqual(self.git(self.remote,'show','main:'+path),value)

    def test_unchanged_parent_retries_transport_once(self):
        from contextlib import chdir
        self.git(self.seed,'remote','add','origin',str(self.remote))
        self.commit(self.seed,'company-classifications.json','approved')
        real=submit.git
        tries=[]
        def transient(*args,**kwargs):
            if 'push' in args:
                tries.append(args)
                if len(tries)==1:
                    return subprocess.CompletedProcess(args,128,'','reset')
            return real(*args,**kwargs)
        with chdir(self.seed),patch.dict(os.environ,self.env),patch.object(submit,'git',transient):
            self.assertTrue(submit.publish('classification'))
            self.assertFalse(submit.publish('classification'))
        self.assertEqual(len(tries),2)
        self.assertIn('http.version=HTTP/1.1',tries[1])

    def test_unreviewed_scope_stops_before_push(self):
        from contextlib import chdir
        self.commit(self.seed,'ledger.json','approved')
        with chdir(self.seed),self.assertRaises(ValueError):
            submit.publish('innovation')

    def test_editorial_drift_and_real_dependency(self):
        before=main_scope.finance_key(self.seed)
        for path in ['papers/edition.py','papers/promote.py','papers/prompts.py','papers/reader.js',
                     'papers/smoke.cjs','papers/sources.py','papers/weekly.py',
                     '.github/workflows/paper-weekly.yml','research-daily.json','innovation/catalog.json']:
            self.commit(self.seed,path,'editorial')
            self.assertEqual(main_scope.finance_key(self.seed),before)
        for path in ['company-classifications.json','ledger.json','historical-financing/reviewed-identities.json',
                     'history_worker/finance_batch.py','unreviewed.py']:
            self.commit(self.seed,path,'changed')
            after=main_scope.finance_key(self.seed)
            self.assertNotEqual(before,after)
            before=after


class Contract(unittest.TestCase):
    def test_writer_and_sole_deployment_boundary(self):
        workflows={p.name:p.read_text() for p in WF.glob('*.y*ml')}
        self.assertEqual([n for n,s in workflows.items() if 'actions/deploy-pages@' in s],['daily.yml'])
        for n,s in workflows.items():
            self.assertNotRegex(s,r'git\s+[^\n]*\bpush\b|createCommitOnBranch|git/refs/heads/main')
        for kind in ('innovation','paper-weekly','paper-people','paper-practice','paper-archive'):
            self.assertIn('main_publish.py '+kind,workflows[kind+'.yml'])
        for name in ('paper-weekly','paper-people','paper-practice','paper-archive','paper-publish'):
            self.assertIn('uses: ./.github/workflows/daily.yml\n    with:\n      paper_views_only: true',workflows[name+'.yml'])
        finance,paper=workflows['daily.yml'].split('\n  paper-views:')
        self.assertEqual(finance.count("inputs.paper_views_only != true"),3)
        self.assertIn('inputs.paper_views_only == true',paper)
        self.assertEqual(paper.count("if: steps.edition.outputs.changed == 'true'"),2)
        self.assertNotRegex(paper,'CF_TOKEN|sync_financing|history_queue|dispatches|main_publish')
        self.assertIn('group: daily-financing',finance)
        for path in ROOT.glob('*.py'):
            if path.name.startswith('test_') or path.name in ('main_publish.py','history_queue.py','classification_checkpoint.py'):
                continue
            self.assertNotRegex(path.read_text(),r"""['"]push['"]\s*,\s*['"](?:origin|--atomic)['"]""",str(path))

    def test_two_serial_page_requests_deploy_once(self):
        with TemporaryDirectory() as tmp,patch.object(release,'OUT',Path(tmp)):
            current={view:b'previous' for view in release.VIEWS}
            candidate={view:view.encode() for view in release.VIEWS}
            for view,data in candidate.items():
                Path(tmp,view).write_bytes(data)
            def read(args):
                view=args[-1].split('?')[0].split('/')[-1]
                return current[view]+b'\n200'
            deployed=0
            with patch.object(subprocess,'check_output',side_effect=read):
                for _ in range(2):
                    if not release.matches('before'):
                        current.update(candidate)
                        deployed+=1
            self.assertEqual(deployed,1)
            self.assertEqual(current,candidate)

    def test_equal_paper_pages_skip_only_when_all_match(self):
        with TemporaryDirectory() as tmp,patch.object(release,'OUT',Path(tmp)):
            for view in release.VIEWS:
                Path(tmp,view).write_bytes(b'same')
            with patch.object(subprocess,'check_output',side_effect=[b'same\n200']*(2*len(release.VIEWS)-1)+[b'older\n200',b'\n404',b'\n503']):
                self.assertTrue(release.matches('before'))
                self.assertFalse(release.matches('before'))
                self.assertFalse(release.matches('before'))
                with self.assertRaises(RuntimeError):
                    release.matches('before')
