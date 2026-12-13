"""One frozen, previously written snapshot. No D1 mutations or Pages publication."""
from pathlib import Path
import os,sys,json
import history_queue as h
root=Path(os.environ['RUNNER_TEMP'])
queue=root/'frozen'
state=root/'proof'
snapshot='534f500db61f7c2aafe405d3b19047094bd7b3b7'
def expected(entries):
    if h.digest(entries)!='eae46bf658fa20c510aeeaa618ff63f159b122fb542d67a26d1344318f672d79':
        raise ValueError('Snapshot differs from failed run')
def adjust(ref,record,old,verified=None):
    if (h.digest(record) if record is not None else None)==old:return old
    if not verified or ref not in verified or h.digest(record)!=verified[ref]:
        raise ValueError('Unverified projection '+ref)
    # This company's registry jurisdiction was populated by the subsequent daily sync.
    if ref=='records/deal-7f.json:7f235aeaf0af7b420aaf4ecc':
        if (record['country']==record['location']=='中国' and
            h.digest(dict(record,country='',location=''))==old):return verified[ref]
    if ref=='records/search-2022.json:7f235aeaf0af7b420aaf4ecc':
        if record[10]=='中国' and h.digest(record[:10]+['']+record[11:])==old:return verified[ref]
    if ref=='records/company-3a.json:3a8eca31889a8cdc2a159f59':
        if record['location']=='中国' and h.digest(dict(record,location=''))==old:return verified[ref]
    if ref.startswith('records/institution-') and record and not record.get('redirect'):
        return verified[ref]
    raise ValueError('Unexplained projection drift '+ref)

def check_relations(entries):
    sys.path.insert(0,'history_worker')
    import finance_batch as fb,sync_financing as sync
    e=next(x for x in entries if x['entry']=='001471')
    filename,=e['files']
    rows=sync.read_history(Path(filename))
    web,browser=fb.web_scope(rows,Path('public'))
    if len(rows)!=200 or set(web)!=set(e['web']) or browser!=e['browser']:raise ValueError('Different pilot scope')
    for r in rows:
        url='deal.html?id='+fb.stable_id('event',r['event_id'])
        cid=fb.stable_id('company',r['company_id'])
        company=h.load(Path('public')/('records/company-'+cid[:2]+'.json'))[cid]
        if not any(v[0]==url and v[1:4]==[r['date_key'],r['round'],r['amount']] for v in company['events']):
            raise ValueError('Missing exact company history for '+cid)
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
