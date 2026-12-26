"""Backstop missed collection slots; never invoke daily.yml or bypass its guard."""
import datetime as dt
import hashlib,json
from pathlib import Path
import guard_pause
import recovery_receipts as recovery
import page_recovery as pages
import source_followup as followup

SOURCE='history-source-worker.yml'
PRE='history-finance-preflight.yml'
CLASS='company-classification.yml'
PINS={SOURCE:'ac91368ec0f4d2ac853b3065fe70956f8f1ff85f5ed44e3d7bb6b05bf9c53ada',
      PRE:'c7c578cfe2b0b0ecbfe6d2fc02155333f4c3fe2e8862d0be79b0930a5133a2b1',
      CLASS:'3b4a501ac5a3683dea3857e6873b1bae18ec82b1d1bb8e1956298ed24e622800'}

def slot(now):
    if now.hour in (5,6,7) and 12<=now.minute<40:return PRE
    if now.hour in (5,6,7) or not 12 <= now.minute < 57:
        return None
    if 8 <= now.hour < 14:
        return None
    return SOURCE if now.hour%2==0 else CLASS

class Decision(str):
    def __new__(cls,value,evidence):
        obj=str.__new__(cls,value)
        obj.evidence=evidence
        return obj


class Cooling(Decision):
    """Keep existing guard return contract and attach the underlying attempt."""
    def __new__(cls,row,release=None):
        evidence=dict(run=row.get('id'),attempt=row.get('run_attempt',1),conclusion=row.get('conclusion'))
        if release:evidence['verifiedRelease']=release
        return super().__new__(cls,'delivery_recovered' if release else 'failed_recently',evidence)


def evaluate(now,name,runs):
    if any(r['status']!='completed' for r in runs):
        return 'busy'
    cutoff=now.replace(hour=4,minute=27,second=0,microsecond=0) if name==PRE else now-dt.timedelta(minutes=110)
    for r in runs:
        if r['conclusion']=='skipped':
            continue
        if dt.datetime.fromisoformat(r['created_at'] if name==PRE else r.get('updated_at') or r['created_at'])>=cutoff:
            return Cooling(r) if r['conclusion']!='success' else 'recent'
    return 'eligible'

def daily_completion(now,api,*,root=None,note=None):
    day=now.date().isoformat()
    data=api('actions/workflows/daily.yml/runs?branch=main&created='+day+'&per_page=100')
    runs=data['workflow_runs']
    if len(runs)!=data['total_count'] or any(r['status']!='completed' for r in runs):return False
    for r in runs:
        started=dt.datetime.fromisoformat(r['created_at']).astimezone(now.tzinfo)
        if started.date()!=now.date() or started.hour<8 or r['display_title']!='Guanshi automatic daily':continue
        if r['conclusion']!='success':continue
        jobs=api('actions/runs/'+str(r['id'])+'/jobs?per_page=100')['jobs']
        for j in jobs:
            if j['name']=='update' and j['conclusion']=='success':
                ok={x['name'] for x in j['steps'] if x['conclusion']=='success'}
                steps={x['name']:x['conclusion'] for x in j['steps']}
                required={'Publish full D1 financing snapshot',pages.WIDTH,pages.COVERAGE_GATE,
                          pages.RECENT_POST,'Verify company enrichment on Pages'}
                if required<=ok and pages.deployed(steps):
                    return dt.datetime.fromisoformat(r.get('updated_at') or r['created_at'])
    if root is not None and note is not None:
        note.update(recovery.ledger_receipt(root,now,runs,api) or {})
    return False

def daily_done(now,api):
    return bool(daily_completion(now,api))


def batch_result(job):
    if not job:
        return 'incomplete'
    if job['conclusion']=='skipped':
        return 'other'
    if job['conclusion']!='success':
        return 'failed_recently'
    steps={s['name']:s['conclusion'] for s in (job.get('steps') or [])}
    if followup.ordinary('success',steps):
        return 'recent'
    if (steps.get(followup.BOOTSTRAP)=='success' or steps.get(followup.BATCH)=='skipped'
            or steps.get(followup.PUBLISH)=='skipped'):
        return 'other'
    return 'incomplete'


def classified_after_daily(runs,api,completed):
    for run in runs:
        if run['conclusion']!='success' or dt.datetime.fromisoformat(run['created_at'])<completed:
            continue
        jobs=api('actions/runs/'+str(run['id'])+'/jobs?per_page=100')['jobs']
        job=next((j for j in jobs if j['name']=='classify'),None)
        result=batch_result(job)
        if result=='incomplete':
            raise ValueError('incomplete classification receipt')
        if result=='recent':
            return True
    return False


def classification_state(now,runs,api,root=None):
    if any(r['status']!='completed' for r in runs):return 'busy'
    cutoff=now-dt.timedelta(minutes=110)
    for r in runs:
        if r['conclusion']=='skipped':continue
        if dt.datetime.fromisoformat(r.get('updated_at') or r['created_at'])<cutoff:continue
        if r['conclusion']!='success':
            # A repaired delivery neither counts as a scan nor enables a retry.
            return Cooling(r,recovery.guard_receipt(root,r,api) if root else None)
        jobs=api('actions/runs/'+str(r['id'])+'/jobs?per_page=100')['jobs']
        job=next((j for j in jobs if j['name']=='classify'),None)
        result=batch_result(job)
        if result!='other':return result
    stamp=api('commits/codex/company-classification-state')['commit']['committer']['date']
    return 'recent' if dt.datetime.fromisoformat(stamp)>=cutoff else 'eligible'

def classification_retry(now,runs,api):
    """One morning recovery after a failed actual classification, never a green gate."""
    last=next((r for r in runs if r['conclusion']!='skipped'),None)
    if not last or last['conclusion']!='failure':
        return False
    age=now-dt.datetime.fromisoformat(last.get('updated_at') or last['created_at'])
    if not dt.timedelta(minutes=10)<=age<=dt.timedelta(minutes=110):
        return False
    job=next((j for j in api('actions/runs/'+str(last['id'])+'/jobs?per_page=100')['jobs'] if j['name']=='classify'),None)
    if not job or job['conclusion']!='failure':
        return False
    return any(step['conclusion']=='failure' and step['name'] in (
        'Restore durable classification state','Discover all companies and verify the next due batch')
        for step in job.get('steps',[]))


def deferred_slot(now,original):
    elapsed=now-original
    if (original.date()!=now.date() or original.hour!=now.hour or
        not dt.timedelta(minutes=9)<=elapsed<=dt.timedelta(minutes=40)):return None
    return slot(original)

def run(now,live,root,api,gh,repo,*,after_daily=False,classification=False,deferred=None,overdue=False):
    if classification and not after_daily:return 'outside'
    if after_daily and not 9<=now.hour<14:return 'outside'
    if deferred and after_daily:return 'outside'
    name=(CLASS if classification else SOURCE) if after_daily else (deferred_slot(now,deferred) if deferred else slot(now))
    if not name:return 'outside'
    if overdue:
        if name!=CLASS or deferred or after_daily:return 'outside'
        name=SOURCE
    key=now.strftime('%Y-%m-%d' if name==PRE else '%Y-%m-%d-%H')
    ticket=root/(key+'-'+name+'.lock')
    retry_ticket=root/(now.date().isoformat()+'-classification-recovery.lock')
    existing_ticket=ticket.exists()
    if existing_ticket and not (after_daily and name==CLASS):return 'reserved'
    path='actions/workflows/'+name
    revisions=[]
    def inspect():
        data=api(path+'/runs?branch=main&per_page=30')
        runs=data['workflow_runs']
        revisions.append([(r.get('id'),r.get('run_attempt'),r.get('updated_at'),r.get('conclusion')) for r in runs])
        if len(runs)>=30 and dt.datetime.fromisoformat(runs[-1]['created_at'])>now-dt.timedelta(hours=3):
            return 'incomplete'
        if overdue:
            if any(r['status']!='completed' for r in runs):return 'busy'
            last=next((r for r in runs if r['conclusion']!='skipped'),None)
            if not last or last['conclusion']!='success':return 'incomplete'
            if now-dt.datetime.fromisoformat(last['updated_at'])<dt.timedelta(hours=4):return 'recent'
        if name==CLASS:
            decision=classification_state(now,runs,api,root)
            if after_daily and decision=='recent':
                completed=daily_completion(now,api)
                if completed and not classified_after_daily(runs,api,completed):
                    return 'eligible'
            if (after_daily and decision=='failed_recently' and not retry_ticket.exists()
                    and classification_retry(now,runs,api)):
                return 'retry_eligible'
            return decision
        return evaluate(now,name,runs)
    first=state=inspect()
    if existing_ticket and state!='retry_eligible':return 'reserved'
    if state not in ('eligible','retry_eligible'):return state
    if after_daily:
        note={}
        if not daily_completion(now,api,root=root,note=note):
            if not note:return 'daily_unconfirmed'
            # A resumed ledger is confirmed, but is not a new automatic daily.
            return Decision('ledger_recovered',note)
    if api(path)['state']!='active':return 'disabled'
    others=['daily.yml','history-recheck.yml',PRE if name==SOURCE else SOURCE]
    if name==CLASS:others.append(PRE)
    if name==SOURCE:others.append(CLASS)
    for other in others:
        runs=api('actions/workflows/'+other+'/runs?branch=main&per_page=20')['workflow_runs']
        if any(r['status']!='completed' for r in runs):return 'busy'
        if other==SOURCE and any(r['conclusion']=='success' and dt.datetime.fromisoformat(r['updated_at'])>now-dt.timedelta(minutes=10) for r in runs):return 'busy'
    raw=gh('api','repos/'+repo+'/contents/.github/workflows/'+name+'?ref=main','-H','Accept: application/vnd.github.raw+json')
    if hashlib.sha256(raw).hexdigest()!=PINS[name]:return 'review_contract'
    state=inspect()
    if existing_ticket and state!='retry_eligible':return 'reserved'
    if state not in ('eligible','retry_eligible') or not live:return state
    if state!=first or revisions[0]!=revisions[-1]:return 'busy'
    current=dt.datetime.now(now.tzinfo)
    expected=CLASS if overdue else name
    if (not after_daily and (deferred_slot(current,deferred) if deferred else slot(current))!=expected) or current.hour!=now.hour or current.date()!=now.date():return 'outside'
    if guard_pause.check(root):return 'paused'
    if state=='retry_eligible':
        with retry_ticket.open('x') as fp:fp.write(now.isoformat())
    if not existing_ticket:
        with ticket.open('x') as fp:fp.write(now.isoformat())
    args=['workflow','run',name,'-R',repo,'--ref','main']
    if name==PRE:args+=['-f','enqueue=true']
    try:gh(*args)
    except Exception:return 'dispatch_uncertain'
    return 'requested'
