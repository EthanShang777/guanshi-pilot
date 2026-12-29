"""Re-fetch source documents without credentials. Only queue new, unambiguous funds."""
from pathlib import Path
from datetime import datetime,timezone
import json,re,os,sys,sqlite3
import history_queue as q
import fund_master as fm

def identity(name):return fm.token('institution'+name)

def convert(doc,parsed,blocked):
    if parsed.get('status')!='balanced-table' or len(parsed['funds'])!=1:return
    name=parsed['funds'][0]
    if len(parsed['managers'])>1 or not parsed.get('currentTable'):return
    if any(p['roundingDifference'] for p in parsed['partners']):return
    if any(identity(n) in blocked for n in [name,*parsed['managers'],*[p['name'] for p in parsed['partners']]]):return
    if name in [p['name'] for p in parsed['partners']]:return
    manager=next(iter(parsed['managers']),'')
    gps=[];lps=[]
    for p in parsed['partners']:
        part=dict(name=p['name'],existingInstitution=identity(p['name']),role=p['role'],
                  disclosedContributionCny=p['committedCny'],disclosedPercent=p['percent'],source=doc['source'])
        (gps if p['role']=='普通合伙人' else lps).append(part)
    if not lps or not gps or set(parsed['gps'])!={p['name'] for p in gps}:return
    source=dict(date=doc['date'],dateKind='公告披露日',issuer=doc['title'].split('：')[0],url=doc['source'],
                lpScope='按公告认缴出资表列示可识别的机构有限合伙人，不含自然人。',generalPartners=gps)
    return dict(fundName=name,fundId=identity(name),managerName=manager,managerId=identity(manager) if manager else '',
                sizeCny=None,capitalBasis='认缴出资额',otherLpCount=0,partners=lps,source=source,reviewedInvestments=[])

def verify_sources(queue):
    from capital_scan import get,pdf,PDF
    existing={r['fundId'] for f in [fm.SEED,Path('capital-work-disclosures.json')] for r in q.load(f)}
    blocked=q.load(Path('historical-financing/reviewed-redirects.json'))['institution']
    path=queue/'preparation/capital-scan.json'
    state=q.load(path) if path.exists() else {}
    found={}
    for key,doc in sorted(state.get('docs',{}).items(),reverse=True):
        if doc.get('status')!='balanced-table':continue
        if not re.fullmatch(r'finalpage/\d{4}-\d\d-\d\d/\d+\.pdf',key,re.I) or doc['source']!=PDF+key or doc['date']!=key.split('/')[1]:raise ValueError('Source mismatch')
        if any(identity(n) in existing for n in doc['funds']):continue
        try:
            data=get(PDF+key)
            if q.digest_bytes(data)!=doc['sha256']:raise ValueError('Changed PDF')
            parsed=pdf(data)
        except (OSError,ValueError) as e:
            print('::warning::Hold',key,type(e).__name__)
            continue
        if any(doc.get(k)!=parsed[k] for k in ('funds','gps','managers','partners','otherRows')):continue
        seed=convert(doc,parsed,blocked)
        if seed:found.setdefault(seed['fundId'],[]).append(seed)
        if len(found)>=10:break
    return [r[0] for r in found.values() if len(r)==1]

def replay(rows,seeds):
    from sync_financing import query
    with sqlite3.connect(':memory:') as db:
        db.row_factory=sqlite3.Row
        fm.ensure_schema(db,query)
        db.executemany('INSERT INTO fund_master_facts VALUES (?,?,?,?,?,?,?)',rows)
        additions=fm.seed_facts(seeds)
        before=db.total_changes
        fm.save_facts(db,query,additions,rows)
        updated=fm.read_facts(db,query)
        changed=db.total_changes
        if changed-before!=len(additions) or not set(additions)<=set(updated):raise ValueError('Fund readback mismatch')
        fm.save_facts(db,query,additions,updated)
        if db.total_changes!=changed:raise ValueError('Fund replay wrote rows')
    return updated

def prepare(queue,seeds):
    import d1,publish_master,institution_evidence as ie,finance_batch as fb
    entries=q.pending(queue)
    files,*_=q.compile_plan(entries,Path('.'),queue)
    if str(fm.SEED) in files:
        print("Awaiting previous fund packet")
        return
    prior=fb.outstanding(queue,entries)
    if not seeds or prior is None:
        print('No independent fund packet ready')
        return
    db=d1.database()
    if fb.awaiting_acceptance(db,prior,d1.query):
        print('Previous release awaiting acceptance')
        return
    facts=fm.read_facts(db,d1.query)
    active={r[2] for r in facts}
    seeds=[s for s in seeds if s['fundId'] not in active]
    if not seeds:return
    rows=publish_master.cloud_rows(db)
    if {r['event_id'] for r in prior}&{r['event_id'] for r in rows}:
        print('Previous release awaiting acceptance')
        return
    after=replay(facts,seeds)
    evidence=ie.SEED
    if str(evidence) in files:evidence=queue/'blobs'/files[str(evidence)][-1]
    original=fm.SEED.read_bytes()
    payload=q.canonical(json.loads(original)+seeds)+b'\n'
    try:
        fm.SEED.write_bytes(payload)
        coverage=publish_master.build(rows+prior,after,institution_facts=ie.compile_evidence(q.load(evidence)))
    finally:
        fm.SEED.write_bytes(original)
    checks=[];browser=[];web={}
    def pin(kind,key):
        name='records/'+kind+'-'+key[:2]+'.json'
        obj=q.load(publish_master.OUT/name)[key]
        web[name+':'+key]=q.digest(obj)
        return obj
    for seed in seeds:
        fid=seed['fundId']
        derived=fm.coverage_facts({fid:coverage[fid]})
        complete=fm.seed_facts([seed])+derived
        checks.append(dict(template='fund_facts',key=fid,before={},after={r[0]:q.digest(dict(zip(fm.FIELDS,r))) for r in complete}))
        fund=pin('capital-fund',fid)
        pin('institution',fid)
        if fund['versions'][-1]['source']['url']!=seed['source']['url']:raise ValueError('Fund version changed')
        browser.append(dict(path='capital.html?kind=fund&id='+fid,labels=[seed['fundName']],links=[seed['source']['url']]))
        for p in seed['partners']:
            lid=p['existingInstitution']
            lp=pin('capital-lp',lid)
            if not any(v['fundId']==fid and v['partner']['disclosedContributionCny']==p['disclosedContributionCny'] for v in lp['versions']):raise ValueError('LP backlink')
            browser.append(dict(path='capital.html?kind=lp&id='+lid,labels=[p['name']],links=[]))
    n=max(b for area in ('ready','receipts') for p in (queue/area).glob('*.json') for b in q.load(p)['batches'])+1
    stats=dict(eventInserts=0,eventCorrections=0,fundEvidenceWrites=len(after)-len(facts),institutionEvidenceWrites=0,sameInputWrites=0)
    proof=dict(candidate=os.environ['GITHUB_SHA'],readyAt=datetime.now(timezone.utc).isoformat(),replay=stats)
    scope=dict(eventKeys=[],journalDigests=[],fundKeys=[s['fundId'] for s in seeds],institutionKeys=[],records=sorted(web))
    entry=dict(schema=1,batches=[n],checks=checks,browser=browser,web=web,perBatch={str(n):scope},perBatchProof={str(n):proof},
               files={str(fm.SEED):[q.digest_bytes(original),q.digest_bytes(payload)]},**proof)
    outputs=fb.stage(queue,entry,payload,q.read_database)
    print('Fund packet',n,len(seeds),'funds',sum(len(s['partners']) for s in seeds),'institutional LP relations')
    return outputs

if __name__=='__main__':
    mode,queue,cache=sys.argv[1:]
    if mode=='verify':q.save(Path(cache),verify_sources(Path(queue)))
    elif mode=='stage':
        outputs=prepare(Path(queue),q.load(Path(cache)))
        if os.getenv('PREFLIGHT_RECEIPTS')=='1':
            q.save(Path('.fund-outputs.json'),outputs)
