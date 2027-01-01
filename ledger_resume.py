"""Authorize a continuation only for an exact saved ledger and still pending history."""
import json
import os
from pathlib import Path
import re
import subprocess

from history_queue import git, pending, digest_bytes, BRANCH

FETCH = 'Fetch ChinaVenture and supplemental disclosures'
SYNC = 'Sync changed disclosures to financing master'
SAVE = 'Save ledger and pages'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify_failure(meta, jobs):
    require(meta['path'] == '.github/workflows/daily.yml' and meta['head_branch'] == 'main'
            and meta['run_attempt'] == 1 and meta['conclusion'] == 'failure'
            and meta['display_title'] == 'Guanshi automatic daily', 'Not an original daily failure')
    job, = [j for j in jobs if j['name'] == 'update']
    steps = {s['name']:s['conclusion'] for s in job['steps']}
    require(job['conclusion'] == 'failure' and steps.get(SAVE) == 'failure'
            and all(steps.get(s) == 'success' for s in ('Freeze the scheduled history queue', FETCH, SYNC))
            and all(steps.get(s) == 'skipped' for s in ('Precheck frozen history and stage reviewed data',
                'Sync reviewed historical financing batches', 'Publish full D1 financing snapshot',
                'Deploy published pages', 'Acknowledge verified history versions')), 'Unsafe resume boundary')


def verify_blocked_daily(meta, jobs, ledger, saved):
    """A complete synchronized build stopped before upload. No write step may replay."""
    # A manually frozen queue can use only the SELECT-only continuation.
    # Its original ledger, exact workflow commit and queue snapshot are pinned.
    reviewed = {
        52314997593: ('a1db37a6c6da35ded72b12c8a83e894e961f5e4d',
                      '36d95a2e3d26e976894187d1abe2fcaee4a7cb5940b050f7085b9b1b287691f0',
                      '33fffdfd85f2f78d6da8b345ae58682d1becff0e'),
        53096125990: ('c8ff1f0cc9dca32fa03f03affec954bd000cc9d8',
                      'f856a6d46ac19cabe62732b036c4af79ad2c6ba2e5b7a1983d36a403045ba022',
                      '603555d325e33799093a0eeea1d422d6d6dd634a'),
        53102328407: ('3a9ab2f644496a297d392b52a0d9e0544e668c13',
                      'f856a6d46ac19cabe62732b036c4af79ad2c6ba2e5b7a1983d36a403045ba022',
                      '0ee926abe6eb952ae8273fa48fd77643e0c04ba1'),
    }
    manual=(meta.get('id') in reviewed and meta.get('event')=='workflow_dispatch'
            and meta.get('display_title')=='Daily financing update'
            and (meta.get('head_sha'),digest_bytes(ledger),os.environ.get('EXPECTED_QUEUE'))==reviewed[meta['id']]
            and os.environ.get('GITHUB_ACTOR')!='github-actions[bot]')
    require(meta.get('path')=='.github/workflows/daily.yml' and meta.get('head_branch')=='main'
            and meta.get('status')=='completed' and meta.get('conclusion')=='failure'
            and meta.get('event') in ('schedule','workflow_dispatch') and meta.get('run_attempt')==1
            and (manual or meta.get('display_title')=='Guanshi automatic daily'),'Expected original synchronized run')
    update,=[j for j in jobs if j['name']=='update']
    steps={s['name']:s['conclusion'] for s in update['steps']}
    require(len(steps)==len(update['steps']) and update['conclusion']=='failure'
            and any(j['name']=='automatic' and j['conclusion']==('skipped' if manual else 'success') for j in jobs)
            and all(steps.get(n)=='success' for n in (
                'Freeze the scheduled history queue',FETCH,SYNC,SAVE,
                'Preserve exact ledger before database synchronization',
                'Precheck frozen history and stage reviewed data',
                'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
                'Project company introductions and institution brands',
                'Verify and enrich recent financing company links','Save coverage comparison',
                'Save historical queue verification and recovery evidence'))
            and {n for n,v in steps.items() if v=='failure'}=={'Check company and sector coverage before upload'}
            and all(steps.get(n)=='skipped' for n in (
                'Verify saved ledger and original pending history','Run actions/upload-pages-artifact@v3',
                'Deploy published pages','Retry Pages deployment','Acknowledge verified history versions')),
            'Unsafe blocked daily boundary')
    require(ledger and ledger==saved,'Synchronized ledger changed')


def compare_scope(frozen, current):
    require(frozen and [(e['entry'], e['version']) for e in frozen] ==
            [(e['entry'], e['version']) for e in current[:len(frozen)]],
            'Original pending versions changed or already accepted')


def main():
    env = os.environ
    run, snapshot = env['RESUME_RUN'], env['EXPECTED_QUEUE']
    require(re.fullmatch('[1-9][0-9]*', run) and re.fullmatch('[a-f0-9]{40}', snapshot)
            and env['GITHUB_RUN_ATTEMPT'] == '1' and env['GITHUB_REF'] == 'refs/heads/main'
            and env['GITHUB_EVENT_NAME'] == 'workflow_dispatch', 'Invalid continuation inputs')
    inputs = json.loads(env['INPUTS'])
    require(not any(v for k,v in inputs.items() if k not in ('resume_ledger_run','history_queue_snapshot','resume_pages_run')),
            'Cannot mix release modes')
    root = f"repos/{env['GITHUB_REPOSITORY']}/actions/runs/{run}"
    def api(path):
        return json.loads(subprocess.check_output(['gh','api',root+path]))
    tmp = Path(env['RUNNER_TEMP'])
    meta=api('')
    jobs=api('/attempts/1/jobs?per_page=100')['jobs']
    direct=inputs.get('resume_pages_run')==run
    if direct:
        require(inputs.get('resume_ledger_run')==run and inputs.get('history_queue_snapshot')==snapshot
                and str(meta['id'])==run, 'Mixed source and snapshot')
        if env.get('GITHUB_ACTOR') == 'github-actions[bot]':
            from synced_recovery import check_receiver
            check_receiver(env, int(run), {k:v for k,v in inputs.items() if v})
        directory=tmp/'original-ledger'
        subprocess.run(['gh','run','download',run,'-n','financing-ledger-1','-D',str(directory)],check=True)
        ledger=Path('ledger.json').read_bytes()
        verify_blocked_daily(meta,jobs,ledger,(directory/'ledger.json').read_bytes())
        git('merge-base','--is-ancestor',meta['head_sha'],'HEAD')
        proof=f'Blocked-daily: {run} {snapshot} {digest_bytes(ledger)}'
    else:
        verify_failure(meta,jobs)
        proof = f"Recovered-ledger: {run} {snapshot} {digest_bytes(Path('ledger.json').read_bytes())}"
        require(proof in git('log','-1','--format=%B','--','ledger.json').splitlines(),
                'Main does not attest this recovered ledger and queue')
    queue = tmp / 'history-queue'
    git('fetch','--no-tags','origin','refs/heads/'+BRANCH)
    current = git('rev-parse','FETCH_HEAD')
    git('merge-base','--is-ancestor',snapshot,current)
    git('worktree','add','--quiet','--detach',str(queue),snapshot)
    latest = tmp / 'latest-queue'
    git('worktree','add','--quiet','--detach',str(latest),current)
    frozen = pending(queue)
    compare_scope(frozen, pending(latest))
    if prior:=inputs.get('resume_pages_run'):
        require(re.fullmatch('[1-9][0-9]*',prior), 'Invalid prior projection')
        if not direct:
            path=f"repos/{env['GITHUB_REPOSITORY']}/actions/runs/{prior}"
            meta=json.loads(subprocess.check_output(['gh','api',path]))
            require(meta['path']=='.github/workflows/daily.yml' and meta['head_branch']=='main'
                    and meta['run_attempt']==1 and meta['conclusion']=='failure', 'Unexpected failed projection')
            info=json.loads(subprocess.check_output(['gh','api',path+'/attempts/1/jobs?per_page=100']))
            update,=[j for j in info['jobs'] if j['name']=='update']
            steps={s['name']:s['conclusion'] for s in update['steps']}
            require(all(steps.get(n)=='success' for n in ('Verify saved ledger and original pending history',
                    'Sync reviewed historical financing batches','Publish full D1 financing snapshot'))
                    and steps.get('Check company and sector coverage before upload')=='failure'
                    and all(steps.get(n)=='skipped' for n in (FETCH,SYNC,SAVE,'Deploy published pages',
                         'Retry Pages deployment','Acknowledge verified history versions')), 'Unsafe projection boundary')
            require(git('rev-parse',meta['head_sha']+':ledger.json')==git('rev-parse','HEAD:ledger.json'),
                    'Ledger changed after synchronization')
        directory=tmp/'synchronized-history'
        subprocess.run(['gh','run','download',prior,'-n','history-daily-receipt-1','-D',str(directory)],check=True)
        original=json.loads((directory/'snapshot.json').read_bytes())
        require(original['snapshot']==snapshot and original['entries']==frozen, 'Wrong synchronized snapshot')
        if direct:
            receipt=tmp/'history-receipt'
            receipt.mkdir(exist_ok=True)
            (receipt/'continuation.json').write_text(json.dumps(dict(
                source=int(run),sourceAttempt=1,snapshot=snapshot,ledger=digest_bytes(ledger),
                mode='synced_pages_only',release=int(env['GITHUB_RUN_ID']))))
    print(proof, 'versions:', len(frozen), flush=True)


def csv_scope(plan):
    # Do not walk the entire historical directory or replay unrelated corrections.
    rows = {r['key']:r for r in plan['d1Pre'] if r['template']=='batch_digest'}
    expected = {c['key']:set(c['newEventIds']) for c in plan['checks'] if c['template']=='batch_digest'}
    selected = []
    for name, versions in plan['files'].items():
        if name == 'historical-financing/reviewed-institution-evidence.json':
            continue
        require(name.endswith('.csv') and versions[0] is None and len(versions)==2,
                'Unexpected changes in continuation')
        key = versions[-1]
        row = rows.pop(key)
        require(row['writes']==0 and digest_bytes(Path(name).read_bytes()) == key, 'Invalid preflight')
        if row['journal'] is None:
            require(set(row['missingEventIds'])==expected[key], 'Partial batch needs review')
            selected.append(Path(name))
        else:
            require(not row['missingEventIds'] and row['final'], 'Invalid processed batch')
    require(not rows, 'Unmatched history journals')
    return selected


def verify_synced():
    from history_queue import read_database
    tmp=Path(os.environ['RUNNER_TEMP'])
    original=json.loads((tmp/'synchronized-history/snapshot.json').read_bytes())
    plan=json.loads((tmp/'history-receipt/snapshot.json').read_bytes())
    require(all(original[k]==plan[k] for k in ('snapshot','files','entries','checks','web')),
            'The frozen publication scope changed')
    if binding:=os.environ.get('D1_SYNCED_PRECHECK'):
        from history_queue import synced_binding
        require(binding==synced_binding(original,plan), 'Changed D1 evidence within page recovery')
        post=plan['d1Pre']
        require(len(post)==len(plan['checks']), 'Incomplete synchronized proof')
        print('Reusing identical strict readback before upload only',len(post))
    else:
        post=read_database(plan['checks'],'post',pre=original['d1Pre'])
    require(post and all(r['final'] and r['writes']==0 for r in post), 'Incomplete read-only verification')
    print('Already synchronized, verified against original preflight:',len(post))


def sync_frozen():
    from tempfile import TemporaryDirectory
    from shutil import copyfile
    from sync_financing import sync_history_queue, database
    plan = json.loads((Path(os.environ['RUNNER_TEMP'])/'history-receipt/snapshot.json').read_bytes())
    require(plan['snapshot']==os.environ['EXPECTED_QUEUE'] and plan['entries'], 'Missing original queue')
    selected = csv_scope(plan)
    print('Verified read-only prechecks:',len(plan['d1Pre']), 'Unprocessed CSVs:',len(selected),flush=True)
    if not selected:
        return
    with TemporaryDirectory() as folder:
        for path in selected:
            copyfile(path,Path(folder)/path.name)
        distinct = Path('historical-financing/reviewed-distinct-events.json')
        if distinct.is_file():
            copyfile(distinct, Path(folder)/distinct.name)
        sync_history_queue(database(), Path(folder))


if __name__ == '__main__':
    import sys
    if sys.argv[1:]==['verify-synced']:
        verify_synced()
    elif sys.argv[1:]==['sync-frozen']:
        sync_frozen()
    else:
        main()
