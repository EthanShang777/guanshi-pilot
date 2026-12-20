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
    require(not any(v for k,v in inputs.items() if k not in ('resume_ledger_run','history_queue_snapshot')),
            'Cannot mix release modes')
    root = f"repos/{env['GITHUB_REPOSITORY']}/actions/runs/{run}"
    def api(path):
        return json.loads(subprocess.check_output(['gh','api',root+path]))
    verify_failure(api(''), api('/attempts/1/jobs?per_page=100')['jobs'])
    proof = f"Recovered-ledger: {run} {snapshot} {digest_bytes(Path('ledger.json').read_bytes())}"
    require(proof in git('log','-1','--format=%B','--','ledger.json').splitlines(),
            'Main does not attest this recovered ledger and queue')
    tmp = Path(env['RUNNER_TEMP'])
    queue = tmp / 'history-queue'
    git('fetch','--no-tags','origin','refs/heads/'+BRANCH)
    current = git('rev-parse','FETCH_HEAD')
    git('merge-base','--is-ancestor',snapshot,current)
    git('worktree','add','--quiet','--detach',str(queue),snapshot)
    latest = tmp / 'latest-queue'
    git('worktree','add','--quiet','--detach',str(latest),current)
    frozen = pending(queue)
    compare_scope(frozen, pending(latest))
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
    if sys.argv[1:]==['sync-frozen']:
        sync_frozen()
    else:
        main()
