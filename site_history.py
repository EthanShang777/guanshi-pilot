"""Select a reproducible historical sample, stratified by last financing year."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
import re,json,sys
from website_index import read,allowed,owner,LEGAL,MARKER
def sample(root,accepted,limit):
    progress=read(accepted/MARKER)
    receipt=read(accepted/'recent-financing-company-audit.json')
    inventory=read(accepted/'company-coverage.json')
    if not (progress['run']==inventory['run']==receipt['run'] and inventory['publicationGuard']==1):
        raise ValueError('Mixed public records')
    exclude=set(receipt['items'])|set(progress['checks'])|set(read(accepted/'facts.json'))
    people={k:v for p in root.glob('company-??.json') for k,v in read(p).items() if not v.get('redirect')}
    if len(people)!=inventory['companies']:raise ValueError('Inventory drift')
    years=defaultdict(list)
    for k,v in people.items():
        if k in exclude or not allowed(v) or not LEGAL.fullmatch(owner(v)):continue
        dates=[e[1] for e in v.get('events',[]) if len(e)>1 and re.fullmatch(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}',e[1] or '')]
        if dates:
            years[max(dates)[:4]].append(k)
    total=sum(map(len,years.values()))
    out={}
    seen=0
    for year,keys in sorted(years.items()):
        seen+=len(keys)
        quota=round(limit*seen/total)-len(out)
        for k in sorted(keys,key=lambda k:sha256(('historical-sites-v1-'+k).encode()).digest())[:quota]:
            v=people[k];out[k]={'name':v['name'],'legal':owner(v),'year':year}
    return dict(list(out.items())[:limit])
if __name__=='__main__':
    selected=sample(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
    Path(sys.argv[4]).write_text(json.dumps(selected,ensure_ascii=False))
    print(len(selected))
