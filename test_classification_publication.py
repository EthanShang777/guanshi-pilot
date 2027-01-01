import unittest
from io import BytesIO
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import patch
from classification_checkpoint import BRANCH, FILENAME, checkpoint
from classification_publish import already_published, dispatch_payload, snapshot_run, source_hash, wait_for_publication


class ClassificationCheckpoint(unittest.TestCase):
    def test_failed_push_uses_one_exact_ref_readback_and_reports_allowlisted_reason(self):
        previous, expected, other = (ch * 40 for ch in 'abc')
        branch = 'refs/heads/' + BRANCH

        def response(output='', error='', code=0):
            return CompletedProcess([], code, output, error)

        with TemporaryDirectory() as directory:
            Path(directory, FILENAME).write_text('{}')
            for readback, error in ((response(expected + '\t' + branch), ''),
                                    (response(previous + '\t' + branch), 'push=non_fast_forward, ref=different'),
                                    (response(other + '\t' + branch), 'push=non_fast_forward, ref=different'),
                                    (response(code=1, error='authentication failed private diagnostic'), 'ref unavailable (read=authorization)')):
                with self.subTest(error=error), patch('classification_checkpoint.git', side_effect=[
                        response(directory), response(), response(), response(expected),
                        response(previous + '\t' + branch),
                        response(code=1, error='[rejected] (non-fast-forward): private details'), readback,
                ]) as git:
                    if not error:
                        checkpoint(directory)
                    else:
                        with self.assertRaises(RuntimeError) as failure:
                            checkpoint(directory)
                        self.assertIn(error, str(failure.exception))
                        self.assertNotIn('private', str(failure.exception))
                    self.assertEqual([call.args[1:] for call in git.call_args_list if call.args[1] == 'push'],
                                     [('push', 'origin', 'HEAD:' + branch)])
                    self.assertEqual(sum(call.args[1:] == ('ls-remote', 'origin', branch) for call in git.call_args_list), 2)

    def test_ref_and_push_transient_failures_recover_without_force(self):
        branch = 'refs/heads/' + BRANCH
        expected, prior = 'a'*40, 'b'*40
        def response(output='', error='', code=0):
            return CompletedProcess([], code, output, error)
        with TemporaryDirectory() as directory:
            Path(directory, FILENAME).write_text('{}')
            with patch('classification_checkpoint.time.sleep'), patch('classification_checkpoint.git', side_effect=[
                response(directory), response(), response(), response(expected),
                response(error='connection reset',code=128),response(prior+'\t'+branch),
                response(error='returned error: 503',code=128),response(error='connection reset',code=128),
                response(prior+'\t'+branch),response(),]) as git:
                checkpoint(directory)
                self.assertEqual([c.args[1:] for c in git.call_args_list if c.args[1]=='push'],
                                 [('push','origin','HEAD:'+branch)]*2)



class ClassificationPublication(unittest.TestCase):
    def test_publication_requires_a_nonempty_snapshot_and_cannot_request_financing(self):
        for value in ['', None, '0', 'latest', '-1']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                dispatch_payload(value)
        self.assertEqual(dispatch_payload(123), {'ref': 'main', 'inputs': {'published_run': '123'}})
        self.assertEqual(dispatch_payload(123,'a'*64),{'ref':'main','inputs':{'published_run':'123','classification_queue':'a'*64}})
        with self.assertRaises(ValueError):dispatch_payload(123,'unverified')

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

    def test_live_hash_after_large_inventory(self):
        value = {'schemaVersion': 1, 'companies': {}}
        body = json.dumps({'inventory': 'a' * 20_000_001, 'sourceHash': source_hash(value)}).encode()
        self.assertTrue(already_published(value, lambda *a, **kw: BytesIO(body)))
        with self.assertRaises(ValueError):
            already_published(value, lambda *a, **kw: BytesIO(body[:-1]))

    def test_a_saved_result_is_not_mistaken_for_a_published_result(self):
        value = {'schemaVersion': 1, 'companies': {'a': {'status': 'queued'}}}
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': 'old'}).encode())
        self.assertFalse(already_published(value, fetch))
        fetch = lambda *args, **kwargs: BytesIO(json.dumps({'sourceHash': source_hash(value)}).encode())
        self.assertTrue(already_published(value, fetch))

    def test_same_hash_waits_for_stable_new_guarded_snapshot(self):
        from classification_publish import newer_publication
        from io import BytesIO
        def verified(runs,guard=1,match=True):
            def load(*args,**kwargs):
                return BytesIO(json.dumps(dict(run=runs.pop(0),publicationGuard=guard)).encode())
            return newer_publication({},'91',lambda value:match,load)
        self.assertFalse(verified(['91']))
        self.assertFalse(verified(['90']))
        self.assertFalse(verified(['92'],guard=0))
        self.assertFalse(verified(['92'],match=False))
        self.assertFalse(verified(['92','93']))
        self.assertTrue(verified(['92','92']))

    def test_slow_pages_upload_must_still_match_the_expected_source(self):
        value={'schemaVersion':1,'companies':{}}
        clock=[0]
        def pause(seconds):
            clock[0]+=seconds
        result=wait_for_publication(value,check=lambda data:data==value and clock[0]>=466,
                                    monotonic=lambda:clock[0],pause=pause)
        self.assertEqual(result,source_hash(value))
        self.assertEqual(clock[0],468)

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

class ClassificationHistoricalScope(unittest.TestCase):
    def test_scope_freezes_direct_company_and_related_name_changes_only(self):
        from classification_scope import scope_from_entries, scope_companies, partial_result
        a,b,c,inst='a'*24,'b'*24,'c'*24,'d'*24
        scope=scope_from_entries([{'web':{f'records/company-aa.json:{a}':'x',f'records/institution-dd.json:{inst}':'y'}}],[('ready/001709.json','z')])
        records={'records/company-aa.json':{a:{'name':'old'}},
                 'records/institution-dd.json':{inst:{'events':[[0,0,0,0,0,0,0,'company.html?id='+b],[0,0,0,0,0,0,0,'company.html?id='+c]]}}}
        old={'companies':{a:{'status':'queued'},b:{'status':'queued'},c:{'status':'queued'}},
             'profileDecisions':{b:{'name':'old'},c:{'name':'same'}},'subsectorDecisions':{}}
        new={'companies':{a:{'status':'fetch_error'},b:{'status':'fetch_error'},c:{'status':'fetch_error'}},
             'profileDecisions':{b:{'name':'new'},c:{'name':'same'}},'subsectorDecisions':{a:{'x':1},c:{'x':2}}}
        held=scope_companies(scope,records.__getitem__,old,new)
        self.assertEqual(held,{a,b})
        out,changed=partial_result(old,new,held)
        self.assertEqual(changed,{a,b})
        self.assertEqual(out['companies'][a],old['companies'][a])
        self.assertEqual(out['companies'][b],old['companies'][b])
        self.assertEqual(out['companies'][c],new['companies'][c])
        self.assertNotIn(a,out['subsectorDecisions'])
        self.assertEqual(out['subsectorDecisions'][c],new['subsectorDecisions'][c])

    def test_page_guard_rejects_changed_records_and_queue_versions(self):
        from classification_scope import scope_from_entries, page_guard
        from unittest.mock import patch
        key='a'*24
        entry={'web':{f'records/company-aa.json:{key}':'x'}}
        scope=scope_from_entries([entry],[('ready/001709.json','z')])
        with TemporaryDirectory() as directory,patch('classification_scope.queue_scope',return_value=scope) as queue:
            root=Path(directory); (root/'records').mkdir()
            path=root/'records/company-aa.json'
            path.write_text(json.dumps({key:{'name':'A'}}))
            receipt=root/'proof.json'
            page_guard('before',scope['fingerprint'],root,receipt,'repo',None)
            page_guard('after',scope['fingerprint'],root,receipt,'repo',None)
            path.write_text(json.dumps({key:{'name':'B'}}))
            with self.assertRaises(ValueError):page_guard('after',scope['fingerprint'],root,receipt,'repo',None)
            queue.return_value=scope|{'fingerprint':'different'}
            with self.assertRaises(ValueError):page_guard('after',scope['fingerprint'],root,receipt,'repo',None)

class ScopedPushRetry(unittest.TestCase):
    def test_submit_only_classification_through_shared_writer(self):
        from classification_publish import push_result, push_delivery
        with patch('main_publish.publish',return_value=False) as submit:
            self.assertFalse(push_result())
            submit.assert_called_once_with('classification')
            self.assertFalse(push_delivery('a'*40))
            submit.assert_called_with('classification','a'*40)
            with self.assertRaises(ValueError):
                push_delivery('')

class ScopeReadRetry(unittest.TestCase):
    def test_truncated_read_recovers(self):
        from http.client import IncompleteRead
        from classification_scope import live_records
        with patch('classification_scope.urlopen',side_effect=[IncompleteRead(b'a',2),BytesIO(b'{"a":1}')]) as call,patch('classification_scope.time.sleep'):
            self.assertEqual(live_records('records/company-aa.json'),{'a':1})
            self.assertEqual(call.call_count,2)

class DeferredHistoryRelease(unittest.TestCase):
    def test_receipt_missing_with_ready_disappeared_keeps_company_held(self):
        from classification_deferred import unresolved,record_deferred,reconstruct
        from classification_scope import partial_result
        import base64
        a,b='a'*24,'b'*24
        old={'companies':{a:{'status':'queued'},b:{'status':'queued'}},'profileDecisions':{},'subsectorDecisions':{}}
        new={'companies':{a:{'status':'verified'},b:{'status':'verified'}},'profileDecisions':{},'subsectorDecisions':{}}
        x={'entry':'001709','version':'1'*64,'batches':[1709]}
        y={'entry':'001710','version':'2'*64,'batches':[1710]}
        held={a:[x],b:[x,y]}
        ledger=record_deferred(old,new,set(held),held)
        self.assertEqual(reconstruct(old,ledger)['companies'],new['companies'])
        def get_with(keys):
            deps={d['entry']+'-'+d['version']:d for d in (x,y)}
            def get(path):
                if '/trees/' in path:return {'truncated':False,'tree':[dict(path='receipts/'+k+'.json',sha=k) for k in keys]}
                dep=deps[path.rsplit('/',1)[-1]]
                content=dep|{'status':'accepted','run':1,'acceptedAt':'2026-12-20'}
                return {'content':base64.b64encode(json.dumps(content).encode()).decode()}
            return get
        self.assertEqual(set(unresolved(ledger,'repo',get_with([]))),{a,b})
        waiting=unresolved(ledger,'repo',get_with(['001709-'+'1'*64]))
        self.assertEqual(waiting,{b:[y]})
        partial,remaining=partial_result(old,reconstruct(old,ledger),set(waiting))
        self.assertEqual(remaining,{b})
        self.assertEqual(partial['companies'][a],new['companies'][a])
        self.assertEqual(partial['companies'][b],old['companies'][b])
        self.assertEqual(unresolved(ledger,'repo',get_with(['001709-'+'1'*64,'001710-'+'2'*64])),{})

    def test_recovery_trigger_requires_actual_acknowledgment(self):
        from classification_deferred import accepted_trigger
        run={'path':'.github/workflows/history-recheck.yml','head_branch':'main','status':'completed','conclusion':'success'}
        job={'name':'acknowledge','conclusion':'success','steps':[{'name':'Archive verified original payload and acknowledge exact versions','conclusion':'success'}]}
        def get(path):return {'jobs':[job]} if '/jobs?' in path else run
        self.assertTrue(accepted_trigger('repo','123','Read-only historical verification',get))
        job['conclusion']='skipped'
        self.assertFalse(accepted_trigger('repo','123','Read-only historical verification',get))

    def test_reconstruct_rejects_changed_published_base(self):
        from classification_deferred import record_deferred,reconstruct
        a='a'*24;dep={'entry':'001709','version':'1'*64,'batches':[1709]}
        old={'companies':{a:{'status':'queued'}}}
        target={'companies':{a:{'status':'verified'}}}
        ledger=record_deferred(old,target,{a},{a:[dep]})
        with self.assertRaises(ValueError):reconstruct({'companies':{a:{'status':'fetch_error'}}},ledger)


class ReadOnlyContinuation(unittest.TestCase):
    def test_only_acknowledged_recovery_releases_saved_classifications(self):
        from classification_deferred import accepted_trigger
        title='Daily financing update'
        run=dict(path='.github/workflows/daily.yml',head_branch='main',status='completed',
                 conclusion='success',event='workflow_dispatch',display_title=title,run_attempt=1)
        steps=[dict(name=name,conclusion='success') for name in (
            'Deploy published pages','Verify saved ledger and original pending history',
            'Verify previously synchronized history without writes','Read back frozen history from D1 and Pages',
            'Read back frozen history in Chrome','Verify company enrichment on Pages',
            'Verify recent company financing receipt on Pages','Verify the deployed website at three widths',
            'Acknowledge verified history versions')]
        steps.extend(dict(name=name,conclusion='skipped') for name in (
            'Fetch ChinaVenture and supplemental disclosures','Sync changed disclosures to financing master',
            'Sync reviewed historical financing batches'))
        def get(path):
            return {'jobs':[dict(name='update',conclusion='success',steps=steps)]} if '/jobs?' in path else run
        self.assertTrue(accepted_trigger('repo','123',title,get))
        for step in steps:
            with patch.dict(step,conclusion='skipped' if step['conclusion']=='success' else 'success'):
                self.assertFalse(accepted_trigger('repo','123',title,get))
        with patch.dict(run,run_attempt=2):
            self.assertFalse(accepted_trigger('repo','123',title,get))

class IsolatedPublication(unittest.TestCase):
    def test_first_conflicting_scan_keeps_the_exact_reviewed_industry_without_a_new_profile(self):
        from classification_preflight import isolate
        from profile_subsectors import REVIEWED_BUSINESS
        for key in ('c4abe2b14779c2c6c571fc3c','bb62a66baaa74b6222689cf0'):
            decision=REVIEWED_BUSINESS[key]
            old=dict(companies={},subsectorDecisions={key:decision},profileDecisions={})
            scan=dict(companyId=key,name=decision['legal'],rootId=decision['root'],status='identity_conflict')
            extra=dict(companyId='other',name='Independent',status='queued')
            new=dict(companies={key:scan,'other':extra},subsectorDecisions={},
                     profileDecisions={key:dict(legal=decision['legal'],name='Unverified alias')})
            loss=dict(id=key,target=key,fields=['industry'],before=[3,3,3],after=[2,3,3])
            report=dict(baseline='1',run='2',losses=[loss],financingErrors=[])
            result,held=isolate(old,new,report,'1','2',set())
            self.assertEqual(held,[key])
            self.assertEqual(result['subsectorDecisions'],old['subsectorDecisions'])
            self.assertEqual(result['profileDecisions'],{})
            self.assertEqual(result['companies'],{'other':extra})
            reset=scan|dict(status='queued',products=[],reason='资料或分类规则更新，等待本地规则核查。')
            def replay(row):
                return isolate(old,new|dict(companies={key:row,'other':extra}),report,'1','2',set())
            self.assertEqual(replay(reset),(result,held))
            for change in (dict(products=['changed']),dict(reason='other'),dict(name='other'),dict(rootId='other')):
                with self.assertRaises(ValueError):
                    replay(reset|change)
            self.assertIn(key,new['companies'])
            for left,right,receipt in [
                (old|{'subsectorDecisions':{}},new,report),
                (old|{'subsectorDecisions':{key:decision|dict(hash='0'*64)}},new,report),
                (old|{'profileDecisions':{key:dict(name='Different issuer')}},new,report),
                (old,new|{'profileDecisions':{key:dict(legal='Different issuer')}},report),
                (old,new,report|dict(losses=[loss|dict(target='other')])),
                (old,new,report|dict(losses=[loss|dict(fields=['business'])])),
                (old,new,report|dict(losses=[],conflicts=[key])),
                (old,new,report|dict(financingErrors=['owner'])),
            ]:
                with self.assertRaises(ValueError):
                    isolate(left,right,receipt,'1','2',set())
            for change in (dict(companyId='other'),dict(name='Other'),dict(status='verified'),dict(rootId='other')):
                with self.assertRaises(ValueError):
                    isolate(old,new|dict(companies={key:scan|change}),report,'1','2',set())
            with self.assertRaises(ValueError):
                isolate(old,new,report,'1','2',{key})

    def test_local_loss_or_projection_mismatch_restores_only_one_company(self):
        from classification_preflight import isolate
        a,b='5aac9ce32ed65fdad48d86e2','62c9007ac980d77cf127ee9a'
        companies={k:dict(companyId=k,name=k,status='queued') for k in (a,b)}
        old=dict(companies=companies,subsectorDecisions={a:dict(direction='耳鼻咽喉科医疗器械')})
        new=dict(companies=companies,subsectorDecisions={b:dict(group='新材料')})
        for failure,key in [(dict(losses=[dict(id=a,target=a,fields=['industry'])]),a),
                            (dict(conflicts=[b]),b)]:
            report=dict(failure,baseline='1',run='2')
            result,held=isolate(old,new,report,'1','2',set())
            self.assertEqual(held,[key])
            self.assertEqual(result['subsectorDecisions'],{} if key==b else
                             old['subsectorDecisions']|new['subsectorDecisions'])
            for changes,reserved in [({}, {key}),({'baseline':'0'},set()),
                                     ({'financingErrors':1},set()),
                                     ({'losses':[dict(id=a,target=b,fields=['industry'])]},set())]:
                with self.assertRaises(ValueError):
                    isolate(old,new,report|changes,'1','2',reserved)


class CandidatePreflightTests(unittest.TestCase):
    def test_busy_worker_saves_original_candidate_only_on_stable_snapshot(self):
        import classification_publish as delivery
        from classification_saved import checked_result
        with (TemporaryDirectory() as tmp, patch('release_order.blocked') as blocked,
              patch.object(delivery, 'accepted_snapshot', return_value='14') as latest,
              patch.object(delivery, 'already_published', return_value=True) as published):
            root = Path(tmp)
            state = root/'company-classification-state'
            state.mkdir()
            current = state/'classification-state.json'
            current.write_text('{}')
            folder = root/'company-classification'
            folder.mkdir()
            output = folder/delivery.DATA
            original = {'companies':{'a':{'name':'保留原始候选'}}}
            output.write_text(json.dumps(original))
            (folder/'profile-report.json').write_text(json.dumps(dict(run='15',verifyOnly=False)))
            (folder/'publication-value.json').write_text('{"companies":{}}')
            report = folder/'publication-report.json'
            def check():
                return delivery.checkpoint_if_busy('owner/repo','14',{},original,output,
                                                   dict(isolatedCompanies=['a']))
            blocked.return_value = ''
            self.assertFalse(check())
            self.assertFalse(report.exists())
            blocked.return_value = 'daily.yml is busy'
            latest.return_value = '16'
            with self.assertRaises(ValueError):
                check()
            latest.return_value = '14'
            published.return_value = False
            with self.assertRaises(ValueError):
                check()
            self.assertFalse(report.exists())
            published.return_value = True
            self.assertTrue(check())
            self.assertEqual(checked_result(root,current,'15'),output.read_bytes())
            self.assertEqual(json.loads(report.read_text())['isolatedCompanies'],['a'])
            output.write_text('{}')
            with self.assertRaises(ValueError):
                checked_result(root,current,'15')

    def test_isolation_reuses_download_only_and_rechecks_live_history(self):
        import classification_preflight as p
        import subprocess
        marker = dict(run='14',companies=7)
        scope = dict(fingerprint='f')
        render_folders = []
        def rebuild(folder, archive, state, value, frozen, expected, run, report):
            self.assertEqual(list(folder.iterdir()),[])
            self.assertEqual(archive.read_bytes(),b'original')
            self.assertEqual(expected, marker)
            (folder/'modified').write_text('preview')
            render_folders.append(folder)
            if not value:
                raise subprocess.CalledProcessError(1,['preview'])
            return dict(run='14',rows={})
        def download(cmd, **kwargs):
            self.assertEqual(cmd[:4],['gh','run','download','14'])
            (Path(cmd[-1])/'artifact.tar').write_bytes(b'original')
        with (patch.dict(p.os.environ,GITHUB_RUN_ID='15',CLASSIFICATION_STATE_DIR='/tmp'),
              patch.object(p.subprocess,'run',side_effect=download) as fetch,
              patch.object(p,'preview',side_effect=rebuild),
              patch.object(p.guard,'live',side_effect=lambda filename,run:
                           marker if filename=='company-coverage.json' else dict(run='14',rows={})),
              patch.object(p,'queue_scope',return_value=scope) as live_scope):
            with p.preflight_session('owner/repo',None,'14',scope) as check:
                with self.assertRaises(subprocess.CalledProcessError):
                    check({},Path('candidate'))
                check({'held':True},Path('isolated'))
                live_scope.return_value=dict(fingerprint='new')
                with self.assertRaisesRegex(ValueError,'historical versions changed'):
                    check({'held':True},Path('isolated'))
            self.assertEqual(len(render_folders),3)
            self.assertTrue(all(not f.exists() for f in render_folders))
            fetch.assert_called_once()


class DeferredRegressionTests(unittest.TestCase):
    def test_preserve_exact_rejected_product_only_and_release_disjoint_keys(self):
        from classification_deferred import (field_value, unchanged_losses,
                                              record_deferred, digest)
        from classification_scope import partial_result
        from classification_recovery import delivery_plan
        from copy import deepcopy
        old = {'companies': {k: {'companyId': k, 'status': 'queued'} for k in ('a','b')}}
        new = deepcopy(old)
        for k in new['companies']:
            new['companies'][k]['status'] = 'evidence_gap'
        deps = {k: [dict(entry='00220'+k,version=k*64,batches=[1])] for k in old['companies']}
        ledger = record_deferred(old,new,set(deps),deps)
        with patch('classification_deferred._BLOCKED_PRODUCTS',{'a':digest(ledger['a'])}):
            holds = unchanged_losses(ledger,old,new)
            self.assertEqual(holds,{'a':deps['a']})
            self.assertEqual(unchanged_losses(ledger,old,old),holds)
            candidate,keys=partial_result(old,new,set(holds))
            self.assertEqual(candidate['companies']['a'],old['companies']['a'])
            self.assertEqual(candidate['companies']['b'],new['companies']['b'])
            keep = record_deferred(candidate,new,keys,holds)
            self.assertEqual(keep,{'a':ledger['a']})
            self.assertEqual(delivery_plan(ledger,keep,candidate,'123','s')['keep'],['a'])
            with patch.dict(new['companies']['a'],status='verified'):
                self.assertEqual(unchanged_losses(ledger,old,new),{})
            with patch.dict(new,profileDecisions={'a':{'name':'new'}}):
                self.assertEqual(unchanged_losses(ledger,old,new),{})
            with patch.dict(old['companies']['a'],status='other'), self.assertRaises(ValueError):
                unchanged_losses(ledger,old,new)
            deps['a'][0]['version']='z'*64
            self.assertEqual(unchanged_losses(ledger,old,new),{})
