"""Generate the discovery view from local public records only."""
from pathlib import Path
import json, re, hashlib, unicodedata
from collections import defaultdict

ROOT=Path(__file__).parent
ALIASES={'GALBOT LIMITED':'银河通用','AGIBOT PTE. LTD.':'智元机器人',
         'Booster Robotics Technology Co., Ltd.':'加速进化',
         'Beijing Zhengqi Future Intelligent Technology Co., Ltd.':'正奇未来',
         'Hypershell':'极壳科技(Hypershell)'}
def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
def link(data,records):
    index=records/'company-lookup.json'
    if not index.exists(): return
    names=defaultdict(set)
    lookup=json.loads(index.read_bytes())
    for i,(name,aliases,*_) in enumerate(lookup):
        for n in [name,*aliases]:
            if n:names[norm(n)].add(i)
    cache={}
    for p in data['products']:
        name=p['company']
        if not name or not any(s['source'] in ('CES','iF') for s in p['signals']):continue
        ids=names.get(norm(ALIASES.get(name,name)),set())
        if len(ids)!=1:continue
        i=next(iter(ids))
        page=records/f'company-summary-{i//30}.json'
        if not page.exists():continue
        if page not in cache:cache[page]=json.loads(page.read_bytes())
        r=cache[page][i%30]
        if r[1]!=lookup[i][0] or not re.fullmatch('[a-f0-9]{24}',r[0]):continue
        p['archive']=dict(id=r[0],name=r[1],area=r[2],sector=r[3],date=r[4],stage=r[5],
                          amount=r[6],investors=[v[0] for v in r[7]],count=r[8])
        p['companyId']=r[0]

def publish(out,header):
    data=json.loads((ROOT/'catalog.json').read_bytes())
    link(data,out/'records')
    covers=json.loads((ROOT/'covers.json').read_bytes())
    for p in data['products']:
        if p['id'] in covers:p['cover']=covers[p['id']]
    assert len(data['products'])==len({p['id'] for p in data['products']})>0
    html=(ROOT/'index.html').read_text().replace('<!--header-->',header.replace('href="innovation.html"', 'href="innovation.html" aria-current="page"'))
    for suffix,body in [('js',(ROOT/'app.js').read_bytes()),('css',(ROOT/'style.css').read_bytes()),
                        ('json',json.dumps(data,ensure_ascii=False,separators=(',',':')).encode())]:
        filename='innovation.'+suffix
        (out/filename).write_bytes(body)
        html=html.replace(f'{filename}"',f'{filename}?v={hashlib.sha256(body).hexdigest()[:12]}"')
    (out/'innovation.html').write_text(html)
    print('Innovation:',len(data['products']),'products,',sum('archive' in p for p in data['products']),'linked')

