"""Opt-in coordinator for one Pages-only continuation per blocked automatic daily.

No database client or publisher. The existing serialized daily entry repeats
the ledger, queue, read-only synchronization and publication checks.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import history_queue as queue
from ledger_resume import compare_scope, require, verify_blocked_daily

REPO = 'EthanShang777/guanshi-pilot'
DAILY = '.github/workflows/daily.yml'
TITLE = 'Guanshi automatic daily'
WORKFLOW = '.github/workflows/synced-recovery.yml'
FIX_INPUTS = ('company_enrichment.py', 'business_queue.py', 'business-reviewed.json',
              'recent_company.py', 'daily_profile.py', 'company_overview.py')
WINDOW = timedelta(hours=24)


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', 'repos/'+REPO+'/'+path]))


def jobs_for(run):
    data = api(f"actions/runs/{int(run['id'])}/attempts/{int(run['run_attempt'])}/jobs?per_page=100")
    jobs = data['jobs']
    require(len(jobs) == data['total_count']
            and len([j for j in jobs if j['name']=='automatic']) == 1
            and len([j for j in jobs if j['name']=='update']) == 1, 'Incomplete or ambiguous jobs')
    for job in jobs:
        require(job['run_id'] == run['id'] and job['run_attempt'] == run['run_attempt']
                and job['status'] == 'completed', 'Unbound job')
    return jobs


def candidate(runs, now, jobs=jobs_for):
    """Ignore only proven late guards. Never leapfrog a later release or recovery."""
    for run in sorted(runs, key=lambda r: r['run_number'], reverse=True):
        if (run['status'] != 'completed' or run['run_attempt'] != 1
                or run['path'] != DAILY or run['head_branch'] != 'main'
                or run['display_title'] != TITLE
                or run['event'] not in ('schedule','workflow_dispatch')
                or run['head_repository']['full_name'] != REPO
                or not timedelta(0) <= now-datetime.fromisoformat(run['created_at']) < WINDOW):
            return None
        if run['conclusion'] == 'failure':
            return run
        if run['conclusion'] != 'success':
            return None
        result = jobs(run)
        if ([j['conclusion'] for j in result if j['name']=='automatic'] != ['success']
                or [j['conclusion'] for j in result if j['name']=='update'] != ['skipped']):
            return None
    return None


def latest(now, exclude=None):
    since = (now-WINDOW).strftime('%Y-%m-%dT%H:%M:%SZ')
    data = api('actions/workflows/daily.yml/runs?branch=main&per_page=100&created=%3E%3D'+since)
    require(len(data['workflow_runs']) == data['total_count'], 'Incomplete daily run window')
    runs = data['workflow_runs']
    if exclude is not None:
        require(sum(r['id'] == exclude for r in runs) == 1, 'Missing current continuation')
        runs = [r for r in runs if r['id'] != exclude]
    return candidate(runs, now)


def business_only(report, source):
    losses = report['losses']
    return (report['run'] == str(source) and report['checked'] > 0
            and report['financing']['errors'] == [] and bool(losses)
            and set(report['reducedTotals']) <= {'introduced','cohort'}
            and all(row['fields'] == ['business'] and row['id'] == row['target']
                    and row['before'][:2] == row['after'][:2]
                    and len(row['before']) == len(row['after']) == 3
                    and 0 <= row['after'][2] < row['before'][2] <= 3 for row in losses))


def verify_snapshot(plan, frozen, current, root, *, issuer_only=False, tip=None):
    entries = queue.pending(frozen)
    if issuer_only and not entries:
        # No historical batch is being replayed or acknowledged by this path.
        # An absent or partial receipt is never proof of an empty queue.
        require(tip == plan['snapshot'] and queue.pending(current) == []
                and plan['entries'] == [] and plan['d1Pre'] == []
                and (plan['files'],plan['checks'],plan['web']) == ({},[],{})
                and queue.compile_plan(entries,root,frozen) == ({},[],{},[]),
                'Missing or changed empty history evidence')
        return
    compare_scope(entries, queue.pending(current))
    require(plan['entries'] == entries, 'Snapshot entries changed')
    files, checks, web, _ = queue.compile_plan(entries, root, frozen)
    require(checks and web and (files, checks, web) == (plan['files'], plan['checks'], plan['web']),
            'Snapshot scope changed')
    rows = plan['d1Pre']
    require(len(rows) == len(checks) and all(
        type(row['writes']) is int and row['writes'] == 0
        and row['template'] == check['template'] and row['key'] == check['key']
        for row, check in zip(rows, checks)), 'Incomplete preflight receipt')


def check_artifact(source, name, filename, tmp):
    folder = tmp/name
    subprocess.run(['gh','run','download',str(source),'-R',REPO,'-n',name,'-D',str(folder)],
                   check=True)
    path = folder/filename
    require(path.is_file() and not path.is_symlink(), 'Missing recovery evidence')
    return path


def blocked_report(run, tmp):
    source = run['id']
    jobs = jobs_for(run)
    ledger = check_artifact(source,'financing-ledger-1','ledger.json',tmp).read_bytes()
    verify_blocked_daily(run, jobs, Path('ledger.json').read_bytes(), ledger)
    return queue.load(check_artifact(source,'coverage-preflight-1','coverage-preflight.json',tmp))


def verified_inputs(source, tmp, *, issuer_only=False):
    plan = queue.load(check_artifact(source,'history-daily-receipt-1','snapshot.json',tmp))
    sha = plan['snapshot']
    require(re.fullmatch('[a-f0-9]{40}',sha), 'Invalid queue revision')
    queue.git('fetch','--no-tags','origin','refs/heads/'+queue.BRANCH)
    tip = queue.git('rev-parse','FETCH_HEAD')
    queue.git('merge-base','--is-ancestor',sha,tip)
    frozen, current = tmp/'frozen', tmp/'current'
    for folder, ref in ((frozen,sha),(current,tip)):
        queue.git('worktree','add','--quiet','--detach',str(folder),ref)
    verify_snapshot(plan, frozen, current, Path('.'), issuer_only=issuer_only, tip=tip)
    return dict(resume_ledger_run=str(source), resume_pages_run=str(source),
                history_queue_snapshot=sha)


def reservation(source, owner=None):
    name = f'synced-recovery-{source}-1'
    data = api('actions/artifacts?name='+name)
    if owner is None:
        return data['total_count'] == 0 and not data['artifacts']
    require(data['total_count'] == len(data['artifacts']) == 1, 'Missing or duplicate reservation')
    item, = data['artifacts']
    require(item['name'] == name and not item['expired'] and item['workflow_run']['id'] == owner,
            'Reservation owner changed')
    return True


def check_receiver(env, source, inputs):
    """Bind an automated continuation to its coordinator even after waiting in the queue."""
    head = env['GITHUB_SHA']
    require(env.get('RECOVERY_ENABLED') == 'true', 'Recovery disabled while waiting')
    require(env['GITHUB_REPOSITORY'] == REPO and queue.git('rev-parse','HEAD') == head
            and api('commits/main')['sha'] == head, 'Main changed during handoff')
    current = latest(datetime.now(timezone.utc), exclude=int(env['GITHUB_RUN_ID']))
    require(current and current['id'] == source, 'Superseded continuation')
    name = f'synced-recovery-{source}-1'
    data = api('actions/artifacts?name='+name)
    item, = data['artifacts']
    owner = int(item['workflow_run']['id'])
    run = api(f'actions/runs/{owner}')
    require(data['total_count'] == 1 and not item['expired'] and item['name'] == name
            and run['id'] == owner and run['head_repository']['full_name'] == REPO
            and run['status'] == 'completed' and run['path'] == WORKFLOW
            and run['head_branch'] == 'main' and run['head_sha'] == head
            and run['run_attempt'] == 1 and run['event'] == 'schedule' and run['conclusion'] == 'success',
            'Unverified recovery coordinator')
    with TemporaryDirectory(dir=env['RUNNER_TEMP']) as tmp:
        record = queue.load(check_artifact(owner, name, 'synced-recovery.json', Path(tmp)))
    require(record == dict(source=source, head=head, inputs=inputs), 'Wrong reservation payload')


def dispatch(inputs):
    # A lost response is terminal. Never repeat this request.
    require(set(inputs) == {'resume_ledger_run','resume_pages_run','history_queue_snapshot'}
            and inputs['resume_ledger_run'] == inputs['resume_pages_run']
            and re.fullmatch('[1-9][0-9]*',inputs['resume_pages_run'])
            and re.fullmatch('[0-9a-f]{40}',inputs['history_queue_snapshot']),
            'Invalid Pages-only dispatch')
    subprocess.run(['gh','api','--method','POST','repos/'+REPO+'/actions/workflows/daily.yml/dispatches',
                    '--input','-'],input=json.dumps(dict(ref='main',inputs=inputs)).encode(),check=True)


def coordinate(env, phase, now):
    require(env.get('RECOVERY_ENABLED') == 'true' and env.get('GITHUB_ACTIONS') == 'true'
            and env['GITHUB_REPOSITORY'] == REPO and env['GITHUB_REF'] == 'refs/heads/main'
            and env['GITHUB_EVENT_NAME'] == 'schedule' and env['GITHUB_RUN_ATTEMPT'] == '1'
            and env['GITHUB_WORKFLOW_REF'] == f'{REPO}/{WORKFLOW}@refs/heads/main'
            and phase in ('plan','send'), 'Recovery is disabled or outside scheduled main')
    run = latest(now)
    if not run:
        return 'no_candidate'
    source, head = run['id'], env['GITHUB_SHA']
    require(type(source) is int and source > 0 and re.fullmatch('[a-f0-9]{40}',run['head_sha']),
            'Invalid source')
    require(queue.git('rev-parse','HEAD') == head == api('commits/main')['sha'], 'Main changed')
    queue.git('merge-base','--is-ancestor',run['head_sha'],head)
    saved = Path(env['RUNNER_TEMP'])/'synced-recovery.json'
    if phase == 'plan':
        if not reservation(source):
            return 'already_reserved'
    else:
        require(queue.load(saved)['source'] == source, 'Source changed after reservation')
        reservation(source, int(env['GITHUB_RUN_ID']))
    with TemporaryDirectory(dir=env['RUNNER_TEMP']) as tmp:
        folder = Path(tmp)
        report = blocked_report(run, folder)
        if report.get('run') != str(source):
            return 'manual_review'
        if report['financing'].get('issuerAudit',{}).get('quarantine'):
            if phase != 'plan':
                return 'manual_review'
            import issuer_recovery
            def still_current():
                current = latest(datetime.now(timezone.utc))
                return (current == run and api('commits/main')['sha'] == head
                        and reservation(source))
            transport = None
            if env.get('ISSUER_SNAPSHOTS')=='true' and env.get('ISSUER_SNAPSHOT_KEY'):
                import issuer_snapshot
                from publication_guard import live
                def transport(prepare):
                    return issuer_snapshot.resume(env,run,report,folder,api,check_artifact,
                                                  live,WORKFLOW,REPO,prepare)
            status = issuer_recovery.prepare(env, run, report,
                lambda: verified_inputs(source, folder, issuer_only=True), still_current, transport)
            if (transport and status in ('batch_staged','batch_already_staged')
                    and env.get('ISSUER_PUBLICATION')=='true'):
                from issuer_publication import offer
                offer(env,run,report)
            return status
        if not business_only(report,source):
            return 'manual_review'
        if not queue.git('diff','--name-only',run['head_sha'],head,'--',*FIX_INPUTS):
            return 'awaiting_business_fix'
        inputs = verified_inputs(source, folder)
    record = dict(source=source, head=head, inputs=inputs)
    if phase == 'plan':
        queue.save(saved, record)
        with open(env['GITHUB_OUTPUT'],'a') as out:
            print('source='+str(source),file=out)
        return 'eligible'
    require(queue.load(saved) == record, 'Continuation inputs changed')
    current = latest(datetime.now(timezone.utc))
    require(current and current['id'] == source and current['updated_at'] == run['updated_at']
            and api('commits/main')['sha'] == head, 'Daily or main changed before dispatch')
    # Consume the local plan before the only outbound request. Even a lost
    # response leaves the remote reservation in place for the whole window.
    saved.rename(saved.with_suffix('.consumed'))
    dispatch(inputs)
    return 'requested'


if __name__ == '__main__':
    import sys
    env = dict(os.environ)
    os.environ.pop('ISSUER_SNAPSHOT_KEY',None)
    print('Synced Pages recovery',coordinate(env,sys.argv[1],datetime.now(timezone.utc)))
