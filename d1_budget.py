"""One account-wide D1 observation per short job window. No SQL, no external writes."""
from datetime import datetime, timezone
from http.client import HTTPException
import json
import os
from pathlib import Path
import time
import urllib.request

# Conservative operational targets, not an assertion about the account plan.
LIMIT = (5_000_000, 100_000)
RESERVE = (1_000_000, 20_000)
# Allow for a further full snapshot and derived facts before admitting optional work.
HEADROOM = (250_000, 5_000)
QUERY = """query Usage($account: string!, $day: Date!) {
  viewer { accounts(filter:{accountTag:$account}) {
    d1AnalyticsAdaptiveGroups(limit:1,filter:{date_geq:$day,date_leq:$day}) {
      sum { rowsRead rowsWritten }
    }
  } }
}"""


def observe(account, token, day):
    body = json.dumps({'query':QUERY, 'variables':{'account':account,'day':day}}).encode()
    req = urllib.request.Request('https://api.cloudflare.com/client/v4/graphql', body,
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.urlopen(req, timeout=6) as response:
        result = json.load(response)
    if result.get('errors'):
        raise ValueError('analytics unavailable')
    account_data, = result['data']['viewer']['accounts']
    # Missing groups, incomplete counters and permission errors are not zero usage.
    group, = account_data['d1AnalyticsAdaptiveGroups']
    counts = [group['sum'][key] for key in ('rowsRead','rowsWritten')]
    if any(type(v) is not int or v < 0 for v in counts):
        raise ValueError('invalid metrics')
    return counts


def report(message, warning=False):
    print(('::warning::' if warning else '')+'D1 budget '+message,flush=True)
    if path := os.getenv('GITHUB_STEP_SUMMARY'):
        try:
            with Path(path).open('a') as output:
                print('- D1 budget '+message,file=output)
        except OSError:
            pass


def job_file():
    env = os.environ
    if (env.get('GITHUB_ACTIONS') != 'true' or not env.get('RUNNER_TEMP')
            or env.get('ACCOUNT') in (None,'','offline','offline-test')
            or not env.get('CF_TOKEN') or not env.get('GITHUB_RUN_ID','').isdigit()):
        return None
    return Path(env['RUNNER_TEMP']) / ('d1-usage-'+env['GITHUB_RUN_ID']+'-'+env.get('GITHUB_RUN_ATTEMPT','1')+'.json')


def read(path, now):
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    try:
        value = json.loads(path.read_bytes())
        if (value['day']==day and value['account']==os.environ['ACCOUNT']
                and type(value['at']) in (int,float) and 0 <= now-value['at']):
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return dict(day=day,account=os.environ['ACCOUNT'],at=0,used=None,local=[0,0])


def save(path, value):
    try:
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(value))
        tmp.replace(path)
    except OSError:
        report('job counters unavailable',True)


def before(optional=False):
    path = job_file()
    if not path:
        return
    now=time.time()
    state=read(path,now)
    if state.get('exhausted'):
        raise RuntimeError('D1 daily quota already exhausted in this job')
    if now-state['at']>=300:
        try:
            counts=observe(state['account'],os.environ['CF_TOKEN'],state['day'])
        except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,HTTPException):
            counts=None
        # Keep the latest known lower bound when Analytics lags or fails.
        known=state['used']
        if counts is not None:
            state['used']=[max(v,(known or [0,0])[i]) for i,v in enumerate(counts)]
        state.update(at=now,unknown=counts is None)
        save(path,state)
        if counts is None:
            report(state['day']+' UTC account usage unknown, check Account Analytics Read',True)
        else:
            report(f"{state['day']} UTC account estimate {counts[0]} reads, {counts[1]} writes")
    used=state['used'] or state['local']
    if any(used[i]+(HEADROOM[i] if optional else 0) >= LIMIT[i]-RESERVE[i] for i in range(2)):
        report('reserve reached, prioritizing daily and historical acceptance',True)
        if optional:
            raise RuntimeError('D1 reserve: discretionary work deferred before database access')


def record(usage=None, exhausted=False):
    path=job_file()
    if not path:
        return
    now=time.time()
    state=read(path,now)
    if exhausted:
        state['exhausted']=True
        report('daily limit reported by D1, no retry before 00:00 UTC',True)
    if usage:
        if usage.get('queries_without_complete_metrics'):
            state['incomplete']=True
        for i,key in enumerate(('rows_read','rows_written')):
            rows=usage.get(key,0)
            state['local'][i]+=rows
            if state['used'] is not None:
                state['used'][i]+=rows
        if any((state['used'] or state['local'])[i]>=LIMIT[i]-RESERVE[i] for i in range(2)):
            report('observed usage inside reserve',True)
        report(f"job total {state['local'][0]} reads, {state['local'][1]} writes"
               + (' (incomplete)' if state.get('incomplete') else ''))
    save(path,state)


def check_errors(obj):
    errors=obj.get('errors') or []
    for err in errors:
        if not isinstance(err,dict):
            continue
        text=str(err.get('message','')).lower()
        if 'daily' in text and any(word in text for word in ('limit','quota','exceeded')):
            record(exhausted=True)
            raise RuntimeError('D1 daily quota exceeded')
        if str(err.get('code'))=='7500':
            raise RuntimeError('D1 7500: query rejected, no automatic retry')
