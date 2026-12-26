"""Local fallback only. Never rerun failed jobs or publish directly."""
import datetime as dt, fcntl, json, os, subprocess, sys, hashlib
from pathlib import Path
import guard_pause
from daily_guard import allowed, ZONE, LABEL

ROOT=Path(__file__).resolve().parent
REPO='EthanShang777/guanshi-pilot'
GH='gh'
HASH='976523f7b0cbc4fbd5ee203a0b9f46c8d68933d527ea6e0010c4ea906f44d58c'
DAILY_HASH='64d15c76f105b045d4b59e6b4d10527bc65032cb1f4a84f623d4cb360ff48050'
def daily_contract():
    return [('history_worker/daily_guard.py',HASH),('.github/workflows/daily.yml',DAILY_HASH)]

def read_error(exc):
    import re
    cmd=getattr(exc,'cmd',[])
    if not isinstance(cmd,(tuple,list)) or len(cmd)<3 or cmd[1]!='api':return type(exc).__name__
    stage='read'
    for marker,label in (('/jobs','jobs'),('/runs','runs'),('/contents/','contract'),('/commits/','commit'),('/workflows/','workflow')):
        if marker in cmd[2]:
            stage=label
            break
    msg=str(getattr(exc,'stderr',None) or '').lower()
    http=re.search(r'http\s+(\d{3})',msg)
    if http:reason='http'+http[1]
    elif 'tls handshake timeout' in msg:reason='tls_timeout'
    elif 'reset by peer' in msg:reason='reset'
    elif 'eof' in msg or 'http2' in msg:reason='transport'
    elif isinstance(exc,subprocess.TimeoutExpired) or 'timeout' in msg or 'timed out' in msg:reason='timeout'
    elif any(x in msg for x in ('no such host','network is','error connecting','connection refused')):reason='network'
    else:reason=type(exc).__name__
    return stage+'/'+reason

def gh(*args):
    import time
    safe=args[0]=='api' and len(args)>=2 and not any(a not in ('-H','Accept: application/vnd.github.raw+json') for a in args[2:])
    for attempt in range(3):
        options={}
        if attempt:options['env']=dict(os.environ,GODEBUG='http2client=0')
        try:return subprocess.run([GH,*args],capture_output=True,check=True,timeout=40,**options).stdout
        except (subprocess.TimeoutExpired,subprocess.CalledProcessError) as exc:
            if not safe or attempt==2 or read_error(exc).split('/')[-1] not in (
                    'http502','http503','http504','tls_timeout','timeout','network','reset','transport'):raise
            time.sleep(2+attempt*2)
def api(path):
    return json.loads(gh('api','repos/'+REPO+'/'+path))
def decide(now,runs):
    if not allowed(now,[],'','wake'): return 'outside'
    if any(r['status']!='completed' for r in runs): return 'busy'
    if not allowed(now,runs,'','wake'): return 'already_attempted'
    return 'eligible'
def check(now,live,root):
    day=now.date().isoformat()
    if decide(now,[])=='outside': return 'outside'
    ticket=root/(day+'.lock')
    if ticket.exists(): return 'reserved'
    path='actions/workflows/daily.yml'
    def inspect():
        data=api(path+'/runs?branch=main&created='+day+'&per_page=100')
        runs=data['workflow_runs']
        if len(runs)!=data['total_count']: return 'incomplete'
        return decide(now,runs)
    result=inspect()
    if result!='eligible': return result
    if api(path)['state']!='active': return 'disabled'
    for name,digest in daily_contract():
        raw=gh('api','repos/'+REPO+'/contents/'+name+'?ref=main','-H','Accept: application/vnd.github.raw+json')
        if hashlib.sha256(raw).hexdigest()!=digest: return 'review_contract'
    # Also gate on any older or cross-midnight run in the shared serial group.
    latest=api(path+'/runs?per_page=100')['workflow_runs']
    if any(r['status']!='completed' for r in latest): return 'busy'
    result=inspect()
    if result!='eligible' or not live: return result
    current=dt.datetime.now(ZONE)
    if current.date()!=now.date() or decide(current,[])!='eligible': return 'outside'
    if guard_pause.check(root):return 'paused'
    with ticket.open('x') as out:
        out.write(current.isoformat())
        out.flush()
        os.fsync(out.fileno())
    try:
        gh('workflow','run','daily.yml','-R',REPO,'--ref','main','-f','automatic_day='+day)
    except Exception:
        return 'dispatch_uncertain'
    return 'requested'
def log_state(name,now,live,state,**extra):
    record=dict(task=name or 'daily.yml',time=now.isoformat(),live=live,state=state,**getattr(state,"evidence",{}),**extra)
    with (ROOT/'events.jsonl').open('a') as out:print(json.dumps(record),file=out)
    print(record,flush=True)

def recheck(original,live):
    import support
    with (ROOT/'process.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 'busy'
        if live and guard_pause.check(ROOT):return 'paused'
        t=dt.datetime.now(ZONE)
        name=support.deferred_slot(t,original)
        if not name:return 'outside'
        try:
            state=support.run(t,live,ROOT,api,gh,REPO,deferred=original)
        except Exception as exc:state='error:'+read_error(exc)
        log_state(name,t,live,state,deferredFrom=original.isoformat())
        return state

def recovery_first(t,live):
    import preflight_recovery as recovery
    try:state=recovery.recover(t,live,ROOT,api,gh,REPO)
    except Exception as exc:state='error:'+read_error(exc)
    if state not in ('outside','none','reserved','not_drift'):
        log_state(recovery.PRE,t,live,state,reason='main_changed')
    return state in ('requested','dispatch_uncertain','busy','changed','eligible')

def main(live=False):
    with (ROOT/'process.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        now=dt.datetime.now(ZONE)
        import support
        if live and guard_pause.check(ROOT):
            log_state('guard',now,live,'paused')
            return
        name=support.slot(now)
        try:
            if name in (support.SOURCE,support.CLASS) and recovery_first(now,live):
                state='busy'
            else:
                state=support.run(now,live,ROOT,api,gh,REPO) if name else check(now,live,ROOT)
            if name==support.CLASS and state in ('recent','reserved'):
                name=support.SOURCE
                state=support.run(now,live,ROOT,api,gh,REPO,overdue=True)
            if not name and state in ('reserved','already_attempted') and 9<=now.hour<14:
                if 32<=now.minute<37 and recovery_first(now,live):return
                name=support.SOURCE
                state=support.run(now,live,ROOT,api,gh,REPO,after_daily=True)
                if state in ('recent','reserved','failed_recently') and 32<=now.minute<57:
                    if state=='failed_recently':log_state(name,now,live,state)
                    name=support.CLASS
                    state=support.run(now,live,ROOT,api,gh,REPO,after_daily=True,classification=True)
        except Exception as exc: state='error:'+read_error(exc)
        log_state(name,now,live,state)
        if state.startswith('error') or state in ('dispatch_uncertain','disabled','review_contract','incomplete'):sys.exit(1)
    return name or "daily.yml",str(state)
