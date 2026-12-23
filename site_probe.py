"""Read-only cold-start experiment. Only identity strings + unlabelled hosts enter verification."""
import base64,json,os,re,time,sys,zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime,timezone
from unicodedata import normalize
from website_index import Reader,host,confirm,scan,owner,allowed,home,LEGAL,source_ownership,FetchError,sha256
from site_search import collect

def norm(s):
    return re.sub(r'[^a-z0-9一-龥]','',normalize('NFKC',s).lower())
def short(s):
    return re.sub(r'(?i)[, ]+(inc\.?|corporation|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab|s\.r\.l\.|b\.v\.)$','',s).strip()
def key(u):
    return host(u).removeprefix('www.')
def identity(x):
    return dict(name=x[0],registeredName=x[1])
def signals(k,row,url,doc):
    final=doc.get('finalUrl') or url
    t=doc['text']
    if not key(final) or key(final)!=key(url) or len(t)<55 or re.search('域名出售|网站已过期|域名停靠|域名已过期|domain (is )?for sale|buy this domain|just a moment|captcha|access denied|Bad Gateway|parked free|under construction',t[:700],re.I):
        return {}
    a=owner(row)
    legal=norm(a)
    b=norm(short(row['name']))
    title=norm(t.strip().splitlines()[0][:150])
    full=bool(LEGAL.fullmatch(a) or short(a)!=a or re.search(r'\bIncorporated$',a,re.I))
    proof=source_ownership(dict(companyId=k,name=a,registeredName=a),doc,final)
    out=dict(url=final,hash=sha256(t.encode()).hexdigest(),strict=bool(confirm(k,row,doc,url)),
             full=full,legal=full and legal in norm(t),tail=full and legal in norm(t[-1000:]),
             title=full and legal in title,brand=len(b)>=3 and b in title,owner=proof['kind'],
             copyright=bool(re.search('©|copyright|版权',t[-1400:],re.I)),about=bool(re.search('关于我们|联系我们|公司介绍|关于公司|关于企业|公司简介|About Us|Contact Us|产品中心|解决方案|Our Products|Our Company|Our team|Privacy Policy',t,re.I)))
    return out
def verify(k,row,hosts,reader,until):
    out={}
    for h in hosts:
        if time.monotonic()>until:break
        origin='https://'+h+'/'
        if not host(origin):continue
        checks=out[h]=[]
        urls=[origin]
        for url in urls:
            if time.monotonic()>until:break
            try:
                page=reader.page(url,datetime.now(timezone.utc))
                found=signals(k,row,url,page)
                if found:checks.append(found)
                if not found or found['strict'] or url!=origin:break
                for link in page.get('links',[]):
                    if (key(link['url'])==key(origin) and link['url']!=origin and
                        re.fullmatch('关于我们|公司简介|公司介绍|企业介绍|公司概况|关于公司|About( Us)?|Our Company|Privacy Policy|Legal Notice|Imprint',link.get('text','').strip(),re.I)):
                        urls.append(link['url'])
                        break
            except (FetchError,ValueError,OSError,UnicodeError):
                continue
    return out

def decode(s):
    d=zlib.decompressobj()
    raw=d.decompress(base64.b64decode(s,validate=True),200000)
    if not d.eof:raise ValueError('incomplete or oversized batch')
    data=json.loads(raw)
    if not 0<len(data)<=500:raise ValueError('invalid batch')
    for k,item in data.items():
        if not re.fullmatch('[0-9a-f]{24}',k) or len(item)!=3:raise ValueError('invalid identity')
        name,legal,sites=item
        if not all(isinstance(x,str) and 1<=len(x)<=150 for x in (name,legal)) or not isinstance(sites,list) or len(sites)>4:raise ValueError('unexpected input')
        for h in sites:
            if not isinstance(h,str) or host('https://'+h+'/')!=h:raise ValueError('invalid origin')
    return data

def run(data,mode):
    reader=Reader()
    until=time.monotonic()+800
    def job(k):
        if time.monotonic()>until:return (k,None)
        row=identity(data[k])
        if mode=='check':
            return k,verify(k,row,data[k][2],reader,until)
        fact,info=scan(k,row,{},None,None,reader,until,True)
        return k,dict(fact=fact,info=info)
    if mode=='engines':
        from site_search import ENGINES,search
        from site_rank import domain
        import subprocess
        def lane(engine):
            out={}
            bad=0
            for k,entry in data.items():
                if time.monotonic()>until:break
                start=time.monotonic()
                try:v=search(dict(name=entry[0],legal=entry[1]),engine)
                except (OSError,ValueError,TimeoutError,subprocess.TimeoutExpired):v=dict(status='error',pages=[])
                out[k]=dict(status=v['status'],sites=list(dict.fromkeys(domain(r[1]) for r in v['pages'] if domain(r[1]))))
                bad=bad+1 if not v['pages'] else 0
                if bad>=5 or v['status'] in ('403','429','202','challenge','302'):break
                time.sleep(max(0,1.2-(time.monotonic()-start)))
            return engine,out
        with ThreadPoolExecutor(max_workers=6) as pool:return dict(pool.map(lane,ENGINES))
    with ThreadPoolExecutor(max_workers=10 if mode=='check' else 3) as pool:
        return dict(pool.map(job,data))

if __name__=='__main__':
    data=decode(os.environ['BATCH'])
    mode=os.environ['PROBE_MODE']
    if mode not in ('check','baseline','engines'):raise ValueError('unknown mode')
    if mode!='check' and any(x[2] for x in data.values()):raise ValueError('name-only mode')
    output=run(data,mode)
    Path('probe.json').write_text(json.dumps(output,ensure_ascii=False))
    print(mode,len(data),len(output))
