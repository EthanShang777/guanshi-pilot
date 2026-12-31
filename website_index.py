"""Publish checked homepages independently of business and classification decisions."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Lock, BoundedSemaphore
from contextlib import ExitStack
from unicodedata import normalize
from urllib.parse import urlencode, urlsplit
import json
import os
import re
import sys
import time

from business_queue import SharedFetcher
from classification_worker import FetchError, source_ownership, source_urls
from daily_profile import read, write, identity_conflict, today, LEGAL
from official_discovery import EXCLUDED, PROVIDERS, destinations
from profile_evidence import KR, direct_page, normalized_name
from profile_sources import SINA, issuer
from recent_company import allowed as article_url, safe_lead

HERE = Path(__file__).parent
MARKER = 'website-progress.json'
BLOCK = EXCLUDED + ('qcc.com','qcc.cn','qichacha.com','tianyancha.com','linkedin.com',
    'pedaily.cn','36kr.com','chinaventure.com.cn','eastmoney.com','sina.com.cn',
    'weibo.com','qq.com','sohu.com','163.com','zhihu.com','cninfo.com.cn','sse.com.cn',
    'szse.cn','businesswire.com','prnewswire.com','globenewswire.com','pitchbook.com',
    'github.com','youtube.com','facebook.com','techcrunch.com','wikipedia.org',
    'reuters.com','qimingpian.com','stockstar.com','chinamoney.com.cn','bloomberg.com',
    'hkexnews.hk','jrj.com.cn','vbdata.cn','jiemian.com','bjnews.com.cn','yicai.com',
    'jingdata.com.cn','nbd.com.cn','elsewhere.news','sina.cn','cs.com.cn','stcn.com','cls.cn',
    'leju.com','lejucaijing.com','sccyzxjj.com','sdholding.com','itjuzi.com','36kr.cn','thepaper.cn','baike.com','bilibili.com','apple.com')
DOMAIN = re.compile(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}')
MAX_SECONDS = 155


def host(url):
    try:
        u = urlsplit(url)
        h = u.hostname or ''
        if (u.scheme == 'https' and u.netloc == h and DOMAIN.fullmatch(h) and
                not u.query and not u.fragment and safe_lead(url) and
                not any(h==x or h.endswith('.'+x) for x in BLOCK)):
            return h
    except (ValueError,TypeError):
        pass
    return ''


def home(url):
    h = host(url)
    return 'https://'+h+'/' if h else ''


def owner(row):
    return row.get('registeredName') or row['name']


def keyhash(row):
    return sha256(owner(row).encode()).hexdigest()[:20]


def allowed(row):
    return not (row.get('redirect') or row.get('namesakes') or row.get('legalCandidates')
                or row.get('identityCandidates') or identity_conflict(row))


def product_url(row):
    c = row.get('classification') or {}
    if c.get('status') not in ('verified','multi_business') or not allowed(row):
        return ''
    refs = {v for p in c.get('products',[]) if p.get('factsVerified') for v in p.get('evidenceRefs',[])}
    sites = {}
    for e in c.get('evidence',[]):
        h = host(e.get('url','').split('?')[0].split('#')[0])
        if (h and not h.startswith(('blog.','news.','docs.','support.')) and
                e.get('sourceKind')=='official_product' and e.get('id') in refs):
            sites[h.removeprefix('www.')] = 'https://'+h+'/'
    return next(iter(sites.values())) if len(sites)==1 else ''


def declared_site(legal,code,page):
    if not issuer(legal,code,page):
        return ''
    matches = re.findall(r'(?<!披露)公司网址:\s*((?:https?://)?[A-Za-z0-9.-]+/?)\s',
                         normalize('NFKC',page['text'])+' ')
    if len(matches)!=1:
        return ''
    return home('https://'+matches[0].split('://')[-1].lower())


def confirm(k,row,page,url,directory=False):
    """Search rank, snippets and a company named in a third-party page never prove ownership."""
    final = page.get('finalUrl') or url
    if not home(final) or host(final).removeprefix('www.')!=host(url).removeprefix('www.'):
        return
    text = page.get('text','')
    # A marketplace may display the tenant's own copyright in its footer.
    if (host(final).removeprefix('www.') in ('ne21.com','made-in-china.com','biomart.cn')
            or re.search('商铺首页|旺铺首页|商家店铺|店铺首页|企业黄页|展商名录|共享展台|卖家店铺', text[:520])):
        return
    if not allowed(row) or len(text)<60 or re.search(
            '域名出售|网站已过期|域名停靠|域名已过期|domain (is )?for sale|buy this domain|just a moment|captcha',text[:700],re.I):
        return
    legal = owner(row)
    if not LEGAL.fullmatch(legal) and not re.search(r'\b(?:Inc\.?|Ltd\.?|Limited|LLC|GmbH|Corp\.?|Corporation|AB|SAS|B\.V\.)$',legal,re.I):
        return
    proof = source_ownership(dict(companyId=k,name=legal,registeredName=legal),page,final)
    exact = normalized_name(legal) in normalized_name(proof.get('ownerQuote') or '')
    if proof['kind']=='official' and exact:
        return home(final)
    # Two independent sources: a named issuer field and a matching site title.
    if directory and proof['kind']!='third_party':
        title = normalized_name(text.strip().splitlines()[0])
        short=normalized_name(row['name'])
        if (normalized_name(legal) in normalized_name(text[-1200:]) and
                (normalized_name(legal) in title or (len(short)>=4 and short in title))):
            return home(final)


class Reader(SharedFetcher):
    def __init__(self):
        super().__init__()
        self.timeout=7
        self.max_bytes=2_500_000
        self.gates=defaultdict(lambda:BoundedSemaphore(2))
        self.search_lock=Lock()
        self.failures=Counter()
        self.sina_lock=Lock()
        self.next_sina=0

    def _request(self,url,*args):
        h=urlsplit(url).hostname
        with self.gates[h]:
            if h in self.paused:
                raise FetchError('paused')
            if h=='vip.stock.finance.sina.com.cn':
                with self.sina_lock:
                    time.sleep(max(0,self.next_sina-time.monotonic()))
                    self.next_sina=time.monotonic()+0.7
            result=super()._request(url,*args)
            if result[0] in (429,403):
                self.paused.add(h)
            return result


def leads(row,profile):
    urls=[*profile.get('sources',[]),*source_urls(row)]
    for field in ('officialWebsite','websiteUrl','website'):
        if row.get(field):
            urls.insert(0,row[field])
    return list(dict.fromkeys(u for u in urls if host(u)))


def directory_search(reader,name,until,detail):
    """Use an exact entity label and P856 only as a lead. The target has to prove ownership."""
    endpoint='https://www.wikidata.org/w/api.php?'
    domain=urlsplit(endpoint).hostname
    if domain in reader.paused or time.monotonic()>=until:
        detail['wikidata']='paused'
        return []
    # Rate-limit across companies without delaying other providers behind this one.
    if time.monotonic()<getattr(reader,'wiki_cooldown',0):
        detail['wikidata']='paused'
        return []
    reader.wiki_cooldown=time.monotonic()+12
    def request(**params):
        # Called under the shared search lock, including both steps of an entity lookup.
        wait=max(0,getattr(reader,'next_wiki',0)-time.monotonic())
        if time.monotonic()+wait>=until:
            raise FetchError('time limit')
        time.sleep(wait)
        reader.next_wiki=time.monotonic()+1
        _,_,body=reader.raw(endpoint+urlencode(dict(params,format='json')),max_bytes=250000,static_json=True)
        data=json.loads(body)
        if not isinstance(data,dict) or data.get('error'):
            raise FetchError('unavailable')
        return data
    label=re.sub(r'(?i)[, ]+(inc\.?|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab)$','',name).strip()
    try:
        matches=request(action='wbsearchentities',search=label,
                        language='zh' if re.search('[一-龥]',label) else 'en',limit=4)
        ids=[item['id'] for item in matches['search']
             if normalized_name(item.get('label'))==normalized_name(label)
             and not re.search(r'\b(?:Python library|software library|Python package|software package|'
                               r'computer program|Wikimedia disambiguation page)\b|消歧义页|软件包',
                               item.get('description') or '',re.I)
             and re.fullmatch('Q[0-9]+',item.get('id',''))]
        if len(ids)!=1:
            detail['wikidata']='ambiguous' if ids else 'no-exact-entity'
            return []
        claims=request(action='wbgetclaims',entity=ids[0],property='P856')
        sites=set()
        for item in claims.get('claims',{}).get('P856',[]):
            if item.get('rank')=='deprecated':
                continue
            raw=item['mainsnak'].get('datavalue',{}).get('value','')
            site=home(re.sub('^http://','https://',raw))
            if site:
                sites.add(site)
        if len(sites)==1:
            detail['wikidata']='candidates'
            return list(sites)
        detail['wikidata']='no-unique-site'
    except (KeyError,TypeError,AttributeError,ValueError,OSError,FetchError) as exc:
        code=re.search('HTTP ([0-9]{3})',str(exc))
        detail['wikidata']=code[1] if code else 'unavailable'
        reader.failures['wikidata']+=1
        if (code and code[1] in ('403','429','202')) or reader.failures['wikidata']>=3:
            reader.paused.add(domain)
    return []


def probe_search(reader):
    # Positive control only. No expected domain is sent to a search service or written to a profile.
    details={}
    until=time.monotonic()+18
    with reader.search_lock:
        urls=directory_search(reader,'Databricks',until,details)
    matched=any(host(u).removeprefix('www.')=='databricks.com' for u in urls)
    return dict(provider=details,domainMatched=matched)


def article_sites(row,page):
    """Extract destinations, never ownership, from a named disclosure."""
    body=normalize('NFKC',page['text'])
    if normalized_name(owner(row)) not in normalized_name(body):
        return []
    links=[link['url'] for link in page.get('links',[]) if host(link['url']) and
           re.search(r'官网|官方网站|visit|website|https?://|www\.',link.get('text',''),re.I)]
    for match in re.finditer(r'(?:官网(?:地址)?|官方网站|官方网址|公司网址|website|visit)\s*:?\s*'
                             r'(?:https?://)?([a-zA-Z0-9.-]+\.[a-zA-Z]{2,24})(?![a-zA-Z0-9@:-])',body,re.I):
        url=home('https://'+match[1].lower().rstrip('.')+'/')
        if url:
            links.append(url)
    return list(dict.fromkeys(links))


def scan(k,row,profile,code,kr,reader,until,search):
    checked=[]
    status={'pages':0}
    def get(url):
        if time.monotonic()>=until:
            return
        try:
            status['pages']+=1
            return reader.page(url,datetime.now(timezone.utc))
        except (ValueError,OSError,FetchError,UnicodeError):
            status['failed']=status.get('failed',0)+1
            return
    def examine(urls,method,reference=''):
        for url in urls:
            if not home(url):
                continue
            for loc in dict.fromkeys([home(url),url]):
                if loc in checked or len(checked)>=5:
                    continue
                checked.append(loc)
                doc=get(loc)
                if not doc:
                    continue
                if site:=confirm(k,row,doc,loc,bool(reference)):
                    return dict(url=site,method=method,source=reference or loc,
                                digest=sha256(doc['text'].encode()).hexdigest())
                if loc==home(url) and len(checked)<5:
                    about=next((a['url'] for a in doc.get('links',[]) if
                                re.fullmatch('关于我们|公司简介|企业介绍|公司介绍|About( Us)?',
                                             a.get('text','').strip(),re.I)
                                and host(a['url'])==host(loc) and a['url'] not in checked),None)
                    if about:
                        checked.append(about)
                        intro=get(about)
                        if intro and (site:=confirm(k,row,intro,about,bool(reference))):
                            return dict(url=site,method=method,source=about,
                                        digest=sha256(intro['text'].encode()).hexdigest())
    found=None
    if kr:
        url,ref=kr
        if not url:
            page=get(ref)
            record=direct_page(owner(row),ref,page) if page else None
            if record:
                url=home(re.sub('^http://','https://',record.get('website') or ''))
        if url:
            found=examine([url],'directory',ref)
    if not found and code and re.fullmatch('[036][0-9]{5}',code):
        ref=SINA.format(code)
        page=get(ref)
        if page and (url:=declared_site(owner(row),code,page)):
            found=examine([url],'issuer',ref)
    if not found:
        found=examine(leads(row,profile)[:2],'profile')
    if not found and search:
        # A disclosure can lead to an issuer homepage, never attest ownership by itself.
        refs=dict.fromkeys([*profile.get('sources',[]),*source_urls(row)])
        for ref in [u for u in refs if article_url(u) and safe_lead(u)][:2]:
            article=get(ref)
            if not article or not article_url(article.get('finalUrl') or ref):
                continue
            found=examine(article_sites(row,article)[:2],'disclosure')
            if found:
                break
    if not found and search and time.monotonic()<until and getattr(reader,'indexes',None):
        from site_cloud import lookup
        found,detail=lookup(k,row,reader,until)
        detail['pages']+=status['pages']
        if not found and not detail['candidates'] and time.monotonic()<until:
            with reader.search_lock:
                wiki=directory_search(reader,row['name'],until,detail['providers'])
            if wiki:
                found=examine(wiki,'wikidata')
                detail.update(search='results',pages=status['pages'])
        return found,detail
    if not found and search and time.monotonic()<until:
        details={}
        with reader.search_lock:
            urls=destinations(reader,owner(row),row['name'],until,details)
            for provider,state in details['providers'].items():
                if state=='unavailable':
                    reader.failures[provider]+=1
                    if reader.failures[provider]>=3:
                        reader.paused.add(next(urlsplit(u).hostname for p,u,_ in PROVIDERS if p==provider))
        found=examine(urls[:3],'search')
        if not found and time.monotonic()<until:
            with reader.search_lock:
                wiki=directory_search(reader,row['name'],until,details['providers'])
            if wiki:
                details['search']='results'
                found=examine(wiki,'wikidata')
            elif details['providers'].get('wikidata','').startswith('no-') and details['search']=='unavailable':
                details['search']='empty'
        status.update(providers=details['providers'],search=details['search'])
    if (not status['pages'] and status.get('providers') and
            set(status['providers'].values())=={'paused'}):
        status['skipped']=True
    if time.monotonic()>=until and not found:
        status['timeout']=True
    return found,status


def directory(state,rows):
    known={}
    for bucket in ('profileChecks','subsectorChecks'):
        for ref,item in state.get(bucket,{}).items():
            k=item.get('id')
            fact=item.get('fact') or {}
            if k in rows and KR.fullmatch(ref) and item.get('legal')==owner(rows[k]) and fact.get('url')==ref:
                url=home(re.sub('^http://','https://',fact.get('website') or ''))
                if url:
                    known[k]=(url,ref)
    for k,refs in state.get('sourceDirectory',{}).get('links',{}).items():
        if k in rows and k not in known:
            ref=next((u for u in refs if KR.fullmatch(u)),None)
            if ref:
                known[k]=('',ref)
    return known


def previous(root,run):
    """Replay the last accepted checkpoint. New publishers must not lose the history cursor."""
    from publication_guard import live
    if (root/MARKER).exists() and os.environ.get('GITHUB_ACTIONS')!='true':
        manifest=read(root/MARKER)
        load=lambda f:read(root/f)
    elif os.environ.get('GITHUB_ACTIONS')=='true':
        marker=live('company-coverage.json',run)
        if not marker.get('websiteIndex'):
            return {},{}
        manifest=live(MARKER,run)
        if marker['run']!=manifest['run'] or marker.get('publicationGuard')!=1:
            raise ValueError('Website baseline does not match accepted publication')
        load=lambda f:live(f,run)
    else:
        return {},{}
    facts={}
    for name in manifest['shards']:
        if not re.fullmatch(r'website-[0-9a-f]\.json',name):
            raise ValueError('Unknown website shard')
        values=load(name)
        if values['run']!=manifest['run']:
            raise ValueError('Partial website baseline')
        facts.update(values['facts'])
    if len(facts)!=manifest['verified']:
        raise ValueError('Incomplete official site baseline')
    return facts,manifest.get('checks',{})


def schedule(rows,known,recent,checks,profiles,codes,kr,day):
    """New disclosures take priority. Historical first passes precede their own retries."""
    new,backlog=[],[]
    for k,row in rows.items():
        if k in known or not allowed(row):
            continue
        last=checks.get(k)
        if last and last[1]==keyhash(row):
            wait=3 if k in recent else 30
            if last[0]>(day-timedelta(days=wait)).isoformat():
                continue
        if k in recent:
            new.append((bool(last),-int(recent[k]['latest'].replace('-','')),k))
        else:
            tier=0 if k in kr or leads(row,profiles.get(k,{})) else 1 if k in codes else 2
            backlog.append((bool(last),tier,0 if k in kr and kr[k][0] else 1 if k in kr else 2,k))
    groups=defaultdict(list)
    for retried,tier,_,k in sorted(backlog):
        groups[tier].append(k)
    # Reserve capacity for the long tail even while there are known domain leads.
    result=[v[-1] for v in sorted(new)[:120]]
    for i in range(100):
        for tier in (0,1,2):
            if i<len(groups[tier]):
                result.append(groups[tier][i])
    return result


def run_batch(rows,known,recent,checks,profiles,state,day,reader,seconds):
    codes=state.get('sourceDirectory',{}).get('tickers',{})
    kr=directory(state,rows)
    order=schedule(rows,known,recent,checks,profiles,codes,kr,day)
    until=time.monotonic()+seconds
    def job(k):
        if time.monotonic()>=until:
            return k,None,{'timeout':True}
        try:
            result,detail=scan(k,rows[k],profiles.get(k,{}),codes.get(k),kr.get(k),reader,until,
                               k in recent or (k not in codes and k not in kr and not leads(rows[k],profiles.get(k,{}))))
            return k,result,detail
        except (ValueError,FetchError,OSError,UnicodeError):
            return k,None,{'error':True}
    runs={}
    with ExitStack() as stack:
        # A blocked search endpoint cannot starve issuer or historical lookups.
        pools=[stack.enter_context(ThreadPoolExecutor(max_workers=2)) for _ in range(4)]
        futures=[]
        for k in order:
            lane=0 if k in recent else 1 if k in kr or k in codes else 2 if leads(rows[k],profiles.get(k,{})) else 3
            futures.append(pools[lane].submit(job,k))
        for future in futures:
            k,item,detail=future.result()
            if detail.get('timeout') or detail.get('skipped'):
                continue
            if item:
                known[k]=dict(item,identity=keyhash(rows[k]),checked=day.isoformat())
            if item:
                status='confirmed'
            elif (detail.get('error') or detail.get('search')=='unavailable' or
                  (detail.get('failed') and detail.get('failed')==detail.get('pages') and not detail.get('search'))):
                status='unavailable'
            else:
                status='unconfirmed'
            checks[k]=[day.isoformat(),keyhash(rows[k]),status]
            runs[k]=dict(detail,result=item['method'] if item else status)
    return runs


def project(root,state,run,scan_live,reader=None,seconds=MAX_SECONDS,review=None):
    rows={k:r for f in root.glob('company-??.json') for k,r in read(f).items() if not r.get('redirect')}
    audit=read(root/'recent-financing-company-audit.json')
    recent=audit['items']
    profiles=read(root/'financing-profiles.json')
    coverage=read(root/'company-coverage.json')
    if audit['run']!=run or coverage['run']!=run or len(rows)!=coverage['companies']:
        raise ValueError('Website inventory mismatch')
    old,checks=previous(root,run)
    day=today()
    checks={k:v for k,v in checks.items() if k in rows and v[1]==keyhash(rows[k])}
    reviewed=read(HERE/'website-review.json') if review is None else review
    probes={}
    known={}
    backup={}
    for k,row in rows.items():
        prior=old.get(k,{})
        if prior.get('identity')==keyhash(row) and host(prior.get('url','')) and allowed(row) and prior.get('name',row['name'])==row['name']:
            known[k]=prior
        profile=profiles.get(k,{})
        site=profile.get('website')
        entry=reviewed.get(k)
        if site and site in profile.get('sources',[]) and host(site):
            known[k]=dict(url=site,method='financing',source=site,identity=keyhash(row))
        elif entry and entry['owner']==owner(row) and entry['name']==row['name'] and allowed(row):
            if not host(entry['url']) or not host(entry['source']):
                raise ValueError('Unverified website source '+k)
            if entry.get('probe'):
                # A new candidate is a reason to revisit an otherwise cooling-down row.
                probes[k]=sha256(entry['url'].encode()).hexdigest()[:16]
                if k in checks and checks[k][3:]!=[probes[k]]:
                    checks.pop(k)
                profiles[k]=dict(profile,sources=[entry['url'],*profile.get('sources',[])])
                continue
            verified=dict(url=entry['url'],method='review',source=entry['source'],
                          identity=keyhash(row),checked=entry['checked'])
            # Let the ordinary scanner independently resolve original source links.
            if (scan_live and k not in known and k in recent and LEGAL.fullmatch(owner(row))
                    and entry['url'] in {home(u) for u in leads(row,profile)}):
                backup[k]=verified
            elif k not in known or known[k]['url']!=verified['url']:
                known[k]=verified
        elif site:=product_url(row):
            known[k]=dict(url=site,method='product',source=site,identity=keyhash(row))
    imported=0
    if review is None:
        from site_batch import import_batches
        imported=import_batches(rows,known,HERE/'website-batches',checks)
    control={}
    if not scan_live:
        runs={}
    else:
        if reader is None:
            from site_cloud import Indexes
            reader=Reader()
            reader.indexes=Indexes()
            control=probe_search(reader)
        runs=run_batch(rows,known,recent,checks,profiles,state,day,reader,seconds)
    for k,digest in probes.items():
        if k in runs:
            checks[k].append(digest)
    for k,verified in backup.items():
        if k in known and known[k]['url']!=verified['url']:
            runs[k]['result']='conflicting-domain'
            known.pop(k)
            checks.pop(k,None)
        known.setdefault(k,verified)
    lost=[k for k,item in old.items() if k in rows and k not in known and
          item['identity']==keyhash(rows[k]) and item.get('name',rows[k]['name'])==rows[k]['name'] and allowed(rows[k])]
    if lost:
        raise ValueError('Lost verified domains '+str(lost[:3]))
    posted=set()
    for f in root.glob('company-overview-??.json'):
        shard=read(f)
        dirty=False
        for k,info in shard.items():
            if not isinstance(info,dict):
                continue
            item=known.get(k)
            if item:
                posted.add(k)
                info['officialSite']={field:item[field] for field in ('url','source','method')}
                dirty=True
            elif info.pop('officialSite',None):
                dirty=True
        if dirty:
            write(f,shard)
    if posted!=set(known):
        raise ValueError('Website profile linkage mismatch')
    shards=[]
    for prefix in '0123456789abcdef':
        file='website-'+prefix+'.json'
        write(root/file,dict(run=run,facts={k:v for k,v in known.items() if k.startswith(prefix)}))
        shards.append(file)
    def counts(keys):
        return dict(total=len(keys),verified=len(keys&known.keys()),attempted=len(keys&(known.keys()|checks.keys())),
                    pending=len(keys-known.keys()),held=sum(not allowed(rows[k]) for k in keys-known.keys()))
    result=dict(run=run,asOf=day.isoformat(),verified=len(known),shards=shards,
                scanLive=scan_live,imported=imported,control=control,providers=dict(Counter(p+'-'+s for r in runs.values()
                    for p,s in r.get('providers',{}).items() if s!='paused')),
                recent=counts(set(recent)),history=counts(set(rows)-set(recent)),
                channels=dict(Counter(v['method'] for v in known.values())),
                automatic=dict(Counter(v['result'] for v in runs.values())),runs=runs,checks=checks)
    from profile_sources import public_product_index
    write(root/'product-leads.json',public_product_index(rows,run))
    write(root/MARKER,result)
    write(root/'company-coverage.json',dict(coverage,websiteIndex=1))
    print('Website readout',json.dumps({k:v for k,v in result.items() if k not in ('runs','checks','shards')}))
    return result


def verify(root,run):
    import subprocess
    from publication_guard import live
    # CDN edges can advance one shard at a time. Always retry the full check
    # against the original local artifact, never just the missing field.
    for attempt in range(4):
        token = run if not attempt else f'{run}-verify-{attempt}'
        try:
            return _verify_once(root,run,lambda name,_: live(name,token))
        except (ValueError,KeyError,subprocess.CalledProcessError) as error:
            if attempt == 3:
                raise
            print('Retrying exact website readback',attempt+1,type(error).__name__)
            time.sleep(12)


def _verify_once(root,run,live):
    report=read(root/MARKER)
    if report['run']!=run or live(MARKER,run)!=report:
        raise ValueError('Website checkpoint readback failed')
    samples={}
    for name in report['shards']:
        local=read(root/name)
        if live(name,run)!=local:
            raise ValueError('Website shard readback failed '+name)
        for k,fact in local['facts'].items():
            if fact['method'] in ('review','search','profile','directory','issuer','disclosure','wikidata','search_batch','public_index'):
                samples.setdefault(fact['method'],(k,fact))
    for method,(k,fact) in samples.items():
        profile=live('company-overview-'+k[:2]+'.json',run)[k]
        if profile['officialSite']['url']!=fact['url']:
            raise ValueError('Website missing on published profile '+k)
        print('Website profile checked',method,k,host(fact['url']))
    if live(MARKER,run)!=report:
        raise ValueError('Website checkpoint changed during readback')


if __name__=='__main__':
    root=Path('public/records')
    run=os.environ['GITHUB_RUN_ID']
    if sys.argv[1]=='verify':
        verify(root,run)
    else:
        project(root,read(Path(sys.argv[1])),run,os.environ.get('CHECK_WEBSITES')=='true')
