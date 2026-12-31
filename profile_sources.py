"""Bounded, independent current-company evidence. No financing writes or private table uploads."""
from collections import Counter, defaultdict
from datetime import timedelta
import json
from hashlib import sha256
import re
import time
from unicodedata import normalize
from urllib.parse import urljoin

import classification_worker as w
from profile_business import product, objects, disclosure_product
from profile_evidence import LEGAL, PE, KR, normalized_name


CODES='https://www.cninfo.com.cn/new/data/szse_stock.json'
SINA='https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpInfo/stockid/{}.phtml'
SINA_LINK=re.compile(r'https://vip\.stock\.finance\.sina\.com\.cn/corp/go\.php/vCI_CorpInfo/stockid/(\d{6})\.phtml')
def identity(text):
    return sha256(normalized_name(text).encode()).hexdigest()


def direct_links(row):
    result=set()
    items=[*row.get('nameSources',[]),*(v for e in row.get('events',[]) if len(e)>5 and isinstance(e[5],list) for v in e[5])]
    for url in items:
        if not isinstance(url,str):
            continue
        match=re.fullmatch(r'https://vc\.pedaily\.cn/company/(\d+)\.html',url)
        if match:
            url='https://m.pedaily.cn/vc/company/'+match[1]+'.html'
        if PE.fullmatch(url) or KR.fullmatch(url):
            result.add(url)
    return sorted(result)


def listed(manual, roster):
    by_name=defaultdict(set)
    for row in roster['stockList']:
        code=row.get('code','')
        if row.get('category')=='A股' and re.fullmatch('[036]\\d{5}',code):
            by_name[normalized_name(row['zwjc']).replace(' ','')].add(code)
    result={}
    for k,m in manual.items():
        codes=by_name.get(normalized_name(m['name']).replace(' ',''),set())
        if len(codes)!=1:
            continue
        code=next(iter(codes))
        urls=m.get('sources',[])
        if (code.startswith('6') and
            'https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code in urls
            or code.startswith(('0','3')) and 'https://www.szse.cn/market/product/stock/list/index.html' in urls):
            result[k]=code
    counts=Counter(result.values())
    return {k:v for k,v in result.items() if counts[v]==1}


def collect(state,fetcher,manual,verify):
    sources=state.setdefault('sourceDirectory',dict(links={},tickers={},press={}))
    stats=Counter()
    try:
        roster=listed(manual,fetcher.json(CODES))
        if not roster or len(roster)<len(sources['tickers'])*.85:
            raise ValueError('Incomplete public roster')
        sources['tickers']=roster
        stats['rosterRefreshed']=1
    except (w.FetchError,ValueError,KeyError,TypeError,OSError):
        stats['rosterFallback']=1
        # The exchange's public issuer links already carry a Shanghai ticker.
        if not sources['tickers']:
            for key,entry in manual.items():
                codes={m[1] for u in entry.get('sources',[]) if (m:=re.fullmatch(
                    r'https://www\.sse\.com\.cn/assortment/stock/list/info/company/index\.shtml\?COMPANY_CODE=(6\d{5})',u))}
                if len(codes)==1:
                    sources['tickers'][key]=codes.pop()
    # A new company can get a document later. Rescan every shard, including
    # those whose last scan found nothing. Don't echo generated evidence.
    start=sources.get('cursor',0)
    for i in range(2 if verify else 24):
        prefix=f'{(start+i)%256:02x}'
        try:
            shard=fetcher.json(urljoin(w.DEFAULT_BASE,'records/company-'+prefix+'.json'))
            if not isinstance(shard,dict) or not shard:
                raise ValueError('Incomplete issuer shard')
            for k,row in shard.items():
                if not k.startswith(prefix) or row.get('redirect'):
                    continue
                urls=sorted({url for event in row.get('events',[]) if len(event)>5 and isinstance(event[5],list)
                            for url in event[5] if isinstance(url,str) and PRESS.fullmatch(url)})
                if urls:
                    sources['press'][k]=urls[:1]
                else:
                    sources['press'].pop(k,None)
                links=direct_links(row)
                if links:
                    sources['links'][k]=links
                else:
                    sources['links'].pop(k,None)
            stats['shardsRefreshed']+=1
        except (w.FetchError,ValueError,TypeError,KeyError,OSError):
            stats['shardErrors']+=1
    sources['cursor']=(start+i+1)%256
    return sources,dict(stats)


def expand(directory, names, owners, links, sources):
    legal={normalized_name(n):k for k,n in names.items()}
    candidates=defaultdict(set)
    for url,rows in owners.items():
        if len(rows)==1 and next(iter(rows)) in legal and PE.fullmatch(url):
            candidates[legal[next(iter(rows))]].add(url)
    extra={}
    for k,name in names.items():
        if k in sources:
            continue
        urls=set(directory['links'].get(k,[]))|candidates.get(k,set())|set(links.get(k,[]))
        urls={u for u in urls if (PE.fullmatch(u) or KR.fullmatch(u)) and
              not owners.get(u,set())-{normalized_name(name)}}
        # No ambiguous project / URL ownership. A discovery lead is never proof.
        if len(urls)==1:
            extra[k]=(name,urls.pop())
    count=Counter(url for _,url in [*sources.values(),*extra.values()])
    added={k:v for k,v in extra.items() if count[v[1]]==1}
    sources.update(added)
    return set(added)


def issuer(name,code,page):
    url=SINA.format(code)
    if page.get('finalUrl')!=url or not re.fullmatch('[036]\\d{5}',code):
        return
    text=normalize('NFKC',' '.join(page['text'].split()))
    if '('+code+')' not in text[:125] or '新浪财经' not in text[:150]:
        return
    names=re.findall(r'公司名称: *(.+?) +公司英文名称:',text)
    if len(names)!=1 or normalized_name(names[0])!=normalized_name(name):
        return
    if text.count('主营业务:')!=1:
        return
    main=text.split('主营业务:')[1].split('↑')[0].split('返回页顶')[0].strip()
    # Keep only short business objects and the page fingerprint, not contact data.
    return dict(url=url,hash=page['contentHash'],terms=objects(main,True))


def stocks(state,tickers,names,roots,fetcher,now,limit):
    cache=state.setdefault('issuerChecks',{})
    eligible={k:code for k,code in tickers.items() if k in names and k in roots and re.fullmatch('[036]\\d{5}',code)}
    queue=[]
    fresh=set()
    stats=Counter(attempted=0,bound=0,fetchErrors=0,rateLimited=0,unbound=0)
    for k,code in eligible.items():
        old=cache.get(k,{})
        if old.get('code')!=code or old.get('identity')!=identity(names[k]):
            cache.pop(k,None)
            old={}
        if w.date_value(old.get('next'))<=now:
            queue.append((old.get('next',''),k))
    start=time.monotonic()
    last=None
    failures=0
    for _,k in sorted(queue)[:limit]:
        if time.monotonic()-start>min(375,limit*1.6):
            break
        if last is not None:
            time.sleep(max(0,1-(time.monotonic()-last)))
        last=time.monotonic()
        code=eligible[k]
        fresh.add(k)
        stats['attempted']+=1
        try:
            page=fetcher.page(SINA.format(code),now)
            fact=issuer(names[k],code,page)
            if fact and fact['terms']:
                # Preserve the bound field for review during the same public read.
                from business_queue import issuer_statement
                line=issuer_statement(page,fact['terms'])
                if line:
                    fact['businessCandidate']=line
            stats['bound' if fact else 'unbound']+=1
            failures=0 if fact else failures+1
            days=30 if fact else 7
        except w.FetchError as error:
            failures+=1
            stats['fetchErrors']+=1
            fact=cache.get(k,{}).get('fact')
            days=1
            if re.search('HTTP (403|429)',str(error)):
                stats['rateLimited']+=1
        cache[k]=dict(identity=identity(names[k]),code=code,fact=fact,next=w.iso(now+timedelta(days=days)))
        if stats['rateLimited'] or failures>=6:
            break
    facts={k:cache[k]['fact'] for k in eligible if cache.get(k,{}).get('fact')}
    stats.update(dict(available=len(eligible),dueRemaining=len(queue)-stats['attempted'],
                      seconds=round(time.monotonic()-start,2)))
    return facts,fresh,dict(stats)


def choose(roots,names,pages,stocks):
    """Unanimity across specific sources, one distinct path, no silent tie-break."""
    results={}
    conflicts=set()
    for k in (pages.keys()|stocks.keys())&roots.keys():
        root=roots[k]
        candidates={}
        if k in pages:
            fact=pages[k]
            for term in fact.get('objects',[]):
                path=disclosure_product(root,term)
                if path:
                    candidates[path]=dict(method='intro',url=fact['url'],legal=names[k],term=term,hash=fact['row'])
        if k in stocks:
            fact=stocks[k]
            for term in fact['terms']:
                path=disclosure_product(root,term)
                if path:
                    candidates[path]=dict(method='listed',url=fact['url'],legal=names[k],term=term,hash=fact['hash'])
        if len(candidates)>1:
            conflicts.add(k)
        if len(candidates)==1 and k not in conflicts:
            results[k]=next(iter(candidates.values()))
    return results,conflicts


def valid(d):
    url=d.get('url','')
    if d.get('method')=='press':
        return bool(PRESS.fullmatch(url) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9 .,&+-]{3,62}',d.get('legal',''))
                    and re.fullmatch('[0-9a-f]{64}',d.get('hash',''))
                    and d['term'] in ENGLISH.get(d['root'],{}).values()
                    and product(d['root'],d['term'])==(d['group'],d['direction']))
    if not (LEGAL.fullmatch(d.get('legal','')) and re.fullmatch('[a-f0-9]{64}',d.get('hash',''))
            and disclosure_product(d['root'],d.get('term'))==(d['group'],d['direction'])):
        return False
    if d.get('method')=='listed':
        return bool(SINA_LINK.fullmatch(url))
    if d.get('method')=='intro':
        return bool(PE.fullmatch(url) or KR.fullmatch(url))
    return False

PRESS=re.compile(r'https://www\.prnewswire\.com/news-releases/[A-Za-z0-9_-]+\.html')
# English names are only used to bind the About section. The short business
# terms below are matched in the issuer's own description, never the headline.
ENGLISH={
    'software-enterprise':{'cybersecurity':'网络安全','cloud security':'云安全','data security':'数据安全',
        'identity verification':'身份认证','database':'数据库','data warehouse':'数据仓库','cloud storage':'云存储',
        'payroll software':'人力资源管理软件','supply chain management software':'供应链管理软件',
        'accounting software':'财务管理软件','collaboration software':'协同办公软件',
        'industrial software':'工业软件','digital marketing':'数字营销','electronic signature':'电子签名'},
    'health':{'gene therapy':'基因治疗','gene therapies':'基因治疗','gene editing':'基因编辑',
        'cell therapy':'细胞治疗','cell therapies':'细胞治疗','small molecule therapeutics':'小分子药物',
        'small molecule drugs':'小分子药物','antibody-drug conjugates':'抗体偶联药物','vaccines':'疫苗',
        'cancer vaccines':'肿瘤疫苗','immunotherapies':'免疫疗法','immunotherapy':'免疫疗法',
        'molecular diagnostics':'分子诊断','in vitro diagnostics':'体外诊断',
        'monoclonal antibodies':'单克隆抗体','surgical robots':'手术机器人','telemedicine':'互联网医疗'},
    'finance':{'wealth management':'财富管理','asset management':'资产管理','investment banking':'投资银行',
               'consumer finance':'消费金融','supply chain finance':'供应链金融','life insurance':'人寿保险'},
    'energy-environment':{'lithium-ion batteries':'锂离子电池','solid-state batteries':'固态电池',
        'energy storage systems':'储能系统','battery recycling':'电池回收','solar cells':'太阳能电池'},
    'chips-computing':{'quantum computing':'量子计算','quantum computers':'量子计算','AI chips':'AI芯片',
                       'photonic chips':'光芯片'},
    'robotics-automation':{'humanoid robots':'人形机器人','industrial robots':'工业机器人',
        'surgical robots':'手术机器人','warehouse robots':'仓储机器人','collaborative robots':'协作机器人'},
    'aerospace':{'satellite communications':'卫星通信','launch vehicles':'运载火箭'},
    'industrial':{'industrial robots':'工业机器人','3D printers':'3D打印机'},
    'consumer-retail':{'pet food':'宠物食品','skin care products':'护肤品','cosmetics':'化妆品'}
}


def press_fact(name,root,url,page):
    if not PRESS.fullmatch(url) or page.get('finalUrl')!=url:
        return
    text=normalize('NFKC',page['text'])
    name=normalize('NFKC',name)
    subject=r'(?<![\w-])'+re.escape(name)+r'(?![\w-])'
    if not re.search(subject,text.splitlines()[0] if text else '',re.I):
        return
    parts=re.split(r'\bAbout\s+'+subject+r'\s*:?\s*'+subject+r'\s+',text,flags=re.I)
    if len(parts)!=2:
        return
    sentence=' '.join(parts[1].split()).split('. ')[0][:280]
    if not re.match(r'(?:is (?:a|an|the) |develops |provides |manufactures |builds |makes )',sentence,re.I):
        return
    if re.search(r'\b(?:plans|customers?|clients?|invests?|aims|formerly|acquired|partners?)\b',sentence,re.I):
        return
    claim=re.split(r'\b(?:for|serving|used by|enabling|helping|to support)\b',sentence,flags=re.I)[0]
    terms={cn for phrase,cn in ENGLISH.get(root,{}).items() if re.search(
        r'\b'+re.escape(phrase)+r'\b(?![- ](?:enabled|consulting|software for|equipment|market research|marketing|investment|services for))',claim,re.I)}
    if len(terms)==1 and product(root,next(iter(terms))):
        return dict(method='press',legal=name,url=url,term=terms.pop(),hash=page['contentHash'])


def press_batch(state,directory,inventory,roots,fetcher,now,limit):
    cache=state.setdefault('pressChecks',{})
    names=Counter(normalized_name(v['name']) for v in inventory.values())
    result={}
    eligible=set()
    pending=[]
    stats=Counter(fetchErrors=0,attempted=0,rateLimited=0)
    owners=Counter(u for links in directory.get('press',{}).values() for u in links)
    for k,links in directory.get('press',{}).items():
        if k not in roots or roots[k] not in ENGLISH or inventory[k].get('identityCandidates'):
            continue
        name=inventory[k]['name']
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9 .,&+-]{3,62}',name) or names[normalized_name(name)]!=1:
            continue
        urls=[u for u in links if owners[u]==1 and PRESS.fullmatch(u)]
        if not urls:
            continue
        eligible.add(k)
        for url in urls:
            old=cache.get(url,{})
            if (old.get('id'),old.get('name'),old.get('root'))!=(k,name,roots[k]):
                old={}
            if old.get('fact'):
                result[k]=old['fact']
            if w.date_value(old.get('next'))<=now:
                pending.append((old.get('next',''),k,name,url))
            if k in result:
                break
    start=time.monotonic()
    last=None
    for _,k,name,url in sorted(pending)[:limit]:
        if time.monotonic()-start>80:
            break
        if last is not None:
            time.sleep(max(0,1.5-(time.monotonic()-last)))
        last=time.monotonic()
        stats['attempted']+=1
        try:
            fact=press_fact(name,roots[k],url,fetcher.page(url,now))
            if fact:
                result[k]=fact
            else:
                result.pop(k,None)
            cache[url]=dict(id=k,name=name,root=roots[k],fact=fact,next=w.iso(now+timedelta(days=45)))
        except w.FetchError as error:
            stats['fetchErrors']+=1
            if re.search('HTTP (403|429)',str(error)):
                stats['rateLimited']+=1
                break
            cache[url]=dict(id=k,name=name,root=roots[k],fact=result.get(k),next=w.iso(now+timedelta(days=1)))
            if stats['fetchErrors']>=5:
                break
    stats.update(dict(matched=len(result),dueRemaining=len(pending)-stats['attempted']))
    return result,dict(stats),eligible


INVESTOR_PAGE=re.compile(r'https?://m\.pedaily\.cn/vc/(?:vc/\d+\.html|invest/v\d+)(?:[/?#].*)?')


SIGNAL_POLICY = 'product-hosts-v2'


def first_party_hint(url):
    """Rank probable product hosts. This is not an ownership determination."""
    from website_index import BLOCK
    from company_classification import REGULATORY_DOMAINS
    from urllib.parse import urlsplit
    try:
        parsed=urlsplit(url)
        hostname=parsed.hostname
    except (ValueError,TypeError):
        return False
    if not hostname or parsed.scheme!='https' or parsed.username or parsed.password:
        return False
    excluded=BLOCK+REGULATORY_DOMAINS+('justraised.io','ifeng.com','ne21.com')
    return not any(hostname==d or hostname.endswith('.'+d) for d in excluded)


def product_hosts(row,company):
    """Rank only. A current public profile must still be opened by the worker."""
    from recent_company import safe_lead
    from business_queue import listing_only
    if (not company.get('name') or company['name']!=row.get('name')
            or any(row.get(field) for field in ('redirect','namesakes','identityCandidates','legalCandidates'))):
        return
    from urllib.parse import urlsplit
    for url in w.source_urls(row):
        if (safe_lead(url) and first_party_hint(url) and not listing_only(url) and not PE.fullmatch(url)
                and not KR.fullmatch(url) and not INVESTOR_PAGE.fullmatch(url)):
            yield urlsplit(url).hostname.removeprefix('www.')


def product_signal(row,company):
    return any(product_hosts(row,company))


def public_product_index(rows,run):
    """A compact release-local list of scheduling hints. No text or URLs."""
    # Repeated news outlets, fund pages and directories are not unique
    # product leads. Do not modify the underlying company or event URLs.
    domains={k:set(product_hosts(r,r)) for k,r in rows.items()}
    owners=Counter(h for hosts in domains.values() for h in hosts)
    hits={}
    for k,row in rows.items():
        if (re.fullmatch('[0-9a-f]{24}',k) and row.get('name')
                and not (row.get('classification') or {}).get('products')
                and any(owners[h]==1 for h in domains[k])):
            hits[k]=w.digest([k,row['name']])[:24]
    return dict(run=run,total=len(rows),policy=SIGNAL_POLICY,hints=hits,checksum=w.digest([SIGNAL_POLICY,hits]))


def projected_product_signals(fetch,receipt,inventory,now):
    """Reject partial, mixed or stale projections. Always refetch actual sources."""
    try:
        run=receipt['run']
        root=urljoin(w.DEFAULT_BASE,'records/')
        value=fetch(root+'product-leads.json')
        hints=value['hints']
        if (value['run']!=run or value['total']!=len(inventory)
                or not isinstance(hints,dict) or not hints.keys()<=inventory.keys()
                or value.get('policy')!=SIGNAL_POLICY or value['checksum']!=w.digest([SIGNAL_POLICY,hints])
                or fetch(root+'company-coverage.json')['run']!=run):
            return {}
        found={}
        for k,label in hints.items():
            co=inventory[k]
            fp=co.get('inputSourceHash')
            if (co.get('companyId')==k and co.get('name')
                    and not any(co.get(f) for f in ('namesakes','identityCandidates','legalCandidates','redirect'))
                    and label==w.digest([k,co['name']])[:24]
                    and isinstance(fp,str) and re.fullmatch('[a-f0-9]{64}',fp)):
                found[k]=[fp,w.iso(now+timedelta(days=3))]
        return found
    except (w.FetchError,OSError,ValueError,TypeError,KeyError,AttributeError):
        return {}


def remember_product_signals(shards,inventory,now):
    # Only ID, input fingerprint and expiry. No claim or URL is propagated.
    found={}
    for shard in shards.values():
        if not isinstance(shard,dict):
            continue
        for k,row in shard.items():
            co=inventory.get(k,{})
            fingerprint=co.get('inputSourceHash')
            if (isinstance(row,dict) and isinstance(fingerprint,str) and re.fullmatch('[a-f0-9]{64}',fingerprint)
                    and product_signal(row,co)):
                found[k]=[fingerprint,w.iso(now+timedelta(days=3))]
    return found


def project_directory(url):
    return bool(PE.fullmatch(url) or KR.fullmatch(url) or
                re.fullmatch(r'https://vc\.pedaily\.cn/company/\d+\.html',url))


def legal_owner(row):
    """Never resolve a disputed brand by a similar name or a person's name."""
    if any(row.get(f) for f in ('redirect','namesakes','identityCandidates','identityWarning','legalCandidates')):
        return ''
    name=row.get('name','')
    legal=row.get('registeredName') or name
    if not LEGAL.fullmatch(legal) or (LEGAL.fullmatch(name) and normalized_name(name)!=normalized_name(legal)):
        return ''
    return legal


def directory_index(state,now):
    """Re-use only unexpired location/ID/name/fingerprint matches, never product assertions."""
    owners=defaultdict(set)
    entries={}
    for bucket in ('profileChecks','subsectorChecks'):
        for u,check in state.get(bucket,{}).items():
            k=check.get('id')
            owners[u].add(k)
            fact=check.get('fact') or {}
            legal=check.get('legal') or ''
            if (k and LEGAL.fullmatch(legal) and project_directory(u) and fact.get('provider')=='direct'
                    and fact.get('url')==u==fact.get('source')
                    and re.fullmatch('[0-9a-f]{64}',fact.get('row',''))
                    and w.date_value(check.get('next'))>now):
                entries.setdefault(u,[]).append((k,normalized_name(legal),fact['row'],fact.get('website','')))
    return {u:values[0] for u,values in entries.items() if len(owners[u])==1 and len(set(values))==1}


def registration_match(company,url,page):
    """Only check explicit registration fields. No personal data goes into reports."""
    from profile_evidence import direct_page
    legal=legal_owner(company)
    if not legal or not project_directory(url) or not page.get('text') or not re.fullmatch('[a-f0-9]{64}',page.get('contentHash','')):
        return ''
    fact=direct_page(legal,url,page)
    if not fact:
        return ''
    text=normalize('NFKC',page['text']).split('AI市场洞察')[0]
    start=text.find('工商信息显示,' if PE.fullmatch(url) else '工商信息')
    block=text[start:start+400] if start>=0 else ''
    fields=[]
    for attr,pattern in [('unifiedSocialCreditCode',r'统一社会信用代码\s*:?\s*([A-Z0-9]{18})(?![A-Z0-9])'),
                         ('legalRepresentative',r'法定代表人\s*:?\s*([\u4e00-\u9fff·]{2,12})(?=\s|,|。|$)')]:
        expected=company.get(attr)
        if not isinstance(expected,str) or not expected.strip():
            continue
        found=set(re.findall(pattern,block))
        if found:
            if found!={normalize('NFKC',expected).strip()}:
                return 'conflict'
            fields.append(attr)
    return '+'.join(['legalName',*fields])
