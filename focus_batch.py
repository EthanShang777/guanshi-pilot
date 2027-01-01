"""Independent source discovery for remaining gaps, within the single classifier lease."""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from threading import Lock
import time
from urllib.parse import quote, urljoin, urlsplit

import classification_worker as w
from profile_evidence import LEGAL, KR, PE
from recent_company import safe_lead

STRATEGIES = ('portfolio','financing','product','disclosure','project','pedaily')
GROUPS = ('discover','reuse','special')
DIGEST = 'a8864da56ed0365d696872b2045c3ea3885af4036578c036393961446b84cc56'


@lru_cache(None)
def cohorts():
    raw=Path(__file__).with_name('focus-cohorts.json').read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError('Unexpected focus cohort revision')
    return json.loads(raw)


def promote(order, slots, lanes, rows, route, tasks, pending):
    # Only first checks or a real new source may displace a flexible task.
    focus={k for ids in cohorts().values() for k in ids}
    def priority(k):
        return (k in focus and min(rows[k])<3 and
                (route[k] not in ('empty','name') or
                 (tasks[k]['status']=='queued' and not tasks[k].get('attempts'))))
    positions=[i for i in slots if lanes[order[i]]!='maintenance' and order[i] not in pending]
    ranked=sorted((order[i] for i in positions),key=lambda k:not priority(k))
    for i,k in zip(positions,ranked):
        order[i]=k


def safe(k, task, *sources):
    result=task.get('result') or {}
    company=task.get('company') or {}
    return (task.get('active') and company.get('companyId')==company.get('id')==k
            and task.get('status') in ('queued','evidence_gap','rule_unmatched','fetch_error')
            and not any(task.get(f) for f in ('profileHolds','quarantinedClassifications','lastVerified','requeueReason'))
            and not (result.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
            and all(x.get('companyId',k)==k and x.get('id',k)==k and x.get('name',company['name'])==company['name']
                    and x.get('status') not in ('identity_conflict','source_conflict')
                    and not any(x.get(f) for f in ('identityWarning','identityCandidates','legalCandidates',
                                                   'namesakes','redirect','usingLastVerified'))
                    for x in (company,result,*sources)))


def plan(state, inventory, coverage, held, limit=400):
    prior=state.get('focusDiscovery',{})
    history=prior.get('checked',{})
    last=prior.get('last',{})
    start=prior.get('round',0)%len(STRATEGIES)
    skip=set(held)|set(state.get('primaryReviewPending',()))|set(state.get('deferredPublication',{}))
    rows=coverage['rows']
    buckets={g:[] for g in GROUPS}
    for g,ids in cohorts().items():
        for i,k in enumerate(ids):
            if (k in skip or k not in inventory or k not in rows or min(rows[k])==3 or
                    (g!='special' and rows[k][2]==3) or
                    not safe(k,state['companies'].get(k,{}),inventory[k])):
                continue
            checked=history.get(k,[])
            remaining=[s for s in STRATEGIES[start:]+STRATEGIES[:start] if s not in checked]
            if remaining:
                buckets[g].append((len(checked),last.get(k,0),i,k,remaining[0]))
    # Complete a first sweep before revisiting a company under a different query.
    pools={g:deque(sorted(v)) for g,v in buckets.items()}
    result={}
    pattern=('discover',)*6+('reuse',)*2+('special',)*2
    for i in range(limit):
        candidates=[g for g,q in pools.items() if q]
        if not candidates:
            break
        g=min(candidates,key=lambda n:(pools[n][0][:2],n!=pattern[i%10]))
        _,_,_,k,method=pools[g].popleft()
        result[k]=[g,method]
    return result,sum(map(len,pools.values()))


def question(row,method):
    name=row['name']
    legal=row.get('registeredName') or name
    def clean(x):
        return re.sub(r'[^一-龥A-Za-z0-9（）()· -]','',x)[:60].strip()
    investors=[clean(p[0]) for e in row.get('events',[]) if len(e)>4 for p in e[4]
               if len(p)>1 and p[1].startswith('institution.html?id=') and re.search('资本|创投|基金|投资',p[0])]
    brand=clean(name)
    subject='"'+clean(legal)+'"'
    if method in ('project','pedaily'):
        host='pitchhub.36kr.com' if method=='project' else 'pedaily.cn'
        return '"'+(brand if len(brand)>=3 else clean(legal))+'" site:'+host
    if method=='portfolio':
        return '"'+brand+'" '+next(iter(investors),'投资机构')+' 投资案例'
    if method=='financing':
        return '"'+brand+'" 融资 主要产品'
    if method=='product':
        return subject+' 产品介绍'
    return subject+' 主营业务 公告'


def documents(row, pages):
    from site_references import PUBLISHERS
    from business_queue import listing_only
    legal=row.get('registeredName') or row['name']
    # A subject-bound project page is more useful than a roundup.
    for title,url,context,_ in sorted(pages,key=lambda p:not (KR.fullmatch(p[1]) or PE.fullmatch(p[1]))):
        if not url.startswith('https://') or safe_lead(url)!=url or '?' in url or listing_only(url):
            continue
        parts=urlsplit(url)
        if (parts.path.strip('/') and any(parts.hostname==h or parts.hostname.endswith('.'+h) for h in PUBLISHERS)
                and (legal in title+context or (len(row['name'])>=3 and row['name'] in title))):
            yield url


def search(plan, rows, paused, until):
    from site_search import ENGINES,fetch
    engines=('japan','naver','brave','mojeek','yahoo')
    # Protect scarce productive requests. Secondary indexes work from
    # the other end and stop early when readable results have no leads.
    def priority(k):
        owner=rows[k].get('registeredName') or rows[k]['name']
        return not LEGAL.fullmatch(owner)
    todo=deque(sorted((k for k in plan if k in rows),key=priority))
    lock=Lock()
    audit={}
    def lane(engine):
        if urlsplit(ENGINES[engine]).hostname in paused:
            return
        unreadable=misses=0
        while time.monotonic()<until:
            with lock:
                if not todo:
                    return
                k=todo.popleft() if engine=='japan' else todo.pop()
            method=plan[k][1]
            query=question(rows[k],method)
            start=time.monotonic()
            try:
                hit=fetch(query,engine,ENGINES[engine]+quote(query))
            except (ValueError,OSError,subprocess.TimeoutExpired):
                hit=dict(status='error',pages=[])
            status=hit['status']
            urls=list(dict.fromkeys(documents(rows[k],hit['pages'])))[:3]
            with lock:
                audit[k]=dict(index=engine,status=status,strategy=method,urls=urls)
            unreadable=0 if hit['pages'] else unreadable+1
            misses=0 if urls else misses+1
            if engine!='japan' and misses>=12:
                break
            if status in ('403','429','202','302','challenge') or unreadable>=4:
                break
            time.sleep(max(0,1.6+start-time.monotonic()))
    with ThreadPoolExecutor(len(engines)) as pool:
        list(pool.map(lane,engines))
    return audit


def run(plan, inventory, legal, fetcher, paused, budget=215):
    deadline=time.monotonic()+budget
    def shard(prefix):
        try:
            return fetcher.json(urljoin(w.DEFAULT_BASE,'records/company-'+prefix+'.json'))
        except w.FetchError:
            return {}
    rows={}
    with ThreadPoolExecutor(5) as pool:
        for data in pool.map(shard,sorted({k[:2] for k in plan})):
            for k,r in data.items():
                if k not in plan:
                    continue
                owner=r.get('registeredName') or r.get('name') or ''
                if (r.get('name')==inventory[k]['name'] and r.get('id',k)==k and not r.get('redirect')
                        and legal.get(k,owner)==owner and inventory[k].get('registeredName') in (None,'',owner)
                        and not any(r.get(f) for f in ('namesakes','identityCandidates','legalCandidates','identityWarning'))
                        and (r.get('classification') or {}).get('status') not in ('identity_conflict','source_conflict')
                        and (LEGAL.fullmatch(owner) or (len(owner)>=4 and re.fullmatch('[A-Za-z0-9 .,()-]+',owner)))):
                    rows[k]=r
    return search(plan,rows,paused,deadline),rows


def record(state, inventory, coverage, batch, more, results, attempted, output):
    audit,rows=results
    progress=state.setdefault('focusDiscovery',dict(round=0,checked={}))
    history=progress['checked']
    for k,item in audit.items():
        # HTTP failures and challenges are not checks of the company.
        if item['status'] in ('ok','empty'):
            history.setdefault(k,[]).append(item['strategy'])
    progress['round']+=1
    # Unavailable shards/owners do not spend a query. Move them behind fresh IDs.
    progress.setdefault('last',{}).update(dict.fromkeys(batch,progress['round']))
    counts=Counter(u for a in audit.values() for u in a['urls'])
    links={}
    for k,item in audit.items():
        task=state['companies'][k]
        row=rows[k]
        owner=row.get('registeredName') or row['name']
        if (coverage['rows'][k]!=[3,3,0] or not LEGAL.fullmatch(owner)
                or task['company'].get('registeredName') not in (None,'',owner)
                or not safe(k,task,inventory[k],row,row.get('classification') or {})):
            continue
        for url in item['urls']:
            if counts[url]==1 and not any(url in state.get(f,{}) for f in ('profileChecks','subsectorChecks')):
                links[k]=url
                break
    report=dict(run=coverage['run'],revision=DIGEST,round=progress['round'],selected=batch,
                boundRows=len(rows),queries=audit,more=more,
                productOverlap={g:sorted(set(attempted)&set(ids)) for g,ids in cohorts().items()},
                nextStrategy=STRATEGIES[progress['round']%len(STRATEGIES)],
                remainingQueries=sum(len(STRATEGIES)-len(history.get(k,[])) for k in batch)+more)
    w.atomic_json(output/'focus-batch.json',report)
    print('Focus batch',len(batch),len(rows),len(audit),len(links),report['nextStrategy'],flush=True)
    return links
