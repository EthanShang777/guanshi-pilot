"""Recover verified history without invoking a collector, importer or publisher."""
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.request import urlopen

from history_queue import (BRANCH, SITE, compile_plan, digest, digest_bytes, git,
                           load, pending, push_receipts, save, apply_files)

REQUIRED = {'Freeze the scheduled history queue',
            'Precheck frozen history and stage reviewed data',
            'Sync reviewed historical financing batches'}
DEPLOY = {'Deploy published pages', 'Retry Pages deployment'}
HISTORY_FAILURE = {'Read back frozen history from D1 and Pages',
                   'Read back frozen history in Chrome',
                   'Acknowledge verified history versions'}


def original_eligible(run, steps):
    successful = {name for name, result in steps.items() if result == 'success'}
    synchronized = (steps.get('Sync reviewed historical financing batches') == 'skipped'
                    and all(steps.get(k) == 'success' for k in (
                        'Verify saved ledger and original pending history',
                        'Verify previously synchronized history without writes',
                        'Publish full D1 financing snapshot',
                        'Check company and sector coverage before upload'))
                    and all(steps.get(k) == 'skipped' for k in (
                        'Fetch ChinaVenture and supplemental disclosures',
                        'Sync changed disclosures to financing master', 'Save ledger and pages')))
    return (run.get('path') == '.github/workflows/daily.yml'
            and run.get('head_branch') == 'main' and run.get('status') == 'completed'
            and run.get('run_attempt') == 1 and (REQUIRED <= successful or
                (synchronized and REQUIRED - {'Sync reviewed historical financing batches'} <= successful))
            and bool(DEPLOY & successful)
            and any(steps.get(name) == 'failure' for name in HISTORY_FAILURE))


def step_results(payload):
    return {step['name']: step['conclusion']
            for job in payload['jobs'] if job['name'] == 'update'
            for step in job['steps']}


def gh(path):
    repo = os.environ['GITHUB_REPOSITORY']
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{repo}/{path}']))


def accepted_names(plan, paths):
    return {e['entry'] for e in plan['entries']
            if f'receipts/{e["entry"]}-{e["version"]}.json' in paths}


def gate(source, requested_pages, automatic):
    if not re.fullmatch(r'[0-9]+', source):
        raise ValueError('Invalid source run')
    base = f'actions/runs/{source}'
    original = gh(base)
    steps = step_results(gh(base+'/jobs?per_page=100'))
    if not original_eligible(original, steps):
        if automatic:
            return None
        raise ValueError('Original run has no recoverable published history failure')
    subprocess.run(['gh', 'run', 'download', source, '-n', 'history-daily-receipt-1', '-D', 'receipt'], check=True)
    plan = load(Path('receipt/snapshot.json'))
    if not plan['entries']:
        raise ValueError('Empty original frozen scope')
    tree = gh('git/trees/'+BRANCH+'?recursive=1')
    if tree['truncated']:
        raise ValueError('Incomplete history queue tree')
    paths = {x['path'] for x in tree['tree']}
    if accepted_names(plan, paths) == {e['entry'] for e in plan['entries']}:
        print('Original exact versions already acknowledged')
        return None
    if requested_pages:
        if not re.fullmatch(r'[0-9]+', requested_pages):
            raise ValueError('Invalid Pages run')
        candidates = [gh('actions/runs/'+requested_pages)]
    else:
        candidates = gh('actions/workflows/daily.yml/runs?branch=main&status=completed&per_page=20')['workflow_runs']
        candidates.append(original)
    for run in candidates:
        if (run['path'] != original['path'] or run['head_branch'] != 'main'
                or run['status'] != 'completed' or run['run_attempt'] != 1
                or run['created_at'] < original['created_at']):
            continue
        if run['id'] == original['id']:
            return str(run['id']), run['head_sha']
        if run['conclusion'] != 'success':
            continue
        current = step_results(gh(f'actions/runs/{run["id"]}/jobs?per_page=100'))
        if any(current.get(name) == 'success' for name in DEPLOY) and current.get('Verify the deployed website at three widths') == 'success':
            return str(run['id']), run['head_sha']
    raise ValueError('No eligible Pages artifact')


def verified_receipt(state, expected_run, expected_attempt):
    plan = load(state/'snapshot.json')
    origin = load(state/'origin.json')
    v = load(state/'verification.json')
    browser = load(state/'browser.json')
    scope = load(state/'browser-scope.json')
    required = {r['path'] for r in scope}
    if (str(v['run']) != str(expected_run) or str(v['attempt']) != str(expected_attempt)
            or origin['snapshot'] != plan['snapshot']
            or origin['versions'] != {e['entry']:e['version'] for e in plan['entries']}
            or origin['targets'] != v['publicChecks'] or v['publicChecks'] != len(plan['web'])
            or origin['browser'] != len(required) or len(required) != browser['passed']
            or browser['failed'] or required != {r['path'] for r in browser['checks'] if r['passed']}
            or len(v['d1Post']) != len(plan['checks']) or not plan['checks']):
        raise ValueError('Incomplete original verification scope')
    for check, row in zip(plan['checks'], v['d1Post'], strict=True):
        if (row['template'] != check['template'] or row['key'] != check['key']
                or row['writes'] != 0 or not row['final']
                or row['recordsSha256'] != digest(check['states'][-1])):
            raise ValueError('Incomplete zero-write D1 verification')
    return plan, v | {'browserChecks':browser['passed']}


def recovery_pointer(plan, verified, origin):
    # Pin the actual Pages artifact, even when it is newer than the failed history run.
    # The consumer independently requires a successful recovery and a matching live manifest.
    if (not re.fullmatch(r'[1-9][0-9]*',str(origin.get('pagesRun','')))
            or not re.fullmatch('[0-9a-f]{40}',origin.get('pagesHead',''))
            or not re.fullmatch('[0-9a-f]{64}',verified.get('manifestSha256',''))):
        raise ValueError('Incomplete deployment identity')
    return dict(source=int(origin['pagesRun']), recheck=int(verified['run']),
                manifestSha256=verified['manifestSha256'], snapshot=plan['snapshot'],
                versions=len(plan['entries']), pagesHead=origin['pagesHead'])


def finalize(state, queue, run, attempt, *, read_manifest=None):
    plan, verified = verified_receipt(state, run, attempt)
    # Under the same daily-financing concurrency group, confirm the website
    # still serves exactly the release that just passed the checks.
    if read_manifest is None:
        def read_manifest():
            with urlopen(SITE+'records/manifest.json?history-ack='+str(run),timeout=20) as response:
                return response.read()
    if digest_bytes(read_manifest()) != verified['manifestSha256']:
        raise ValueError('Pages advanced during recovery')
    if git('rev-parse','HEAD',cwd=queue) != plan['snapshot']:
        raise ValueError('Original queue snapshot mismatch')
    entries = pending(queue)
    if entries != plan['entries']:
        raise ValueError('Original queue version mismatch')
    files, checks, web, browser = compile_plan(entries, Path('.'), queue)
    if (files, checks, web, browser) != (plan['files'], plan['checks'], plan['web'], load(state/'browser-scope.json')):
        raise ValueError('Original queue scope changed')
    git('fetch','--no-tags','origin','refs/heads/main')
    from main_scope import compatible
    if not compatible(Path('.'), git('rev-parse','HEAD'), git('rev-parse','FETCH_HEAD'), 'recovery'):
        raise ValueError('Main advanced during recovery')
    apply_files(files, queue)
    # Archive alongside the exact payload so downstream readers never choose an older green run.
    pointer=Path('history-recovery.json')
    save(pointer,recovery_pointer(plan,verified,load(state/'pages-origin.json')))
    git('add','--',*files,str(pointer))
    if git('diff','--cached','--name-only'):
        git('-c','user.name=github-actions[bot]','-c','user.email=41898282+github-actions[bot]@users.noreply.github.com',
            'commit','-m','Archive verified history after read-only recovery [skip ci]')
        from main_publish import publish
        publish('recovery')
    else:
        print('Exact original data files already archived')
    verified['main'] = git('rev-parse','HEAD')
    pending_batches = push_receipts(queue,plan,verified)
    save(state/'acknowledgment.json',verified|{'pendingBatches':pending_batches,'snapshot':plan['snapshot']})
    return pending_batches


if __name__ == '__main__':
    import sys
    if sys.argv[1] == 'gate':
        result = gate(os.environ['SOURCE_RUN'], os.environ.get('PAGES_RUN',''), os.environ.get('AUTOMATIC') == 'true')
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('needed='+('true' if result else 'false'),file=out)
            if result:
                print('pages='+result[0],file=out)
                print('head='+result[1],file=out)
    elif sys.argv[1] == 'finalize':
        print('Remaining versions:',finalize(Path('receipt'),Path('queue'),os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT']))
