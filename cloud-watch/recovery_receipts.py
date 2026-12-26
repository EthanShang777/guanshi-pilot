"""Read-only classification delivery receipts shared by the guard and monitor."""
import datetime as dt
import json
import re
import page_recovery as pages

CLASS='.github/workflows/company-classification.yml'
DAILY='.github/workflows/daily.yml'
PUBLISH='Publish released deferred classifications'
BOUNDARY='Require classification-only snapshot boundary'
FROZEN='Verify frozen historical records stayed unchanged'
REQUIRED=(BOUNDARY,FROZEN,pages.COVERAGE_GATE,pages.UPLOAD,pages.WIDTH,pages.RECENT_PRE,
          pages.RECENT_POST,'Project company introductions and institution brands',
          'Verify company enrichment on Pages')


def delivery_only(jobs):
    return (jobs.get('release_deferred',[None])[0] in ('failure','timed_out')
            and jobs.get('classify',[None])[0]=='skipped')


def load(directory,failed):
    if (failed.get('path')!=CLASS or failed.get('conclusion')!='failure'
            or failed.get('head_branch')!='main' or failed.get('status')!='completed'):
        return
    try:
        data=json.loads((directory/f"classification-recovery-{int(failed['id'])}.json").read_bytes())
        if (data['failed']==failed['id'] and data.get('failedAttempt',1)==failed['run_attempt']
                and type(data['release']) is int and data['replacement']['release']==data['release']
                and data['profile']['notConfirmed']==data['subsector']['notConfirmed']==[]
                and re.fullmatch('[a-f0-9]{40}',data['stateCommit'])
                and re.fullmatch('[a-f0-9]{64}',data['sourceHash'])
                and re.fullmatch('[a-f0-9]{64}',data['replacement']['manifest'])):
            return data
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return


SCAN='Discover all companies and verify the next due batch'
SEND='Publish classifications through the current Pages snapshot'


def completed_scan(original,failed,data,state):
    result,steps=original.get('classify',[None,{}])
    ref=data['replacement']
    return (result=='failure' and steps.get(SCAN)=='success'
            and steps.get('Retain exact run results')=='success'
            and steps.get('Bootstrap company business evidence')=='skipped'
            and steps.get('Check accepted history and verify fixed review 49186550839')=='skipped'
            and {k for k,v in steps.items() if v=='failure'}=={SEND}
            and original.get('release_deferred',[None])[0]=='skipped'
            and data.get('mode')=='saved_batch' and data.get('failedHead')==failed.get('head_sha')
            and bool(re.fullmatch('[a-f0-9]{40}',data.get('failedHead') or ''))
            and bool(re.fullmatch('[a-f0-9]{64}',data.get('savedHash') or ''))
            and bool(ref.get('classificationScope')) and ref.get('assetsOnly') is False
            and state.get('verifiedPages',{}).get(str(data.get('page')))==ref)


def verified(state,failed,release,data,jobs):
    """A later green workflow by itself never closes a failed release."""
    ref=data['replacement']
    if not (release and release.get('path')==DAILY and release.get('status')=='completed'
            and release.get('conclusion')=='success' and release['id']==data['release']
            and release['created_at']>failed['updated_at']
            and release.get('head_sha')==ref.get('head') and release.get('head_sha')
            and release.get('run_attempt')==ref.get('releaseAttempt') and release.get('run_attempt')):
        return False
    matches=[p for p in state.get('verifiedPages',{}).values()
             if all(p.get(k)==ref.get(k) and k in ref for k in
                    ('attempt','release','releaseAttempt','head','source','artifact','assetsOnly','manifest'))
             and re.fullmatch('[a-f0-9]{64}',p.get('classificationScope') or '')
             and p['classificationScope']==ref.get('classificationScope',p['classificationScope'])]
    if len(matches)!=1:return False
    # Pin the source scope even for older receipts written before it was mandatory.
    page_key=f"{release['id']}-{release['run_attempt']}"
    page=state.get('pageProofs',{}).get(page_key)
    if page and any(page.get(k)!=matches[0].get(k) for k in
                    ('classificationScope','source','artifact','manifest','assetsOnly')):return False
    original=jobs(failed)
    if data.get('mode')=='saved_batch':
        if not completed_scan(original,failed,data,state):return False
    elif not delivery_only(original) or original['release_deferred'][1].get(PUBLISH)!='failure':
        return False
    result,steps=jobs(release).get('update',[None,{}])
    return (result=='success' and pages.interface(release,steps) and pages.deployed(steps)
            and all(steps.get(k)=='success' for k in REQUIRED)
            and not any(v=='failure' and k!=pages.DEPLOY for k,v in steps.items()))


def binding(data):
    ref=data['replacement']
    link=[data['release'],ref['releaseAttempt'],ref['head'],ref['manifest'],
            data['stateCommit'],data['sourceHash']]
    if data.get('mode')=='saved_batch':
        link.extend([data['failedHead'],data['savedHash'],data['page'],ref['classificationScope']])
    return link


def accepted(state,failed,data):
    key=f"{failed['id']}-{failed['run_attempt']}"
    cached=state.get('confirmedDeliveries',{}).get(key)
    last=state.get('lastPublishedClassification',{})
    if last.get('run')==data['release'] and last.get('hash')!=data['sourceHash']:return False
    if cached is not None:return cached==binding(data)
    if data.get('mode')=='saved_batch':return False
    return (state.get('classificationRepairs',{}).get(str(failed['id']))==data['release']
            and last.get('run')==data['release'] and last.get('hash')==data['sourceHash'])


def guard_receipt(root,failed,api):
    directory=root/'alerts'
    data=load(directory,failed)
    if not data:return
    try:
        state=json.loads((directory/'state.json').read_bytes())
    except (OSError,ValueError):
        return
    if not accepted(state,failed,data):return
    release=api('actions/runs/'+str(data['release']))
    def jobs(run):
        return state.get('jobs',{}).get(f"{run['id']}-{run['run_attempt']}",{})
    if verified(state,failed,release,data,jobs):return release['id']


def synced_block(bad):
    return (bad.get('Save ledger and pages')=='success'
            and bad.get('Sync changed disclosures to financing master')=='success'
            and bad.get('Sync reviewed historical financing batches')=='success'
            and bad.get('Publish full D1 financing snapshot')=='success'
            and {k for k,v in bad.items() if v=='failure'}=={pages.COVERAGE_GATE}
            and all(bad.get(k)=='skipped' for k in (pages.UPLOAD,pages.DEPLOY,pages.RETRY,
                'Acknowledge verified history versions')))


POST_CHECKS=('Read back frozen history from D1 and Pages','Read back frozen history in Chrome',
             'Acknowledge verified history versions','Verify company enrichment on Pages',
             pages.RECENT_POST,pages.WIDTH)


def rechecked(steps,proof):
    # A derived view of acceptance only. The original job outcome stays untouched.
    verify,checks=proof.get('verify',[None,{}])
    ack,archive=proof.get('acknowledge',[None,{}])
    if (verify!='success' or ack!='success'
            or any(checks.get(k)!='success' for k in (
                'Check D1 with fixed SELECT queries and read live Pages','Check original Chrome scope',
                'Verify recovered Pages coverage and recent financing','Verify recovered Pages at three widths'))
            or archive.get('Archive verified original payload and acknowledge exact versions')!='success'
            or not pages.deployed(steps)
            or steps.get(pages.COVERAGE_GATE)!='success'
            or steps.get('Verify previously synchronized history without writes')!='success'
            or {k for k,v in steps.items() if v=='failure'}!={POST_CHECKS[0]}
            or any(steps.get(k)!='skipped' for k in POST_CHECKS[1:])):return
    return steps | dict.fromkeys(POST_CHECKS,'success')


def ledger_receipt(root,now,runs,api):
    """Recognize a completed continuation for reporting only. Never authorize a wake."""
    try:
        state=json.loads((root/'alerts'/'state.json').read_bytes())
    except (OSError,ValueError):
        return
    if state.get('errors'):return
    branch={r['id']:r for r in runs if r.get('path')==DAILY and r.get('head_branch')=='main'
            and r.get('run_attempt')==1 and r['status']=='completed'
            and dt.datetime.fromisoformat(r['created_at']).astimezone(now.tzinfo).date()==now.date()}
    candidates=[]
    for rid,receipt in state.get('ledgerContinuations',{}).items():
        if not rid.isdecimal():continue
        source=branch.get(receipt.get('source'))
        release=branch.get(int(rid))
        if not source or not release:continue
        recheck=receipt.get('recheck')
        if (source['display_title']!='Guanshi automatic daily' or source['conclusion']!='failure'
                or release['event']!='workflow_dispatch' or release['conclusion']!=('failure' if recheck else 'success')
                or release['created_at']<=source['updated_at']):continue
        def update(run):
            return state.get('jobs',{}).get(str(run['id'])+'-1',{}).get('update',[None,{}])
        failed,bad=update(source)
        result,steps=update(release)
        if recheck:
            if (result!='failure' or receipt.get('mode')!='synced_pages_only'
                    or not isinstance(recheck,int) or recheck<=release['id']):continue
            proof=state.get('jobs',{}).get(str(recheck)+'-1',{})
            steps=rechecked(steps,proof)
            if not steps:continue
            result='success'
        if receipt.get('mode')=='synced_pages_only':
            if (not synced_block(bad) or not re.fullmatch('[0-9a-f]{40}',receipt.get('snapshot',''))
                    or steps.get('Verify previously synchronized history without writes')!='success'):continue
        elif (bad.get('Save ledger and pages')!='failure'
              or bad.get('Sync changed disclosures to financing master')!='success'
              or bad.get('Sync reviewed historical financing batches')!='skipped'):continue
        if (failed!='failure'
                or result!='success' or not pages.deployed(steps)
                or (steps.get('Sync reviewed historical financing batches'),
                    steps.get('Verify previously synchronized history without writes','skipped'))
                   not in (('success','skipped'),('skipped','success'))
                or any(steps.get(k)!='success' for k in (
                    'Verify saved ledger and original pending history','Publish full D1 financing snapshot',
                    'Freeze the scheduled history queue','Precheck frozen history and stage reviewed data',
                    'Read back frozen history from D1 and Pages','Read back frozen history in Chrome',
                    'Acknowledge verified history versions','Verify company enrichment on Pages',
                    pages.WIDTH,pages.COVERAGE_GATE,pages.RECENT_POST))
                or any(steps.get(k)!='skipped' for k in (
                    'Fetch ChinaVenture and supplemental disclosures','Sync changed disclosures to financing master',
                    'Save ledger and pages'))):continue
        versions=receipt.get('versions')
        if not versions or not all(re.fullmatch('[0-9]{6}',k) and re.fullmatch('[0-9a-f]{64}',v)
                                   for k,v in versions.items()):continue
        candidates.append((source,release,versions))
    if len(candidates)!=1:return
    source,release,versions=candidates[0]
    queue=api('git/trees/codex/history-daily-queue?recursive=1')
    if queue.get('truncated') is not False:return
    paths={x['path'] for x in queue['tree']}
    if all(f'receipts/{k}-{v}.json' in paths and f'ready/{k}.json' not in paths for k,v in versions.items()):
        return dict(originalDaily=source['id'],verifiedRelease=release['id'],verifiedVersions=len(versions))
