"""Free, name-only public indexes. Never pass labels or stored domain hints."""
from concurrent.futures import ThreadPoolExecutor
from subprocess import TimeoutExpired
from threading import Lock
import time

from site_rank import rank
from site_probe import verify, identity
from site_search import search
from site_decision import predict,accepted
from website_index import host,home,owner,allowed

class Channel:
    def __init__(self, engine):
        self.engine=engine
        self.lock=Lock()
        self.next=0
        self.failed=0
        self.paused=False

    def lookup(self, row, until):
        with self.lock:
            if self.paused or max(time.monotonic(),self.next)>=until:
                return dict(status='paused' if self.paused else 'timeout',pages=[])
            time.sleep(max(0,self.next-time.monotonic()))
            self.next=time.monotonic()+1.6
            try:
                result=search(row,self.engine)
            except (ValueError,OSError,TimeoutExpired):
                result=dict(status='error',pages=[])
            self.failed=0 if result['pages'] else self.failed+1
            if self.failed>=5 or result['status'] in ('302','202','403','429','challenge'):
                self.paused=True
            return result

class Indexes:
    def __init__(self):
        self.channels=[Channel(e) for e in ('japan','so','naver','ddg')]

    def lookup(self, k, row, until):
        results=[]
        for c in self.channels:
            result=c.lookup(row,until)
            results.append((c.engine,{k:result}))
        return results

def shortlist(names,streams):
    results=rank(names,streams)
    for k,items in results.items():
        results[k]=[x for x in items if x['score']>=6 and
                    (x['brand'] or x['full'] or x['lex'] or x['votes']>=2 or x['field'])][:3]
    return results

def discover(names,reader,until):
    channels=Indexes().channels
    def lane(channel):
        found={}
        for k,row in names.items():
            result=channel.lookup(row,until)
            if result['status'] in ('paused','timeout'):break
            found[k]=result
        return channel.engine,found
    with ThreadPoolExecutor(max_workers=4) as pool:
        streams=list(pool.map(lane,channels))
    ranking=shortlist(names,streams)
    def check(k):
        hosts=[h['host'] for h in ranking[k]]
        return k,verify(k,identity([names[k]['name'],names[k]['legal']]),hosts,reader,until)
    with ThreadPoolExecutor(max_workers=12) as pool:
        proofs=dict(pool.map(check,names))
    return dict(status={tag:{k:r['status'] for k,r in records.items()} for tag,records in streams},
                ranking=ranking,proofs=proofs)

def resolve(k,row,ranking,proofs):
    if not allowed(row) or set(proofs)!={x['host'] for x in ranking}:
        return None
    result=predict(ranking,proofs)
    match=accepted(result)
    if match:
        proof=match['proof']
        origin=home(proof['url'])
        if origin and host(origin).removeprefix('www.')==match['host'].removeprefix('www.'):
            return dict(url=origin,method='public_index',basis=match['basis'],name=row['name'],
                        source=proof['url'],digest=proof['hash'])

def lookup(k,row,reader,until):
    name=dict(name=row['name'],legal=owner(row))
    streams=reader.indexes.lookup(k,name,until)
    statuses={tag:records[k]['status'] for tag,records in streams}
    ranking=shortlist({k:name},streams)[k]
    sites=[v['host'] for v in ranking]
    proofs=verify(k,row,sites,reader,until)
    detail=dict(providers=statuses,search='results' if sites else
                'empty' if 'ok' in statuses.values() else 'unavailable',
                pages=sum(len(group) for group in proofs.values()),candidates=len(sites))
    if time.monotonic()>=until or 'timeout' in statuses.values():
        return None,dict(detail,timeout=True)
    if sites and all(p.get('status') for docs in proofs.values() for p in docs):
        detail['search']='unavailable'
    return resolve(k,row,ranking,proofs),detail
