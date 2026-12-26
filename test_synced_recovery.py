"""Offline tests. All GitHub, git, artifact and dispatch boundaries are fakes."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import synced_recovery as sr
import history_queue as queue
import ledger_resume as resume

dispatch_request = sr.dispatch


class RecoveryFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.now = datetime.now(timezone.utc)
        self.head, self.sha = 'c'*40, 'a'*40
        self.env = dict(RECOVERY_ENABLED='true', GITHUB_ACTIONS='true',
                        GITHUB_REPOSITORY=sr.REPO, GITHUB_REF='refs/heads/main',
                        GITHUB_EVENT_NAME='schedule', GITHUB_RUN_ATTEMPT='1',
                        GITHUB_WORKFLOW_REF=f'{sr.REPO}/{sr.WORKFLOW}@refs/heads/main',
                        GITHUB_RUN_ID='200', GITHUB_SHA=self.head, RUNNER_TEMP=str(self.tmp),
                        GITHUB_OUTPUT=str(self.tmp/'output'))
        self.run = dict(id=100, run_number=7, run_attempt=1, head_branch='main',
                        status='completed', conclusion='failure', display_title=sr.TITLE,
                        event='workflow_dispatch', path=sr.DAILY, head_sha='b'*40,
                        head_repository={'full_name':sr.REPO}, updated_at=self.now.isoformat(),
                        created_at=(self.now-timedelta(hours=1)).isoformat())
        self.runs = [self.run]
        self.steps = dict.fromkeys((
            'Freeze the scheduled history queue',resume.FETCH,resume.SYNC,resume.SAVE,
            'Preserve exact ledger before database synchronization',
            'Precheck frozen history and stage reviewed data',
            'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
            'Project company introductions and institution brands',
            'Verify and enrich recent financing company links','Save coverage comparison',
            'Save historical queue verification and recovery evidence'), 'success')
        self.steps.update(dict.fromkeys(('Verify saved ledger and original pending history',
                          'Run actions/upload-pages-artifact@v3','Deploy published pages',
                          'Retry Pages deployment','Acknowledge verified history versions'),'skipped'))
        self.steps['Check company and sector coverage before upload']='failure'
        self.loss = dict(id='same',target='same',fields=['business'],before=[2,3,3],after=[2,3,0])
        self.report = dict(run='100', checked=2, financing={'errors':[]}, losses=[self.loss],
                           reducedTotals={'introduced':[2,1]})
        self.check = dict(template='event_key',key='example')
        self.entries = [dict(entry='000123',version='e'*64)]
        self.plan = dict(snapshot=self.sha, entries=self.entries, files={'x':['test']},
                         checks=[self.check],web={'example':'hash'},
                         d1Pre=[dict(self.check,writes=0)])
        self.artifacts = []
        self.ledger = b'synthetic ledger'
        self.saved = self.ledger
        self.inputs = dict(resume_ledger_run='100',resume_pages_run='100',history_queue_snapshot=self.sha)
        self.changed = 'company_enrichment.py'
        self.enterContext(patch.object(sr,'api',side_effect=self.api))
        self.enterContext(patch.object(sr,'check_artifact',side_effect=self.file))
        self.enterContext(patch.object(queue,'git',side_effect=self.git))
        self.enterContext(patch.object(queue,'compile_plan',return_value=(
            self.plan['files'], [self.check], self.plan['web'], [])))
        self.pending = self.enterContext(patch.object(queue,'pending',return_value=self.entries))
        self.send = self.enterContext(patch.object(sr,'dispatch'))
        read = Path.read_bytes
        self.enterContext(patch.object(Path,'read_bytes',lambda p:
            self.ledger if p == Path('ledger.json') else read(p)))

    def api(self, path):
        if path.startswith('actions/workflows/daily.yml/runs?'):
            return dict(total_count=len(self.runs),workflow_runs=self.runs)
        if path.startswith('actions/artifacts?name=synced-recovery-100-1'):
            return dict(total_count=len(self.artifacts),artifacts=self.artifacts)
        if path == 'commits/main':
            return {'sha':self.head}
        if path == 'actions/runs/200':
            return dict(id=200,path=sr.WORKFLOW,head_branch='main',head_sha=self.head,
                        head_repository={'full_name':sr.REPO},status='completed',
                        event='schedule',run_attempt=1,conclusion='success')
        if path == 'actions/runs/100/attempts/1/jobs?per_page=100':
            job = dict(run_id=100,run_attempt=1,status='completed')
            return dict(total_count=2,jobs=[
                dict(job,name='automatic',conclusion='success'),
                dict(job,name='update',conclusion='failure',
                     steps=[dict(name=k,conclusion=v) for k,v in self.steps.items()])])
        self.fail(path)

    def git(self, *args):
        if args[0]=='rev-parse':
            return self.head
        if args[0]=='diff':
            return self.changed
        self.assertIn(args[0], ('merge-base','fetch','worktree'))

    def file(self, source, name, filename, tmp):
        if source==200:
            return self.tmp/'synced-recovery.consumed'
        self.assertEqual(source,100)
        path = tmp/filename
        if filename=='ledger.json':
            path.write_bytes(self.saved)
        else:
            queue.save(path,{'snapshot.json':self.plan,'coverage-preflight.json':self.report}[filename])
        return path

    def phase(self, phase='plan'):
        return sr.coordinate(self.env,phase,self.now)

    def reserve(self):
        self.assertEqual(self.phase(),'eligible')
        self.send.assert_not_called()
        self.artifacts.append(dict(name='synced-recovery-100-1',expired=False,workflow_run={'id':200}))


class Recovery(RecoveryFixture):
    def test_handoff(self):
        self.reserve()
        self.assertEqual(self.phase('send'),'requested')
        self.send.assert_called_once_with(self.inputs)
        self.assertEqual(self.phase(),'already_reserved')
        self.runs.append(dict(self.run,id=300,run_number=8,status='in_progress'))
        receiver = dict(self.env,GITHUB_RUN_ID='300')
        sr.check_receiver(receiver,100,self.inputs)
        with self.assertRaises(ValueError):
            sr.check_receiver(dict(receiver,RECOVERY_ENABLED='false'),100,self.inputs)
        with self.assertRaises(ValueError):
            sr.check_receiver(receiver,100,dict(self.inputs,resume_pages_run='101'))
        self.runs.append(dict(self.run,id=301,run_number=9,display_title='Another publication'))
        with self.assertRaises(ValueError):
            sr.check_receiver(receiver,100,self.inputs)

    def test_untrusted_launch(self):
        for key in ('RECOVERY_ENABLED','GITHUB_EVENT_NAME','GITHUB_REPOSITORY',
                    'GITHUB_RUN_ATTEMPT','GITHUB_WORKFLOW_REF','GITHUB_REF','GITHUB_ACTIONS'):
            with self.subTest(key=key), patch.dict(self.env,{key:'other'}), self.assertRaises(ValueError):
                self.phase()
        self.send.assert_not_called()

    def test_lost_reply_is_not_retried(self):
        self.reserve()
        self.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.phase('send')
        self.assertEqual(self.phase(),'already_reserved')
        with self.assertRaises(FileNotFoundError):
            self.phase('send')
        self.send.assert_called_once()

    def test_foreign_or_missing_reservation(self):
        self.assertEqual(self.phase(),'eligible')
        with self.assertRaises(ValueError):
            self.phase('send')
        self.artifacts.append(dict(name='synced-recovery-100-1',expired=False,workflow_run={'id':201}))
        with self.assertRaises(ValueError):
            self.phase('send')
        self.send.assert_not_called()

    def test_unsafe_or_expired_run(self):
        for change in (dict(created_at=(self.now-timedelta(days=1)).isoformat()),dict(run_attempt=2),
                       dict(head_branch='other'),dict(status='queued'),dict(event='push'),
                       dict(head_repository={'full_name':'other/repo'}),dict(conclusion='cancelled')):
            with self.subTest(change=change), patch.dict(self.run,change):
                self.assertEqual(self.phase(),'no_candidate')
        self.send.assert_not_called()

    def test_guard_only_is_transparent(self):
        guard = dict(self.run,id=101,run_number=8,conclusion='success')
        jobs = [dict(name='automatic',conclusion='success'),dict(name='update',conclusion='skipped')]
        self.assertEqual(sr.candidate([self.run,guard],self.now,lambda r:jobs),self.run)
        jobs[1]['conclusion']='success'
        self.assertIsNone(sr.candidate([guard,self.run],self.now,lambda r:jobs))

    def test_no_business_fix(self):
        self.changed = ''
        self.assertEqual(self.phase(),'awaiting_business_fix')
        self.send.assert_not_called()

    def test_unresolved_identity_or_other_decline(self):
        for change in (dict(financing={'errors':[['issuer_legal_split']]}),dict(losses=[]),
                       dict(losses=[dict(self.loss,fields=['industry'])]),dict(run='99'),
                       dict(losses=[dict(self.loss,target='different')])):
            with self.subTest(change=change), patch.dict(self.report,change):
                self.assertEqual(self.phase(),'manual_review')
        self.send.assert_not_called()

    def test_unconfirmed_sync_or_already_published(self):
        for key in self.steps:
            with self.subTest(key=key), patch.dict(self.steps,{key:'cancelled'}), self.assertRaises(ValueError):
                self.phase()
        self.steps['Deploy published pages']='success'
        with self.assertRaises(ValueError):
            self.phase()
        self.send.assert_not_called()

    def test_changed_ledger_and_queue(self):
        self.reserve()
        self.saved=b'other'
        with self.assertRaisesRegex(ValueError,'ledger changed'):
            self.phase('send')
        self.saved=self.ledger
        self.pending.side_effect=[self.entries,[]]
        with self.assertRaisesRegex(ValueError,'already accepted'):
            self.phase('send')
        self.send.assert_not_called()

    def test_evidence_changes_after_reservation(self):
        self.reserve()
        for change in (dict(d1Pre=[]),dict(d1Pre=[dict(self.check,writes=1)]),
                       dict(snapshot='e'*40),dict(entries=[]),dict(web={})):
            with self.subTest(change=change),patch.dict(self.plan,change),self.assertRaises(ValueError):
                self.phase('send')
        self.send.assert_not_called()

    def test_serial_boundary(self):
        workflow = Path(sr.WORKFLOW).read_text()
        self.assertIn('group: daily-financing',workflow)
        self.assertIn("vars.GUANSHI_SYNCED_RECOVERY == 'true'",workflow)
        self.assertLess(workflow.index('upload-artifact@'),workflow.index('synced_recovery.py send'))
        self.assertEqual(workflow.count('secrets.'),2)
        self.assertEqual(workflow.count("secrets.GUANSHI_ISSUER_SNAPSHOT_KEY != ''"),1)
        self.assertIn("steps.rollout.outputs.RECOVERY_ENABLED == 'true'",workflow)
        plan = workflow.split('id: plan')[1].split('run: python3 synced_recovery.py plan')[0]
        self.assertIn("steps.rollout.outputs.ISSUER_SNAPSHOTS == 'true' && secrets.GUANSHI_ISSUER_SNAPSHOT_KEY",plan)
        for phrase in ('contents: write','deploy-pages','workflow_dispatch:'):
            self.assertNotIn(phrase,workflow)

    def test_dispatch_payload_is_closed(self):
        with patch.object(sr.subprocess, 'run') as command:
            for change in (dict(automatic_day='2026-12-26'), dict(resume_ledger_run='101'),
                           dict(resume_pages_run=''), dict(history_queue_snapshot='main')):
                with self.assertRaises(ValueError):
                    dispatch_request(dict(self.inputs, **change))
            command.assert_not_called()
            dispatch_request(self.inputs)
            command.assert_called_once()
            self.assertIn('repos/'+sr.REPO+'/actions/workflows/daily.yml/dispatches',
                          command.call_args.args[0])
            self.assertEqual(json.loads(command.call_args.kwargs['input']),
                             dict(ref='main',inputs=self.inputs))

    def test_branch_advance_after_reservation(self):
        self.reserve()
        self.head = 'd'*40
        with self.assertRaisesRegex(ValueError,'Main changed'):
            self.phase('send')
        self.send.assert_not_called()

    def test_duplicate_and_partial_evidence(self):
        with patch.object(sr,'api',return_value=dict(total_count=2,workflow_runs=[self.run])):
            with self.assertRaisesRegex(ValueError,'Incomplete daily run window'):
                self.phase()
        jobs = sr.jobs_for(self.run)
        jobs[1]['steps'].append(jobs[1]['steps'][0])
        with patch.object(sr,'jobs_for',return_value=jobs), self.assertRaises(ValueError):
            self.phase()
        self.send.assert_not_called()

    def test_bot_requires_receipt_before_continuation(self):
        env = dict(self.env, GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_ACTOR='github-actions[bot]',
                   RESUME_RUN='100', EXPECTED_QUEUE=self.sha, INPUTS=json.dumps(self.inputs))
        jobs = sr.jobs_for(self.run)
        with patch.dict(resume.os.environ,env,clear=True), \
             patch.object(resume.subprocess,'check_output',side_effect=[
                 json.dumps(self.run),json.dumps(dict(jobs=jobs))]), \
             patch.object(sr,'check_receiver',side_effect=ValueError('reservation rejected')) as check, \
             patch.object(resume.subprocess,'run') as command:
            with self.assertRaisesRegex(ValueError,'reservation rejected'):
                resume.main()
            self.assertEqual(check.call_args.args[1:], (100,self.inputs))
            command.assert_not_called()
