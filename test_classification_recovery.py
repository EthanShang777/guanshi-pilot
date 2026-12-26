"""Offline replay of deferred delivery, recovery and pre-commit rejection."""
import base64
from copy import deepcopy
from record_identity import snapshot_revision
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import classification_checkpoint as checkpoint
import classification_deferred as deferred
import classification_preflight as preflight
import classification_publish as publish
import classification_recovery as recovery
from history_queue import digest, load, save
from company_classification import public_index


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/checkpoint.FILENAME
        self.one, self.two = 'a'*24, 'b'*24
        self.scope = 'a'*64
        self.dep = dict(entry='001821', batches=[1821], version='a'*64)
        self.value = dict(schemaVersion=1, companies={self.one:{'status':'verified'}}, publicationScope={'heldCompanies':[self.two]})
        record = dict(dependencies=[self.dep], changes={'companies':dict(
            base=digest(deferred.field_value({},'companies',self.one)),
            target={'present':True,'value':{'status':'verified'}})})
        self.previous = {self.one:record}
        self.keep = {self.two:deepcopy(record)}
        self.plan = recovery.delivery_plan(self.previous,self.keep,self.value,'11',self.scope)
        self.state = {deferred.KEY:self.previous | self.keep, recovery.PENDING:self.plan, 'cursor':9}
        save(self.path,self.state)
        self.run_info = dict(id=22, head_branch='main', status='completed', conclusion='success',
            head_sha='d'*40, run_attempt=1, event='workflow_dispatch', path='.github/workflows/daily.yml',
            display_title='Daily financing update')
        self.steps = [dict(name=k,conclusion='success') for k in
                      (*recovery.REQUIRED, 'Deploy published pages')]
        self.steps += [dict(name=k,conclusion='skipped') for k in recovery.SKIP]
        self.log = 'Z   run-id: 11\nZ   CLASSIFICATION_QUEUE: '+self.scope+'\n'
        self.site = {'company-classifications.json':dict(companies=public_index(self.value['companies']),sourceHash=digest(self.value)),
            'company-coverage.json':dict(run='22',publicationGuard=1,companies=2),
            'publication-coverage.json':dict(run='22',rows={self.one:[1,2,3],self.two:[2,3,1]}),
            'recent-financing-company-audit.json':dict(run='22',linkageErrors=[],sourceRequests=0),
            'answer-companies.json':[]}
        self.receipt = dict(self.dep, status='accepted',run='12',acceptedAt='2026-12-21')
        self.tree = [dict(path='receipts/'+deferred.version_key(self.dep)+'.json',sha='x')]

    def get(self, path):
        if path.endswith('/runs/22'):
            return self.run_info
        if '/jobs?' in path:
            return {'jobs':[dict(name='update',id=5,conclusion='success',steps=self.steps)]}
        if '/trees/' in path:
            return dict(tree=self.tree,truncated=False)
        if path.endswith('/blobs/x'):
            return dict(content=base64.b64encode(json.dumps(self.receipt).encode()).decode())
        if path.endswith('/commits/main'):
            return {'sha':'main'}
        raise AssertionError(path)

    def reconcile(self):
        return recovery.reconcile(self.state,self.value,self.run_info,'offline',self.get,
                                  lambda name:self.site.get(name,{}),lambda _:self.log)

    def test_inline_confirmation_waits_without_dispatch_and_keeps_partial_holds(self):
        event=dict(status='published', confirmedSourceHash=self.plan['candidate'],
                   snapshotRun='11', historyScope=self.scope)
        calls=[]
        def read(path):
            calls.append(path)
            self.assertEqual(path,'repos/offline/actions/runs/22')
            return self.run_info if len(calls)>1 else dict(status='in_progress')
        def accept(directory,repository,get,rid):
            self.assertEqual(rid,'22')
            new=self.reconcile()
            save(self.path,new)
            return new['lastClassificationDelivery']
        with patch.dict(os.environ,GITHUB_RUN_ID='99'), patch.object(recovery,'fetch',return_value=dict(run='22')), \
                patch.object(recovery,'recover',side_effect=accept) as write:
            result=recovery.finish_delivery(self.path.parent,'offline',read,event,pause=lambda _:None)
            self.assertEqual(result['removed'],[self.one])
            self.assertEqual(load(self.path)[deferred.KEY],self.keep)
            self.assertIsNone(recovery.finish_delivery(self.path.parent,'offline',read,event))
            self.assertEqual(len(calls),2)
            write.assert_called_once()

    def test_inline_rejects_incomplete_stale_or_failed_pages(self):
        event=dict(status='published', confirmedSourceHash=self.plan['candidate'],
                   snapshotRun='11', historyScope=self.scope)
        with patch.dict(os.environ,GITHUB_RUN_ID='99'), patch.object(recovery,'fetch',return_value=dict(run='22')), \
                patch.object(recovery,'recover') as write:
            for k in event:
                with self.assertRaises(ValueError):
                    recovery.finish_delivery(self.path.parent,'offline',self.get,dict(event,**{k:'other'}))
            for status,err in [('in_progress',TimeoutError),('completed',ValueError)]:
                with self.assertRaises(err):
                    recovery.finish_delivery(self.path.parent,'offline',
                        lambda _:dict(status=status,conclusion='failure'),event,timeout=0)
            write.assert_not_called()
            self.assertEqual(load(self.path),self.state)

    def test_escaped_actions_log_is_captured_only_and_other_failures_stop(self):
        error = recovery.subprocess.CalledProcessError
        refused = error(1, ['gh'], stderr=b'the response contains terminal escape sequences; pass --allow-escape-sequences')
        raw = b'Z  \x1b[36msetup\x1b[0m\n'+self.log.encode()
        with patch.object(recovery.subprocess,'check_output',side_effect=[refused,raw]) as call:
            self.assertEqual(recovery.delivery_log('base',5),self.log.strip())
            self.assertEqual(call.call_args.args[0],['gh','api','base/jobs/5/logs','--allow-escape-sequences'])
        with patch.object(recovery.subprocess,'check_output',side_effect=error(1,['gh'],stderr=b'HTTP 403')) as call:
            with self.assertRaises(error):
                recovery.delivery_log('base',5)
            self.assertEqual(call.call_count,1)
        with patch.object(recovery.subprocess,'check_output',return_value=raw+b'Z  run-id: 1\x1b[0m1'):
            with self.assertRaises(ValueError):
                recovery.delivery_log('base',5)

    def test_keeps_pending_and_unrelated_state(self):
        result = self.reconcile()
        self.assertEqual(result[deferred.KEY],self.keep)
        self.assertEqual(result['cursor'],9)
        self.assertNotIn(recovery.PENDING,result)
        self.assertEqual(result['lastClassificationDelivery']['removed'],[self.one])
        self.assertIsNone(recovery.delivery_plan(self.keep,self.keep,self.value,'11',self.scope))

    def test_unchanged_base_is_not_a_successor(self):
        with self.assertRaisesRegex(ValueError,'No successor'):
            recovery.delivery_plan(self.previous,self.keep,dict(self.value,companies={}), '11',self.scope)

    def test_missing_or_inexact_history_never_retires(self):
        for updates in [dict(version='b'*64),dict(entry='bad'),dict(batches=[1822]),
                        dict(status='ready'),dict(acceptedAt=''),dict(run='')]:
            with patch.dict(self.receipt,updates), self.assertRaises(ValueError):
                self.reconcile()
        self.tree.clear()
        with self.assertRaises(ValueError):
            self.reconcile()

    def test_only_matching_accepted_pages(self):
        for updates in [dict(event='schedule'),dict(status='in_progress'),dict(conclusion='failure'),
                        dict(head_branch='other'),dict(display_title='Guanshi automatic daily')]:
            with patch.dict(self.run_info,updates), self.assertRaises(ValueError):
                self.reconcile()
        for step in self.steps:
            with patch.dict(step,conclusion='failure'), self.assertRaises(ValueError):
                self.reconcile()
        for bad in [self.log.replace('11','12'),self.log.replace(self.scope,'b'*64),'']:
            with patch.object(self,'log',bad), self.assertRaises(ValueError):
                self.reconcile()

    def test_no_cleanup_on_mixed_or_changed_projection(self):
        for target,updates in [(self.site['company-coverage.json'],dict(run='23')),
                (self.site['company-classifications.json'],dict(sourceHash='wrong')),
                (self.site['company-classifications.json'],dict(companies={'bad':{}})),
                (self.site['recent-financing-company-audit.json'],dict(sourceRequests=1)),
                (self.value['companies'],{self.one:dict(status='changed')}),
                (self.value['companies'],{self.two:dict(status='changed')}),
                (self.plan,dict(keep=[])),(self.plan,dict(ledger='changed'))]:
            with patch.dict(target,updates), self.assertRaises(ValueError):
                self.reconcile()
        with patch('profile_subsectors.verify_index',return_value={'notConfirmed':[self.one]}):
            with self.assertRaises(ValueError):
                self.reconcile()

    def test_coalesced_duplicate_and_concurrent_callbacks(self):
        def output(args,**kwargs):
            return (json.dumps(self.value) if args[0]=='git' else self.log).encode()
        def recover(release=''):
            recovery.recover(self.path.parent,'offline',self.get,release)
        with (patch.dict(os.environ,GITHUB_RUN_ID='88'), patch.object(recovery,'load',return_value=self.value),
              patch.object(recovery,'fetch',side_effect=lambda name,tag:self.site.get(name,{})),
              patch.object(recovery.subprocess,'check_output',side_effect=output),
              patch.object(checkpoint,'git') as git, patch.object(checkpoint,'remote_ref') as remote,
              patch.object(checkpoint,'checkpoint') as write):
            git.return_value.stdout = 'main'
            remote.return_value = 'moved'
            recover('21')
            with self.assertRaisesRegex(ValueError,'State changed'):
                recover('22')
            self.assertEqual(load(self.path),self.state)
            write.assert_not_called()
            remote.return_value = 'main'
            recover()
            recover('22')
            write.assert_called_once()
            self.assertEqual(load(self.path)[deferred.KEY],self.keep)

    def test_pending_plan_cannot_be_overwritten(self):
        with patch.object(checkpoint,'checkpoint') as write:
            with self.assertRaises(ValueError):
                deferred.save_ledger({},self.path.parent)
            write.assert_not_called()
            self.assertEqual(load(self.path),self.state)

    def test_preflight_detects_individual_and_total_regressions(self):
        before = dict(run='11',rows={self.one:[3,3,3]},recent=[self.one],window=[self.one],
                      introduced=1,cohort=1,financing={'errors':[]})
        report = self.path.parent/'unlock.json'
        for changes in [dict(rows={self.one:row}) for row in ([2,3,3],[3,2,3],[3,3,2])] + [
                dict(rows={}),dict(recent=[]),dict(introduced=0),dict(cohort=0),dict(financing={'errors':['x']})]:
            with self.assertRaises(ValueError):
                preflight.check_result(before,dict(before,**changes),{},report)
            self.assertTrue(report.exists())
        preflight.check_result(before,dict(before,run='22'),{},report)
        self.assertEqual(load(report)['losses'],[])

    def test_regression_blocks_before_save_commit_or_dispatch(self):
        old = self.path.parent/'old.json'
        out = self.path.parent/'result.json'
        save(old,dict(self.value,companies={},publicationScope={'heldCompanies':[self.one]}))
        save(out,dict(schemaVersion=1,companies=self.value['companies']))
        identity = snapshot_revision(load(Path('historical-financing/reviewed-identities.json')))
        with (patch.object(publish,'DATA',str(old)),patch.object(publish,'command') as command,
              patch.object(publish,'api') as api,patch.object(publish,'already_published',return_value=True),
              patch.object(publish,'accepted_snapshot',return_value='11'),
              patch('classification_scope.live_records',return_value=identity),
              patch('classification_scope.queue_scope',return_value=dict(versions=0,fingerprint=self.scope)),
              patch('release_order.blocked',return_value=None),
              patch.object(deferred,'active_ledger',return_value=self.previous),
              patch.object(deferred,'unresolved',return_value={}),
              patch.object(deferred,'save_ledger') as write,
              patch.object(preflight,'preflight',side_effect=ValueError('regression')) as gate):
            with self.assertRaisesRegex(ValueError,'regression'):
                publish.publish(out,'EthanShang777/guanshi-pilot')
            gate.assert_called_once()
            write.assert_not_called()
            api.assert_not_called()
            self.assertEqual([c.args[1] for c in command.call_args_list],['fetch','checkout'])

    def test_atomic_delivery_rejects_either_stale_ref(self):
        from contextlib import chdir
        import subprocess
        root = self.path.parent
        def git(*args):
            return subprocess.check_output(['git',*args],text=True,stderr=subprocess.PIPE).strip()
        with chdir(root), patch.dict(os.environ,GIT_ALLOW_PROTOCOL='file'):
            git('init','-b','main','work')
            with chdir('work'):
                git('config','user.name','Offline')
                git('config','user.email','offline@example.invalid')
                git('commit','--allow-empty','-m','baseline')
                base = git('rev-parse','HEAD')
                git('worktree','add','--detach',str(root/'state'),base)
                save(root/'state'/checkpoint.FILENAME,{deferred.KEY:self.previous})
                state = deferred.save_ledger(self.state[deferred.KEY],root/'state',plan=self.plan)
                self.assertEqual(load(root/'state'/checkpoint.FILENAME)[recovery.PENDING],self.plan)
                save(Path(publish.DATA),self.value)
                git('add',publish.DATA)
                git('commit','-m','candidate')
                candidate = git('rev-parse','HEAD')
                for i,stale in enumerate(('main',checkpoint.BRANCH,None)):
                    remote = str(root/f'remote-{i}')
                    git('init','--bare',remote)
                    git('remote','set-url' if i else 'add','origin',remote)
                    git('push','origin',base+':refs/heads/main',base+':refs/heads/'+checkpoint.BRANCH)
                    if stale:
                        other = git('commit-tree',state+'^{tree}','-p',base,'-m','other writer')
                        git('push','origin',other+':refs/heads/'+stale)
                        before = git('ls-remote','origin')
                        with self.assertRaises(RuntimeError):
                            publish.push_delivery(state)
                        self.assertEqual(git('ls-remote','origin'),before)
                    else:
                        publish.push_delivery(state)
                        self.assertEqual(git('--git-dir',remote,'rev-parse','main'),candidate)
                        self.assertEqual(git('--git-dir',remote,'rev-parse',checkpoint.BRANCH),state)

    def test_ordinary_publish_does_not_repeat_pending_delivery(self):
        out = self.path.parent/'candidate.json'
        save(out,self.value)
        with (patch.dict(os.environ,CLASSIFICATION_STATE_DIR=str(self.path.parent)),
              patch.object(publish,'command'),patch.object(publish,'api') as api,
              patch.object(publish,'DATA',str(out)),patch.object(deferred,'save_ledger') as write):
            publish.publish(out,'EthanShang777/guanshi-pilot')
            self.assertEqual(load(out.with_name('publication-report.json'))['status'],'checkpointed')
            self.assertEqual(load(self.path),self.state)
            api.assert_not_called()
            write.assert_not_called()

    def test_unchanged_scan_preserves_exact_pending_target(self):
        old = self.path.parent/'old.json'
        out = self.path.parent/'candidate.json'
        save(old,self.value)
        save(out,{k:v for k,v in self.value.items() if k!='publicationScope'})
        identity = snapshot_revision(load(Path('historical-financing/reviewed-identities.json')))
        with (patch.object(publish,'DATA',str(old)),patch.object(publish,'command'),
              patch.object(publish,'api') as api, patch.object(publish,'already_published',return_value=True),
              patch('classification_scope.live_records',return_value=identity),
              patch('classification_scope.queue_scope',return_value=dict(versions=0,entries=[],refs=[],fingerprint=self.scope)),
              patch('release_order.blocked',return_value=None),
              patch.object(deferred,'active_ledger',return_value=self.keep),
              patch.object(deferred,'unresolved',return_value={self.two:[self.dep]}),
              patch.object(deferred,'save_ledger') as write):
            publish.publish(out,'EthanShang777/guanshi-pilot')
            write.assert_called_once_with(self.keep)
            api.assert_not_called()
