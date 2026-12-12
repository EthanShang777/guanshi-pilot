"""Frozen source replay. Never connect to D1 or modify the source files."""
import csv
import json
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch
from reuse import Decisions, raw_table
import sync_financing as sync

samples = [('成都技转创投','*215*首轮*','*215*逐行*',215,754),
           ('西高投','*119*首配*','第802*固定ID.json',119,802),
           ('中科创星','*937*首轮*','*937条*全表*',937,793),
           ('国中资本','*360行*首配*','*360条*全表*',360,806),
           ('唐兴资本','*50行*首配*','第821*固定ID.json',50,821),
           ('陕西金资','*68行*首配*','第815*行来源归位固定ID.json',68,815),
           ('长安信托','*71行*首配*','第830*行来源归位固定ID.json',71,830),
           ('一八九六资本','*63行*首配*','第809*行来源归位固定ID.json',63,809),
           ('晟道投资','*30行*首配*','第832*行来源归位固定ID.json',30,832),
           ('西投控股','*25行*首配*','第825*行来源归位固定ID.json',25,825),
           ('追光硬科技创投','*29行*首配*','第813*行来源归位固定ID.json',29,813),
           ('西安恒信资本','*9行*首配*','第828*行来源归位固定ID.json',9,828),
           ('陕财投','*6行*首配*','第823*行来源归位固定ID.json',6,823),
           ('中兴众创投资','*20行*首配*','第811*行来源归位固定ID.json',20,811),
           ('西安产业投资基金','*3行*首配*','第826*行来源归位固定ID.json',3,826),
           ('成都博源投资','*89行*首轮*','第791*对照.json',89,791),
           ('湖北高投','*230行*首配*','第834*230行来源归位固定ID.json',230,834),
           ('西安财金','*11行*首配*','第818*行来源归位固定ID.json',11,818),
           ('财金基金','*88行*首配*','第819*行来源归位固定ID.json',88,819)]


def table(path, pattern):
    file, = path.glob(pattern)
    return json.loads(file.read_bytes())


def record(row, source, cid, eid):
    company = row.get('company') or row['rawCompany']
    actors = row['sourceActors'] + row.get('sourceCoInvestors',row.get('coInvestors',[]))
    investors = [dict(name=n,source=source) for n in dict.fromkeys(a['text'] for a in actors if a['text'] and a['text']!='-')]
    urls = [source]+[link['url'] for link in row['companyLinks'] if link['text']==company]
    return dict.fromkeys(sync.FIELDS,'') | dict(company_id=cid,event_id=eid,company_name=company,
        raw_company_key=company,date=row['date'],date_key=row['date'],round=row['round'],
        amount='未披露' if row['amount']=='-' else row['amount'], primary_sector='待归类',sector='待归类',
        investors_json=json.dumps(investors,ensure_ascii=False), sources_json=json.dumps(urls),
        date_kind=f"{row.get('provider','企查查')}第{row['page']}页第{row['row']}行")


def run(root,out,sample):
    name,first,last,size,before=sample
    folder=root/('西安财金' if name=='财金基金' else name)
    baseline=Decisions(Path('historical-financing'),before,root.parents[1]/'观势V2融资上线总表_20261124.csv')
    for prior in root.glob('*/*行来源归位固定ID.json'):
        number=int(prior.name.split('批')[0].removeprefix('第'))
        if number < before and prior.parent!=folder:
            for row in json.loads(prior.read_bytes())['rows']:
                baseline.add_review(row)
    if '--raw' in sys.argv:
        source=table(folder,name+'*企查查*投资事件*原表.json')
        if name=='湖北高投':
            # Test only the captured prefix. The live importer still rejects an incomplete table.
            assert not source['complete'] and source['declaredRows']==233 and len(source['pages'])==23
            source=dict(source,declaredRows=size,declaredPages=23,complete=True)
        data=raw_table(source,baseline)
    else:
        data=table(folder,first)
    rows=data['rows']
    decisions=[baseline.decide(row) for row in rows]
    repeats=Counter(e for action,_,e in decisions if action=='candidate')
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE financing_events ('+','.join(f+' TEXT' for f in sync.FIELDS)+', PRIMARY KEY(event_id))')
    db.execute('CREATE INDEX day_index ON financing_events(date_key)')
    db.executemany('INSERT INTO financing_events VALUES ('+','.join('?' for f in sync.FIELDS)+')',
                   ([r[f] for f in sync.FIELDS] for r in baseline.rows.values()))
    inputs=[]
    for x,(action,cid,eid) in zip(rows,decisions,strict=True):
        if action=='candidate' and repeats[eid]==1:
            inputs.append(record(x,data['source'],cid,eid))
    path=out/(name+'-隔离输入.csv')
    with path.open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=sync.FIELDS)
        writer.writeheader()
        writer.writerows(inputs)
    inputs=sync.read_history(path) if inputs else []
    with patch.object(sync,'event_decision',return_value=None), patch.object(sync,'reviewed_company_id',return_value=None), redirect_stdout(StringIO()):
        inserted,linked,held=sync.sync_rows(db,inputs)
        changes=db.total_changes
        again=sync.sync_rows(db,inputs)
        assert changes==db.total_changes and again[:2]==(0,0)
    written={r[0] for r in db.execute('SELECT event_id FROM financing_events')}-baseline.rows.keys()
    assert len(written)==inserted
    outcome=table(folder,last)
    truth={x['row']:x for x in outcome.get('rows',outcome.get('decisions'))}
    assert len(rows)==len(truth)==size==len({x['row'] for x in rows})
    stats=Counter(total=size,priorFiles=baseline.files,priorEvents=len(baseline.rows),inserted=inserted,linked=linked,held=held)
    if name=='湖北高投':
        stats['uncaptured']=3
    tasks=[]
    results=[]
    for x,(action,cid,eid) in zip(rows,decisions,strict=True):
        t=truth[x['row']]
        assert (x.get('company') or x['rawCompany'],x['date'],x['round'])==(t.get('company') or t['rawCompany'],t.get('date') or t['rawDate'],t.get('round') or t['rawRound'])
        refs=t.get('formalDisposition',{}).get('eventIds') or t.get('eventIds') or t.get('resolvedEventIds') or [t.get('eventId')]
        if action=='candidate' and repeats[eid]>1:
            action='review'
        stats[action]+=1
        ok=action!='review' and eid in refs and (action in ('match','cross_reference') or eid in written)
        if ok:
            stats[action+'Verified']+=1
        if not ok or action=='cross_reference':
            tasks.append(dict(source=data['source'],row=x,decision=[action,cid,eid],historicalOutcome=t,
                              trialWritten=eid in written, reason=('轮次差异只作交叉引用' if action=='cross_reference'
                              else eid if action=='review' else '固定ID不一致' if eid not in refs else '防重拦截')))
        results.append(dict(row=x['row'],action=action,companyId=cid,result=eid,verified=ok))
    stats['reviewTotal']=len(tasks)
    for suffix,items in [('逐行结果',results),('复核',tasks)]:
        (out/(name+'-'+suffix+'.json')).write_text(json.dumps(items,ensure_ascii=False,indent=2))
    db.close()
    return dict(stats)


if __name__=='__main__':
    root,out=map(Path,sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    summary={}
    for sample in (samples[10:] if '--new' in sys.argv else samples):
        summary[sample[0]]=run(root,out,sample)
        print(sample[0],summary[sample[0]])
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
