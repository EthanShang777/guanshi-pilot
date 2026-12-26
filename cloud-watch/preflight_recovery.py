"""Fresh preflight for a superseded main only. Never rerun a job or write production."""
import datetime as dt
import hashlib
import json
import os
import guard_pause
import re
from support import PRE, PINS, SOURCE, CLASS, Decision

QUEUE='codex/history-daily-queue'
APPEND='Append only to daily queue'
REQUIRED={'Test rejected and repeated packets','Replay against read-only D1 snapshot and verify projections',
          'Recheck original fund tables without D1 credentials','Replay new funds, LP links and the combined queue'}
# Directional, evidence-only transitions. A historical hash can never authorize dispatch.
# acc9ce36 -> c260edac added another isolated replay of the same queue.
REVIEWED_TRANSITIONS={
    ('6f6240ecb727b853617652c73199c24b2c1860d2c7653e568a8480df0a9f0eb8',
     'c7c578cfe2b0b0ecbfe6d2fc02155333f4c3fe2e8862d0be79b0930a5133a2b1')
}

def contract_issue(gh,repo,main,run,job,base):
    def digest(ref):
        data=gh('api','repos/'+repo+'/contents/.github/workflows/'+PRE+'?ref='+ref,
                '-H','Accept: application/vnd.github.raw+json')
        return hashlib.sha256(data).hexdigest()
    current=digest(main)
    if current!=PINS[PRE]:return 'current'
    original=digest(run['head_sha'])
    if original==current:return None
    if (original,current) not in REVIEWED_TRANSITIONS:return 'original'
    # Crossing workflow versions needs direct proof of the failed append and its input.
    if (job.get('run_id')!=run['id'] or job.get('run_attempt')!=1 or
        not any(s['name']=='Recompute combined proof on the new main' and s['conclusion']=='success'
                for s in job['steps'])):return 'proof'
    log=gh('api','repos/'+repo+'/actions/jobs/'+str(job['id'])+'/logs').decode('utf8','replace')
    checked=re.findall(r'(?m)^\S+\s+CHECKED_QUEUE: ([0-9a-f]{40})\s*$',log)
    if set(checked)!={base['sha']} or not re.search(
            r'(?m)^\S+ ValueError: Preflight base changed again, no queue append\s*$',log):
        return 'proof'
    return None

def superseded(run,jobs,previous,queue):
    if run.get('run_attempt')!=1 or run['event'] not in ('schedule','workflow_dispatch'):return False
    if run['head_branch']!='main' or run['conclusion']!='failure' or run['path']!='.github/workflows/'+PRE:return False
    if len(jobs)!=1 or jobs[0]['name']!='verify':return False
    steps=jobs[0]['steps']
    if not REQUIRED.issubset({x['name'] for x in steps if x['conclusion']=='success'}):return False
    failed=[x for x in steps if x['conclusion']=='failure']
    if len(failed)!=1 or failed[0]['name']!=APPEND:return False
    return (queue['commit']['committer']['date']<run['created_at'] and
            run['created_at']<previous['commit']['committer']['date']<failed[0]['started_at']
            and previous['sha']!=run['head_sha'])

def original_queue(root,run,tip,api):
    # A single new inbox file after the failure can be consumed only by a fresh full preflight.
    if tip['commit']['committer']['date']<run['created_at']:return tip
    parents=tip.get('parents',[])
    files=tip.get('files',[])
    if len(parents)!=1 or len(files)!=1 or tip['commit']['committer']['date']<=run['updated_at']:return None
    file=files[0]
    if file.get('status')!='added' or file.get('deletions')!=0 or not re.fullmatch(
            r'preparation/qcc-candidates/[0-9a-f]{32}\.json',file.get('filename','')):return None
    parent=parents[0]['sha']
    if (root/('preflight-recovery-'+parent+'.lock')).exists():return None
    base=api('commits/'+parent)
    if base['sha']!=parent or base['commit']['committer']['date']>=run['created_at']:return None
    return base

def recover(now,live,root,api,gh,repo):
    if not (14<=now.hour or now.hour<3 or (9<=now.hour<14 and 32<=now.minute<37)):return 'outside'
    path='actions/workflows/'+PRE
    def latest():
        rows=api(path+'/runs?branch=main&per_page=20')['workflow_runs']
        if not rows or any(r['status']!='completed' for r in rows):return None
        return rows[0]
    r=latest()
    if not r or r['conclusion']!='failure':return 'none'
    age=now-dt.datetime.fromisoformat(r['updated_at'])
    if not dt.timedelta(minutes=10)<=age<=dt.timedelta(hours=12):return 'outside'
    queue=api('commits/'+QUEUE)
    ticket=root/('preflight-recovery-'+queue['sha']+'.lock')
    if ticket.exists():return 'reserved'
    for prior in root.glob('preflight-recovery-*.lock'):
        if json.loads(prior.read_bytes()).get('previous')==r['id']:return 'reserved'
    jobs=api('actions/runs/'+str(r['id'])+'/jobs?per_page=100')['jobs']
    step=next((x for j in jobs for x in j['steps'] if x['name']==APPEND and x['conclusion']=='failure'),None)
    if not step:return 'not_drift'
    commits=api('commits?sha=main&until='+step['started_at']+'&per_page=1')
    base=original_queue(root,r,queue,api)
    if not base or not commits or not superseded(r,jobs,commits[0],base):return 'not_drift'
    main=api('commits/main')
    if now-dt.datetime.fromisoformat(main['commit']['committer']['date'])<dt.timedelta(minutes=10):return 'busy'
    if api(path)['state']!='active':return 'disabled'
    issue=contract_issue(gh,repo,main['sha'],r,jobs[0],base)
    if issue:
        return Decision('review_contract',dict(contractSide=issue,run=r['id'],attempt=r['run_attempt'],
                        originalHead=r['head_sha'],checkedMain=main['sha'],originalQueue=base['sha']))
    for other in ('daily.yml','history-recheck.yml',SOURCE,CLASS):
        rows=api('actions/workflows/'+other+'/runs?branch=main&per_page=20')['workflow_runs']
        if any(x['status']!='completed' for x in rows):return 'busy'
    if api('commits/main')['sha']!=main['sha'] or api('commits/'+QUEUE)['sha']!=queue['sha']:return 'changed'
    last=latest()
    if not last or (last['id'],last['run_attempt'],last['conclusion'])!=(r['id'],1,'failure'):return 'changed'
    if not live:return 'eligible'
    if dt.datetime.now(now.tzinfo)-now>dt.timedelta(minutes=3):return 'outside'
    if guard_pause.check(root):return 'paused'
    with ticket.open('x') as f:
        json.dump(dict(previous=r['id'],main=main['sha'],queue=queue['sha'],time=now.isoformat()),f)
        f.flush()
        os.fsync(f.fileno())
    try:gh('workflow','run',PRE,'-R',repo,'--ref','main','-f','enqueue=true')
    except Exception:return 'dispatch_uncertain'
    return 'requested'
