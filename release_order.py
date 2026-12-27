"""Observe real deployment steps. A green guard or a UI refresh is not a daily."""
import json
import os
import subprocess
import sys


def completed(steps, name):
    return steps.get(name) == 'success'


def deployment(jobs, automatic=False):
    update = next((j for j in jobs if j['name'] == 'update'), None)
    if not update or update['conclusion'] != 'success':
        return False
    steps = {s['name']:s['conclusion'] for s in update['steps']}
    # A continue-on-error primary deployment can appear green after retrying.
    retry='Retry Pages deployment'
    retried=steps.get(retry,'skipped')!='skipped' or completed(steps,'Allow time for artifact indexing')
    if not completed(steps,retry if retried else 'Deploy published pages'):
        return False
    if any(name in steps and not completed(steps,name) for name in (
            'Verify the deployed website at three widths','Verify company enrichment on Pages',
            'Verify recent company financing receipt on Pages')):
        return False
    if not automatic:
        return True
    fetch = ('Fetch ChinaVenture disclosures', 'Fetch ChinaVenture and supplemental disclosures')
    present = [n for n in fetch if n in steps]
    if len(present) != 1 or not completed(steps, present[0]):
        return False
    if not all(completed(steps,n) for n in (
            'Sync changed disclosures to financing master','Freeze the scheduled history queue',
            'Precheck frozen history and stage reviewed data','Publish full D1 financing snapshot')):
        return False
    readbacks = [steps.get(n) for n in ('Read back frozen history from D1 and Pages',
                 'Read back frozen history in Chrome','Acknowledge verified history versions')]
    return readbacks in (['success']*3, ['skipped']*3)


def gate(repo, run, automatic, get):
    if not str(run).isdigit():
        raise ValueError('Expected run ID')
    path = f'repos/{repo}/actions/runs/{run}'
    meta = get(path)
    if (meta['head_branch'] != 'main' or meta['path'] != '.github/workflows/daily.yml'
            or meta['conclusion'] != 'success'):
        return False
    if automatic and (meta['event'] not in ('workflow_dispatch','schedule')
                      or meta['display_title'] != 'Guanshi automatic daily'):
        return False
    return deployment(get(path+'/jobs?filter=latest&per_page=100')['jobs'], automatic)


def blocked(repo, get, *, scoped=False):
    base = 'repos/'+repo
    workflows=('daily.yml','history-recheck.yml','history-finance-preflight.yml') + (('history-source-worker.yml',) if scoped else ())
    for name in workflows:
        runs = get(base+'/actions/workflows/'+name+'/runs?branch=main&per_page=30')['workflow_runs']
        if any(r['status'] != 'completed' for r in runs):
            return name+' is busy'
    root = get(base+'/git/trees/codex/history-daily-queue')
    if root.get('truncated') or not any(r['path']=='receipts' for r in root['tree']):
        raise ValueError('Cannot verify queue root')
    if not scoped and any(r['path']=='ready' for r in root['tree']):
        return 'Pending history versions require a stable classification snapshot'
    return ''


def extra_scan(repo, current, fetch, now):
    """Do not spend a second source budget after a recent or failed scan."""
    from datetime import datetime, timedelta
    if blocked(repo, fetch, scoped=True):
        return False
    base = f'repos/{repo}/actions'
    prior = fetch(base+'/workflows/company-classification.yml/runs?branch=main&per_page=20')
    for run in prior['workflow_runs']:
        if str(run['id']) == str(current) or run['conclusion'] == 'skipped':
            continue
        if run['status'] != 'completed':
            return False
        jobs = fetch(base+f"/runs/{run['id']}/jobs?per_page=100")
        for job in jobs['jobs']:
            if job['name'] == 'classify' and job['conclusion'] != 'skipped':
                return (job['conclusion'] == 'success'
                        and now-datetime.fromisoformat(job['completed_at']) >= timedelta(minutes=10))
    return False


def get(path):
    return json.loads(subprocess.check_output(['gh','api',path]))


if __name__=='__main__':
    repo = os.environ['GITHUB_REPOSITORY']
    run = os.environ.get('SOURCE_RUN','')
    ok = gate(repo,run,sys.argv[1]=='automatic',get) if run else sys.argv[1]=='automatic'
    if ok and os.getenv('EXTRA_SCAN') == 'true':
        from datetime import datetime, timezone
        ok = extra_scan(repo,os.environ['GITHUB_RUN_ID'],get,datetime.now(timezone.utc))
    print('Eligible deployment:',ok)
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('eligible='+str(ok).lower(),file=out)
