"""Build a replayable financing packet. All production SQL here is read only."""
from collections import Counter, defaultdict
from contextlib import closing
from itertools import islice
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import csv, json, os, re, sqlite3, sys
import history_queue as q
import sync_financing as sync
from enqueue import enqueue
from institution_identity import participant, public_participant
from record_identity import normalized_name, stable_id
from reuse import fingerprint
from onboarding import stem
from verified_financing import close_rounds, trial_insert

ROOT=Path('historical-financing')
SOURCE=re.compile(r'https://m\.pedaily\.cn/vc/(?:invest/v|vc/)(\d+)(?:\.html|-p\d+)?/?')
COMPANY=re.compile(r'https://m\.pedaily\.cn/vc/company/\d+\.html')
ROUND=re.compile(r'天使[+]?轮|种子轮|(?:Pre-)?[A-H][0-9+]*轮')
DAY=date.today()

DAILY_LIMIT = 1000


def candidates(queue, *, visit=None, scan_state=None):
    redirects=q.load(ROOT/"reviewed-redirects.json")["institution"]
    groups=defaultdict(list)
    urls=defaultdict(set)
    names=defaultdict(set)
    actors=defaultdict(set)
    keys=defaultdict(set)
    for f in sorted((queue/'preparation/observations').glob('*.json')):
        page=q.load(f)
        if visit is not None:visit(f,page)
        for r in page['rows']:
            raw=r['raw']
            name=r['company']
            url=r['companyLinks'][0]['url']
            key=raw['sourceRow']
            urls[url].add(name)
            names[name].add(url)
            keys[name,r['date'],r['round']].add(key)
            for a in r['sourceActors']:
                if a['url']:actors[a['url']].add(a['text'])
            groups[key].append((page['profile'],page['institution'],r))
    eligible=[]
    reasons=Counter()
    for key,items in groups.items():
        rows=[r for _,_,r in items if r['action']=='candidate']
        if not rows:continue
        first=rows[0]
        name,day,stage=first['company'],first['date'],first['round']
        url=first['companyLinks'][0]['url']
        labels=sorted(set(a['text'] for a in first['sourceActors']))
        def signature(r):
            return (r['company'],r['companyLinks'][0]['url'],r['date'],r['round'],r['amount'],
                    tuple(sorted(set(a['text'] for a in r['sourceActors']))))
        if len({signature(r) for _,_,r in items})!=1 or len(keys[name,day,stage])!=1:
            reasons['inconsistent source']+=1;continue
        if len(names[name])!=1 or len(urls[url])!=1 or not COMPANY.fullmatch(url) or not name.endswith('公司'):
            reasons['issuer']+=1;continue
        if not ROUND.fullmatch(stage) or not (date(1990,1,1)<=date.fromisoformat(day)<DAY) or first.get('mixedTransfer'):
            reasons['type or day']+=1;continue
        if any(stable_id('institution',label) in redirects for label in labels):
            reasons['retired institution ID']+=1;continue
        if not 2<=len(labels)<=10 or any(participant(n).status!='具名' or participant(n).name!=n or re.search(r'未披露|个人|不详|财务顾问|自然人|匿名|其他投资|不公开|投资方未',n) for n in labels):
            reasons['investors']+=1;continue
        if not first['amount'] or any(re.search(r'[\x00-\x1f<>]|^[=+@]',v) for v in [first['amount'],name,*labels]):
            reasons['invalid fields']+=1;continue
        sources={}
        for profile,manager,r in items:
            link=SOURCE.fullmatch(r['source'])
            if not link or profile!='pedaily:'+link[1] or r['action']!='candidate':continue
            own='https://m.pedaily.cn/vc/vc/'+link[1]+'.html'
            if actors[own]!={manager} or not any(a['url']==own and a['text']==manager for a in r['sourceActors']):continue
            raw=r['raw']['text']
            if not all(v in raw for v in (name,day,stage,r['amount'],*labels)):continue
            sources.setdefault(manager,r['source'])
        if len(sources)<2:
            reasons['single or ambiguous listing']+=1;continue
        # Quarantine new labels that would change at publication. Keep the
        # original observations and the strict frozen-packet checks untouched.
        if any(public_participant(n).name != n for n in labels):
            reasons['investor display mismatch']+=1;continue
        eligible.append((key,first,labels,sorted(sources.values())))
    print('Observed IDs',len(groups),'eligible',len(eligible),'held',dict(reasons),flush=True)
    scan=queue/'preparation/capital-scan.json'
    gaps=set()
    if scan_state is not None or scan.exists():
        state=q.load(scan) if scan_state is None else scan_state
        gaps={(url,d['date'][:10]) for k,d in state['news'].items()
              if state.get('matches',{}).get(k,{}).get('status')=='check-gap' for url in d['companies']}
    def priority(item):
        r=item[1]
        return ((r['companyLinks'][0]['url'],r['date']) not in gaps,-len(item[3]),item[0])
    return sorted(eligible,key=priority)

def record(item):
    key,r,labels,links=item
    name,day,stage=r['company'],r['date'],r['round']
    cid='co:full_legal_name:'+fingerprint(normalized_name(name),32)
    eid='public:historical-disclosure:'+fingerprint(f'{cid}|{day}|{stage}',22)
    if (r['companyId'],r['result'])!=(cid,eid):return
    urls=[r['companyLinks'][0]['url'],*links]
    return dict.fromkeys(sync.FIELDS,'') | dict(date=day,date_key=day,company_name=name,company_id=cid,
        raw_company_key=name,event_id=eid,round=stage,amount=r['amount'],date_kind='投资界投资事件披露日期 '+key,
        primary_sector='待归类',sector='待归类',sources_json=sync.packed(urls),
        investors_json=sync.packed([dict(name=n,source=links[0]) for n in labels]))

def database(rows):
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE financing_events ('+','.join(f+' TEXT' for f in sync.FIELDS)+',PRIMARY KEY(event_id))')
    db.execute('CREATE INDEX days ON financing_events(date_key)')
    db.execute('CREATE INDEX company ON financing_events(company_id,date_key)')
    db.executemany('INSERT INTO financing_events VALUES ('+','.join('?' for _ in sync.FIELDS)+')',
                   ([r[k] for k in sync.FIELDS] for r in rows))
    return db

class PedailyIssuers:
    """Track issuer names, brands and sources across both portions of a mixed batch."""

    def __init__(self, rows):
        self.ids = set()
        self.names = set()
        self.links = set()
        self.reserve(rows)
        for c in q.load(ROOT/'reviewed-identities.json')['companies']:
            for name in [c.get('name'), c.get('registeredName'), *c.get('aliases', [])]:
                if name:
                    self.names.add(stem(name))

    def reserve(self, rows):
        for row in rows:
            self.ids.add(row['company_id'])
            self.names.update(stem(n) for n in [row['company_name'],
                              *re.split('[;；]',row['raw_company_key'] or '')] if n)
            self.links.update(json.loads(row['sources_json'] or '[]'))

    def select(self, items, db):
        for item in items:
            row = record(item)
            brand = item[1].get('sourceBrand')
            if (not row or row['company_id'] in self.ids or stem(row['company_name']) in self.names
                    or item[1]['companyLinks'][0]['url'] in self.links
                    or (brand and stem(brand) in self.names)):
                continue
            if not trial_insert(db, row):
                continue
            self.reserve([row])
            if brand:
                self.names.add(stem(brand))
            yield row


def disputed_events(items, incoming):
    """An overlapping source cannot win a conflicting disclosure by getting the first slot."""
    by_company = defaultdict(list)
    for _, row, actors, _ in items:
        by_company[row['companyId']].append((row, sorted(actors)))
    held = set()
    for x in incoming:
        for row, actors in by_company.get(x['cid'], ()):
            if row['result'] == x['eid']:
                if (row['company'], row['amount'], actors) != (x['company'], x['amount'], sorted(x['actors'])):
                    held.add(x['eid'])
            elif close_rounds(date.fromisoformat(row['date']), row['round'],
                              date.fromisoformat(x['day']), x['stage']):
                held.update((row['result'], x['eid']))
    return held


def choose_batch(items, incoming, rows, slots, *, qcc_reasons=None):
    """Split slots between providers, then fill vacancies from the same validated stream."""
    if slots <= 0 or not (items or incoming):
        return []
    held = set()
    if items and incoming:
        items, incoming = list(items), list(incoming)
        held = disputed_events(items, incoming)
        if held:
            print('Cross-source conflicts held', len(held), flush=True)
            items = [item for item in items if item[1]['result'] not in held]
    with closing(database(rows)) as db:
        if items:
            issuers = PedailyIssuers(rows)
            stream = issuers.select(items, db)
            if not incoming:
                return list(islice(stream, slots))
            chosen = list(islice(stream, slots // 2))
        else:
            chosen = []
        import qcc_packet
        extra = qcc_packet.choose(incoming, rows + chosen, slots - len(chosen), db,
                                  held=held, reasons=qcc_reasons)
        print('QCC candidates', len(incoming), 'selected', len(extra), flush=True)
        chosen.extend(extra)
        if items and len(chosen) < slots:
            issuers.reserve(extra)
            chosen.extend(islice(stream, slots - len(chosen)))
        return chosen


def choose(items, rows, limit):
    return choose_batch(items, [], rows, limit)


def replay(rows,chosen,path):
    with path.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=sync.FIELDS)
        writer.writeheader()
        writer.writerows(chosen)
    payload=path.read_bytes()
    if sync.read_history(path)!=chosen:raise ValueError('CSV roundtrip changed rows')
    db=database(rows)
    initial=db.total_changes
    sync.sync_history_queue(db,path.parent)
    changes=db.total_changes
    sync.sync_history_queue(db,path.parent)
    if db.total_changes!=changes or changes-initial!=len(chosen)+1:raise ValueError('Unexpected or repeated write')
    saved=db.execute('SELECT rows_added,sources_linked,rows_held FROM historical_financing_batches').fetchone()
    if tuple(saved)!=(len(chosen),0,0):raise ValueError('Import did not insert exactly this batch')
    for row in chosen:
        stored=db.execute('SELECT * FROM financing_events WHERE event_id=?',(row['event_id'],)).fetchone()
        if not stored or dict(stored)!=row:raise ValueError('Incorrect event readback')
    db.close()
    return payload


def checks_for(chosen,path,payload):
    h=q.digest_bytes(payload)
    journal=dict(digest=h,filename=path.name,sources_linked=0,rows_held=0)
    checks=[dict(template='batch_digest',key=h,before={},after={h:q.digest(journal)},newEventIds=[r['event_id'] for r in chosen])]
    for row in chosen:
        for kind,key in [('event_key',row['event_id']),('company_date_window',dict(company_id=row['company_id'],day=row['date_key']))]:
            after={row['event_id']:q.digest({k:row[k] for k in q.FIELDS[kind].split()})}
            checks.append(dict(template=kind,key=key,before={},after=after))
    return checks


def web_scope(chosen,root,*,pins=None):
    from history_projection_guard import selected_records, backlinks
    targets=set()
    links=set()
    for r in chosen:
        eid=stable_id('event',r['event_id'])
        cid=stable_id('company',r['company_id'])
        links.add('deal.html?id='+eid)
        targets.update([f'records/deal-{eid[:2]}.json:{eid}',
                        f'records/company-{cid[:2]}.json:{cid}',
                        f"records/search-{r['date'][:4]}.json:{eid}"])
    records=selected_records(root,targets)
    parties=defaultdict(set)
    web={}
    def pin(kind,identifier,suffix=None):
        path='records/'+kind+'-'+(suffix or identifier[:2])+'.json'
        obj=records(path)[identifier]
        ref=path+':'+identifier
        if ref not in web:web[ref]=q.digest(obj)
        return obj
    browser=[]
    for r in chosen:
        eid=stable_id('event',r['event_id'])
        cid=stable_id('company',r['company_id'])
        deal=pin('deal',eid)
        company=pin('company',cid)
        search=pin('search',eid,r['date'][:4])
        href='deal.html?id='+eid
        if (deal.get('companyHref')!='company.html?id='+cid or deal.get('day')!=r['date_key']
            or deal['stage']!=r['round'] or deal['amount']!=r['amount'] or search[0]!=eid
            or not any(x[0]==href for x in company['events'])
            or set(deal['sources'])!=set(json.loads(r['sources_json']))
            or set(deal['investors'])!={a['name'] for a in json.loads(r['investors_json'])}):
            raise ValueError('Projected company/event differs')
        for name,url in deal['parties']:
            iid=url.split('id=')[-1]
            parties[f'records/institution-{iid[:2]}.json:{iid}'].add(href)
        browser.extend([dict(path=href,labels=[r['round']],links=[deal['companyHref'],deal['sources'][0]]),
                        dict(path=deal['companyHref']+'&view=full',labels=[],links=[href])])
    records=selected_records(root,parties)
    for ref,expected in parties.items():
        institution=pin('institution',ref.split(':')[1])
        if not expected.issubset({item[0] for item in institution['events']}):
            raise ValueError('Missing investor backlink')
        if pins is not None:
            signature=backlinks(institution,links)
            if not signature:raise ValueError('Missing or duplicate company backlink')
            pins[ref]=signature
    return web,browser


def packet(queue,rows,funds,chosen,entries,n,project):
    import institution_evidence as ie
    with TemporaryDirectory() as temp:
        root=Path(temp)
        providers={'qcc' if r['date_kind'].startswith('企查查') else 'pedaily' for r in chosen}
        provider=next(iter(providers)) if len(providers)==1 else 'mixed'
        path=root/f'{DAY}-{provider}-verified-{n}.csv'
        payload=replay(rows,chosen,path)
        h=q.digest_bytes(payload)
        checks=checks_for(chosen,path,payload)
        seed=ie.SEED
        for prior in entries:
            if str(ie.SEED) in prior['files']:
                seed=queue/'blobs'/prior['files'][str(ie.SEED)][1]
        facts=ie.compile_evidence(q.load(seed))
        public=project(rows+chosen,funds,facts)
        pins={}
        web,browser=web_scope(chosen,public,pins=pins)
        head=os.environ['GITHUB_SHA']
        stamp=datetime.now(timezone.utc).isoformat()
        stats=dict(eventInserts=len(chosen),eventCorrections=0,fundEvidenceWrites=0,institutionEvidenceWrites=0,sameInputWrites=0)
        scope=dict(eventKeys=checks[0]['newEventIds'],journalDigests=[h],fundKeys=[],institutionKeys=[],records=sorted(web))
        proof=dict(candidate=head,readyAt=stamp,replay=stats)
        entry=dict(schema=1,pinnedBacklinks=pins,batches=[n],files={str(ROOT/path.name):[None,h]},checks=checks,web=web,
                   browser=browser,perBatch={str(n):scope},perBatchProof={str(n):proof},**proof)
        q.verify_batch_scope(entry|dict(entry=str(n)))
        return entry,payload


def stage(queue,entry,payload,check,*,commit=True):
    h=q.digest_bytes(payload)
    n=entry['batches'][0]
    with TemporaryDirectory() as temp:
        work=Path(temp)
        (work/h).write_bytes(payload)
        path=work/f'{n:06}.json'
        q.save(path,entry)
        trial=work/'trial'
        previous=q.pending(queue)
        files,*_=q.compile_plan(previous,Path('.'),queue)
        for chain in files.values():
            (trial/'blobs').mkdir(parents=True,exist_ok=True)
            (trial/'blobs'/chain[-1]).write_bytes((queue/'blobs'/chain[-1]).read_bytes())
        if enqueue(path,work,trial)!=2 or enqueue(path,work,trial)!=0:
            raise ValueError('Queue replay not exact')
        _,checks,web,browser=q.compile_plan(previous+q.pending(trial),Path('.'),trial)
        result=check(checks,'pre')
        if Counter(map(q.check_key,result))!=Counter(map(q.check_key,checks)):
            raise ValueError('Missing preflight result')
        keys={q.check_key(c) for c in entry['checks']}
        if any(i['rows'] for i in result if q.check_key(i) in keys):
            raise ValueError('Unexpected existing company, event or journal')
        if commit and enqueue(path,work,queue)!=2:
            raise ValueError('Queue changed')
        print('Prechecked',n,len(entry['checks']),'new checks;',len(web),'web targets;',len(browser),'browser scenarios',flush=True)
        if commit:
            return {'ready/'+path.name:q.digest_bytes(path.read_bytes()), 'blobs/'+h:h}


def projection(rows,funds,facts):
    import publish_master
    publish_master.build(rows,funds,institution_facts=facts)
    return publish_master.OUT


PILOT='b98ac2c1ce284d34821824684f40e18de41187f4bf256871545043ac1944db9e'

def outstanding(queue,entries):
    pending=[]
    with TemporaryDirectory() as tmp:
        for entry in entries:
            for file,(before,h) in entry['files'].items():
                if file in ('historical-financing/reviewed-institution-evidence.json','institution-fund-lps.json'):continue
                if before is not None or not re.fullmatch(r'historical-financing/\d{4}-\d{2}-\d{2}-(?:pedaily|qcc|mixed)-verified-\d+\.csv',file):
                    return None
                path=Path(tmp)/Path(file).name
                payload=(queue/'blobs'/h).read_bytes()
                if q.digest_bytes(payload)!=h:raise ValueError('Pending CSV changed')
                path.write_bytes(payload)
                rows=sync.read_history(path)
                if checks_for(rows,path,payload)!=entry['checks']:
                    raise ValueError('Pending CSV and checks differ')
                pending.extend(rows)
    return pending


def pilot_accepted(queue):
    path=queue/'receipts'/('001382-'+PILOT+'.json')
    if not path.is_file():return False
    ack=q.load(path)
    return (ack.get('version'),ack.get('status'),ack.get('entry'),ack.get('batches'))==(PILOT,'accepted','001382',[1382])


def evidence_keys(queue,entries):
    import institution_evidence as ie
    seed=ie.SEED
    for prior in entries:
        if str(ie.SEED) in prior['files']:
            seed=queue/'blobs'/prior['files'][str(ie.SEED)][1]
    return {normalized_name(o['companyName']):o['companyKey'] for o in q.load(seed) if 'companyKey' in o}


def shadow_qcc(rows, incoming):
    """One non-staging replay for the linkage audit and manual preflight."""
    incoming = list(incoming)
    ids = {x['eid'] for x in incoming}
    pending = ids - {row['event_id'] for row in rows}
    reasons = {}
    selected = choose_batch([], incoming, rows, len(ids), qcc_reasons=reasons)
    accepted = {row['event_id'] for row in selected}
    if len(accepted) != len(selected) or not accepted <= pending:
        raise ValueError('Duplicate or unbound QCC replay')
    if selected:
        with TemporaryDirectory() as tmp:
            replay(rows, selected, Path(tmp)/'isolated.csv')
    held = pending - accepted
    if set(reasons) != held:
        raise ValueError('QCC replay decisions do not cover pending events')
    if held:
        print('QCC hold reasons',json.dumps(Counter(reasons.values()),sort_keys=True),flush=True)
    print('QCC candidate rows',len(incoming),'distinct',len(ids),'outside D1',len(pending),
          'isolated replay',len(accepted),'held',len(held),'no enqueue',flush=True)
    for label, group in [('held',held), ('replayed',accepted)]:
        for key in sorted(group):
            print('QCC',label,stable_id('event',key))
    return selected


def awaiting_acceptance(db, prior, query):
    # A hit can only defer work. A miss never authorizes a packet, and the
    # normal full projection still rechecks the IDs if another writer raced.
    if not prior:
        return False
    keys=sorted({r['event_id'] for r in prior})
    return bool(query(db, 'SELECT event_id FROM financing_events WHERE event_id IN '
                      '(SELECT value FROM json_each(?)) LIMIT 1',[json.dumps(keys)]))


def independently_writable(items,incoming,rows,slots):
    """Read QCC only to hold disagreements. Never use it to assemble a new packet."""
    items=list(items)
    held=disputed_events(items,incoming)
    filtered=[item for item in items if item[1]['result'] not in held]
    if held:
        print('Cross-source conflicts held',len(held),flush=True)
    return choose_batch(filtered,[],rows,slots)


def main(queue,limit):
    import publish_master,d1,fund_master
    entries=q.pending(queue)
    q.compile_plan(entries,Path('.'),queue)
    prior=outstanding(queue,entries)
    if prior is None or len(prior)>=limit:
        print('Awaiting existing packet acceptance or daily capacity')
        return
    items=candidates(queue)
    import qcc_packet
    incoming=list(qcc_packet.inbox(queue))
    restricted=evidence_keys(queue,entries)
    items=[i for i in items if normalized_name(i[1]['company']) not in restricted]
    incoming=[x for x in incoming if restricted.get(normalized_name(x['company']),x['cid'])==x['cid']]
    if not items and not incoming:return
    db=d1.database()
    if not (incoming and os.getenv('GITHUB_EVENT_NAME')=='workflow_dispatch') and awaiting_acceptance(db,prior,d1.query):
        print('Outstanding events already present. Awaiting acceptance without rewriting.')
        return
    rows=publish_master.cloud_rows(db)
    if prior:
        seen={r['event_id'] for r in rows}
        if any(r['event_id'] in seen for r in prior):
            if incoming and os.getenv('GITHUB_EVENT_NAME')=='workflow_dispatch':
                trial=shadow_qcc(rows,incoming)
                if trial:
                    import institution_evidence as ie
                    projected=projection(rows+trial,fund_master.read_facts(db,d1.query),ie.read_facts(db,d1.query))
                    web,browser=web_scope(trial,projected)
                    print('QCC isolated projection',len(web),'records',len(browser),'scenarios; no enqueue',flush=True)
            print('Outstanding events already present. Awaiting acceptance without rewriting.')
            return
        with TemporaryDirectory() as tmp:
            replay(rows,prior,Path(tmp)/'outstanding.csv')
    chosen=independently_writable(items,incoming,rows+prior,limit-len(prior))
    if not chosen:return
    funds=fund_master.read_facts(db,d1.query)
    n=max(b for area in ('ready','receipts') for p in (queue/area).glob('*.json') for b in q.load(p)['batches'])+1
    fund_versions=[e['files'][str(fund_master.SEED)] for e in entries if str(fund_master.SEED) in e['files']]
    if fund_versions:
        old=fund_master.SEED.read_bytes()
        new=(queue/'blobs'/fund_versions[-1][1]).read_bytes()
        base=json.loads(old)
        merged=json.loads(new)
        if merged[:len(base)]!=base or len(merged)<=len(base):
            print('Waiting for fund update acceptance')
            return
        extra=merged[len(base):]
        if {f['fundId'] for f in extra}&{r[2] for r in funds}:
            print('Waiting for written fund acknowledgement')
            return
        from fund_packet import replay as fund_replay
        funds=fund_replay(funds,extra)
        try:
            fund_master.SEED.write_bytes(new)
            entry,payload=packet(queue,rows+prior,funds,chosen,entries,n,projection)
        finally:
            fund_master.SEED.write_bytes(old)
    else:
        entry,payload=packet(queue,rows+prior,funds,chosen,entries,n,projection)
    if not pilot_accepted(queue):
        stage(queue,entry,payload,q.read_database,commit=False)
        print('Shadow only until 1382 accepted. Pending',len(prior),'additional',len(chosen),flush=True)
        return
    outputs=stage(queue,entry,payload,q.read_database)
    print('Prepared financing batch',n,len(chosen),flush=True)
    return outputs


if __name__=='__main__':
    outputs=main(Path(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)>2 else DAILY_LIMIT)
    if os.getenv('PREFLIGHT_RECEIPTS')=='1':
        q.save(Path('.finance-outputs.json'),outputs)
