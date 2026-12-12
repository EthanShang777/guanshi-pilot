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
def adjust(ref,record,old):
    if (h.digest(record) if record is not None else None)==old:return old
    if ref.startswith('records/company-') and isinstance(record,dict) and record.get('eventRoles'):
        if h.digest({k:v for k,v in record.items() if k!='eventRoles'})==old:return h.digest(record)
    raise ValueError('Unexplained projection drift '+ref)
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
    actual={};delta={};errors=[]
    for ref,old in web.items():
        name,ident=ref.rsplit(':',1)
        obj=h.public_rows((Path('public')/name).read_bytes()).get(ident)
        try:actual[ref]=adjust(ref,obj,old)
        except ValueError:errors.append(ref);continue
        if actual[ref]!=old:delta[ref]=[old,actual[ref]]
    print('Checks',len(checks),'public',len(web),'Chrome',len(browser),'verified role extensions',len(delta),'unexplained',len(errors),errors[:18],flush=True)
    if errors:raise ValueError('Unexplained record mismatch')
    h.save(state/'snapshot.json',dict(snapshot=snapshot,entries=entries,files=files,checks=checks,d1Pre=pre,web=actual,originalWeb=web,verifiedRoleExtensions=delta))
    h.save(state/'browser-scope.json',browser)
if __name__=='__main__':main()
