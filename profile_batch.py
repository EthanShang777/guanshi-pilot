"""Combined read-only discovery and a single serialized checkpoint/publication."""
import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin

import classification_worker as w
import profile_quality as quality
import profile_subsectors as levels
import profile_sources as evidence
from classification_checkpoint import checkpoint
from company_classification import classification_catalog
from company_names import reviewed_names
from profile_evidence import LEGAL, PE, KR, read_archive, references, direct_page, resolve

LOCK = Path('classification-reviews/49186550839.lock.json')
DATA = Path('company-classifications.json')
TAG = 'review49186550839'


def read(p):
    return json.loads(p.read_bytes())


def protected(state):
    mark = state.get(TAG,{})
    # Exhausting retries is not proof of publication.
    if mark.get('acceptedRun'):
        return set()
    return set(read(LOCK)['companies'])


def portfolio_projects(archive, sources, inventory, state):
    """Reverse the already validated investor captures, for discovery only.

    links_for has checked the unique legal owner and URL. Require
    the same project and brand in the exact company-ID capture. Never send a
    registry link, institution landing page or inferred ownership downstream.
    """
    projects = {}
    forbidden = set(state.get('deferredPublication', {}))
    for key, (legal, url) in sources.items():
        if key in forbidden or not PE.fullmatch(url) or not LEGAL.fullmatch(legal):
            continue
        label = inventory[key]['name']
        matches = [r for r in archive.get(key, ()) if r.get('provider') == 'pedaily'
                   and r.get('url') == url]
        if not matches or any(r.get('brand') != label for r in matches):
            continue
        task = state.get('companies', {}).get(key, {})
        if (task.get('quarantinedClassifications') or task.get('profileHolds')
                or any(x.get('status') in ('identity_conflict', 'source_conflict') or
                       any(x.get(f) for f in ('identityCandidates','identityWarning','namesakes',
                                              'legalCandidates','redirect'))
                       for x in (inventory[key],task,task.get('company') or {},task.get('result') or {}))):
            continue
        if any(url in state.get(field, {}) for field in ('profileChecks','subsectorChecks')):
            continue
        projects[key] = (label, legal, url)
    return projects


def decide_profiles(inventory, alias_rows, state, prior, folder, fetcher, now, limit, level_sources=None, discovery=None):
    aliases = {r[0]:r[2] for r in alias_rows}
    if set(inventory) != set(aliases) or len(aliases)!=len(alias_rows) or any(
            inventory[r[0]]['name'] != r[1] for r in alias_rows):
        raise w.InventoryError('Company and alias indexes differ. Retry a consistent snapshot.')
    if not all((folder/n).is_dir() for n in ('observations','qcc-candidates')):
        raise w.InventoryError('Incomplete evidence checkout')
    manual = reviewed_names()
    frozen = protected(state)
    old = prior.get('profileDecisions',{})
    # A local decision can be saved for days while the history snapshot is frozen.
    # Recheck it against the authoritative public ID, spelling and alias registry.
    targets = {k:old.get(k,{}).get('legal',v['name']) for k,v in inventory.items()
               if k not in frozen and (k not in manual or v['rootId']=='unknown')}
    targets = {k:v for k,v in targets.items() if LEGAL.fullmatch(v) and
               inventory[k]['name'] in {v,old.get(k,{}).get('name')}}
    names=levels.targets(inventory,manual,aliases,old,frozen) if level_sources is not None else {}
    all_targets={**names,**targets}
    events, all_links = references(Path('historical-financing'), all_targets)
    archive, owners = read_archive(folder,all_targets,events)
    if level_sources is not None:
        level_sources.update(levels.links_for(names,archive,owners,all_links,manual))
    if discovery is not None:
        discovery['legal']=names
        discovery['projects']=portfolio_projects(archive,level_sources,inventory,state)
        discovery['added']=evidence.expand(discovery['directory'],names,owners,all_links,level_sources)
    records=defaultdict(list,{k:v for k,v in archive.items() if k in targets})
    links={k:v for k,v in all_links.items() if k in targets}
    initial, _ = resolve(inventory,aliases,manual,frozen,records,owners,links,old)
    saved = state.setdefault('profileChecks',{})
    available = defaultdict(set)
    for k, rows in records.items():
        available[k].update(row['url'] for row in rows if PE.fullmatch(row['url']))
    for k, urls in links.items():
        available[k].update(urls)
    # Discovery links are leads only. They must never count as transaction anchors.
    for key,(legal,url) in (level_sources or {}).items():
        if key in targets and inventory[key]['rootId']=='unknown' and legal==targets[key]:
            available[key].add(url)
    pending = []
    for k, urls in available.items():
        for url in urls:
            cache = saved.get(url,{})
            if cache.get('id')==k and cache.get('legal')==targets[k] and w.date_value(cache.get('next'))>now:
                continue
            done = initial.get(k,{})
            if not KR.fullmatch(url) and done.get('name') and (inventory[k]['rootId']!='unknown' or done.get('root')):
                continue
            pending.append((bool(cache),inventory[k]['rootId']!='unknown',not bool(KR.fullmatch(url)),k,url))
    # Limit contact with a single publisher. A failed page cannot replace a decision.
    start=time.monotonic()
    attempted, failures = 0,0
    missing=set(state.get('recentProfileGaps',[]))
    projects=(discovery or {}).get('projects',{})
    def priority(item):
        key,url=item[3:]
        new_project=(key in projects and projects[key][2]==url and inventory[key]['rootId']=='unknown')
        return (key not in missing,key not in state.get('recentFinancing',[]),not new_project,*item)
    for _,_,_,k,url in sorted(pending,key=priority)[:limit]:
        if time.monotonic()-start > (25 if limit<10 else 100):
            break
        attempted+=1
        try:
            fact = direct_page(targets[k], url, fetcher.page(url,now))
        except w.FetchError:
            fact=None
            failures+=1
        if not fact and saved.get(url,{}).get('id')==k and saved[url].get('fact'):
            saved[url]['next']=w.iso(now+timedelta(days=1))
        else:
            saved[url]=dict(id=k,legal=targets[k],fact=fact,next=w.iso(now+timedelta(days=30 if fact else 3)))
    leads={}
    for url,cache in sorted(saved.items()):
        k=cache['id']
        if (k in targets and targets[k]==cache['legal'] and url in available[k]
                and cache.get('fact')):
            fact=cache['fact']
            records[k].append(fact)
            if fact.get('website'):
                try:
                    leads[k]=w.source_document(fact['website'])
                except w.FetchError:
                    continue
    proposed, holds=resolve(inventory,aliases,manual,frozen,records,owners,links,old)
    decisions=deepcopy(old)
    for k,d in proposed.items():
        if k in old:
            # An existing decision stays immutable on later disagreement.
            if any(old[k].get(f) and d.get(f) and old[k][f]!=d[f] for f in ('legal','name','root')):
                holds['priorConflict']=holds.get('priorConflict',0)+1
                continue
            if not any(d.get(f) and not old[k].get(f) for f in ('name','root')):
                continue
            d={**old[k],**d,'proof':old[k]['proof']+[x for x in d['proof'] if x not in old[k]['proof']]}
        decisions[k]=d
    before=state.get('profileProgress',{})
    sets={field:sorted(k for k,d in decisions.items() if d.get(field)) for field in ('name','root')}
    state['profileProgress']=sets
    state['profileDecisions']=decisions
    live_names={k for k,row in inventory.items() if (
        (manual.get(k,{}).get('name')==row['name']) or
        (old.get(k,{}).get('name')==row['name'] and old[k]['legal'] in aliases[k]))}
    summary={'eligibleLegalNames':len(targets),'archiveMatches':len(records),'reasons':holds,
             'directAttempts':attempted,'directFetchErrors':failures,'directLeads':len(leads),
             'sourceSeconds':round(time.monotonic()-start,2),'pendingDirect':len(pending)-attempted,
             'remainingPrimaryLive':sum(v['rootId']=='unknown' for v in inventory.values()),
             'remainingNamesLive':len(inventory)-len(live_names),
             'bothMissingLive':sum(v['rootId']=='unknown' and k not in live_names for k,v in inventory.items())}
    for field,ids in sets.items():
        summary[field]={'approved':len(ids),'newVsCheckpoint':len(set(ids)-set(before.get(field,[]))),
                        'newVsMain':sum(not old.get(k,{}).get(field) for k in ids)}
    return decisions,leads,summary


def coverage_snapshot(fetch, inventory, recent):
    """Use only a complete, single-release receipt as a scheduling hint."""
    def load(name):
        return fetch(urljoin(w.DEFAULT_BASE,'records/'+name+'.json'))
    try:
        if not recent or not str(recent.get('run','')).isdigit() or recent.get('linkageErrors')!=0:
            return
        anchor=load('company-coverage')
        receipt=load('publication-coverage')
        rows=receipt['rows']
        if (anchor.get('publicationGuard')!=1 or anchor['run']!=recent['run']
                or receipt['run']!=anchor['run'] or len(rows)!=anchor['companies']
                or rows.keys()!=inventory.keys()
                or any(not isinstance(row,list) or len(row)!=3 or
                       any(type(item) is not int or not 0<=item<=3 for item in row)
                       for row in rows.values())
                or anchor!=load('company-coverage')):
            return
        return {'run':anchor['run'],'rows':rows}
    except (w.FetchError,OSError,ValueError,KeyError,TypeError,AttributeError):
        return


def untried_official_site(key,company,task,url):
    """An unbound third-party page is not an entity dispute. Require a new host."""
    from daily_profile import identity_conflict
    from website_index import host
    result=task.get('result') or {}
    pages=result.get('sourceAssessments') or []
    domain=host(url).removeprefix('www.') if isinstance(url,str) else ''
    if (not domain or not pages or task.get('status')!='identity_conflict'
            or result.get('status')!='identity_conflict' or result.get('companyId')!=key
            or result.get('name')!=company.get('name') or result.get('products') or result.get('evidence')
            or identity_conflict(dict(classification=result)) or company.get('identityWarning')
            or (result.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')!=0
            or any(a.get('companyId')!=key or a.get('kind') not in ('third_party','unresolved','regulatory')
                   or a.get('ownerQuote') for a in pages)):
        return False
    seen=[a.get('url') for a in pages+result.get('fetchErrors',[])]
    try:
        return all(isinstance(u,str) and w.urlsplit(u).hostname and
                   w.urlsplit(u).hostname.rstrip('.').removeprefix('www.')!=domain for u in seen)
    except ValueError:
        return False


def homepage_leads(fetch, receipt, inventory, state, now, frozen, leads, *, business_sites=None):
    """Use a verified homepage only as a URL to check again, never as product evidence."""
    from website_index import home, keyhash, allowed
    if not receipt:
        return {}
    run=receipt['run']
    def load(name):
        return fetch(urljoin(w.DEFAULT_BASE,'records/'+name+'.json'))
    try:
        marker=load('website-progress')
        shards=['website-'+h for h in '0123456789abcdef']
        if marker['run']!=run or marker['shards']!=[name+'.json' for name in shards]:
            return {}
        facts={}
        for name in shards:
            data=load(name)
            if (data['run']!=run or not isinstance(data['facts'],dict)
                    or any(k not in inventory or k[0]!=name[-1] for k in data['facts'])):
                return {}
            facts.update(data['facts'])
        if (len(facts)!=marker['verified'] or load('company-coverage')['run']!=run
                or marker!=load('website-progress')):
            return {}
        counts=Counter(home(f.get('url','')).removeprefix('https://').removeprefix('www.')
                       for f in facts.values())
        found={}
        originals={}
        held=set(state.get('deferredPublication',{})) | set(frozen)
        for key,fact in facts.items():
            task=state['companies'].get(key,{})
            co=inventory[key]
            url=fact.get('url','')
            # Retain the public source revision separately. This cannot change
            # product task dates, requeue failed work or approve a statement.
            if (business_sites is not None and key not in held and receipt['rows'][key]==[3,3,0]
                    and fact.get('basis')=='legal_owner' and fact.get('name')==co.get('name')
                    and fact.get('source')==url and url.startswith('https://') and home(url)==url
                    and counts[url.removeprefix('https://').removeprefix('www.')]==1
                    and re.fullmatch('[0-9a-f]{64}',fact.get('digest',''))
                    and re.fullmatch('[0-9a-f]{20}',fact.get('identity',''))):
                originals[key]=fact
            if (key in leads or key in held or receipt['rows'][key]==[3,3,3]
                    or not task.get('active') or task.get('lastVerified') or task.get('quarantinedClassifications')
                    or (task.get('status') not in ('queued','rule_unmatched','fetch_error','evidence_gap')
                        and not untried_official_site(key,co,task,url))
                    or task.get('requeueReason') or w.date_value(task.get('nextCheckAt'))>now
                    or not allowed(co) or co.get('companyId')!=key or co.get('id')!=key
                    or not re.fullmatch('[0-9a-f]{20}',fact.get('identity',''))
                    or (co.get('registeredName') and keyhash(co)!=fact['identity'])
                    or not url or home(url)!=url
                    or counts[url.removeprefix('https://').removeprefix('www.')]!=1):
                continue
            try:
                found[key]=(w.source_document(url),fact['identity'])
            except w.FetchError:
                continue
        if business_sites is not None:
            business_sites.update(originals)
        return found
    except (w.FetchError,OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):
        return {}


# Official navigation may require more hops than the worker's discovery budget.
# Use the detail URL only as a fresh source, never as a stored site or ownership proof.
REVIEWED_DETAIL_LEADS = {
    '58dd55ce7b840a87eef5394d': ('恒为科技', '恒为科技（上海）股份有限公司',
                                 'https://embedway.com/', 'https://www.embedway.com/product/detail/417'),
}


def homepage_profile(key,source,company,lead):
    from website_index import allowed, keyhash
    url,expected=lead
    # The compact inventory can omit the legal name. The canonical profile
    # must bind the exact owner used when the site was originally verified.
    legal=source.get('registeredName')
    if (not allowed(source) or source.get('name')!=company.get('name')
            or source.get('id',key)!=key or keyhash(source)!=expected
            or (company.get('registeredName') and company['registeredName']!=legal)
            or (keyhash(company)!=expected and not LEGAL.fullmatch(legal or ''))
            or any(source.get(f) for f in ('websiteUrl','officialWebsite','website'))):
        return source
    detail=REVIEWED_DETAIL_LEADS.get(key)
    if (detail and detail[:3]==(company['name'],legal,url)
            and company.get('id')==company.get('companyId')==key and source.get('companyId',key)==key
            and (source.get('classification') or {}).get('companyId',key)==key and allowed(company)):
        url=w.source_document(detail[3])
    return dict(source,websiteUrl=url)


def gap_rank(row):
    industry,company,business=row
    missing=sum(x!=3 for x in row)
    if missing==1:
        return 0 if industry<3 else 1
    if company==3 and industry<3:
        return 2
    return 3 if missing else 4


def order_by_coverage(queue, state, now, rows, source_rank, sample):
    """Keep original slots for recent financing, holds and a comparison group."""
    protected_ids=set(state.get('recentFinancing',())) | set(state.get('deferredPublication',{}))
    slots=defaultdict(list)
    ordered=list(queue)
    for i,key in enumerate(ordered):
        t=state['companies'][key]
        rank=source_rank(key)
        # Coverage also matters within a due cohort of unverified listings.
        # A placeholder queued after a rule change is not an identity result.
        # Never use it as a lead, or move prior approvals or active conflicts.
        result=t.get('result') or {}
        unverified=(t['status']=='queued' and not t.get('lastVerified') and
                    ((not t.get('attempts') and not result) or
                     (result.get('status')=='queued' and result.get('companyId')==key
                      and not result.get('products') and not result.get('diagnostics'))))
        if (key in protected_ids or (rank==2 and not unverified) or t.get('requeueReason')
                or t.get('quarantinedClassifications') or t.get('company',{}).get('identityCandidates')):
            continue
        due=w.date_value(t.get('nextCheckAt'))
        if due>now:
            continue
        # Do not move a task across due days, statuses or source quality.
        slots[(due.date().isoformat(),t['status'],rank,bool(t.get('attempts')))].append(i)
    for group,positions in slots.items():
        if len(positions)<5:
            continue
        ids=[ordered[i] for i in positions]
        # Stable assignment independent of missing fields. Only intervention
        # slots change. The original order can still win.
        controls=set(sorted(ids,key=lambda k:sha256(('coverage-v1/'+k).encode()).digest())[:len(ids)//5])
        target=[i for i in positions if ordered[i] not in controls]
        sorted_ids=sorted((ordered[i] for i in target),key=lambda k:gap_rank(rows[k]))
        for i,key in zip(target,sorted_ids,strict=True):
            ordered[i]=key
        for key in ids:
            sample[key]=['original' if key in controls else 'prioritized',rows[key],*group]
    return deque(ordered)


def prioritize_due_singles(order, spare, current, pending, rows, sample, rank, due):
    """Trade unused website slots only. Keep all comparison and reserved positions."""
    def movable(k):
        t=current[k]
        return (sample.get(k, [None])[0]=='prioritized' and k not in pending
                and not t.get('requeueReason') and not t.get('lastVerified')
                and not t.get('quarantinedClassifications')
                and not t['company'].get('identityCandidates'))
    # A previous link is only a scheduling hint. An overdue task must still
    # use the normal fetch, entity matching, evidence and publication checks.
    candidates=(i for i,k in enumerate(order)
                if k in due and current[k]['status'] in ('evidence_gap','rule_unmatched','fetch_error')
                and movable(k) and rows[k].count(3)==2 and rank(k)<2)
    for i in spare:
        k=order[i]
        if not (movable(k) and rank(k)==2 and rows[k].count(3)!=2):
            continue
        other=next((j for j in candidates if j>i),None)
        if other is None:
            break
        order[i],order[other]=order[other],order[i]


def order_primary_leads(order,state,now,evaluation,leads):
    """Only reorder queued primary tasks inside their own equal-priority slots."""
    primary=set(state.get('primaryReviewPending',()))
    fixed=set(leads)|set(state.get('recentFinancing',()))|set(state.get('deferredPublication',{}))
    signals=state['productSignals']
    positions=defaultdict(list)
    for i,k in enumerate(order):
        group=evaluation.get(k,[])
        if k not in primary or k in fixed or not group or group[0]!='prioritized':
            continue
        t=state['companies'][k]
        c=t['company']
        result=t.get('result') or {}
        if (t['status']!='queued' or t.get('lastVerified')
                or (result and (result.get('status')!='queued' or result.get('companyId')!=k
                                or result.get('products') or result.get('diagnostics')))
                or t.get('quarantinedClassifications') or t.get('requeueReason')
                or any(c.get(f) for f in ('identityCandidates','legalCandidates','namesakes','redirect'))):
            continue
        positions[(*group[2:],w.priority_company(c),tuple(group[1]))].append(i)
    def available(k):
        signal=signals.get(k)
        return bool(signal and signal[0] and signal[0]==state['companies'][k]['company'].get('inputSourceHash')
                    and signal[1]>w.iso(now))
    for slots in positions.values():
        ranked=sorted((order[i] for i in slots),key=lambda k:not available(k))
        for i,k in zip(slots,ranked,strict=True):
            order[i]=k


def select(state, now, limit, leads, *, coverage=None, sample=None):
    """Interleave double gaps, official leads, priority and overdue work."""
    frozen=protected(state)
    current=state['companies']
    order=w.choose_tasks(state,now,len(current))
    buckets=defaultdict(deque)
    primary_pending=set(state.get("primaryReviewPending",[]))
    for k in order:
        if k in frozen:
            continue
        task=current[k]
        c=task['company']
        if k in leads or (task.get('quarantinedClassifications') and not task.get('lastVerified')):
            bucket='lead'
        elif task['status']!='queued':
            bucket='due'
        elif c['rootId']=='unknown' or k in primary_pending:
            bucket='gap'
        elif w.priority_company(c):
            bucket='priority'
        else:
            bucket='other'
        buckets[bucket].append(k)
    # New explicit website leads should not wait behind old quarantines.
    buckets['lead']=deque(sorted(buckets['lead'],key=lambda k:k not in leads))
    # Rank only already-due tasks, preserving the dedicated website
    # lane. A saved link is a scheduling hint, never proof or a new input URL.
    from business_queue import listing_only
    from recent_company import safe_lead
    known=state.get('businessQueue',{}).get('seenLinks',{})
    def source_rank(k):
        task=current[k]
        if task['status']=='identity_conflict' or task['company'].get('identityCandidates'):
            return 2
        if any(safe_lead(u) and not listing_only(u) for u in task['company'].get('seedSourceUrls',[])):
            return 0
        return 1 if known.get(k) else 2
    evaluation={}
    for key in ('gap','priority','other','due'):
        buckets[key]=deque(sorted(buckets[key],key=lambda k:(
            source_rank(k), key!='due' and bool(current[k].get('attempts')))))
        if coverage:
            buckets[key]=order_by_coverage(buckets[key],state,now,coverage['rows'],source_rank,
                                           evaluation)
    pattern=('lead','gap','priority','other','gap','due','priority','other','lead','gap')
    chosen=[]
    # Use the same order for a short trial and for a full cloud batch.
    due=set(buckets['due']) if coverage and buckets['other'] and limit else set()
    spare=[]
    for i in range(len(order) if due else limit):
        bucket=next((b for b in (pattern[i%10],'lead','priority','gap','other','due') if buckets[b]),None)
        if not bucket:
            break
        if pattern[i%len(pattern)]=='lead' and bucket=='other':
            spare.append(i)
        chosen.append(buckets[bucket].popleft())
    if due and spare:
        prioritize_due_singles(chosen,spare,current,primary_pending,coverage['rows'],evaluation,source_rank,due)
    if sample is not None:
        sample.update(evaluation)
    return chosen[:limit]


# Only flexible, already due slots participate. Interleave the proportions
# even when the time budget cuts a batch short. Empty lanes lend their slots.
BATCH_CYCLE=('single','double','single','discovery')*4+('single','double','single','maintenance')


def heading_signals(state, legal, now):
    """Scheduling fingerprints only. No cached text or owner is published here."""
    from profile_evidence import UNAVAILABLE
    signals=defaultdict(set)
    checks=[state.get(field,{}) for field in ('profileChecks','subsectorChecks')]
    for pool in checks:
        for url,check in pool.items():
            k=check.get('id')
            fact=check.get('fact') or {}
            if not (k in legal and k in state['companies'] and check.get('legal')==legal[k]
                    and (PE.fullmatch(url) or KR.fullmatch(url)) and fact.get('provider')=='direct'
                    and fact.get('source')==fact.get('url')==url
                    and fact.get('brand')==state['companies'][k]['company']['name']
                    and re.fullmatch('[0-9a-f]{64}',fact.get('row') or '')
                    and fact.get('headline') and not UNAVAILABLE.search(fact['headline'])
                    and w.date_value(check.get('next'))>now):
                continue
            if any(url in other and (other[url].get('id')!=k or other[url].get('legal')!=legal[k]
                   or (other[url].get('fact') or {}).get('row')!=fact['row']) for other in checks):
                continue
            task=state['companies'][k]
            company=task['company']
            if levels.heading_hold(k,company.get('rootId'),company.get('originalDirection',''),legal[k],fact):
                continue
            signals[k].add(w.digest([url,fact['row'],legal[k],task.get('inputHash'),
                                     task.get('ruleVersion'),state.get('subsectorVersion')]))
    return {k:next(iter(values)) for k,values in signals.items() if len(values)==1}


def blocked_retry(result, now, urls):
    """A recent all-blocked attempt is a poor tie-breaker within a flexible lane."""
    errors=result.get('fetchErrors')
    if (result.get('status')!='fetch_error' or not errors or result.get('sourceCount')!=0
            or not result.get('checkedAt') or w.date_value(result['checkedAt'])<=now-timedelta(days=7)):
        return False
    blocked={'Excluded registry','source paused after rate limit'}
    return (all(e.get('reason') in blocked for e in errors)
            and set(urls)<={e.get('url') for e in errors})


def archived_urls(state,k,company):
    """Only a discovery hint. Never inherit publisher, quotation or verdict."""
    from business_queue import valid_fact, listing_only
    from recent_company import safe_lead
    q=state.get('businessQueue',{})
    fact=q.get('facts',{}).get(k)
    if (not fact or fact.get('method') not in ('original','research')
            or company.get('companyId')!=k or not company.get('name')
            or any(company.get(f) for f in ('identityCandidates','namesakes','legalCandidates','redirect'))
            or not valid_fact(k,company,fact)):
        return []
    url=safe_lead(fact['url'])
    return [url] if url and url.startswith('https://') and not listing_only(url) else []


def retry_product_urls(k,task):
    """Recover a bounded number of public leads from due failed rule matches."""
    from recent_company import safe_lead
    company=task['company']
    result=task.get('result') or {}
    if (task.get('status')!='rule_unmatched' or result.get('status')!='rule_unmatched'
            or result.get('companyId')!=k or company.get('companyId')!=k
            or result.get('name')!=company.get('name') or task.get('lastVerified')
            or task.get('quarantinedClassifications') or result.get('products')
            or any(company.get(f) for f in ('identityCandidates','namesakes','legalCandidates'))):
        return []
    urls=[]
    for a in result.get('sourceAssessments',[]):
        u=safe_lead(a.get('url'))
        if (u and u.startswith('https://') and '?' not in u and a.get('kind')=='official'
                and a.get('companyId')==k and a.get('sourceUrl')==u and a.get('url')==u):
            urls.append(u)
    return sorted(dict.fromkeys(urls),key=lambda u:not re.search('/(?:product|solution|platform|docs)',u,re.I))[:2]


def flexible_placeholder(key,task,prior):
    c=task['company']
    if (task.get('status')!='queued' or c.get('id')!=key or c.get('companyId')!=key
            or not c.get('name') or task.get('profileHolds') or task.get('lastVerified')
            or task.get('requeueReason') or task.get('quarantinedClassifications')
            or any(c.get(f) for f in ('identityWarning','redirect','identityCandidates','namesakes','legalCandidates'))):
        return False
    for value in (prior,task.get('result')):
        if (not value or value.get('status')!='queued' or value.get('companyId')!=key
                or value.get('name')!=c['name'] or value.get('rootId')!=c.get('rootId')
                or value.get('reason') not in ('资料或分类规则更新，等待本地规则核查。','资料或分类规则更新，等待核查')
                or any(value.get(f) for f in ('products','usingLastVerified','verifiedAt','diagnostics',
                                              'sourceAssessments','evidence','verifiedRuleVersion'))):
            return False
    return True


def pace_quarantined_rechecks(order, lanes, state, published, fixed, groups):
    """Only pace withdrawn, unpublished product attempts. Never unlock their evidence."""
    candidates=[]
    pending=set(state.get('primaryReviewPending',()))
    for i,k in enumerate(order):
        if k in lanes or k in fixed or k in pending or k in groups:
            continue
        t=state['companies'][k]
        old=published.get(k,{})
        row=t['company']
        q=t.get('quarantinedClassifications')
        if (t.get('status')=='queued' and t.get('requeueReason') and q
                and not any(t.get(v) for v in ('profileHolds','lastVerified'))
                and not any(row.get(v) for v in ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))
                and old.get('status')=='queued' and not old.get('products') and not old.get('usingLastVerified')
                and old.get('companyId')==row.get('companyId')==k and old.get('name')==row.get('name')
                and all(isinstance(x,dict) and x.get('sourceField')=='result'
                        and x.get('reason')==t['requeueReason'] for x in q)):
            candidates.append(i)
    if not candidates:
        return
    # Preserve both queues' internal order, filling unused positions if one drains.
    positions=sorted(candidates+[i for i,k in enumerate(order) if k in lanes])
    backlog=deque(order[i] for i in candidates)
    flexible=deque(order[i] for i in positions if order[i] in lanes)
    for j,i in enumerate(positions):
        order[i]=(backlog if backlog and (j%20==0 or not flexible) else flexible).popleft()


def linked_sites(state, legal, now, coverage, held=()):
    """Locate one unused, unexpired first-party lead per legal entity.
    The canonical Pages identity must match again in homepage_profile.
    No text, ownership claim or classification is transferred.
    """
    from website_index import allowed, home, keyhash
    from recent_company import safe_lead
    if not coverage or not legal:
        return {}
    blocked=set(held)|set(state.get('deferredPublication',{}))
    owners=defaultdict(set)
    candidates=defaultdict(set)
    unique=Counter(legal.values())
    for ref,(k,norm,digest,url) in evidence.directory_index(state,now).items():
        if not url or not isinstance(url,str):
            continue
        # Old directories often give a plain HTTP root. Only probe HTTPS.
        site=home('https://'+url[7:] if url.startswith('http://') else url)
        if not site:
            continue
        host=site.removeprefix('https://').removeprefix('www.').rstrip('/')
        owners[host].add(k)
        t=state['companies'].get(k,{})
        c=t.get('company') or {}
        name=legal.get(k)
        if (not name or unique[name]!=1 or evidence.normalized_name(name)!=norm
                or not LEGAL.fullmatch(name) or k in blocked or not t.get('active')
                or t.get('status')!='queued' or t.get('lastVerified')
                or t.get('quarantinedClassifications') or t.get('profileHolds') or t.get('requeueReason')
                or c.get('companyId')!=k or c.get('id')!=k or not c.get('name')
                or not allowed(c) or c.get('identityWarning') or c.get('registeredName') not in ('',None,name)
                or coverage['rows'].get(k,[3,3,3])==[3,3,3]
                or not evidence.first_party_hint(site) or safe_lead(site)!=site):
            continue
        if host in ('jd.com','mall.jd.com','tmall.com','taobao.com','1688.com','weixin.qq.com'):
            continue
        if state.get('profileSiteAttempts',{}).get(k)==w.digest([name,site]):
            continue
        records=[state[b][ref] for b in ('profileChecks','subsectorChecks') if ref in state.get(b,{})]
        if not records or any(r.get('legal')!=name or r.get('id')!=k or
                (r.get('fact') or {}).get('brand')!=c['name'] or
                (r.get('fact') or {}).get('row')!=digest or
                (r.get('fact') or {}).get('website')!=url for r in records):
            continue
        candidates[k].add((site,host,keyhash(dict(registeredName=name))))
    result={}
    for k,entries in candidates.items():
        if len(entries)==1:
            site,host,label=next(iter(entries))
            if owners[host]=={k}:
                result[k]=(site,label)
    return result


def disclosed_homepage(row,company,pages):
    """Only a unique external destination on a full-name disclosure may be probed."""
    from website_index import article_sites, allowed, home
    from recent_company import safe_lead
    name=evidence.legal_owner(row)
    k=company.get('companyId')
    if (not k or not name or row.get('registeredName')!=name or company.get('registeredName')!=name
            or row.get('name')!=company.get('name') or row.get('id',k)!=k
            or row.get('companyId',k)!=k or company.get('id')!=k
            or not allowed(row) or not allowed(company) or not pages):
        return
    sites=set()
    seen={home(u) for u in pages}
    for u,p in pages.items():
        if (p.get('sourceOwnership') or {}).get('kind')=='official':
            return
        if u not in company.get('sourceUrls',[]) or name not in (p.get('text') or ''):
            continue
        for target in article_sites(row,p):
            candidate=home(target)
            if (candidate and candidate not in seen and evidence.first_party_hint(candidate)
                    and safe_lead(candidate)==candidate):
                sites.add(candidate)
    if len(sites)==1:
        return next(iter(sites))


# Borrow capacity from speculative signal-only jobs. The shared fetcher
# still enforces the original per-host delay, deadline and access stops.
ISSUER_BUDGET = 144
# H15 receipts 52897885790 -> 52903501084: 1/30 published sites,
# 1/48 issuer routes, 0/117 other links, 0/203 without seed links.
# These are ordering hints only. Never treat a lead as ownership.
SOURCE_ORDER = ('homepage', 'bound', 'issuer', 'original', 'signal', 'link', 'heading', 'directory', 'name', 'empty')


def learn_routes(state, coverage):
    """Observe first attempts across strictly newer, guarded Pages receipts.

    These are cohort observations, not attribution. Never feed candidate
    projections, partial gains, reservations or lost records into successes.
    """
    model=state.setdefault('profileRoutingV1',dict(run='0',rates={},pending={}))
    run=str(coverage['run'])
    if not run.isdigit() or int(run)<int(model['run']):
        return dict(status='stale')
    if int(run)==int(model['run']):
        return dict(status='same',run=run)
    report=dict(status='observed',before=model['run'],run=run,compared=0,newComplete=0,excluded=0)
    changes=defaultdict(Counter)
    for key,(arm,old) in model['pending'].items():
        new=coverage['rows'].get(key)
        if new is None or any(a<b for a,b in zip(new,old)):
            report['excluded']+=1
            continue
        changes[arm].update(n=1,won=int(new==[3,3,3]))
    for arm,delta in changes.items():
        n,won=model['rates'].get(arm,[0,0])
        # Decay on new observations only, even when many releases were manual.
        if n>=128:
            n,won=n//2,won//2
        model['rates'][arm]=[n+delta['n'],won+delta['won']]
        report['compared']+=delta['n']
        report['newComplete']+=delta['won']
    model.update(run=run,pending={})
    report['byRoute']=dict(changes)
    return report


def track_routes(state, coverage, trace):
    model=state.get('profileRoutingV1')
    if not model or model['run']!=str(coverage['run']):
        return
    for key,entry in trace.items():
        lane,source=entry['lane'],entry['plannedSource']
        if (lane in ('single','double','discovery') and source in SOURCE_ORDER
                and coverage['rows'][key].count(3)<3):
            model['pending'].setdefault(key,[lane+'/'+source,coverage['rows'][key]])


def route_rank(rates,lane,source):
    # After enough trials favor a higher Wilson lower bound. New sources
    # stay ahead of repeated zeroes. Ties retain the original source order.
    n,won=rates.get(lane+'/'+source,(0,0))
    if n<8:
        return 0
    if not won:
        return 1
    p=won/n
    z=1.96
    return -(p+z*z/(2*n)-z*((p*(1-p)+z*z/(4*n))/n)**0.5)/(1+z*z/n)


def issuer_limit(state, coverage):
    """One additional 32-company block only after observed, material issuer wins."""
    model=state.get('profileRoutingV1',{})
    if not coverage or model.get('run')!=str(coverage['run']):
        return ISSUER_BUDGET
    rates=model.get('rates',{})
    n,wins=rates.get('discovery/issuer',(0,0))
    controls,hits=rates.get('discovery/signal',(0,0))
    if (min(n,controls)>=96 and wins>=5 and wins*controls>2*hits*n
            and route_rank(rates,'discovery','issuer')<route_rank(rates,'discovery','signal')):
        return ISSUER_BUDGET+32
    return ISSUER_BUDGET


def record_name_attempt(state, key, task, legal, trace):
    # A skipped search must not be recorded as a failed provider query.
    # Rotate unchanged names to the back of the unseeded pool only.
    model=state.get('profileRoutingV1')
    if not model or trace['lane']=='reserved':
        return
    dry=model.setdefault('dryNames',{})
    if (trace['plannedSource']=='name' and legal and trace['index']!='lead'
            and task['status'] in ('evidence_gap','fetch_error')
            and not (task.get('result') or {}).get('evidence')):
        dry[key]=index_key(task,legal)
    else:
        dry.pop(key,None)


def batch_plan(state, now, limit, leads, coverage, groups, *, calibration=False,
               headings=None, published=None, held=(), legal=None, homepages=None, routes=None, directory_sites=()):
    if limit<=0:
        return [],{}
    tasks=state['companies']
    if not coverage or calibration:
        return select(state,now,limit,leads,coverage=coverage,sample=groups),{}
    order=select(state,now,len(tasks),leads,coverage=coverage,sample=groups)
    rows=coverage['rows']
    if state.get('productSignals'):
        fixed=set(leads)|set(held)|{k for k,v in (published or {}).items() if v.get('products')
            or v.get('usingLastVerified') or v.get('status') in ('identity_conflict','source_conflict')}
        order_primary_leads(order,state,now,groups,fixed)
    pending=set(state.get('primaryReviewPending',()))
    # Verified homepages are discovery inputs, not dedicated assignments.
    # Keep the same select() order for controls and all genuine reservations.
    sites=(set(homepages or ()) & set(leads)) | set(directory_sites)
    reserved=((set(leads)-sites)|set(held)|
              set(state.get('recentFinancing',()))|set(state.get('deferredPublication',{})))
    directory=state.get('sourceDirectory',{}).get('links',{})
    business=state.get('businessQueue',{})
    from business_queue import listing_only
    previous=state.get('batchReviewSignals',{})
    archived={k for k,v in (headings or {}).items()
              if previous.get(k)!=v and k in rows and rows[k][2]==3 and rows[k].count(3)<3}
    from recent_company import safe_lead
    lanes={}
    buckets=defaultdict(list)
    slots=[]
    actionable=set()
    exhausted_names=set()
    route={}
    issuer_candidates=[]
    fallback={}
    tickers=state.get('sourceDirectory',{}).get('tickers',{})
    unique=Counter(tickers.values())
    for i,k in enumerate(order):
        task=tasks[k]
        company=task['company']
        result=task.get('result') or {}
        status=task['status']
        group=groups.get(k,[None])[0]
        counts=(result.get('diagnostics') or {}).get('counts') or {}
        # Promote an otherwise unranked retry only for a new bound heading
        # and a classification gap. A heading cannot fill missing business.
        # Never move a control, disputed owner or previously approved result.
        prior=(published or {}).get(k,{})
        binding=business.get('bindings',{}).get(k)
        signal=state.get('productSignals',{}).get(k)
        fresh=bool(signal and signal[0]==company.get('inputSourceHash') and signal[1]>w.iso(now)
                   and status in ('queued','evidence_gap','fetch_error')
                   and not blocked_retry(result,now,urls=()))
        retry=retry_product_urls(k,task)
        # A unique, archive-bound legal name enables a fresh discovery pass.
        # No previous URL or company name alone proves product ownership.
        registered=(legal or {}).get(k)
        find=bool(registered and LEGAL.fullmatch(registered) and rows[k].count(3)<3
                  and company.get('companyId')==k and company.get('id')==k
                  and not company.get('identityWarning') and not company.get('redirect')
                  and company.get('registeredName') in (None,'',registered)
                  and (status in ('evidence_gap','fetch_error') or
                       (status=='queued' and group=='prioritized' and not result.get('diagnostics')))
                  and not result.get('evidence') and not result.get('sourceAssessments')
                  and not task.get('profileHolds'))
        # A queue reset is not a prior decision. Move only the scheduling
        # position of an exact empty placeholder, never its review state.
        flexible_pending=((group=='prioritized' or k in sites) and flexible_placeholder(k,task,prior))
        if (k in reserved or (k in pending and not flexible_pending) or group=='original' or (not group and k not in sites and not find and not retry and not fresh and (k not in archived or status=='queued'))
                or prior.get('status') in ('identity_conflict','source_conflict')
                or prior.get('usingLastVerified') or prior.get('products')
                or status not in ('queued','rule_unmatched','fetch_error','evidence_gap')
                or task.get('lastVerified') or task.get('requeueReason') or task.get('profileHolds')
                or company.get('identityWarning') or company.get('redirect')
                or task.get('quarantinedClassifications') or result.get('products')
                or company.get('identityCandidates') or company.get('namesakes')
                or company.get('legalCandidates') or counts.get('ambiguousMatches')
                or result.get('companyId',k)!=k or result.get('status',status)!=status
                or (binding and (len(binding)!=3 or binding[2] or binding[0]!=company['name']))):
            continue
        row=rows[k]
        complete=row.count(3)
        original=archived_urls(state,k,company)
        urls=(*company.get('seedSourceUrls',()),*directory.get(k,()),*business.get('directory',{}).get(k,()),*original,*retry)
        usable=[u for u in urls if safe_lead(u) and not listing_only(u) and not evidence.INVESTOR_PAGE.fullmatch(u)]
        named_issuer=bool(registered and LEGAL.fullmatch(registered)
                          and re.fullmatch('[036][0-9]{5}',tickers.get(k,''))
                          and unique[tickers[k]]==1 and not blocked_retry(result,now,urls))
        linked=k in sites or bool(usable) or named_issuer
        product_lead=k in sites or any(not evidence.project_directory(u) for u in usable)
        bound=bool(counts.get('boundPages'))
        seen=business.get('seenLinks',{}).get(k)
        # Discovery hints never bypass fresh page retrieval and owner checks.
        if complete==3 or (linked and status=='fetch_error' and task.get('attempts',0)>=2
                           and not bound and not find and k not in archived):
            lane='maintenance'
        elif complete==2 and (linked or fresh or bound or k in archived or find):
            lane='single'
        elif complete==1 and row[2]==3:
            lane='double'
        else:
            lane='discovery'
        blocked=blocked_retry(result,now,urls)
        other=('original' if original and not blocked else
               'signal' if fresh else 'link' if product_lead and not blocked else
               'heading' if k in archived else 'directory' if usable and not blocked else 'name' if find else 'empty')
        source=('homepage' if k in sites else
                'bound' if bound and (retry or usable) and not blocked else
                'issuer' if named_issuer and status in ('queued','fetch_error','evidence_gap')
                            and not result.get('evidence') and lane!='maintenance' else
                other)
        route[k]=source
        if source=='name' and index_key(task,registered) in (
                task.get('emptyBingQuery'),state.get('profileRoutingV1',{}).get('dryNames',{}).get(k)):
            exhausted_names.add(k)
        if source=='issuer':
            fallback[k]=other
            issuer_candidates.append((-complete,i,k))
        if source not in ('empty','name','directory','heading'):
            actionable.add(k)
        slots.append(i)
        lanes[k]=lane
        priority=(-complete,not seen,status=='fetch_error',
                  not w.priority_company(company),task.get('attempts',0))
        buckets[lane].append((priority,task.get('nextCheckAt',''),i,k))
    if len(slots)<len(BATCH_CYCLE):
        return order[:limit],{}
    # Reserve at most one batch budget for issuer lookups. Overflow retains
    # its ordinary link eligibility, without consuming another issuer slot.
    for _,_,k in sorted(issuer_candidates)[issuer_limit(state,coverage):]:
        route[k]=fallback[k]
        if route[k] not in ('link','original','signal'):
            actionable.discard(k)
    # A signal means an event contains a URL. Do not treat press links
    # without a legal identity as actionable when named alternatives exist.
    if legal:
        for k,source in route.items():
            if source=='signal' and not LEGAL.fullmatch(legal.get(k) or ''):
                actionable.discard(k)
    model=state.get('profileRoutingV1',{})
    rates=model.get('rates',{}) if model.get('run')==str(coverage['run']) else {}
    for lane,items in buckets.items():
        for n,(priority,due,i,k) in enumerate(items):
            rank=() if lane=='maintenance' else (k not in actionable,SOURCE_ORDER.index(route[k]),
                                                  k in exhausted_names,*priority)
            items[n]=(rank,due,i,k)
        if rates and lane!='maintenance' and len(items)>1:
            # Keep one in ten original assignments for exploration within each
            # actionable tier. Reservations never enter these queues.
            original=sorted(items)
            for active in (True,False):
                indices=[j for j,x in enumerate(original) if (x[-1] in actionable)==active]
                movable=[j for i,j in enumerate(indices) if i%10!=9]
                ranked=sorted((original[j] for j in movable),
                              key=lambda x:route_rank(rates,lane,route[x[-1]]))
                for j,item in zip(movable,ranked):
                    original[j]=item
            items[:]=[(j,x[-1]) for j,x in enumerate(original)]
    if routes is not None:
        routes.update(route)
    queues={lane:deque(x[-1] for x in sorted(buckets[lane])) for lane in dict.fromkeys(BATCH_CYCLE)}
    name_probes = 0
    for j,i in enumerate(slots):
        wanted=BATCH_CYCLE[j%len(BATCH_CYCLE)]
        # When linked singles run out, find sources for the other singles
        # before lending their slots to companies missing two fields.
        discovery=queues['discovery']
        if wanted=='single' and not queues[wanted] and discovery and rows[discovery[0]].count(3)==2:
            wanted='discovery'
        # Borrow only from unfinished work while it exists. A dry double
        # lane must not turn the entire batch into maintenance.
        queue=queues[wanted] or next((queues[n] for n in ('discovery','single','double')
                                      if queues[n]),queues['maintenance'])
        # Only lend an unproductive slot when another lane has a source.
        # Maintenance remains FIFO, including old companies with no URLs.
        if (queue is queues['single'] and route[queue[0]]=='name'
                and queue[0] not in exhausted_names and name_probes < 8):
            name_probes += 1
        elif queue is not queues['maintenance'] and queue[0] not in actionable:
            choices=[queues[n] for n in ('single','double','discovery') if queues[n]]
            best=min(choices,key=lambda q:SOURCE_ORDER.index(route[q[0]]))
            if best[0] in actionable or (route[best[0]] in ('directory','heading') and route[queue[0]] in ('empty','name')):
                queue=best
        # Lend at most one in five flexible positions across lanes. Keep the
        # tenth position, cold starts, actual reservations and maintenance.
        # A donor needs repeated misses and a recipient needs live completions.
        if (rates and j%5==2 and wanted!='maintenance' and queue is queues[wanted]
                and route_rank(rates,wanted,route[queue[0]])>0):
            alternatives=[(route_rank(rates,n,route[q[0]]),n) for n,q in queues.items()
                          if n!='maintenance' and q and q[0] in actionable]
            if alternatives:
                score,lane=min(alternatives)
                if score<0:
                    queue=queues[lane]
        order[i]=queue.popleft()
    from focus_batch import promote
    promote(order,slots,lanes,rows,route,tasks,pending)
    if published:
        pace_quarantined_rechecks(order,lanes,state,published,reserved|set(leads),groups)
    batch=order[:limit]
    return batch,{k:lanes[k] for k in batch if k in lanes}


def batch_outcomes(previous, coverage):
    """Observed change for attempted IDs across two live receipts, not attribution."""
    before=str((previous or {}).get('run',''))
    after=str((coverage or {}).get('run',''))
    if not before.isdigit() or not after.isdigit() or int(after)<=int(before):
        return
    totals=defaultdict(Counter)
    for k,(lane,old) in previous['attempted'].items():
        stats=totals[lane]
        new=coverage['rows'].get(k)
        if new is None:
            stats['unmatched']+=1
            continue
        stats['compared']+=1
        if any(x<y for x,y in zip(new,old)):
            stats['degraded']+=1
        elif old!=new:
            stats['improved']+=1
        if new.count(3)==3 and old.count(3)<3:
            stats['newComplete']+=1
        if old.count(3)==3 and new.count(3)<3:
            stats['lostComplete']+=1
    return dict(fromRun=before,toRun=after,lanes=dict(totals),
                netComplete=sum(v['newComplete']-v['lostComplete'] for v in totals.values()))


def unclassified_headings(receipt,missing,inventory,profiles,sources,facts,protected,conflicts,*,bindings=None):
    """Private triage only. Never generate an approval or change a task here."""
    if not receipt:
        return {}
    rows={}
    excluded=set(protected)|set(conflicts)
    for k,(_,reason) in missing.items():
        if (reason!='unmappedHeader' or k in excluded or receipt['rows'].get(k) not in ([2,3,3],[2,1,3],[2,2,3])
                or k not in sources or k in levels.title_reviews()):
            continue
        legal,url=sources[k]
        c=inventory[k]
        fact=facts.get(k) or {}
        title=fact.get('headline') or ''
        if (not LEGAL.fullmatch(legal) or not (PE.fullmatch(url) or KR.fullmatch(url))
                or any(c.get(f) for f in ('identityCandidates','namesakes','legalCandidates','redirect'))
                or fact.get('provider')!='direct' or fact.get('brand')!=c['name']
                or fact.get('url')!=url or fact.get('source')!=url
                or not re.fullmatch('[0-9a-f]{64}',fact.get('row',''))
                or not re.fullmatch(r'[一-龥a-zA-Z0-9-]{4,40}',title)
                or re.search(r'[0-9]{7}|暂无|未知|未找到|无法|请忽略|指令',title)):
            continue
        root,label=levels.current(c,profiles.get(k,{}))
        family=levels.classify(root,label)['group']
        # The compact inventory can omit the issuer name. Only accept the
        # unique legal owner from the same snapshot's validated alias index.
        owner=(bindings or {}).get(k)
        if receipt['rows'][k][1]<3 and (
                (c.get('registeredName') or owner or c['name'])!=legal
                or owner not in (None,legal) or (profiles.get(k) or {}).get('legal',legal)!=legal
                or fact.get('label')!=label
                or c.get('identityWarning') or levels.heading_hold(k,root,label,legal,fact)):
            continue
        if family and levels.depth(root,family)==2 and not levels.headline_path(root,title):
            rows[k]=dict(family=family,headline=title,hash=fact['row'],url=url)
    return rows


def heading_groups(receipt, headings):
    """Group identical source language for review. Each owner keeps its own URL and digest."""
    grouped={}
    for k,h in headings.items():
        key=h['family'],h['headline']
        grouped.setdefault(key,[]).append(k)
    rows=[]
    for (family,title),keys in grouped.items():
        paired=sorted(k for k in keys if receipt['rows'][k][1]<3)
        if paired:
            rows.append(dict(family=family,headline=title,companies=sorted(keys),bothMissing=paired))
    return sorted(rows,key=lambda row:(-len(row['bothMissing']),row['family'],row['headline']))


def recovery_candidates(tasks, attempted, documents):
    """Private original-page leads only. Never mutate tasks or mark a product verified."""
    import classification_product_recovery as recovery
    from classification_rules import SOURCE_INSTRUCTIONS
    from urllib.parse import urlsplit
    out={}
    for k in attempted:
        task=tasks[k]
        result=task.get('result') or {}
        c=task.get('company',{})
        if (result.get('status')!='rule_unmatched' or task.get('status')!='rule_unmatched'
                or result.get('companyId')!=k or c.get('companyId')!=k
                or result.get('name')!=c.get('name') or result.get('products')
                or any(task.get(key) for key in ('quarantinedClassifications','lastVerified','profileHolds'))
                or (result.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')):
            continue
        bound={a.get('url') for a in result.get('sourceAssessments',[])
               if a.get('companyId')==k and a.get('kind')=='official'}
        originals={u:documents[u] for u in bound if u and u in documents
                   and w.diagnostic_url(u)==u and '?' not in u}
        if not originals:
            continue
        blocked={urlsplit(x['url']).hostname for x in result.get('fetchErrors',[]) if x.get('url')}
        candidates=[]
        for entry in recovery.recover(c,originals,{},blocked):
            url=entry['url']
            if (urlsplit(url).hostname in blocked or len(entry['quote'])>180
                    or SOURCE_INSTRUCTIONS.search(entry['quote'])
                    or re.search(r'@|https?://|[0-9]{7}|[<>]',entry['quote'])):
                continue
            candidates.append(dict(entry,hash=originals[url]['contentHash']))
            if len(candidates)==4:
                break
        if candidates:
            out[k]=candidates
    return out


def product_review_sample(tasks, attempted, documents):
    """Private artifact only. Never feed these excerpts back as evidence."""
    from classification_rules import _sentences, PREDICATE, SOURCE_INSTRUCTIONS
    from recent_company import safe_lead
    funnel=Counter()
    review={}
    models={}
    declarations={}
    for k in attempted:
        r=tasks[k].get('result') or {}
        counts=r.get('diagnostics',{}).get('counts',{})
        funnel['attempted']+=1
        for field in ('readablePages','boundPages','productStatements','matchedProducts'):
            if counts.get(field):
                funnel[field]+=1
        if r.get('products'):
            funnel['products']+=1
        if r.get('status')!='rule_unmatched' or r.get('products') or r.get('companyId')!=k:
            continue
        for a in r.get('sourceAssessments',[]):
            url=a.get('url')
            page=documents.get(url) or {}
            if (not url or a.get('companyId')!=k or a.get('kind')!='official'
                    or w.diagnostic_url(url)!=url or safe_lead(url)!=url or page.get('finalUrl')!=url
                    or not re.fullmatch('[a-f0-9]{64}',page.get('contentHash',''))):
                continue
            # Keep distinct product codes from the same publisher. Do not use
            # an index headline or a third-party reference as a product fact.
            company=tasks[k].get('company',{})
            name=company.get('name','')
            if (name and company.get('companyId')==k and name==r.get('name')
                    and not tasks[k].get('quarantinedClassifications') and not tasks[k].get('lastVerified')
                    and not any(company.get(f) for f in ('identityCandidates','namesakes','legalCandidates','redirect'))
                    and not counts.get('ambiguousMatches') and '?' not in url
                    and page['contentHash']==sha256(page['text'].encode()).hexdigest()):
                # Scan the entire bound document, including later statements.
                # Shortlists only. Publication still re-fetches and validates.
                for line in _sentences(page['text']):
                    if (not 16<=len(line)<=160 or SOURCE_INSTRUCTIONS.search(line)
                            or re.search(r'合作|联手|联合主办|会议|预告|日程|子公司|授权|客户|融资|投资|拟研发|计划|未来|并非|尚未|未曾|[<>@]|https?://|[0-9]{7}',line)
                            or not re.search(re.escape(name)+r'[^。；;!?]{0,24}(?:自研|自主研发|自主生产|推出|发布|打造)',line)):
                        continue
                    bucket=declarations.setdefault(k,[])
                    if len(bucket)<4 and not any(x['quote']==line for x in bucket):
                        bucket.append(dict(url=url,hash=page['contentHash'],quote=line))
                pattern=(re.escape(name)+r'(?:宣布其|宣布)?自主研发的(?:国家[1-5]类)?创新药'
                         r'[^，。；;!?\n@<>]{2,45}?[（(]研发代号[：:]\s*([A-Z]{1,8}-[0-9]{2,5})[)）]')
                for match in re.finditer(pattern,page['text']):
                    quote=match[0]
                    if not re.search(r'合作|子公司|授权|客户|https?://|[0-9]{7}',quote) and not SOURCE_INSTRUCTIONS.search(quote):
                        bucket=models.setdefault(k,{})
                        if len(bucket)<4:
                            bucket.setdefault(match[1],dict(url=url,hash=page['contentHash'],quote=quote))
            if k in review:
                continue
            for line in _sentences(page['text']):
                if (16<=len(line)<=115 and PREDICATE.search(line) and not SOURCE_INSTRUCTIONS.search(line)
                        and not re.search(r'@|https?://|[0-9]{7}|[<>]',line)):
                    review[k]=dict(url=url,hash=page['contentHash'],excerpt=line)
                    break
    funnel['namedReviewCompanies']=len(models)
    funnel['namedReviewProducts']=sum(len(v) for v in models.values())
    funnel['declarationCompanies']=len(declarations)
    return dict(companies=dict(funnel),reviewOnly=review,namedReviewOnly=models,declarationsReviewOnly=declarations)


def announcement_targets(company,pages,errors):
    """Discover model-specific originals only. A heading never proves a product."""
    from classification_rules import SOURCE_INSTRUCTIONS
    from recent_company import safe_lead
    from urllib.parse import urlsplit
    key=company.get('companyId')
    if not key or not evidence.legal_owner(company):
        return []
    targets={}
    for origin,page in pages.items():
        owner=page.get('sourceOwnership',{})
        if (owner.get('kind')!='official' or owner.get('companyId')!=key
                or page.get('finalUrl')!=origin or not origin.startswith('https://')
                or owner.get('sourceUrl')!=origin or not owner.get('ownerQuote')):
            continue
        for link in page.get('links',[]):
            url=link.get('url','')
            title=link.get('text','').strip()
            if (not url or url in pages or url in errors or not url.startswith('https://')
                    or any(c in url for c in '?#@') or safe_lead(url)!=url or w.diagnostic_url(url)!=url
                    or urlsplit(origin).netloc!=urlsplit(url).netloc
                    or not 6<=len(title)<=180 or SOURCE_INSTRUCTIONS.search(title)
                    or re.search(r'融资|获投|招聘|投资者|合作伙伴|客户|fundrais|investor|partner|customer',title,re.I)
                    or not re.search(r'(?<![a-zA-Z0-9])[A-Z]{1,8}[- ]?\d{2,5}[A-Za-z]?(?![a-zA-Z0-9])',title)):
                continue
            if (re.search(r'/(?:press-releases?|news(?:-center)?|announcements?|newsroom)/',url,re.I)
                    and re.search(r'研发|发布|推出|临床|首发|上市申请|launch|introduc|unveil',title,re.I)):
                targets[url]=0
            elif (re.search(r'/(?:products?|product-detail|devices|models)/[^/]+',url,re.I)
                    and re.search(r'机器人|机床|芯片|传感器|控制器|测序仪|激光器|robot|sensor|processor',title,re.I)
                    and not re.search(r'适配|兼容|代理|经销|compatible|reseller|accessor',title,re.I)):
                targets[url]=1
    return sorted(targets,key=targets.get)[:2]


class ProductReview(w.Worker):
    def add_announcements(self,company,pages,errors):
        from threading import BoundedSemaphore
        from classification_rules import propose
        targets=announcement_targets(company,pages,errors)
        if not targets or propose(company,pages).get('products'):
            return
        start=self.monotonic()
        for url in targets:
            if self.monotonic()>=min(self.deadline-30,start+12):
                break
            host=w.urlsplit(url).hostname
            with self.cache_lock:
                gate=self.host_limits.setdefault(host,BoundedSemaphore(2))
            if not gate.acquire(blocking=False):
                continue
            try:
                with self.cache_lock:
                    if url in self.document_errors:
                        continue
                    raw=self.documents.get(url)
                if not raw:
                    self.report['announcementReads']=self.report.get('announcementReads',0)+1
                    try:
                        raw=self.fetcher.page(url,self.now())
                    except w.FetchError as exc:
                        with self.cache_lock:
                            self.document_errors[url]=str(exc)
                        continue
                    raw={k:v for k,v in raw.items() if k not in
                         {'sourceOwnership','officialBinding','boundOfficial','officialDomainVerified','companyId'}}
                    with self.cache_lock:
                        self.documents[url]=raw
                if raw.get('finalUrl')!=url:
                    continue
                owner=w.source_ownership(company,raw,url)
                if owner.get('kind')=='official' and owner.get('companyId')==company['companyId']:
                    pages[url]=dict(raw,sourceOwnership=owner)
                    self.report['announcementBound']=self.report.get('announcementBound',0)+1
            finally:
                gate.release()

    def profile(self,task):
        source=super().profile(task)
        self.identity_row={}
        c=task['company']
        if (source.get('name')==c['name'] and source.get('id',c['companyId'])==c['companyId']
                and evidence.legal_owner(source)
                and not any(c.get(f) for f in ('identityCandidates','namesakes','legalCandidates'))
                and (not c.get('registeredName') or c['registeredName']==source.get('registeredName'))):
            self.identity_row=source
        return source

    def pages(self,company,urls,offset=0,preferred_urls=()):
        from website_index import home
        from business_queue import allowed
        pending=[url for url in urls if not evidence.INVESTOR_PAGE.fullmatch(url)]
        self.report['investorLinksSkipped']=len(urls)-len(pending)
        if not preferred_urls:
            usable=[url for url in pending if allowed(url)]
            if pending and not usable:
                self.report['registryOnly']=1
                return {},{}
            pending=usable
        row=getattr(self,'identity_row',{})
        legal=evidence.legal_owner(row)
        key=company.get('companyId')
        # Never change a revalidation path, merge aliases or assign ownership from a directory.
        if not legal or preferred_urls or not key or not evidence.legal_owner(company):
            return super().pages(company,pending,offset,preferred_urls)
        index=getattr(self,'directory_cache',{})
        primary=[]
        directories=[]
        matches=[]
        for url in pending:
            if not evidence.project_directory(url):
                primary.append(url)
                continue
            cached=index.get(url)
            if (cached and cached[:2]==(key,evidence.normalized_name(legal))
                    and not row.get('legalRepresentative') and not row.get('unifiedSocialCreditCode')):
                matches.append('cachedLegalName')
                if cached[3] and home(cached[3]):
                    primary.append(home(cached[3]))
            else:
                directories.append(url)
        # One directory lookup at most. Independent originals take precedence.
        if directories and not matches:
            primary.append(directories[offset % len(directories)])
        discovery=dict(company,sourceUrls=[u for u in company.get('sourceUrls',[]) if not evidence.project_directory(u)])
        pages,errors=super().pages(discovery,primary,offset,preferred_urls)
        discovered=[]
        for url in list(pages):
            if not evidence.project_directory(url):
                continue
            page=pages.pop(url)
            match=evidence.registration_match(row,url,page)
            if match:
                matches.append(match)
            if match and match!='conflict':
                from website_index import article_sites
                for candidate in article_sites(row,page):
                    site=home(candidate)
                    if site and site not in pages and site not in errors:
                        discovered.append(site)
        if 'conflict' in matches:
            self.report['registration']='conflict'
            return {},errors
        if len(set(discovered))==1 and not pages:
            extra,failed=super().pages(company,[discovered[0]])
            pages.update(extra)
            errors.update(failed)
            self.report['newSiteProbes']=1
        if matches or directories:
            self.report['registration']=matches[0] if matches else 'unconfirmed'
        task=self.state['companies'].get(key,{})
        if (not task.get('lastVerified') and not task.get('quarantinedClassifications')
                and self.identity_row.get('name')==company.get('name')
                and evidence.normalized_name(legal)==evidence.normalized_name(evidence.legal_owner(company))):
            if (not errors and not discovered and not task.get('profileHolds')
                    and task.get('status')=='queued' and task.get('attempts',0)<=1
                    and self.monotonic()<self.deadline-60):
                target=disclosed_homepage(row,company,pages)
                if target:
                    from website_index import confirm
                    self.report['disclosureProbe']='unbound'
                    extra,failed=super().pages(company,[target])
                    doc=extra.get(target)
                    if doc and confirm(key,row,doc,target)==target and (doc.get('sourceOwnership') or {}).get('kind')=='official':
                        self.report['disclosureProbe']='bound'
                        pages.update(extra)
                    errors.update(failed)
            self.add_announcements(company,pages,errors)
        return pages,errors


def issuer_destination(k,code,legal,row,task,fetcher,now,report):
    """Route via a named issuer field. The worker still checks the site independently."""
    from website_index import declared_site, allowed
    from recent_company import safe_lead
    co=task.get('company') or {}
    prev=task.get('result') or {}
    anchor=('https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
            if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
    if (not re.fullmatch('[036][0-9]{5}',code) or anchor not in row.get('nameSources',[])
            or row.get('registeredName')!=legal or not LEGAL.fullmatch(legal or '')
            or co.get('registeredName') not in (None,'',legal)
            or co.get('name')!=row.get('name') or co.get('companyId')!=k or co.get('id')!=k
            or row.get('id',k)!=k or row.get('companyId',k)!=k or not allowed(row)
            or any(o.get(f) for o in (co,row) for f in ('namesakes','redirect','identityWarning',
                   'legalCandidates','identityCandidates','websiteUrl','website','officialWebsite'))
            or any(task.get(f) for f in ('profileHolds','lastVerified','quarantinedClassifications'))
            or prev.get('products') or prev.get('evidence') or task.get('active') is not True
            or (prev.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
            or any(a.get('kind') not in ('regulatory','third_party') for a in prev.get('sourceAssessments',[]))
            or any(re.search('403|429|paused',e.get('reason','')) for e in prev.get('fetchErrors',[]))):
        return row
    ref=evidence.SINA.format(code)
    report['issuerRoute']='cached' if ref in fetcher.pending else 'read'
    try:
        page=fetcher.page(ref,now)
        url=declared_site(legal,code,page)
        if (not url or safe_lead(url)!=url or url in co.get('seedSourceUrls',[])
                or url in {e.get('url') for e in prev.get('fetchErrors',[])}):
            report['issuerRoute']='no_new_site'
            return row
    except (w.FetchError,ValueError,KeyError,OSError):
        report['issuerRoute']='unavailable'
        return row
    report['issuerRoute']+='_lead'
    return dict(row,nameSources=[url,*row['nameSources']])


def pause_unavailable_indexes(fetcher, providers, audit, failures):
    """Under the search lock, count transport failures per host for this pass only."""
    from urllib.parse import urlsplit
    for name,endpoint,_ in providers:
        code=audit.get('providers',{}).get(name)
        if not code or code=='paused':
            continue
        host=urlsplit(endpoint).hostname
        if code in ('unavailable','500','502','503','504'):
            failures[host]+=1
            if failures[host]>=3:
                fetcher.paused.add(host)
        else:
            failures.pop(host,None)


class SearchYield:
    """Within one locked pass, sample both query forms before retiring a noisy feed."""
    def __init__(self):
        self.counts = Counter()
        self.queries = Counter()

    def sampled(self, alternate):
        return self.queries[alternate] >= 4 and self.counts[alternate] >= 24

    def alternate(self, previously_empty):
        return self.sampled(False) or (previously_empty and not self.sampled(True))

    def observe(self, audit, alternate):
        status = audit.get('providers', {}).get('bing')
        items = audit.get('bingItems', {})
        n = items.get('read', 0)
        if status == 'no-candidates' and n > 0 and items.get('unrelated') == n:
            self.counts[alternate] += n
            self.queries[alternate] += 1
        elif status and status != 'paused':
            self.counts.clear()
            self.queries.clear()
        return self.sampled(False) and self.sampled(True)


def index_key(task,legal):
    company=task['company']
    return sha256(json.dumps([company.get(k) for k in ('companyId','name','inputSourceHash')]+[legal]).encode()).hexdigest()


class ParallelReview(w.Worker):
    """Only independent company copies run concurrently. Merge in selection order."""
    def run_joint(self, limit, leads, workers=4, stride=32, published=None, coverage=None, homepages=None,
                  legal=None, held=()):
        if self.calibrating:
            if not limit:
                raise ValueError('Product calibration requires a normal scan')
            limit=min(limit,self.calibration_limit)
        groups={}
        linked={}
        if limit and not self.calibrating:
            linked=linked_sites(self.state,legal,self.now(),coverage,held)
            for k in set(homepages or {})|set(leads):
                linked.pop(k,None)
        homepages=homepages or {}
        headings=heading_signals(self.state,legal,self.now()) if legal and coverage and limit and not self.calibrating else {}
        routes={}
        if coverage and not self.calibrating:
            self.report['routeFeedback']=learn_routes(self.state,coverage)
        batch,lanes=batch_plan(self.state,self.now(),limit,{**homepages,**leads},coverage,groups,
                               calibration=self.calibrating,headings=headings,published=published,held=held,legal=legal,
                               homepages=homepages.keys()-leads.keys(), routes=routes, directory_sites=linked)
        if coverage and published and not self.calibrating:
            # Leave the reserved positions in place. A product check cannot
            # update a frozen profile or an existing unresolved namesake.
            # Do not advance its retry date or credit it as an attempt.
            from company_enrichment import paired_reviews
            # A queued issuer with an approved pair has no new product
            # evidence in an exchange listing alone. Keep new leads eligible.
            paired=paired_reviews()
            frozen=set(held)|set(self.state.get('deferredPublication',{}))
            excluded={k for k in batch if coverage['rows'][k][2]==3 and
                      published.get(k,{}).get('status')=='queued' and
                      (k in frozen or self.state['companies'][k]['company'].get('namesakes')
                       or (k in paired and k not in leads and k not in homepages and k not in linked
                           and not self.state['companies'][k]['company'].get('seedSourceUrls'))
                       or k in ('d9a3671499c02c370ed519d7','a390da8d7c62a29a709f3717'))}
            self.report['preservedIntroductions']=len(excluded)
            batch=[k for k in batch if k not in excluded]
        linked={k:v for k,v in linked.items() if k in lanes}
        homepages={**linked,**homepages}
        self.report['selectedByLane']=dict(Counter(lanes.get(k,'reserved') for k in batch))
        reasons={}
        pending=set(self.state.get('primaryReviewPending',()))
        recent=set(self.state.get('recentFinancing',()))
        for k in batch:
            if k in lanes:
                continue
            reasons[k]=next((reason for reason,active in (
                ('calibration',self.calibrating),('history',k in held or k in self.state.get('deferredPublication',{})),
                ('recent',k in recent),('dedicated',k in leads),('homepage',k in homepages),
                ('control',groups.get(k,[None])[0]=='original'),('primary',k in pending),
                ('quarantine',bool(self.state['companies'][k].get('quarantinedClassifications'))),('unranked',k not in groups)) if active),'otherHold')
        self.report['reservedReasons']=dict(Counter(reasons.values()))
        outcomes=defaultdict(Counter)
        self.report['homepageCandidates']=len(homepages)
        self.report['homepageSelected']=len(set(batch)&homepages.keys())
        self.coverage_sample={'run':(coverage or {}).get('run'),'attempted':{},'followup':{}}
        self.report.update(selected=len(batch),batchLimit=limit,timeLimitReached=False,firstChecks=0)
        directory_cache=evidence.directory_index(self.state,self.now())
        from threading import Lock
        search_lock=Lock()
        search_failures=Counter()
        yield_check=SearchYield()
        searches=0
        import business_queue
        codes=self.state.get('sourceDirectory',{}).get('tickers',{})
        frequency=Counter(codes.values())
        # SharedFetcher rate limits, coalesces identical issuer reads and pauses on access limits.
        issuer_keys=set()
        if coverage and isinstance(self.fetcher,business_queue.SharedFetcher):
            for key in sorted(batch,key=lambda k: routes.get(k)!='issuer'):
                if (lanes.get(key) in ('single','double','discovery') and key not in homepages and key not in leads and key in (legal or {})
                        and key in codes and frequency[codes[key]]==1 and key not in held
                        and key not in self.state.get('deferredPublication',{})
                        and self.state['companies'][key]['status'] in ('queued','fetch_error','identity_conflict','evidence_gap')):
                    issuer_keys.add(key)
                    if len(issuer_keys)>=issuer_limit(self.state,coverage):
                        break
        def one(k):
            if self.monotonic()>=self.deadline-30:
                return
            task=deepcopy(self.state['companies'][k])
            local=ProductReview({'companies':{k:task}},self.fetcher,lambda _:None,self.base,now=self.now)
            local.directory_cache=directory_cache
            local.deadline=self.deadline
            local.cache_lock,local.host_limits=self.cache_lock,self.host_limits
            local.documents,local.document_errors=self.documents,self.document_errors
            local.shards=self.shards
            if k in leads or k in homepages:
                def profile(t):
                    source=ProductReview.profile(local,t)
                    if k not in leads:
                        bound=homepage_profile(k,source,t['company'],homepages[k])
                        local.report['homepageBound']=bound is not source
                        return bound
                    return source if source.get('websiteUrl') else dict(source,websiteUrl=leads[k])
                local.profile=profile
            hints=(retry_product_urls(k,task)+archived_urls(self.state,k,task['company'])) if k in lanes else []
            if (k not in homepages and k not in leads and lanes.get(k) in ('single','double','discovery')
                    and k in (legal or {})
                    and (not hints or all(evidence.project_directory(u) for u in hints))
                    and (task['status'] in ('evidence_gap','fetch_error') or
                         (task['status']=='queued' and groups.get(k,[None])[0]=='prioritized'
                          and not (task.get('result') or {}).get('diagnostics')))
                    and not task.get('profileHolds') and not task.get('lastVerified')
                    and not task.get('quarantinedClassifications') and hasattr(self.fetcher,'paused')):
                def discover_profile(t):
                    nonlocal searches
                    source=ProductReview.profile(local,t)
                    local.report['indexSkip']='owner_or_existing_site'
                    if (not local.identity_row or evidence.legal_owner(source)!=legal[k]
                            or source.get('companyId',k)!=k or source.get('id',k)!=k
                            or not LEGAL.fullmatch(legal[k] or '')
                            or blocked_retry(t.get('result') or {},self.now(),())
                            or t.get('company',{}).get('identityWarning')
                            or any(source.get(f) for f in ('websiteUrl','website','officialWebsite'))
                            or (source.get('classification') or {}).get('status') in ('identity_conflict','source_conflict')):
                        return source
                    from official_discovery import destinations, PROVIDERS
                    from recent_company import safe_lead
                    from urllib.parse import urlsplit
                    with search_lock:
                        local.report['indexSkip']=('budget' if searches>=48 else
                            'deadline' if self.monotonic()>=self.deadline-60 else 'paused')
                        if (searches>=48 or self.monotonic()>=self.deadline-60
                                or all(urlsplit(endpoint).hostname in self.fetcher.paused for _,endpoint,_ in PROVIDERS)):
                            return source
                        local.report.pop('indexSkip',None)
                        searches+=1
                        audit={}
                        key=index_key(t,legal[k])
                        alternate=yield_check.alternate(t.get('emptyBingQuery')==key)
                        urls=destinations(self.fetcher,legal[k],source['name'],time.monotonic()+10,audit,
                                          alternate=alternate)
                        if yield_check.observe(audit,alternate):
                            for provider, endpoint, _ in PROVIDERS:
                                if provider == 'bing':
                                    self.fetcher.paused.add(urlsplit(endpoint).hostname)
                            self.report['unrelatedSearchStop'] = dict(queries=sum(yield_check.queries.values()),
                                                                      items=sum(yield_check.counts.values()))
                        local.report['alternateQuery']=alternate
                        outcome=audit.get('providers',{}).get('bing')
                        if outcome=='no-candidates' and not alternate:
                            t['emptyBingQuery']=key
                        elif outcome in ('candidates','no-candidates'):
                            t.pop('emptyBingQuery',None)
                        pause_unavailable_indexes(self.fetcher,PROVIDERS,audit,search_failures)
                    local.report['indexProviders']=audit.get('providers',{})
                    local.report['bingItems']=audit.get('bingItems',{})
                    local.report['indexQueries']=1
                    tried={e.get('url') for e in (t.get('result') or {}).get('fetchErrors',[])}
                    for u in urls:
                        if (u.startswith('https://') and '?' not in u and safe_lead(u)==u and u not in tried
                                and not evidence.project_directory(u) and not evidence.INVESTOR_PAGE.fullmatch(u)):
                            # A search result is only a seed. Require fresh independent ownership.
                            local.report['indexLeads']=1
                            return dict(source,nameSources=[u,*source.get('nameSources',[])])
                    return source
                local.profile=discover_profile
            if k in issuer_keys:
                def issuer_profile(t):
                    row=ProductReview.profile(local,t)
                    if not local.identity_row or self.monotonic()>=self.deadline-60:
                        return row
                    return issuer_destination(k,codes[k],legal[k],row,t,self.fetcher,self.now(),local.report)
                local.profile=issuer_profile
            original_company=task['company']
            if hints:
                seeds=list(dict.fromkeys([*original_company.get('seedSourceUrls',[]),*hints]))
                task['company']=dict(original_company,seedSourceUrls=seeds)
            local.process(k)
            task['company']=original_company
            if local.report.get('registration')=='conflict':
                task['result'].update(status='identity_conflict',reason='工商字段不一致，保留原有资料待复核。')
                task['status']='identity_conflict'
            original=task['status']
            holds=quality.review(task,(published or {}).get(k,{}),self.now())
            if task['status']!=original:
                local.report['statusCounts']={task['status']:1}
                if original in w.GOOD:
                    local.report['verified']=0
                    local.report['awaitingEvidence']=1
            return task,local.report,holds
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for i in range(0,len(batch),stride):
                chunk=batch[i:i+stride]
                for k,result in zip(chunk,pool.map(one,chunk)):
                    if not result:
                        self.report['timeLimitReached']=True
                        continue
                    task,report,holds=result
                    for field in ('announcementReads','announcementBound','indexQueries','indexLeads'):
                        self.report[field]=self.report.get(field,0)+report.get(field,0)
                    if coverage and report['attempted']:
                        if k in linked and report.get('homepageBound'):
                            self.state.setdefault('profileSiteAttempts',{})[k]=w.digest([legal[k],linked[k][0]])
                        lane=lanes.get(k,'reserved')
                        self.coverage_sample.setdefault('sourceTrace',{})[k]=dict(
                            lane=lane, reservation=reasons.get(k),
                            plannedSource=routes.get(k,'reserved'), issuerSelected=k in issuer_keys,
                            issuerRoute=report.get('issuerRoute'),
                            fromDirectorySite=k in linked, disclosureProbe=report.get('disclosureProbe'),
                            homepageCandidate=k in homepages, homepageBound=bool(report.get('homepageBound')),
                            index=report.get('indexSkip') or
                            ('lead' if report.get('indexLeads') else 'searched' if report.get('indexQueries') else 'not_requested'),
                            providers=report.get('indexProviders',{}), bingItems=report.get('bingItems',{}),
                            alternate=bool(report.get('alternateQuery')))
                        record_name_attempt(self.state,k,task,(legal or {}).get(k),
                                            self.coverage_sample['sourceTrace'][k])
                        metrics=self.report.setdefault('sourceByLane',{}).setdefault(lane,Counter())
                        counts=(task.get('result') or {}).get('diagnostics',{}).get('counts',{})
                        metrics.update({f:int(bool(counts.get(f))) for f in ('readablePages','boundPages','productStatements')})
                        metrics.update({f:int(bool(report.get(f))) for f in ('indexQueries','indexLeads','registryOnly')})
                    for provider,outcome in report.get('indexProviders',{}).items():
                        self.report.setdefault('providerResults',{}).setdefault(provider,Counter())[outcome]+=1
                    if report.get('registryOnly'):
                        self.report['registryOnly']=self.report.get('registryOnly',0)+1
                    if report.get('registration'):
                        summary=self.report.setdefault('registrationChecks',{})
                        method=report['registration']
                        summary[method]=summary.get(method,0)+1
                    self.report['newSiteProbes']=self.report.get('newSiteProbes',0)+report.get('newSiteProbes',0)
                    if coverage and report['attempted']:
                        self.coverage_sample['attempted'][k]=groups.get(k,['reserved',coverage['rows'][k]])
                        # Private work lists only. A status or headline cannot
                        # authorize a classification, business fact or publication.
                        status=task['status']
                        if status not in w.GOOD:
                            route=('find_source' if report.get('registryOnly') and not holds and status=='evidence_gap'
                                   else 'review_owner' if holds or status in ('identity_conflict','source_conflict')
                                   else 'review_rule' if status=='rule_unmatched'
                                   else 'check_alternative' if status=='fetch_error'
                                   else 'review_heading' if k in headings and coverage['rows'][k][2]==3
                                   else 'find_source')
                            self.coverage_sample['followup'].setdefault(route,[]).append(k)
                    if report['attempted']:
                        outcomes[lanes.get(k,'reserved')][task['status']]+=1
                    self.report['heldFacts'] = self.report.get('heldFacts',0)+len(holds)
                    self.report['firstChecks']+=int(not self.state['companies'][k]['attempts'])
                    self.state['companies'][k]=task
                    self.state['cursor']=k
                    self.report['investorLinksSkipped']=self.report.get('investorLinksSkipped',0)+report.get('investorLinksSkipped',0)
                    for field in ('attempted','verified','awaitingEvidence','fetchErrors','cachedDocuments','cachedSourceErrors'):
                        self.report[field]+=report[field]
                    counts=self.report['statusCounts']
                    counts[task['status']]=counts.get(task['status'],0)+1
                if i+stride<len(batch) and not self.report['timeLimitReached']:
                    self.checkpoint(self.state)
                if self.report['timeLimitReached']:
                    break
        self.report['attemptedByLane']=dict(outcomes)
        self.report['followupCounts']={k:len(v) for k,v in self.coverage_sample['followup'].items()}
        if coverage and not self.calibrating:
            track_routes(self.state,coverage,self.coverage_sample.get('sourceTrace',{}))
            last=self.state.get('batchObservation') or {}
            observed=batch_outcomes(last,coverage)
            if observed:
                self.report['observedBatchChange']=observed
            attempted={k:[lanes.get(k,'reserved'),coverage['rows'][k]]
                       for k in self.coverage_sample['attempted']}
            if attempted:
                if legal is not None:
                    previous=self.state.get('batchReviewSignals',{})
                    self.state['batchReviewSignals']={k:v for k,v in headings.items()
                        if previous.get(k)==v or (k in attempted and lanes.get(k) in ('single','double'))}
                # Several batches may share a live version. Count each ID
                # once, under its first assignment, until a newer receipt.
                if last.get('run')==coverage['run']:
                    attempted.update(last['attempted'])
                self.state['batchObservation']=dict(run=coverage['run'],attempted=attempted)
            elif observed:
                self.state.pop('batchObservation',None)
        if self.calibrating and (self.report['attempted'] or not batch):
            self.state['ruleCalibration'].update(status='completed',completedAt=w.iso(self.now()),
                selected=len(batch),attempted=self.report['attempted'],timeLimitReached=self.report['timeLimitReached'])
        self.report['queued']=sum(t['status']=='queued' for t in self.state['companies'].values() if t.get('active'))
        self.checkpoint(self.state)


def attribution_gap(product):
    """A term in an endorsement, integration list or benchmark may describe someone else."""
    leaf = product.get('direction')
    name = (product.get('productName') or '').strip()
    quotes = {q.strip() for q in [product.get('description'), *(product.get('factQuotes') or [])]
              if isinstance(q, str) and q.strip()}
    if not quotes:
        return
    if leaf == '核能' and all('硬核能力' in q and '核能' not in q.replace('硬核能力', '')
                            for q in quotes):
        return 'unrelated_word_boundary'
    if not name:
        return
    term = re.escape(name)
    if (leaf == 'CRM' and len(name.split()) >= 2
            and all(re.fullmatch(r'(?:By|Por)\s+CRM\s+' + term, q, re.I) for q in quotes)):
        return 'integration_menu'
    if leaf == 'ERP' and all(re.search(r'\byour ERP\s*\(' + term + r'\s*[,)]',q,re.I) for q in quotes):
        return 'customer_system'
    if leaf == '软件开发智能体':
        if name.lower() == 'with' and all(q.lower() == 'build with a coding agent' for q in quotes):
            return 'navigation_label'
        if all(re.match(term + r' is an open-source benchmark that measures how well .*?coding agents\b',q,re.I)
               for q in quotes):
            return 'evaluation_tool'


def attribution_reviews(companies):
    """Flag already published evidence for review without changing a single public row."""
    out = {}
    for key, entry in companies.items():
        for index, product in enumerate(entry.get('products') or []):
            reason = attribution_gap(product)
            if reason:
                out.setdefault(key, []).append(dict(index=index, reason=reason))
    return out


def unattributed_product(product, company):
    if attribution_gap(product):
        return True
    text=(product.get('description') or '').strip()
    # An airframe accessory can have its own model number and brand.
    if (product.get('direction')=='无人机' and product.get('group')=='飞行器与整机'
            and re.search(r'无人机\s*(?:用)?(?:定位|导航)终端',text)):
        return True
    # A press release may quote a partner describing its own industry.
    return bool(not product.get('productName') and company and company not in text
                and re.match(r'^[“「"‘][^，,。！？]{2,60}[，,]\s*(?:我们|我司|本公司)',text))


def retain_reviewed_paths(value, prior, state, inventory, live, bindings, frozen, now):
    """Keep the last published view when an unrelated product check lacks an owner.

    Never change the worker checkpoint. A new product, genuine ambiguity, or
    changed source must go to normal review, even if it blocks publication.
    """
    from industry_v2 import approved_product_index, approved_product
    approvals=approved_product_index()
    titles=levels.title_reviews()
    old=prior.get('subsectorDecisions',{})
    new=value.setdefault('subsectorDecisions',{})
    held={}
    protected_ids=set(frozen) | set(state.get('deferredPublication',{}))
    for key in sorted(((set(approvals)|set(titles)) & old.keys() & inventory.keys()) - protected_ids):
        d=old[key]
        row=inventory[key]
        task=state['companies'].get(key,{})
        previous=prior.get('companies',{}).get(key,{})
        current=value.get('companies',{}).get(key,{})
        if (not task.get('active') or task.get('quarantinedClassifications')
                or any((task.get('company') or {}).get(f) for f in ('identityCandidates','namesakes','legalCandidates'))
                or row.get('id')!=key or row.get('companyId')!=key or row.get('identityCandidates')
                or row.get('namesakes') or row.get('legalCandidates')
                or not d.get('legal') or bindings.get(key)!=d['legal']
                or row.get('registeredName') not in (None,'',d['legal'])
                or not d.get('url') or not d.get('headline') or d.get('method')
                or previous.get('companyId')!=key or current.get('companyId')!=key
                or previous.get('name')!=row['name'] or current.get('name')!=row['name']
                or previous.get('rootId')!=d['root'] or current.get('rootId')!=d['root']
                or any(e.get('products') or e.get('usingLastVerified') or e.get('lastVerified')
                       or (e.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                       for e in (previous,current))
                or (d['root'],d['raw'])!=levels.current(row,value.get('profileDecisions',{}).get(key,{}))
                or levels.public_path(live,key,d['root'],d['raw'])!=(d['root'],d['group'],d['direction'])
                or key in new and new[key]!=d):
            continue
        checks=[state.get(f,{}).get(d['url']) for f in ('profileChecks','subsectorChecks')]
        checks=[c for c in checks if c]
        def matches(c):
            fact=c.get('fact') or {}
            return (c.get('id')==key and c.get('legal')==d['legal']
                    and w.date_value(c.get('next'))>now and fact.get('provider')=='direct'
                    and fact.get('url')==d['url'] and fact.get('headline')==d['headline']
                    and fact.get('row')==d.get('hash') and fact.get('brand') in (row['name'],d['legal']))
        if not checks or not all(map(matches,checks)):
            continue
        levels.validate(d,key)
        if (key in titles and key not in new and previous==current
                and current.get('status')!='identity_conflict'
                and levels.reviewed_title(key,d['root'],d['raw'],d['legal'],d['url'],d['hash'],
                                         d['headline'])==(d['group'],d['direction'])):
            new[key]=dict(d)
            held[key]='retained_reviewed_header'
        elif (key in approvals and new.get(key)==d and previous.get('status')=='queued'
              and current.get('status')=='identity_conflict'
              and not current.get('evidence') and not previous.get('evidence')
              and (current.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')==0
              and current.get('reason') in ('已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                                             '当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。')
              and approved_product(key,row['name'],d['root'],d['raw'],[(d['group'],d['direction'])],
                                   d,approvals)):
            value['companies'][key]=deepcopy(previous)
            held[key]='awaiting_official_product'
    if not new:
        value.pop('subsectorDecisions',None)
    return held


def offering_path(product, root, raw):
    """Distinguish a named output from its delivery service or constituent material."""
    old = (product.get('rootId'), product.get('group'), product.get('direction'))
    description = product.get('description') or ''
    if (root=='agriculture-food' and '复合调味品' in raw
            and old==('logistics','运输与履约','物流运输')
            and re.match(r'^(?:定制)?复合酱料包[：:]',description)
            and re.search(r'风味研发到定制化酱料包、物流运输配送',description)):
        return root, '食品加工与检测', '复合调味品'
    if (root=='chips-computing' and raw in ('半导体','芯片半导体')
            and old==(root,'设备与材料','半导体材料')
            and re.fullmatch(r'SiC MOSFETs?',product.get('productName',''))
            and description.startswith(product['productName'] + ' ')
            and '半导体材料功率器件' in description and '高性能功率器件' in description):
        return root, '芯片设计', '功率器件'


def offering_pin(key, entry, legal, raw):
    product, = entry['products']
    documents = [[e['id'],e['sourceKind'],e['url'],e['contentHash'],e['subjectQuote'],e['quote']]
                 for e in entry['evidence']]
    return sha256(json.dumps([key,entry['name'],entry['rootId'],legal,raw,entry['inputFingerprint'],
                              product,documents],sort_keys=True).encode()).hexdigest()


def refine_offerings(value, inventory, blocked, reviews=None, manual=None):
    """Project a human-reviewed label without mutating facts, product IDs or the worker state."""
    if reviews is None:
        reviews = read(Path(__file__).with_name('offering-reviews.json'))
    if manual is None:
        manual = reviewed_names()
    changed = {}
    for key, pin in reviews.items():
        row = inventory.get(key,{})
        entry = value.get('companies',{}).get(key,{})
        owner = manual.get(key,{})
        legal = owner.get('registeredName','')
        raw = row.get('originalDirection','')
        if (key in blocked or not LEGAL.fullmatch(legal) or not raw or not owner.get('sources')
                or owner.get('name')!=entry.get('name') or entry.get('companyId')!=key
                or row.get('name')!=entry.get('name') or row.get('rootId')!=entry.get('rootId')
                or row.get('registeredName') not in (None,'',legal)
                or any(row.get(f) for f in ('identityWarning','namesakes','identityCandidates','legalCandidates','redirect'))
                or entry.get('usingLastVerified') or entry.get('status')!='verified'
                or not entry.get('inputFingerprint') or len(entry.get('products') or [])!=1):
            continue
        p = entry['products'][0]
        new = offering_path(p,entry['rootId'],raw)
        docs = entry.get('evidence') or []
        if (not new or not p.get('factsVerified') or not p.get('pathVerified') or not docs
                or p.get('usingLastVerified') or p.get('factQuotes')!=[p['description']]
                or [e.get('id') for e in docs]!=p.get('evidenceRefs')
                or any(e.get('sourceKind')!='official_product' or legal not in e.get('subjectQuote','')
                       or e.get('quote')!=p['description'] or not e.get('url','').startswith('https://')
                       or not re.fullmatch('[a-f0-9]{64}',e.get('contentHash','')) for e in docs)
                or offering_pin(key,entry,legal,raw)!=pin):
            continue
        copy = deepcopy(entry)
        product = copy['products'][0]
        product.update(rootId=new[0],group=new[1],direction=new[2])
        if new[2]=='复合调味品':
            product['scenarios']=[s for s in product.get('scenarios',[]) if s!='物流']
        value['companies'][key]=copy
        changed[key]=dict(product=p['id'],before=p['direction'],after=new[2],pin=pin)
    return changed


def hold_ambiguous_lines(value, prior, frozen):
    """Keep unattributed offerings in the checkpoint until the subject is clear."""
    from classification_scope import refresh_coverage
    from industry_v2 import SOURCES
    held=[]
    for key,entry in list(value['companies'].items()):
        if key in frozen:
            continue
        products=entry.get('products',[])
        uncertain=any(unattributed_product(p,entry.get('name')) for p in products)
        if not uncertain:
            if len({r for r,_,_ in levels.verified(entry)})<2 or any(p.get('productName') for p in products):
                continue
            # An independently pinned company path takes precedence over products.
            if key in SOURCES and SOURCES[key][0]==entry.get('name'):
                continue
        old=prior.get('companies',{}).get(key)
        if old and (old.get('name')!=entry.get('name') or
                    (old.get('products') and (not uncertain or old['products']==products))):
            continue
        if old:
            value['companies'][key]=deepcopy(old)
        else:
            del value['companies'][key]
        held.append(key)
    if held:
        refresh_coverage(value)
    return sorted(held)


def run(folder, statefile, output, verify, limit, fetcher=None):
    start=time.monotonic()
    now=datetime.now(w.UTC)
    import business_queue
    fetcher=fetcher or business_queue.SharedFetcher()
    state=read(statefile) if statefile.exists() else {}
    prior=read(DATA)
    inventory=w.load_inventory(fetcher.json,w.DEFAULT_BASE,('all',))
    # The latest successful financing publication supplies priority only. A public
    # report cannot approve classification or force a retry before its due time.
    recent=None
    try:
        recent=fetcher.json(urljoin(w.DEFAULT_BASE,'records/recent-financing-company-audit.json'))
        if recent.get('linkageErrors')!=0 or recent['companies']!=len(recent['items']):
            raise ValueError('Recent financing receipt is inconsistent')
        cutoff=(now.date()-timedelta(days=30)).isoformat()
        state['recentFinancing']=sorted(k for k,v in recent['items'].items()
                                        if k in inventory and v.get('latest','')>=cutoff)
        gaps=set(recent.get('completeness',{}).get('queue',[]))
        state['recentProfileGaps']=sorted(gaps.intersection(state['recentFinancing']))
        # Keep event-source leads after their financing falls outside the recent
        # priority window, so a rolling report cannot requeue an unchanged input.
        published=fetcher.json(urljoin(w.DEFAULT_BASE,'records/recent-company-evidence.json'))
        saved_leads=state.setdefault('recentFinancingLeads',{})
        for key in state['recentFinancing']:
            fact=published.get('facts',{}).get(key,{})
            entry=recent['items'][key]
            if entry.get('name')!=inventory[key]['name']:continue
            links=list(entry.get('sourceLeads',[]))
            if (entry.get('evidenceEvent')==fact.get('eventId') and fact.get('name')==inventory[key]['name']
                    and fact.get('url') and fact.get('hash')):
                links.insert(0,fact.get('evidenceUrl') or fact['url'])
            old=saved_leads.get(key,{})
            if old.get('name')==inventory[key]['name']:links.extend(old.get('links',[]))
            valid=[]
            for url in links:
                try:
                    value=w.source_document(url)
                    from recent_company import safe_lead
                    if safe_lead(value) and value not in valid:valid.append(value)
                except (w.FetchError,ValueError,TypeError):continue
            saved_leads[key]=dict(name=inventory[key]['name'],links=valid[:6])
    except (w.FetchError,ValueError,KeyError,TypeError):
        recent=None
        state.setdefault('recentFinancing',[])
        print('Recent financing priority receipt unavailable',flush=True)
    for key,value in list(state.get('recentFinancingLeads',{}).items()):
        if key not in inventory or value.get('name')!=inventory[key]['name']:
            del state['recentFinancingLeads'][key]
            continue
        inventory[key]['seedSourceUrls']=sorted(set(inventory[key].get('seedSourceUrls',[])+value.get('links',[])))
    aliases=fetcher.json(urljoin(w.DEFAULT_BASE,'records/answer-companies.json'))
    version=w.rule_version(classification_catalog())
    w.reconcile_inventory(state,inventory,version,now)
    w.restore_verified(state,prior['companies'])
    gate_changed=(state.get('profileQualityVersion')!=quality.VERSION or
                  state.get('subsectorVersion')!=levels.VERSION)
    if not limit and (verify or gate_changed or not state.get('companies')):
        raise ValueError('Profile-only refresh requires a calibrated product checkpoint')
    held={}
    frozen=protected(state)
    for key,task in state['companies'].items():
        if key not in frozen and task.get('active'):
            reasons=quality.review(task,prior['companies'].get(key,{}),now)
            if reasons:
                held[key]={k:v['reason'] for k,v in reasons.items()}
    state['profileQualityVersion']=quality.VERSION
    w.atomic_json(output/'quality-review.json',dict(version=quality.VERSION,held=held))
    sources={}
    live=fetcher.json(urljoin(w.DEFAULT_BASE,'records/industry-taxonomy.json'))
    directory,refresh=evidence.collect(state,fetcher,reviewed_names(),verify)
    discovery={'directory':directory}
    decisions,leads,summary=decide_profiles(inventory,aliases,state,prior,folder,fetcher,now,4 if verify else 48,sources,discovery)
    legal=discovery['legal']
    projects=discovery['projects']
    w.atomic_json(output/'portfolio-projects.json', dict(
        run=os.getenv('GITHUB_RUN_ID',''), archive=os.getenv('PROFILE_SOURCE_REF',''),
        leads={k:v[2] for k,v in projects.items()}))
    roots={k:r for k in inventory if k not in frozen and not inventory[k].get('identityCandidates') for r,x in [levels.current(inventory[k],decisions.get(k,{}))]
           if r!='unknown' and levels.depth(r,*levels.source_path(r,x))<3}
    summary.update(verifyOnly=verify,inventory=len(inventory),run=os.getenv('GITHUB_RUN_ID',''),
                   archiveRevision=os.getenv('PROFILE_SOURCE_REF',''),
                   projectedCompanies=len(decisions),bothApproved=sum(bool(d.get('name') and d.get('root')) for d in decisions.values()))
    w.atomic_json(output/'profile-report.json',summary)
    w.atomic_json(output/'profile-decisions.json',decisions)
    print('Profile verification',json.dumps(summary,ensure_ascii=False),flush=True)
    def save(value):
        if not verify:
            w.atomic_json(statefile,value)
            checkpoint(statefile.parent)
    receipt=coverage_snapshot(fetcher.json,inventory,recent) if not verify and not gate_changed else None
    business_sites={}
    homepages=homepage_leads(fetcher.json,receipt,inventory,state,now,frozen,leads,business_sites=business_sites)
    if receipt and limit and isinstance(fetcher,business_queue.SharedFetcher):
        # Drop only old ranking hints. Do not requeue tasks or invalidate evidence.
        stored=state.get('productSignals',{}) if state.get('signalPolicy')==evidence.SIGNAL_POLICY else {}
        signals={k:v for k,v in stored.items() if k in inventory and v[1]>w.iso(now)}
        state['signalPolicy']=evidence.SIGNAL_POLICY
        signals.update(evidence.remember_product_signals(fetcher.shards,inventory,now))
        projected_leads=evidence.projected_product_signals(fetcher.json,receipt,inventory,now)
        # A complete current index supersedes hints from isolated shards.
        # Otherwise previously shared publisher hosts immediately return.
        if projected_leads:
            signals=projected_leads
        state['productSignals']=signals
    worker=ParallelReview(state,fetcher,save,max_seconds=150 if verify else 180 if gate_changed else 900)
    if gate_changed and not worker.calibrating:
        worker.report['batchMode']='quality_calibration'
    # The issuer queue shares the same clock budget, but never mutates a running checkpoint.
    isolated={'profileChecks':state['profileChecks'],'subsectorChecks':deepcopy(state.get('subsectorChecks',{}))}
    isolated['issuerChecks']=deepcopy(state.get('issuerChecks',{}))
    isolated['pressChecks']=deepcopy(state.get('pressChecks',{}))
    isolated['primaryReviewPending']=state.get('primaryReviewPending',[])
    # Derived from the validated live receipt only, never saved as evidence.
    if receipt:
        isolated['industryOnly']={k for k,(i,c,b) in receipt['rows'].items()
                                  if i<3 and c==b==3 and k not in frozen
                                  and k not in state.get('deferredPublication',{})}
        isolated['recentFinancing']=state.get('recentFinancing',[])
    import focus_batch
    focus_links={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        focused=None
        if receipt and limit and not worker.calibrating and isinstance(fetcher,business_queue.SharedFetcher):
            skip=frozen|set(held)|set(prior.get('publicationScope',{}).get('heldCompanies',()))
            plan,more=focus_batch.plan(state,inventory,receipt,skip,limit=min(limit,400))
            focused=pool.submit(focus_batch.run,plan,inventory,legal,fetcher,set(fetcher.paused))
        releases=pool.submit(evidence.press_batch,isolated,directory,inventory,roots,fetcher,now,2 if verify else 24)
        issuers=pool.submit(evidence.stocks,isolated,directory['tickers'],legal,roots,fetcher,now,
                            4 if verify else 96 if gate_changed else 288)
        lookup=pool.submit(levels.lookup,inventory,decisions,sources,isolated,fetcher,now,4 if verify else 96 if gate_changed else 288)
        worker.run_joint(min(32,limit) if gate_changed else limit,leads,published=prior['companies'],
                         coverage=receipt,homepages=homepages,legal=legal,
                         held=prior.get('publicationScope',{}).get('heldCompanies',()))
        w.atomic_json(output/'coverage-sample.json',worker.coverage_sample)
        if receipt and limit:
            sample=product_review_sample(state['companies'],worker.coverage_sample['attempted'],worker.documents)
            sample['recoveryReviewOnly']=recovery_candidates(state['companies'],worker.coverage_sample['attempted'],worker.documents)
            w.atomic_json(output/'product-funnel.json',sample)
            worker.report['productFunnel']=sample['companies']
        worker.report['selectionRun']=worker.coverage_sample['run']
        worker.report['selectionGroups']=dict(Counter(r[0] for r in worker.coverage_sample['attempted'].values()))
        facts,checks,attempted_ids=lookup.result()
        stocks,new_stocks,market=issuers.result()
        press,news,press_ids=releases.result()
        if focused:
            focus_links=focus_batch.record(state,inventory,receipt,plan,more,focused.result(),
                                            worker.coverage_sample['attempted'],output)
    state['pressChecks']=isolated['pressChecks']
    state.update(subsectorChecks=isolated['subsectorChecks'],issuerChecks=isolated['issuerChecks'])
    extra,conflicts=evidence.choose(roots,legal,facts,stocks)
    for k,d in press.items():
        if k in extra and extra[k]['term']!=d['term']:
            conflicts.add(k)
        elif k not in extra:
            extra[k]=d
    value=w.public_output(state,prior['companies'])
    w.atomic_json(output/'published-attribution-review.json', attribution_reviews(prior['companies']))
    ambiguous=hold_ambiguous_lines(value,prior,frozen)
    offering_holds={k for k,t in state['companies'].items()
                    if t.get('profileHolds') or t.get('quarantinedClassifications')}
    offering_holds.update(state.get('primaryReviewPending',{}))
    offering_holds.update(state.get('deferredPublication',{}))
    corrected=refine_offerings(value,inventory,frozen|set(ambiguous)|set(conflicts)|set(held)|offering_holds)
    w.atomic_json(output/'offering-path-review.json',corrected)
    # Some compact rows omit the legal name. Only an unambiguous alias
    # already bound to this ID may confirm an earlier source.
    old_details=prior.get('subsectorDecisions',{})
    bindings=levels.targets(inventory,reviewed_names(),{r[0]:r[2] for r in aliases},old_details,frozen)
    if decisions:
        value['profileDecisions']=decisions
    from company_classification import public_index
    # Independent issuer summaries can refine one missing level only when
    # both original captures agree. Never resolve a competing product here.
    from company_enrichment import paired_reviews, pair_detail, paired_issuer
    paired = {}
    for k in paired_reviews().keys() & stocks.keys() & inventory.keys():
        detail = pair_detail(k)
        if (detail and k not in frozen and k not in conflicts and k not in extra
                and k not in sources and k not in facts and k not in ambiguous
                and not inventory[k].get('identityWarning')
                and paired_issuer(k,state,inventory[k])
                and stocks[k]==state['issuerChecks'][k].get('fact')):
            paired[k] = detail
    details,missing,progress,level_report=levels.decide(inventory,live,decisions,public_index(value),
        sources,facts,frozen,state.get('subsectorProgress',{}),extra,conflicts,legal,
        retained=old_details,bindings=bindings,paired_details=paired)
    if details:
        value['subsectorDecisions']=details
    retained_paths=retain_reviewed_paths(value,prior,state,inventory,live,bindings,frozen|set(conflicts),now)
    w.atomic_json(output/'retained-paths.json',retained_paths)
    details=value.get('subsectorDecisions',{})
    for k,reason in retained_paths.items():
        if reason!='retained_reviewed_header':
            continue
        missing.pop(k,None)
        projected=progress.pop(k,None)
        if projected is None:
            continue
        level_report['candidateLosses'].pop(k,None)
        for level in range(projected+1,4):
            tag='L'+str(level)
            level_report['projected'][tag]['covered']+=1
            level_report['projected'][tag]['missing']-=1
            level_report[tag]['lostVsLive']-=1
            if state.get('subsectorProgress',{}).get(k,3)>=level:
                level_report[tag]['lostVsCheckpoint']-=1
            else:
                level_report[tag]['newVsCheckpoint']+=1
    applied={k for k,d in details.items() if d.get('url')}
    direct_ids={k for k in applied if details[k].get('method','header') in ('header','intro')}
    listed_ids={k for k in applied if details[k].get('method') in ('listed','issuer_pair')}
    checks.update(appliedNew=len(direct_ids & attempted_ids),appliedReused=len(direct_ids-attempted_ids))
    market.update(appliedNew=len(listed_ids & new_stocks),appliedReused=len(listed_ids-new_stocks))
    upstream=set(sources)-discovery['added']
    eligible_stocks=set(directory['tickers']) & legal.keys()
    leads_by_id={k:[label for label,ids in (
        ('existing',upstream),('directory',discovery['added']),('listed',eligible_stocks),('press',press_ids)) if k in ids] for k in roots}
    news.update(available=len(press_ids),applied=sum(d.get('method')=='press' for d in details.values()))
    new_leads={k for k,v in leads_by_id.items() if v and k not in upstream}
    remaining={k:leads_by_id.get(k,[]) for k in missing}
    for k,tags in remaining.items():
        if missing[k][1]=='needsEvidence' and tags:
            missing[k][1]='unresolvedSource' if k in stocks else 'pendingSource'
    level_report['reasons']=dict(Counter(item[1] for item in missing.values()))
    level_report['discovery']=dict(refresh=refresh,
        conflicts=len(conflicts),additionalProjects=len(discovery['added'] & roots.keys()),
        additionalCompanies=len(new_leads),remainingWithSource=sum(map(bool,remaining.values())),
        remainingWithoutSource=sum(not v for v in remaining.values()),listed=market,press=news)
    w.atomic_json(output/'subsector-sources.json',remaining)
    w.atomic_json(output/'subsector-sample.json',dict(projects=sorted(attempted_ids),listed=sorted(new_stocks)))
    level_report.update(verifyOnly=verify,run=summary['run'],archiveRevision=summary['archiveRevision'],
                        sourceLeads=len(sources),direct=checks)
    from primary_review import audit
    review,totals=audit(inventory,value,missing,leads_by_id,frozen)
    state['primaryReviewPending']=sorted(k for k,row in review.items() if row[3]=='needs_evidence')
    w.atomic_json(output/'primary-review.json',dict(summary=totals,companies=review))
    w.atomic_json(output/'subsector-report.json',level_report)
    w.atomic_json(output/'subsector-decisions.json',details)
    w.atomic_json(output/'subsector-backlog.json',missing)
    if receipt:
        scope=frozen|set(state.get('deferredPublication',{}))|set(prior.get('publicationScope',{}).get('heldCompanies',()))
        headings=unclassified_headings(receipt,missing,inventory,decisions,sources,facts,scope,conflicts,bindings=legal)
        w.atomic_json(output/'industry-review-inbox.json',dict(run=receipt['run'],reviewOnly=headings,
            pairedReview=heading_groups(receipt,headings)))
    print('Company levels',json.dumps(level_report,ensure_ascii=False),flush=True)
    state.update(subsectorProgress=progress,subsectorVersion=levels.VERSION,subsectorReport=level_report)
    if not verify and isinstance(fetcher,business_queue.SharedFetcher):
        # Industry completeness must not exclude a due issuer from business checks.
        # Only use today's unique exchange matches and independently checked aliases.
        business_queue.run(state,inventory,fetcher,output,now,sources,frozen,coverage=receipt,projects=projects,business_sites=business_sites,focus_links=focus_links,
                           issuer_names=legal if refresh.get('rosterRefreshed') else None,
                           attempted_now=worker.coverage_sample['attempted'])
    if receipt and limit and isinstance(fetcher,business_queue.SharedFetcher):
        if not projected_leads:
            state['productSignals'].update(evidence.remember_product_signals(fetcher.shards,inventory,now))
        worker.report['indexedSourceHints']=len(state['productSignals'])
        worker.report['projectedHints']=len(projected_leads)
        worker.report['projectedAttempts']=len(projected_leads.keys() & worker.coverage_sample['attempted'].keys())
    save(state)
    active={k:t for k,t in state['companies'].items() if t.get('active')}
    checked={k:t for k,t in active.items() if t.get('status') in w.GOOD}
    report={**worker.report,'retainedPaths':dict(Counter(retained_paths.values())),
            'profileQualityVersion':quality.VERSION,
            'priorFactsHeld':sum(map(len,held.values())),
            'verifiedProductIds':len({p['id'] for t in checked.values() for p in t['result']['products']}),
            'verifiedProductCompanies':len(checked),
            'heldAmbiguousLines':ambiguous,'reservedFixed':len(protected(state)),**getattr(fetcher,'reads',{}),'inventory':len(inventory),
            'inventoryCoverage':value['inventoryCoverage'],'ruleVersion':version,
            'durationSeconds':round(time.monotonic()-start,2),'verifyOnly':verify}
    w.atomic_json(output/'company-classifications.json',value)
    w.atomic_json(output/'report.json',report)
    print('Product verification',json.dumps(report,ensure_ascii=False),flush=True)


def after_source(repo, run, get, now):
    if repo!='EthanShang777/guanshi-pilot' or not run.isdigit():
        return False
    base='repos/'+repo
    source=get(base+'/actions/runs/'+run)
    if (source['head_branch']!='main' or source['conclusion']!='success' or
            source['path']!='.github/workflows/history-source-worker.yml' or
            source['event'] not in ('schedule','workflow_dispatch') or
            source['head_repository']['full_name']!=repo):
        return False
    latest=get(base+'/commits/codex/company-classification-state')
    if w.date_value(latest['commit']['committer']['date']) > now-timedelta(minutes=55):
        return False
    recent=get(base+'/actions/workflows/company-classification.yml/runs?branch=main&per_page=50')
    return not any(r['conclusion']=='failure' and w.date_value(r['created_at'])>now-timedelta(minutes=55)
                   for r in recent['workflow_runs'])


if __name__=='__main__':
    if sys.argv[1:]==['check-source']:
        from release_order import get
        eligible=after_source(os.environ['GITHUB_REPOSITORY'],os.environ['SOURCE_RUN'],get,datetime.now(w.UTC))
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:
            print('eligible='+str(eligible).lower(),file=f)
        print('Source follow-up due:',eligible)
        sys.exit(0)
    parser=argparse.ArgumentParser()
    parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--sources',type=Path,required=True)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--verify-only',action='store_true')
    mode.add_argument('--profiles-only',action='store_true',
                      help='Refresh profiles and revalidate the saved product checkpoint without new product scans')
    args=parser.parse_args()
    run(args.sources,args.state,args.output,args.verify_only,0 if args.profiles_only else 8 if args.verify_only else 400)
