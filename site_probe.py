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
    return re.sub(r'(?i)[, ]+(inc\.?|corporation|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab|s\.r\.l\.|b\.?v\.?|sa|incorporated|sarl|oy|ag)$','',s).strip()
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
    # Distinguish the publisher, a named customer, and an abbreviated brand footer.
    tail=t[-2200:]
    q=norm(proof.get('ownerQuote',''))
    brand=source_ownership(dict(companyId=k,name=short(row['name']),registeredName=a),doc,final)
    label=norm(key(final).split('.')[0])
    # Match a complete publisher token, never a prefix of e.g. "X News".
    phrase=normalize('NFKC',proof.get('ownerQuote','')).casefold()
    token=r'[\W_]*'.join(map(re.escape,b))
    publisher=bool(len(b)>=4 and re.search(
        r'(?:©|copyright|版权所有|operated by|owned by)[\W_\d]*(?:all rights reserved to\s+)?'+token+
        r'(?=$|[\W_]|all rights reserved|版权所有|[京沪浙粤苏]ICP)',phrase,re.I))
    out.update(
        brandClaim=publisher or brand.get('method')=='publisher' and brand['kind']=='official',
        footer=full and legal in q,
        brandOwner=brand['kind']=='official' or (len(b)>=4 and b in q),
        different=bool(proof['kind']=='third_party' and
            (proof.get('method')=='publisher' or re.search(r'有限公司|有限责任公司|股份公司|\b(?:Inc|Ltd|LLC|GmbH|Corporation|Limited)\b',proof.get('ownerQuote',''),re.I)) and legal not in q),
        brandTail=len(b)>=4 and b in norm(tail),
        domainName=len(b)>=4 and b==label,
        contact=bool(re.search('@'+re.escape(key(final))+r'(?![\w-]|\.[\w-])',t,re.I)),
        icp=bool(re.search(r'ICP\s*备\s*\d{6,}',tail,re.I)),
        identityLine=full and any(norm(line).startswith(legal) for line in t.splitlines() if line.strip()),
        legalRole=full and bool(re.search(r'(?:operatedby|ownedby|providedby|网站运营主体|运营方|版权所有|copyright)'+re.escape(legal),norm(t))),
        corporate=bool(re.search('关于|联系|产品|方案|隐私|公司|技术|加入我们|company|about|contact|solutions|products|careers|privacy|terms',t,re.I)))
    from site_identity import evidence
    out.update(evidence(row,dict(doc,finalUrl=final),proof,full))
    return out

def failure(status):
    return dict(status=status,strict=False,legal=False,full=False,brand=False,about=False)

def verify(k,row,hosts,reader,until):
    from site_identity import more_links,shell
    out={}
    for h in hosts:
        if time.monotonic()>until:break
        origin='https://'+h+'/'
        if not host(origin):continue
        checks=out[h]=[]
        from site_decision import company_home
        urls=[origin]
        for url in urls:
            if time.monotonic()>until:break
            try:
                page=reader.page(url,datetime.now(timezone.utc))
                found=signals(k,row,url,page)
                if not found:
                    reason='redirect' if key(page.get('finalUrl') or url)!=key(url) else ('short' if len(page['text'])<55 else 'blocked')
                    checks.append(failure(reason))
                    break
                checks.append(found)
                if found['strict']:break
                if len(urls)<5:
                    urls.extend(more_links(page,origin,urls)[:5-len(urls)])
            except (FetchError,ValueError,OSError,UnicodeError) as exc:
                reason=next((x for x in ['HTTP 403','HTTP 429','HTTP 404','paused','insufficient','time limit','size limit','connection failed','redirect','format','public address'] if x in str(exc)),type(exc).__name__)
                checks.append(failure(reason))
                if reason in ('HTTP 403','HTTP 429','paused'):break
                if reason=='insufficient' and url in (origin,home(url)):
                    try:
                        extra=shell(row,url,reader,until)
                        if extra:
                            checks.append(extra)
                            if extra['assetOwner']:break
                    except (FetchError,ValueError,OSError,UnicodeError):
                        pass
                if url==origin and company_home(h):
                    urls.append('https://'+('' if h.startswith('www.') else 'www.')+key(origin)+'/')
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

def statement_reviews(data, facts, reader):
    """Reuse only the exact, completed response. No new read or fallback host."""
    from business_queue import official_statement
    from collections import Counter
    hosts = Counter(key(f['url']) for f in facts.values() if f)
    reviews = {}
    for k, fact in facts.items():
        if not fact or fact.get('basis') != 'legal_owner' or k not in data:
            continue
        row = identity(data[k])
        url = fact['source']
        if (fact.get('name') != row['name'] or fact['url'] != url or hosts[key(url)] != 1):
            continue
        future = reader.pending.get(url)
        if not future or not future.done() or future.cancelled() or future.exception():
            continue
        candidate = official_statement(k, row, future.result(), url, fact['digest'])
        if candidate:
            reviews[k] = candidate
    return reviews


def run(data,mode):
    if mode=='references':
        from site_references import collect
        return collect(data)
    reader=Reader()
    until=time.monotonic()+800
    def job(k):
        if time.monotonic()>until:return (k,None)
        row=identity(data[k])
        if mode=='check':
            return k,verify(k,row,data[k][2],reader,until)
        fact,info=scan(k,row,{},None,None,reader,until,True)
        return k,dict(fact=fact,info=info)
    if mode=='spaced':
        from site_cloud import spaced
        result = spaced({k:dict(name=x[0],legal=x[1]) for k,x in data.items()},reader,time.monotonic()+1300)
        result['statementReviews'] = statement_reviews(data, result['facts'], reader)
        return result
    if mode=='cloud':
        from site_cloud import discover
        return discover({k:dict(name=x[0],legal=x[1]) for k,x in data.items()},reader,until)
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
                out[k]=dict(status=v['status'],redirect=v.get('redirect'),sites=list(dict.fromkeys(domain(r[1]) for r in v['pages'] if domain(r[1]))))
                bad=bad+1 if not v['pages'] else 0
                if bad>=5 or v['status'] in ('403','429','202','challenge','302'):break
                time.sleep(max(0,1.2-(time.monotonic()-start)))
            return engine,out
        with ThreadPoolExecutor(max_workers=6) as pool:return dict(pool.map(lane,['naver','google','japan','yandex','toutiao','bing','so','sogou','baidu']))
    with ThreadPoolExecutor(max_workers=10 if mode=='check' else 3) as pool:
        return dict(pool.map(job,data))

if __name__=='__main__':
    data=decode(os.environ['BATCH'])
    mode=os.environ['PROBE_MODE']
    if mode not in ('check','baseline','engines','cloud','spaced','references'):raise ValueError('unknown mode')
    if mode!='check' and any(x[2] for x in data.values()):raise ValueError('name-only mode')
    output=run(data,mode)
    Path('probe.json').write_text(json.dumps(output,ensure_ascii=False))
    print(mode,len(data),len(output))
