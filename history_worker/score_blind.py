"""Grade sealed outputs only. Never invoke the matcher during scoring."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from prepare import collect
from record_identity import stable_id

root,out=map(Path,sys.argv[1:])
hashes=json.loads((out/'sealed.json').read_bytes())
for filename,expected in hashes.items():
    assert sha256((out/filename).read_bytes()).hexdigest()==expected
answers={tuple(x['location']):x for x in collect(root).values()}
summary={}
tasks=[]
for filename in hashes:
    result=json.loads((out/filename).read_bytes())
    name=result['institution']
    counts=Counter(total=len(result['rows']))
    for p in result['rows']:
        row=p['row']
        ref=answers[(row['source'],row['page'],row['row'])]
        assert row['raw']==ref['raw']
        ids=ref.get('eventIds',[])
        written=p['value'] in result['written']
        hit=p['value'] in ids and (not ref.get('companyId') or ref['companyId'] in (p['cid'],stable_id('company',p['cid'])))
        if written:
            status='correctInsert' if hit else 'wrongInsert' if ids else 'unverifiedInsert'
        elif p['action']=='match':
            status='correctMatch' if hit else 'wrongMatch' if ids else 'unverifiedMatch'
        else:
            status='deferred'
        counts[status]+=1
        if not status.startswith('correct'):
            tasks.append(dict(institution=name,status=status,prediction=p,reference=ref))
    summary[name]=dict(counts)
print(summary)
(out/'grades.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
(out/'review.json').write_text(json.dumps(tasks,ensure_ascii=False,indent=2))
