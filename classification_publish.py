"""Publish classification results through an existing, verified Pages snapshot."""
import json
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DATA = 'company-classifications.json'
CODE = ('classification_worker.py', 'classification_rules.py', 'company_classification.py', 'industry_taxonomy.py', 'embodied_taxonomy.py')


def source_hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def already_published(value, fetch=urlopen):
    request = Request('https://ethanshang777.github.io/guanshi-pilot/records/company-classifications.json',
                      headers={'Cache-Control': 'no-cache', 'User-Agent': 'Guanshi-Classification-Publication/1'})
    try:
        with fetch(request, timeout=25) as response:
            data = json.loads(response.read(20000000))
    except HTTPError as error:
        if error.code == 404:
            return False
        raise
    return data.get('sourceHash') == source_hash(value)


def command(*args, input=None, check=True):
    return subprocess.run(args, input=input, check=check, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def api(path, payload=None):
    args = ['gh', 'api', path]
    if payload is not None:
        args += ['--method', 'POST', '--input', '-']
    result = command(*args, input=json.dumps(payload) if payload is not None else None)
    return json.loads(result.stdout) if result.stdout.strip() else {}


def snapshot_run(repository, get=api):
    runs = get(f'repos/{repository}/actions/workflows/daily.yml/runs?branch=main&status=success&per_page=30')
    latest_run, latest_deploy = '', ''
    candidates = sorted(runs.get('workflow_runs', []), key=lambda run: run.get('updated_at', ''), reverse=True)
    for run in candidates:
        if run.get('head_branch') != 'main' or run.get('status') != 'completed' or run.get('conclusion') != 'success':
            continue
        if run.get('updated_at') and run['updated_at'] < latest_deploy:
            break
        run_id = str(run.get('id', ''))
        if not run_id.isdigit():
            continue
        jobs = get(f'repos/{repository}/actions/runs/{run_id}/jobs?filter=latest&per_page=100')
        deployed = max((step['completed_at'] for job in jobs.get('jobs', []) for step in job.get('steps', [])
                        if step.get('name') in {'Deploy published pages', 'Retry Pages deployment'}
                        and step.get('conclusion') == 'success' and step.get('completed_at')), default='')
        if deployed <= latest_deploy:
            continue
        artifacts = get(f'repos/{repository}/actions/runs/{run_id}/artifacts?per_page=100')
        if any(a.get('name') == 'github-pages' and not a.get('expired') for a in artifacts.get('artifacts', [])):
            latest_run, latest_deploy = run_id, deployed
    if not latest_run:
        raise RuntimeError('No successfully deployed Pages artifact is available; classification results remain saved')
    return latest_run


def dispatch_payload(run_id):
    if not str(run_id).isdigit() or int(run_id) <= 0:
        raise ValueError('A nonempty, existing Pages run is required')
    # No Dots, automatic-day, history-queue or reconciliation inputs are allowed.
    # daily.yml compares this artifact with the live manifest before rebuilding.
    return {'ref': 'main', 'inputs': {'published_run': str(run_id)}}


def publish(output, repository):
    if repository != 'EthanShang777/guanshi-pilot':
        raise ValueError('Unexpected classification publication repository')
    path = Path(output).resolve()
    if not path.is_file():
        print('No classification output; publication skipped')
        return
    value = json.loads(path.read_text())
    if value.get('schemaVersion') != 1 or not isinstance(value.get('companies'), dict):
        raise ValueError('Invalid classification publication schema')
    code = {name: Path(name).read_bytes() for name in CODE}
    command('git', 'fetch', '--no-tags', 'origin', 'main')
    command('git', 'checkout', '-B', 'classification-publish', 'origin/main')
    if any(Path(name).read_bytes() != before for name, before in code.items()):
        print('Classification code changed during this batch; results remain checkpointed')
        return
    old = json.loads(Path(DATA).read_text()) if Path(DATA).is_file() else None
    if old == value and already_published(value):
        print('Public classifications match the live snapshot; no publication requested')
        return
    run_id = snapshot_run(repository)
    if old != value:
        Path(DATA).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n')
        command('git', 'add', '--', DATA)
        if command('git', 'diff', '--cached', '--name-only').stdout.splitlines() != [DATA]:
            raise ValueError('Classification publication may only change its result file')
        command('git', 'commit', '-m', 'Update source-checked company classifications')
        # Fast-forward only. A concurrent data refresh cannot be overwritten.
        pushed = command('git', 'push', 'origin', 'HEAD:main', check=False)
        if pushed.returncode:
            head = command('git', 'rev-parse', 'HEAD').stdout.strip()
            remote = command('git', 'ls-remote', 'origin', 'refs/heads/main').stdout.split()
            if not remote or remote[0] != head:
                raise RuntimeError('Main changed during classification publication; saved state will retry next run')
    api(f'repos/{repository}/actions/workflows/daily.yml/dispatches', dispatch_payload(run_id))
    print('Classification results saved; matching-snapshot publication requested', run_id)


if __name__ == '__main__':
    publish(sys.argv[1], os.environ['GITHUB_REPOSITORY'])
