"""Two-stage prediction with no access to adjudications until the output is sealed."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch
from replay_investments import record, sync
from reuse import Decisions, normalized_name, flag_mixed

PRIMARY={'三元资本':31,'西科控股':23}
CONTROL={'西科天使':119}


def predict(root, out):
    out.mkdir(exist_ok=False, parents=True)
    baseline=Decisions(Path('historical-financing'), 835, root.parents[1]/'观势V2融资上线总表_20261124.csv')
    by_id=defaultdict(list)
    for event in baseline.rows.values():
        if event['company_id']:
            by_id[event['company_id']].append(event)
    for name,total in (PRIMARY|CONTROL).items():
        path,=(root/name).glob('投资界*全分页原表.json')
        table=json.loads(path.read_bytes())
        rows=[]
        for page in table['pages']:
            for pos,x in enumerate(page['rows'],1):
                actors=x.get('investors',x.get('actors',[]))
                parties={a['name'] for a in actors if a.get('name')}
                issuer=x['company'] or ''
                ids=baseline.names.get(normalized_name(issuer),set())
                candidates=[]
                for cid in sorted(ids):
                    for old in by_id[cid]:
                        try:
                            apart=abs((date.fromisoformat(old['date_key'])-date.fromisoformat(x['date'])).days)
                        except ValueError:
                            continue
                        if apart>90:
                            continue
                        labels={a.get('name') for a in json.loads(old['investors_json'] or '[]') if isinstance(a,dict)}
                        candidates.append(dict(companyId=cid,eventId=old['event_id'],round=old['round'],
                            amount=old['amount'],date=old['date_key'],daysApart=apart,
                            sourceOverlap=sorted(parties & labels),managerOverlap=name in labels))
                rows.append(dict(company=issuer,companyIds=sorted(ids),companyLinks=[dict(text=issuer,url=x.get('companyUrl'))],
                    provider='投资界',source=table['source'],page=page['position'],row=pos,
                    date=x['date'],round=x['round'],amount=x['amount'],sourceBrand=x.get('brand'),
                    sourceActors=[dict(text=a) for a in sorted(parties)], candidates=candidates,raw=x))
        assert len(rows)==total==len({(r['page'],r['row']) for r in rows})
        flag_mixed(rows)
        predictions=[]
        for r in rows:
            try:
                action,cid,value=baseline.decide(r)
            except (TypeError,ValueError) as err:
                action,cid,value='review','',str(err)
            predictions.append(dict(row=r,action=action,cid=cid,value=value))
        counts=Counter(p['value'] for p in predictions if p['action']=='candidate')
        inputs=[]
        for p in predictions:
            if p['action']=='candidate':
                if counts[p['value']]!=1:
                    p['action']='review'
                else:
                    inputs.append(record(p['row'],table['source'],p['cid'],p['value']))
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        db.execute('CREATE TABLE financing_events ('+','.join(f+' TEXT' for f in sync.FIELDS)+', PRIMARY KEY(event_id))')
        db.execute('CREATE INDEX day_index ON financing_events(date_key)')
        db.executemany('INSERT INTO financing_events VALUES ('+','.join('?' for _ in sync.FIELDS)+')',
                       ([r[f] for f in sync.FIELDS] for r in baseline.rows.values()))
        with patch.object(sync,'event_decision',return_value=None),patch.object(sync,'reviewed_company_id',return_value=None):
            sync.sync_rows(db,inputs)
            changes=db.total_changes
            sync.sync_rows(db,inputs)
            assert db.total_changes==changes
        written={r[0] for r in db.execute('SELECT event_id FROM financing_events')}-baseline.rows.keys()
        db.close()
        report=dict(institution=name,rawHash=sha256(path.read_bytes()).hexdigest(),rows=predictions,written=sorted(written))
        (out/(name+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    manifest={p.name:sha256(p.read_bytes()).hexdigest() for p in out.glob('*.json')}
    (out/'sealed.json').write_text(json.dumps(manifest,sort_keys=True))


if __name__=='__main__':
    predict(*map(Path,sys.argv[1:]))
