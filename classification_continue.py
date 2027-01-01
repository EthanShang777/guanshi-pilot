"""Re-enter the same serialized workflow only after accepted progress or a measured, rotating discovery pass."""
import os
from pathlib import Path
import re
import sys
import subprocess
import time

from classification_lease import FREE
from classification_publish import api, source_hash
from guanshi_efficiency import delta
from publication_guard import live, read
from release_order import blocked, gate

FLOW = 'company-classification.yml'


def rotating(folder, before):
    from focus_batch import DIGEST, STRATEGIES, cohorts
    path=folder/'focus-batch.json'
    if not path.is_file():
        return False
    item=read(path)
    queries=item['queries']
    selected=item['selected']
    return (item['revision']==DIGEST and item['run']==before['run'] and item['remainingQueries']>0
            and item['nextStrategy']==STRATEGIES[item['round']%len(STRATEGIES)]
            and 0<len(queries)<=len(selected)<=400
            and any(q.get('status') in ('ok','empty') for q in queries.values())
            and all(k in cohorts()[group] and method in STRATEGIES and min(before['rows'][k])<3
                    for k,(group,method) in selected.items())
            and all(k in selected and q['strategy']==selected[k][1] for k,q in queries.items()))


def progress(folder):
    if not all((folder/f).is_file() for f in ('publication-report.json','efficiency-before.json')):
        return ''
    delivery = read(folder/'publication-report.json')
    before = read(folder/'efficiency-before.json')
    if not (folder/'efficiency-after.json').is_file():
        if (delivery['status']=='published' and delivery.get('alreadyPublished')
                and rotating(folder,before) and delivery['expectedSourceHash']==before['sourceHash']):
            from classification_publish import already_published
            value=folder/'publication-value.json'
            data=read(value if value.exists() else folder/'company-classifications.json')
            if source_hash(data)==before['sourceHash'] and already_published(data):
                return before['run']
        return ''
    after = read(folder/'efficiency-after.json')
    report = delta(before, after)
    if (delivery['status'] == 'published' and not delivery.get('alreadyPublished')
            and delivery['snapshotRun'] == before['run']
            and delivery['expectedSourceHash'] == delivery['confirmedSourceHash'] == after['sourceHash']
            and (report['net']>0 or (report['net']==0 and rotating(folder,before)))
            and not report['degraded'] and report['remaining'] > 0):
        return after['run']
    return ''


def current(base, parent, pages):
    lease = api(base+'/commits/codex/guanshi-publish-lock')['commit']['message'].strip()
    return (lease == f'{FREE} {parent}/1/classify [skip ci]'
            and api(base+'/commits/main')['sha'] == pages['head_sha']
            and live('company-coverage.json', str(time.time_ns()))['run'] == str(pages['id']))


def accepted(base, pages):
    runs = api(base+'/actions/workflows/rsi-acceptance.yml/runs?branch=main&event=workflow_run&per_page=15')
    latest = next((r for r in runs['workflow_runs'] if r['head_sha'] == pages['head_sha']
                   and r['created_at'] >= pages['created_at']), None)
    if latest and latest['status'] == 'completed' and latest['conclusion'] != 'success':
        raise ValueError('Independent acceptance did not pass')
    return None if latest is None else latest['conclusion']=='success'


def independent_read(parent,run):
    # A dispatch chain can lack workflow_run notifications. The eligibility
    # job has read-only permissions. Audit both exact runs, never a nearby head.
    from rsi_acceptance import observe, CLASSIFY, DAILY, retry
    parent_report=retry(lambda:observe(CLASSIFY,parent))['result']
    pages=retry(lambda:observe(DAILY,run))['result']
    if pages['scope']!='live' or pages['live']['run']!=run:
        return False
    for item in parent_report['batches']:
        if item.get('status')=='already published':
            return True
        m=item.get('measurement')
        if m and m['run']==run and not m['degraded'] and all(
                m[key]==pages['live'][key] for key in ('companies','complete')):
            return True
    return False


def advance(repo, parent, run, resume):
    if not all(re.fullmatch('[1-9][0-9]{6,15}', x) for x in (parent, run)):
        raise ValueError('Missing continuation receipt')
    base = 'repos/'+repo
    workflow = base+'/actions/workflows/'+FLOW
    if resume:
        prior = api(base+'/actions/runs/'+parent)
        if (prior['path'] != '.github/workflows/'+FLOW or prior['head_branch'] != 'main'
                or prior['run_attempt'] != 1 or prior['conclusion'] != 'success'
                or prior['event'] not in ('schedule', 'workflow_dispatch', 'workflow_run')):
            return False
    for attempt in range(13):
        if attempt:
            time.sleep(6)
        pages = api(base+'/actions/runs/'+run)
        if pages['status'] != 'completed':
            continue
        if (pages['conclusion'] != 'success' or pages['path'] != '.github/workflows/daily.yml'
                or pages['head_branch'] != 'main' or not current(base, parent, pages)):
            return False
        if resume:
            check=accepted(base,pages)
            if not check:
                if check is not None or attempt<2:
                    continue
                print('Missing acceptance callback. Rechecking classification and Pages', parent,run,flush=True)
                if not independent_read(parent,run) or not current(base,parent,pages):
                    return False
                if accepted(base,pages) is False:
                    continue
        if blocked(repo, api, scoped=True) or not gate(repo,run,False,api):
            return False
        if not resume:
            pending = api(workflow+'/runs?branch=main&per_page=30')['workflow_runs']
            # FIFO callbacks may be read-only or skipped. Preserve them and
            # enqueue behind them. The child rechecks the exact lease and site
            # so an intervening writer always supersedes this continuation.
            if any(str(r['id']) != parent and r['status'] != 'completed'
                   and r.get('event') != 'workflow_run' for r in pending):
                return False
            # Never retry an ambiguous POST. A scheduled wakeup is the fallback.
            api(workflow+'/dispatches', dict(ref='main', inputs=dict(
                continuous='true', parent_run=parent, parent_pages=run)))
        return True
    return False


def retry_busy(repo, folder, attempts=17):
    """Retry once after contention, with unchanged input and a brand new full preflight."""
    path = folder/'publication-report.json'
    if not path.is_file() or not (folder/'efficiency-before.json').is_file():
        return False
    receipt = read(path)
    busy = {name+'.yml is busy' for name in (
        'daily','history-recheck','history-finance-preflight','history-source-worker')}
    if receipt.get('status') != 'checkpointed' or receipt.get('reason') not in busy:
        return False
    candidate = folder/'company-classifications.json'
    before = read(folder/'efficiency-before.json')
    if receipt['expectedSourceHash'] != source_hash(read(candidate)):
        return False
    for attempt in range(attempts):
        if attempt:
            time.sleep(30)
        if blocked(repo, api, scoped=True):
            continue
        # A different site may have a different set of companies. The existing
        # automatic daily callback reselects against that version.
        if live('company-coverage.json', str(time.time_ns()))['run'] != before['run']:
            return False
        if source_hash(read(Path('company-classifications.json'))) != before['sourceHash']:
            return False
        (folder/'busy-checkpoint.json').write_bytes(path.read_bytes())
        subprocess.run([sys.executable,'-B','classification_publish.py',str(candidate)], check=True)
        return True
    return False


def resume_sources(repo, owner):
    """Only the named writer may return a productive slice to the collector."""
    base = 'repos/' + repo
    flow = base + '/actions/workflows/history-source-worker.yml'
    marker = 'Checkpoint reviewed history and source cursor for classifier ' + owner
    if api(base+'/commits/codex/history-daily-queue')['commit']['message'].strip() != marker:
        return False
    if api(base+'/commits/codex/guanshi-publish-lock')['commit']['message'].strip() != (
            f'{FREE} {owner}/1/classify [skip ci]'):
        return False
    runs = api(flow+'/runs?branch=main&per_page=30')['workflow_runs']
    if not runs or any(run['status'] != 'completed' for run in runs) or runs[0]['conclusion'] != 'success':
        return False
    api(flow+'/dispatches', dict(ref='main'))
    return True


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    resume = sys.argv[1] == 'resume'
    ready = False
    if (repo == 'EthanShang777/guanshi-pilot' and os.environ['GITHUB_RUN_ATTEMPT'] == '1'
            and os.getenv('PAUSED','').lower() not in ('true','yes','1')):
        if sys.argv[1] == 'sources':
            print('Resumed portfolio collection:', resume_sources(repo, os.environ['GITHUB_RUN_ID']))
            return
        if sys.argv[1] == 'retry':
            print('Resumed busy publication:',retry_busy(repo, Path(os.environ['RUNNER_TEMP'])/'company-classification'))
            return
        if resume:
            ready = advance(repo, os.environ['PARENT_RUN'], os.environ['PARENT_PAGES'], True)
        else:
            run = progress(Path(os.environ['RUNNER_TEMP'])/'company-classification')
            if run:
                ready = advance(repo, os.environ['GITHUB_RUN_ID'], run, False)
    print('Continuation',sys.argv[1],ready)
    if resume and not ready:
        # A stale continuation is a deliberate no-op, never an eligible scan.
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('eligible=false', file=out)
            print('deliver=false', file=out)
        print('Continuation was superseded, paused or unconfirmed')
        raise SystemExit(20)


if __name__ == '__main__':
    main()
