import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ledger_resume as resume
import main_publish as main


class ConcurrentWriters(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.git('init', '--bare', '--initial-branch=main', 'remote')
        self.git('clone', 'remote', 'one')
        self.commit('one', 'initial', 'base')
        self.git('-C', 'one', 'push', 'origin', 'main')
        self.git('clone', 'remote', 'two')

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.email=test@example.invalid',
            '-c', 'user.name=test', *args], text=True, stderr=subprocess.PIPE).strip()

    def commit(self, repo, path, value):
        f = Path(repo, path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(value)
        self.git('-C',repo,'add',path)
        self.git('-C',repo,'commit','-m',value)

    def race(self, kind, first, second):
        self.commit('one',first,'earlier')
        self.commit('two',second,'later')
        self.git('-C','one','push','origin','main')
        os.chdir('two')
        with patch('main_publish.time.sleep'):
            main.publish(kind)
        for file,expected in ((first,'earlier'),(second,'later')):
            self.assertEqual(self.git('--git-dir=../remote','show','main:'+file),expected)

    def test_ledger_after_dots(self):
        self.race('ledger', 'research-daily.json', 'ledger.json')

    def test_dots_after_ledger(self):
        self.race('research', 'ledger.json', 'research-updates.json')

    def test_history_after_dots(self):
        self.race('history','research-index.json','historical-financing/batch.csv')

    def test_same_path_stops(self):
        with self.assertRaisesRegex(RuntimeError,'require review'):
            self.race('ledger','ledger.json','ledger.json')

    def test_code_change_stops(self):
        with self.assertRaisesRegex(RuntimeError,'require review'):
            self.race('ledger','update.py','ledger.json')

    def test_accepted_push_lost_reply(self):
        self.commit('two','ledger.json','value')
        os.chdir('two')
        real = main.git
        calls = []
        def lose(*args,**kwargs):
            result = real(*args,**kwargs)
            if args[0] == 'push':
                calls.append(args)
                result.returncode = 1
            return result
        with patch('main_publish.git',lose):
            main.publish('ledger')
        self.assertEqual(len(calls),1)


class Resume(unittest.TestCase):
    def test_scope(self):
        a,b = [dict(entry=str(i),version=str(i)) for i in range(2)]
        resume.compare_scope([a],[a,b])
        for bad in ([], [b], [dict(a,version='changed')]):
            with self.assertRaises(ValueError):
                resume.compare_scope([a],bad)

    def test_success_boundary(self):
        meta=dict(path='.github/workflows/daily.yml',head_branch='main',run_attempt=1,
                  conclusion='failure',display_title='Guanshi automatic daily')
        steps={resume.FETCH:'success',resume.SYNC:'success',resume.SAVE:'failure',
               'Freeze the scheduled history queue':'success',
               'Precheck frozen history and stage reviewed data':'skipped',
               'Sync reviewed historical financing batches':'skipped',
               'Publish full D1 financing snapshot':'skipped','Deploy published pages':'skipped',
               'Acknowledge verified history versions':'skipped'}
        def verify():
            resume.verify_failure(meta,[dict(name='update',conclusion='failure',
                steps=[dict(name=k,conclusion=v) for k,v in steps.items()])])
        verify()
        for k,v in steps.copy().items():
            steps[k]='cancelled'
            with self.assertRaises(ValueError):
                verify()
            steps[k]=v

    def test_no_ordinary_ingestion_on_resume(self):
        yaml = Path('.github/workflows/daily.yml').read_text()
        for name in ('Restore supplemental disclosures', resume.FETCH, resume.SYNC, resume.SAVE):
            self.assertIn("inputs.resume_ledger_run == ''",yaml.split('- name: '+name+'\n')[1].splitlines()[0])

    def test_only_unprocessed_batches(self):
        key=resume.digest_bytes(b'csv')
        row=dict(template='batch_digest',key=key,missingEventIds=['event'],writes=0,journal=None)
        plan=dict(d1Pre=[row],checks=[dict(row,newEventIds=['event'])],files={'batch.csv':[None,key]})
        with patch.object(Path,'read_bytes',return_value=b'csv'):
            self.assertEqual(resume.csv_scope(plan),[Path('batch.csv')])
            row['missingEventIds']=[]
            with self.assertRaises(ValueError):
                resume.csv_scope(plan)
            row.update(journal={'added':1},final=True)
            self.assertEqual(resume.csv_scope(plan),[])
            row['writes']=1
            with self.assertRaises(ValueError):
                resume.csv_scope(plan)


class SynchronizedBoundary(unittest.TestCase):
    def test_require_exact_block_and_saved_ledger(self):
        meta=dict(path='.github/workflows/daily.yml',head_branch='main',run_attempt=1,
                  event='workflow_dispatch',status='completed',conclusion='failure',display_title='Guanshi automatic daily')
        steps={n:'success' for n in (resume.FETCH,resume.SYNC,resume.SAVE,'Freeze the scheduled history queue',
            'Preserve exact ledger before database synchronization','Precheck frozen history and stage reviewed data',
            'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
            'Project company introductions and institution brands','Verify and enrich recent financing company links',
            'Save coverage comparison','Save historical queue verification and recovery evidence')}
        steps.update({n:'skipped' for n in ('Verify saved ledger and original pending history',
            'Run actions/upload-pages-artifact@v3','Deploy published pages','Retry Pages deployment',
            'Acknowledge verified history versions')})
        steps['Check company and sector coverage before upload']='failure'
        def check(saved=b'ledger'):
            jobs=[dict(name='automatic',conclusion='success'),dict(name='update',conclusion='failure',
                  steps=[dict(name=k,conclusion=v) for k,v in steps.items()])]
            resume.verify_blocked_daily(meta,jobs,b'ledger',saved)
        check()
        with self.assertRaises(ValueError):check(b'changed')
        for key in steps:
            with self.subTest(key=key), patch.dict(steps,{key:'cancelled'}):
                with self.assertRaises(ValueError):check()
        with patch.dict(meta,run_attempt=2):
            with self.assertRaises(ValueError):check()

    def test_manual_pages_recovery_requires_pinned_commit_ledger_and_queue(self):
        from unittest.mock import patch
        meta = dict(id=53096125990, event='workflow_dispatch', display_title='Daily financing update',
                    head_sha='c8ff1f0cc9dca32fa03f03affec954bd000cc9d8', status='completed',
                    path='.github/workflows/daily.yml', head_branch='main', run_attempt=1, conclusion='failure')
        success = (resume.FETCH,resume.SYNC,resume.SAVE,'Freeze the scheduled history queue',
            'Preserve exact ledger before database synchronization','Precheck frozen history and stage reviewed data',
            'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
            'Project company introductions and institution brands','Verify and enrich recent financing company links',
            'Save coverage comparison','Save historical queue verification and recovery evidence')
        skipped = ('Verify saved ledger and original pending history','Run actions/upload-pages-artifact@v3',
                   'Deploy published pages','Retry Pages deployment','Acknowledge verified history versions')
        steps = [dict(name=n,conclusion='success') for n in success]
        steps.extend(dict(name=n,conclusion='skipped') for n in skipped)
        steps.append(dict(name='Check company and sector coverage before upload',conclusion='failure'))
        jobs = [dict(name='automatic',conclusion='skipped'),dict(name='update',conclusion='failure',steps=steps)]
        def verify():
            resume.verify_blocked_daily(meta,jobs,b'original',b'original')
        with patch.dict(resume.os.environ, EXPECTED_QUEUE='603555d325e33799093a0eeea1d422d6d6dd634a',
                         GITHUB_ACTOR='operator'), patch.object(resume,'digest_bytes') as digest:
            digest.return_value='f856a6d46ac19cabe62732b036c4af79ad2c6ba2e5b7a1983d36a403045ba022'
            verify()
            for env in (dict(EXPECTED_QUEUE='0'*40),dict(GITHUB_ACTOR='github-actions[bot]')):
                with patch.dict(resume.os.environ,env), self.assertRaises(ValueError):verify()
            for change in (dict(head_sha='0'*40),dict(id=52314997593),dict(id=53096125991)):
                with patch.dict(meta,change), self.assertRaises(ValueError):verify()
            digest.return_value='0'*64
            with self.assertRaises(ValueError):verify()
