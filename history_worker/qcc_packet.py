"""Candidate-only QCC inbox. Raw tables and browser state stay on the collector."""
from collections import defaultdict
from datetime import date,timedelta
from functools import lru_cache
import json,re
from pathlib import Path
from record_identity import normalized_name, stable_id
from reuse import fingerprint
from institution_identity import participant
from onboarding import stem
import sync_financing as sync
from verified_financing import blocked, close_rounds, trial_insert

LEGAL=re.compile(r'(?:[A-Za-z].{2,}(?:\bInc\.?|\bAG|\bGmbH|\bLtd\.?|\bLimited|\bLLC)|.{3,}(?:香港|[體藥聯無康數術際滬麥]).*有限公司|.{3,}股份有限公司)$',re.I)
ROUND=re.compile(r'(?:Pre-)?[A-H][0-9+]*轮|天使[+]?轮|种子轮|战略融资|股权融资|Pre-IPO|定向增发')
def identity(name,day,stage):
    cid='co:full_legal_name:'+fingerprint(normalized_name(name),32)
    return cid,'public:historical-disclosure:'+fingerprint(f'{cid}|{day}|{stage}',22)

def short(name):
    return re.sub(r'(?i)(?:inc|gmbh|limited|ltd|llc|ag)$','',re.sub(r'[\s.,，。]','',stem(name)))

@lru_cache(maxsize=8192)
def valid_actor(name):
    actor=participant(name)
    return (actor.status=='具名' and actor.name==name and participant(name,parse_news=True).name==name
            and not re.search(r'未披露|匿名|不详|财务顾问|其他投资|未公开|等\d|…|，|、|\.\.\.',name))

def valid(x):
    if not isinstance(x,dict) or set(x)!=set('company brand day stage amount actors source firm cid eid page row'.split()):return False
    if not isinstance(x['actors'],list) or not 1<=len(x['actors'])<=60:return False
    if any(type(x[k])!=int or x[k]<1 for k in ['page','row']):return False
    if any(not isinstance(v,str) or len(v)>300 or re.search(r'[\x00-\x1f<>]|^[=+@]',v) for v in [*x['actors'],*(v for k,v in x.items() if k not in ('actors','page','row'))]):return False
    try:d=date.fromisoformat(x['day'])
    except ValueError:return False
    n=x['company']
    if not n or n=='-' or not x['cid'] or x['cid'].startswith('mirror:') or d>date.today() or d.isoformat()!=x['day'] or not ROUND.fullmatch(x['stage']):return False
    if not re.fullmatch(r'https://www.qcc.com/investor/[a-f0-9]{32}\.html',x['source']):return False
    if x['firm']:
        if not re.search('公司|合伙企业|研究院|中心',n):return False
        if not re.fullmatch(r'https://www.qcc.com/firm/[a-f0-9]{32}\.html',x['firm']):return False
    elif not LEGAL.fullmatch(n):return False
    if not all(valid_actor(a) for a in x['actors']):return False
    if len(set(x['actors']))!=len(x['actors']):return False
    return x['eid']=='public:historical-disclosure:'+fingerprint(f"{x['cid']}|{x['day']}|{x['stage']}",22)

def record(x):
    return dict.fromkeys(sync.FIELDS,'')|dict(company_name=x['company'],company_id=x['cid'],event_id=x['eid'],
        raw_company_key=x['company'],date=x['day'],date_key=x['day'],round=x['stage'],amount=x['amount'],
        date_kind=f"企查查投资事件披露日期 第{x['page']}页 第{x['row']}行",primary_sector='待归类',sector='待归类',
        sources_json=sync.packed([v for v in [x['source'],x['firm']] if v]),
        investors_json=sync.packed([dict(name=n,source=x['source']) for n in x['actors']]))

def inbox(queue):
    from itertools import zip_longest
    groups=[]
    for path in sorted((queue/'preparation/qcc-candidates').glob('*.json')):
        if not re.fullmatch('[a-f0-9]{32}',path.stem):raise ValueError('Invalid investor ID')
        items=json.loads(path.read_bytes())
        if not isinstance(items,list):raise ValueError('Invalid QCC candidate table')
        for x in items:
            if not valid(x) or not x['source'].endswith('/'+path.stem+'.html'):raise ValueError('Invalid QCC candidate')
        groups.append([x for x in items if not blocked(x)])
    # Interleave institutions while preserving order and conflict checks within each table.
    for tranche in zip_longest(*groups):
        yield from (x for x in tranche if x is not None)

def disclosed_subjects():
    """Include reviewed companies whose public card has no financing event yet."""
    from institution_evidence import SEED, compile_evidence
    root=SEED.parent
    entries=json.loads(SEED.read_bytes())
    compile_evidence(entries)  # verifies the reviewed company key against its public ID
    subjects=defaultdict(set)
    for row in entries:
        if row.get('companyKey'):
            subjects[short(row['companyName'])].add(row['companyId'])
    registrations=json.loads((root/'reviewed-company-registrations.json').read_bytes())
    for key,row in registrations.items():
        subjects[short(row['registeredName'])].add(key)
    return subjects


def choose(items,rows,limit,db,*,held=frozenset(),reasons=None):
    if limit<=0:return []
    partial=defaultdict(set)
    names=defaultdict(set);links=defaultdict(set);timeline=defaultdict(list);existing=set()
    for r in rows:
        cid=r['company_id'];existing.add(r['event_id'])
        for n in [r['company_name'],*re.split('[;；]',r['raw_company_key'] or '')]:
            if n:names[short(n)].add(cid)
        for u in json.loads(r['sources_json'] or '[]'):
            if isinstance(u,str) and '/firm/' in u:links[u].add(cid)
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',r['date_key']):timeline[cid].append((date.fromisoformat(r['date_key']),r['round']))
        for value in (r['date_key'],r['date']):
            if value and len(value) in (4,7):partial[cid].add(value)
    for c in json.loads(Path('historical-financing/reviewed-identities.json').read_bytes())['companies']:
        for n in [c.get('name'),c.get('registeredName'),*c.get('aliases',[])]:
            if n:names[short(n)].add(c['id'])
    # Index all observations before accepting anything. A second source may
    # corroborate the first, disagree with it, or identify a competing round.
    by_name=defaultdict(set);by_link=defaultdict(set);events=defaultdict(set)
    evidence=defaultdict(dict)
    pending=defaultdict(dict)
    for x in items:
        if not valid(x):raise ValueError('Invalid QCC fields')
        by_name[short(x['company'])].add((x['cid'],x['firm']))
        if x['firm']:by_link[x['firm']].add(x['cid'])
        eid=x['eid']
        events[eid].add((x['company'],x['brand'],x['firm'],x['cid'],x['day'],x['stage'],
                         x['amount'],tuple(sorted(x['actors']))))
        if eid in existing:continue
        if blocked(x):
            if reasons is not None and eid not in evidence:reasons[eid]='blocked'
            continue
        evidence[eid].setdefault(x['source'],x)
        pending[x['cid']][eid]=(date.fromisoformat(x['day']),x['stage'])
    reviewed=disclosed_subjects()
    def rejection(eid,x):
        # Return the first failing check so one event has exactly one review reason.
        if eid in held:return 'cross_source'
        cid=x['cid'];n=short(x['company']);u=x['firm'];d=date.fromisoformat(x['day'])
        if len(events[eid])!=1:return 'conflicting_disclosures'
        if len(by_name[n])!=1 or len(by_link[u])>1:return 'candidate_identity'
        if not n or (names[n]|names[short(x['brand'])]|links[u])-{cid}:return 'existing_identity'
        # A same-name legal ID must not duplicate a credit-code-based
        # company. Do not guess the canonical entity or rewrite event IDs.
        known=reviewed.get(n,set())|reviewed.get(short(x['brand']),set())
        if known-{stable_id('company',cid)}:return 'reviewed_identity'
        if cid not in names[n] and cid!=identity(x['company'],x['day'],x['stage'])[0]:return 'unbound_identity'
        if any(k in partial[cid] for day in (d-timedelta(days=14),d+timedelta(days=14)) for k in (day.isoformat()[:4],day.isoformat()[:7])):return 'partial_date'
        if any(close_rounds(d,x['stage'],day,stage) for day,stage in timeline[cid]):return 'existing_round'
        if any(other!=eid and close_rounds(d,x['stage'],day,stage)
               for other,(day,stage) in pending[cid].items()):return 'pending_round'

    chosen=[]
    for eid,corroboration in evidence.items():
        x=next(iter(corroboration.values()))
        reason=rejection(eid,x)
        if reason:
            if reasons is not None:reasons[eid]=reason
            continue
        u=x['firm']
        r=record(x)
        if len(corroboration)>1:
            urls=[x['source'],*sorted(set(corroboration)-{x['source']})]
            r['sources_json']=sync.packed(urls+([u] if u else []))
            r['date_kind']='企查查投资事件披露日期 '+ '；'.join(
                f"来源{i}第{corroboration[url]['page']}页第{corroboration[url]['row']}行"
                for i,url in enumerate(urls,1))
        if not trial_insert(db,r):
            if reasons is not None:reasons[eid]='trial_rejected'
            continue
        chosen.append(r)
        names[short(x['company'])].add(x['cid'])
        if len(chosen)>=limit:break
    return chosen
