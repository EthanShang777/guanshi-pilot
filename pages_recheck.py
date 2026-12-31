"""Read-only recheck for a classification deployment interrupted at browser QA."""
from pathlib import Path
import json
import re

BROWSER = 'Verify the deployed website at three widths'
CONFIRM = 'Compare deployed records with pinned candidate'


def require(condition):
    if not condition:
        raise ValueError('Invalid classification-only Pages recovery evidence')


def checked_run(get, repo, rid, workflow, result):
    require(re.fullmatch('[1-9][0-9]*', str(rid)))
    url = f'repos/{repo}/actions/runs/{rid}'
    run = get(url)
    require(run['repository']['full_name'] == repo and str(run['id']) == str(rid)
            and run['event'] == 'workflow_dispatch' and run['head_branch'] == 'main'
            and run['path'] == '.github/workflows/' + workflow + '.yml'
            and run['run_attempt'] == 1 and run['status'] == 'completed'
            and run['conclusion'] == result)
    jobs = get(url+'/jobs?filter=latest&per_page=100')
    require(jobs['total_count'] == len(jobs['jobs']))
    active = [j for j in jobs['jobs'] if j['conclusion'] != 'skipped']
    require(len(active) == 1 and active[0]['conclusion'] == result)
    steps = active[0]['steps']
    require(all(s['conclusion'] in ('success','skipped') or
                (result == 'failure' and s['name'] == BROWSER and s['conclusion'] == 'failure')
                for s in steps))
    return run, {s['name']: s['conclusion'] for s in steps}


def original(get, repo, rid):
    run, steps = checked_run(get, repo, rid, 'daily', 'failure')
    require(steps.get(BROWSER) == 'failure' and steps.get(CONFIRM) == 'skipped')
    for name in ('Require classification-only snapshot boundary', 'Restore current public snapshot',
                 'Verify frozen historical records stayed unchanged', 'Check company and sector coverage before upload',
                 'Check and repair disposable directory shards', 'Deploy published pages',
                 'Verify company enrichment on Pages', 'Verify recent company financing receipt on Pages',
                 'Verify official sites on Pages', 'Retain directory and fixed record evidence'):
        require(steps.get(name) == 'success')
    return run


def recovered(get, repo, evidence):
    source, digest = evidence['source'], evidence['manifestSha256']
    run = original(get, repo, source)
    check, steps = checked_run(get, repo, evidence['recheck'], 'pages-recheck', 'success')
    require(check['head_sha'] == evidence['revision'] and run['head_sha'] == evidence['sourceHead'])
    require(steps.get(f'Confirm {source} {digest}') == 'success' and steps.get(BROWSER) == 'success')
    return run


if __name__ == '__main__':
    import os
    import subprocess
    import sys
    import rsi_delivery as r
    from classification_publish import api
    rid, digest = os.environ['SOURCE'], os.environ['DIGEST']
    require(re.fullmatch('[0-9a-f]{64}', digest))
    run = original(api, os.environ['GITHUB_REPOSITORY'], rid)
    subprocess.run(['git','diff','--exit-code',run['head_sha'],'HEAD','--',
                    'site_acceptance.cjs','rsi_delivery.py','fast_views.py'], check=True)
    spec = r.parse(Path('receipt/prepare.json').read_bytes())
    require(spec['attempt'] == '1' and spec['revision'] == run['head_sha']
            and spec['expected']['hashes']['records/manifest.json'] == digest)
    r.retry(lambda: r.online(rid, spec['expected']), delays=(0,8,24,45,75))
    print('Pinned records verified', rid, digest)
