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
    for _,_,_,k,url in sorted(pending,key=lambda x:(x[3] not in missing,x[3] not in state.get('recentFinancing',[]),*x))[:limit]:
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
        if (key in protected_ids or rank==2 or t.get('requeueReason')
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
    # Rank only already-due tasks, preserving the mix and the dedicated website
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
    for key in ('gap','priority','other','due'):
        buckets[key]=deque(sorted(buckets[key],key=lambda k:(
            source_rank(k), key!='due' and bool(current[k].get('attempts')))))
        if coverage:
            buckets[key]=order_by_coverage(buckets[key],state,now,coverage['rows'],source_rank,
                                           sample if sample is not None else {})
    pattern=('lead','gap','priority','other','gap','due','priority','other','lead','gap')
    chosen=[]
    for i in range(limit):
        bucket=next((b for b in (pattern[i%10],'lead','priority','gap','other','due') if buckets[b]),None)
        if not bucket:
            break
        chosen.append(buckets[bucket].popleft())
    return chosen


class ParallelReview(w.Worker):
    """Only independent company copies run concurrently. Merge in selection order."""
    def run_joint(self, limit, leads, workers=4, stride=32, published=None, coverage=None):
        if self.calibrating:
            limit=min(limit,self.calibration_limit)
        groups={}
        batch=select(self.state,self.now(),limit,leads,coverage=coverage,sample=groups)
        self.coverage_sample={'run':(coverage or {}).get('run'),'attempted':{}}
        self.report.update(selected=len(batch),batchLimit=limit,timeLimitReached=False,firstChecks=0)
        def one(k):
            if self.monotonic()>=self.deadline-30:
                return
            task=deepcopy(self.state['companies'][k])
            local=w.Worker({'companies':{k:task}},self.fetcher,lambda _:None,self.base,now=self.now)
            local.deadline=self.deadline
            local.cache_lock,local.host_limits=self.cache_lock,self.host_limits
            local.documents,local.document_errors=self.documents,self.document_errors
            local.shards=self.shards
            if k in leads:
                def profile(t):
                    source=w.Worker.profile(local,t)
                    return source if source.get('websiteUrl') else dict(source,websiteUrl=leads[k])
                local.profile=profile
            local.process(k)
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
                    if coverage and report['attempted']:
                        self.coverage_sample['attempted'][k]=groups.get(k,['reserved',coverage['rows'][k]])
                    self.report['heldFacts'] = self.report.get('heldFacts',0)+len(holds)
                    self.report['firstChecks']+=int(not self.state['companies'][k]['attempts'])
                    self.state['companies'][k]=task
                    self.state['cursor']=k
                    for field in ('attempted','verified','awaitingEvidence','fetchErrors','cachedDocuments','cachedSourceErrors'):
                        self.report[field]+=report[field]
                    counts=self.report['statusCounts']
                    counts[task['status']]=counts.get(task['status'],0)+1
                if i+stride<len(batch) and not self.report['timeLimitReached']:
                    self.checkpoint(self.state)
                if self.report['timeLimitReached']:
                    break
        if self.calibrating and (self.report['attempted'] or not batch):
            self.state['ruleCalibration'].update(status='completed',completedAt=w.iso(self.now()),
                selected=len(batch),attempted=self.report['attempted'],timeLimitReached=self.report['timeLimitReached'])
        self.report['queued']=sum(t['status']=='queued' for t in self.state['companies'].values() if t.get('active'))
        self.checkpoint(self.state)


def unattributed_product(product, company):
    text=(product.get('description') or '').strip()
    # An airframe accessory can have its own model number and brand.
    if (product.get('direction')=='无人机' and product.get('group')=='飞行器与整机'
            and re.search(r'无人机\s*(?:用)?(?:定位|导航)终端',text)):
        return True
    # A press release may quote a partner describing its own industry.
    return bool(not product.get('productName') and company and company not in text
                and re.match(r'^[“「"‘][^，,。！？]{2,60}[，,]\s*(?:我们|我司|本公司)',text))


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
    worker=ParallelReview(state,fetcher,save,max_seconds=150 if verify else 180 if gate_changed else 900)
    if gate_changed and not worker.calibrating:
        worker.report['batchMode']='quality_calibration'
    # The issuer queue shares the same clock budget, but never mutates a running checkpoint.
    isolated={'profileChecks':state['profileChecks'],'subsectorChecks':deepcopy(state.get('subsectorChecks',{}))}
    isolated['issuerChecks']=deepcopy(state.get('issuerChecks',{}))
    isolated['pressChecks']=deepcopy(state.get('pressChecks',{}))
    isolated['primaryReviewPending']=state.get('primaryReviewPending',[])
    with ThreadPoolExecutor(max_workers=3) as pool:
        releases=pool.submit(evidence.press_batch,isolated,directory,inventory,roots,fetcher,now,2 if verify else 24)
        issuers=pool.submit(evidence.stocks,isolated,directory['tickers'],legal,roots,fetcher,now,
                            4 if verify else 96 if gate_changed else 288)
        lookup=pool.submit(levels.lookup,inventory,decisions,sources,isolated,fetcher,now,4 if verify else 96 if gate_changed else 288)
        worker.run_joint(min(32,limit) if gate_changed else limit,leads,published=prior['companies'],coverage=receipt)
        w.atomic_json(output/'coverage-sample.json',worker.coverage_sample)
        worker.report['selectionRun']=worker.coverage_sample['run']
        worker.report['selectionGroups']=dict(Counter(r[0] for r in worker.coverage_sample['attempted'].values()))
        facts,checks,attempted_ids=lookup.result()
        stocks,new_stocks,market=issuers.result()
        press,news,press_ids=releases.result()
    state['pressChecks']=isolated['pressChecks']
    state.update(subsectorChecks=isolated['subsectorChecks'],issuerChecks=isolated['issuerChecks'])
    extra,conflicts=evidence.choose(roots,legal,facts,stocks)
    for k,d in press.items():
        if k in extra and extra[k]['term']!=d['term']:
            conflicts.add(k)
        elif k not in extra:
            extra[k]=d
    value=w.public_output(state,prior['companies'])
    ambiguous=hold_ambiguous_lines(value,prior,frozen)
    # Some compact rows omit the legal name. Only an unambiguous alias
    # already bound to this ID may confirm an earlier source.
    old_details=prior.get('subsectorDecisions',{})
    bindings=levels.targets(inventory,reviewed_names(),{r[0]:r[2] for r in aliases},old_details,frozen)
    if decisions:
        value['profileDecisions']=decisions
    from company_classification import public_index
    details,missing,progress,level_report=levels.decide(inventory,live,decisions,public_index(value),
        sources,facts,frozen,state.get('subsectorProgress',{}),extra,conflicts,legal,
        retained=old_details,bindings=bindings)
    applied={k for k,d in details.items() if d.get('url')}
    direct_ids={k for k in applied if details[k].get('method','header') in ('header','intro')}
    listed_ids={k for k in applied if details[k].get('method')=='listed'}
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
    if details:
        value['subsectorDecisions']=details
    from primary_review import audit
    review,totals=audit(inventory,value,missing,leads_by_id,frozen)
    state['primaryReviewPending']=sorted(k for k,row in review.items() if row[3]=='needs_evidence')
    w.atomic_json(output/'primary-review.json',dict(summary=totals,companies=review))
    w.atomic_json(output/'subsector-report.json',level_report)
    w.atomic_json(output/'subsector-decisions.json',details)
    w.atomic_json(output/'subsector-backlog.json',missing)
    print('Company levels',json.dumps(level_report,ensure_ascii=False),flush=True)
    state.update(subsectorProgress=progress,subsectorVersion=levels.VERSION,subsectorReport=level_report)
    if not verify and isinstance(fetcher,business_queue.SharedFetcher):
        business_queue.run(state,inventory,fetcher,output,now,sources,frozen,coverage=receipt)
    save(state)
    active={k:t for k,t in state['companies'].items() if t.get('active')}
    checked={k:t for k,t in active.items() if t.get('status') in w.GOOD}
    report={**worker.report,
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
    parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args()
    run(args.sources,args.state,args.output,args.verify_only,8 if args.verify_only else 400)
