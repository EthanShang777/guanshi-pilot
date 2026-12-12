"""One frozen, previously written snapshot. No D1 mutations or Pages publication."""
from pathlib import Path
import os,sys,json
import history_queue as h
root=Path(os.environ['RUNNER_TEMP'])
queue=root/'frozen'
state=root/'proof'
snapshot='4690dcdd85ee4b6a81d6e7c1ff1a69d5a352d410'
def expected(entries):
    if h.digest(entries)!='6cbca43c1f56a656524f7dd61adda8224fa6740dd80887dcb7cf9c2b454a1a6a':
        raise ValueError('Snapshot differs from failed run')
def adjust(ref,record,old,verified=None):
    if (h.digest(record) if record is not None else None)==old:return old
    if ref.startswith('records/company-') and isinstance(record,dict) and record.get('eventRoles'):
        if h.digest({k:v for k,v in record.items() if k!='eventRoles'})==old:return h.digest(record)
    if ref.startswith('records/institution-') and record and record.get('hasCoInvestors') is True:
        if h.digest({k:v for k,v in record.items() if k!='hasCoInvestors'})==old:return h.digest(record)
    # Whole institution histories can change as unrelated records are merged.
    # Require batch-specific backlink proof AND a byte-equivalent independent current projection.
    if ref.startswith('records/institution-') and verified and ref in verified and record and not record.get('redirect'):
        if h.digest(record)==verified[ref]:return verified[ref]
    raise ValueError('Unexplained projection drift '+ref)

def check_relations(entries):
    sys.path.insert(0,'history_worker')
    import finance_batch as fb,sync_financing as sync
    e=next(x for x in entries if x['entry']=='001382')
    filename,=e['files']
    rows=sync.read_history(Path(filename))
    web,browser=fb.web_scope(rows,Path('public'))
    if len(rows)!=48 or set(web)!=set(e['web']) or browser!=e['browser']:raise ValueError('Different pilot scope')
    for r in rows:
        url='deal.html?id='+fb.stable_id('event',r['event_id'])
        for a in json.loads(r['investors_json']):
            ident=fb.stable_id('institution',a['name'])
            name='records/institution-'+ident[:2]+'.json'
            doc=h.load(Path('public')/name)[ident]
            if doc['name']!=a['name'] or not any(row[0]==url and row[2:5]==[r['date_key'],r['round'],r['amount']] and row[7]=='company.html?id='+fb.stable_id('company',r['company_id']) for row in doc['events']):
                raise ValueError('Missing original pilot investor link '+ident)
    for entry in entries:
        if 'historical-financing/reviewed-institution-evidence.json' not in entry['files']:continue
        for sc in entry['browser']:
            kind,ident=sc['path'].split('.html?id=')
            ident=ident.split('&')[0]
            name='records/'+kind+'-'+ident[:2]+'.json'
            obj=h.load(Path('public')/name)[ident]
            if not any({v.get('source'),v.get('href')}==set(sc['links']) for v in obj.get('portfolioDisclosures',[])):
                raise ValueError('Missing portfolio evidence '+ident)
            web[name+':'+ident]=h.digest(obj)
    return web
def main():
    import d1,fund_master,institution_evidence,publish_master
    if h.git('rev-parse','HEAD',cwd=queue)!=snapshot:raise ValueError('Wrong queue')
    entries=h.pending(queue)
    expected(entries)
    files,checks,web,browser=h.compile_plan(entries,Path('.'),queue)
    pre=h.read_database(checks,'pre')
    if not all(x['final'] for x in pre):raise ValueError('Incomplete D1 version')
    h.apply_files(files,queue)
    db=d1.database()
    publish_master.build(publish_master.cloud_rows(db),fund_master.read_facts(db,d1.query),institution_facts=institution_evidence.read_facts(db,d1.query))
    verified=check_relations(entries)
    actual={};delta={};errors=[]
    for ref,old in web.items():
        name,ident=ref.rsplit(':',1)
        obj=h.public_rows((Path('public')/name).read_bytes()).get(ident)
        try:actual[ref]=adjust(ref,obj,old,verified)
        except ValueError:errors.append(ref);continue
        if actual[ref]!=old:delta[ref]=[old,actual[ref]]
    print('Checks',len(checks),'public',len(web),'Chrome',len(browser),'verified projection differences',len(delta),'unexplained',len(errors),errors[:18],flush=True)
    if errors:raise ValueError('Unexplained record mismatch')
    h.save(state/'snapshot.json',dict(snapshot=snapshot,entries=entries,files=files,checks=checks,d1Pre=pre,web=actual,originalWeb=web,verifiedProjectionDifferences=delta))
    h.save(state/'browser-scope.json',browser)
if __name__=='__main__':main()
