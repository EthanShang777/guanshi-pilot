"""Route completed source snapshots to candidate and review files. Never write production."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from history_queue import save, pending
from knowledge import Knowledge
from reuse import Decisions, raw_table
from qcc import historical_index
from review_memory import Reviews


def route(queue, directory):
    folder=queue/'preparation'
    tables=sorted((folder/'qcc').glob('*.json'))
    if not tables:
        return
    master=folder/'financing-master.csv'
    decisions=Decisions(directory,master=master if master.is_file() else None)
    knowledge=Knowledge(decisions,directory.parent)
    for table_path in tables:
        for page in json.loads(table_path.read_bytes())['pages']:
            for row in page['rows']:
                fields=dict(zip(page['headers'],row,strict=True))
                for a in fields['工商全称']['links']:
                    knowledge.registry.observe(fields['工商全称']['text'],a['url'],fields['投资日期']['text'],fields['投资轮次']['text'])
    for archive in sorted((folder/'reviewed-links').glob('*.json')):
        for row in json.loads(archive.read_bytes())['rows']:
            decisions.add_review(row)
    # Resolve queued versions for exact events. Hold in-flight source changes for reconciliation.
    index=historical_index(directory,queue=queue)
    for (name,day,stage), candidates in index.items():
        for cid,eid in candidates:
            # Don't restore obsolete versions of a corrected date, round or issuer.
            if eid not in decisions.rows:
                decisions.events[cid,day,stage].add(eid)
    reviews=Reviews.read(folder/"reviewed-observations.json")
    moving=any(any(path.startswith('historical-financing/') for path in e['files']) for e in pending(queue))
    for path in tables:
        raw=path.read_bytes()
        data=raw_table(json.loads(raw),decisions)
        rows=data['rows']
        selected=[reviews.resolve(row,decisions.rows) or knowledge.resolve(row) for row in rows]
        seen=Counter(eid for action,_,eid in selected if action=='candidate')
        output=[]
        for row,(action,cid,value) in zip(rows,selected,strict=True):
            if moving and action=='reuse':
                action='defer'
            if action=='candidate' and (seen[value]>1 or moving or not master.is_file()):
                action='defer'
            output.append(dict(action=action,companyId=cid,result=value,
                               needsReview=action in ('review','cross_reference'),sourceRow=row))
        report=dict(masterAvailable=master.is_file(),source=data['source'],sha256=sha256(raw).hexdigest(),counts=dict(Counter(x['action'] for x in output)),
                    needsFullPreflight=True,rows=output)
        target=folder/'routed'/(path.stem+'.json')
        if not target.exists() or json.loads(target.read_bytes())!=report:
            save(target,report)
        print(path.name,report['counts'])


if __name__=='__main__':
    route(Path(sys.argv[1]),Path('historical-financing'))
