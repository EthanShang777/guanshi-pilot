"""Bounded daily discovery. Search results supply destinations, never company facts."""
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from business_queue import statement, suitable
from classification_worker import FetchError, source_ownership
from daily_profile import LEGAL, extract, allowed_source
from profile_evidence import distinctive, PE
from recent_company import allowed, safe_lead

PROVIDERS = (
    ('ddg','https://html.duckduckgo.com/html/?','q'),
    ('sogou','https://www.sogou.com/web?','query'),
    ('bing','https://www.bing.com/search?format=rss&setlang=zh-CN&cc=cn&','q'),
    ('so','https://www.so.com/s?','q'),
)
FAILURES = (FetchError, OSError, ValueError, TimeoutError)
EXCLUDED = ('duckduckgo.com','baidu.com','shuidi.cn','shuididp.cn','aiqicha.com',
            'sogou.com','so.com','bing.com','qichamao.com','qibook.com','qixin.com','liepin.com','zhipin.com','pitchhub.36kr.com','crunchbase.com')


class Results(HTMLParser):
    def __init__(self,provider='ddg'):
        super().__init__()
        self.provider=provider
        self.matched=False
        self.urls = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.provider=='ddg' and tag=='a' and 'result__a' in (a.get('class') or '').split():
            self.add(a.get('href') or '')
        if self.provider=='so' and tag=='a' and a.get('data-mdurl'):
            url=a['data-mdurl']
            if not re.search(r'//(?:[a-z0-9-]+\.)*(?:360\.com|360kan\.com|360\.cn)/',url):
                self.add(url)
        if self.provider=='sogou' and 'result_list' in (a.get('class') or '').split() and a.get('data-url'):
            self.add(a['data-url'])

    def add(self,url):
        self.matched=True
        try:
            parts = urlsplit(url)
            if parts.hostname in ('duckduckgo.com','www.duckduckgo.com') and parts.path == '/l/':
                url = parse_qs(parts.query).get('uddg',[''])[0]
            url = safe_lead(url)
            if not url or not allowed_source(url) or urlsplit(url).query:
                return
            host = urlsplit(url).hostname
            if any(host == h or host.endswith('.'+h) for h in EXCLUDED):
                return
            if url not in self.urls:
                self.urls.append(url)
        except ValueError:
            return


def destinations(fetcher,legal,name,until,audit,*,alternate=False):
    """Each independent index can fail closed without suppressing later evidence reads."""
    from xml.etree import ElementTree as ET
    audit.update(search='unavailable',pages=0,providers={})
    for provider,endpoint,param in PROVIDERS:
        host=urlsplit(endpoint).hostname
        if time.monotonic()>=until:
            break
        if host in fetcher.paused:
            audit['providers'][provider]='paused'
            continue
        result=Results(provider)
        try:
            suffix=' 官网' if re.search('[一-龥]',legal) else ' official website'
            query=('"'+legal+'"' if provider=='bing' else legal)+suffix
            if provider=='bing' and alternate:
                # Rotate a previously empty query, never retry a blocked provider here.
                query=(name+' '+legal if distinctive(name,legal) else legal)+suffix
            _,_,body=fetcher.raw(endpoint+urlencode({param:query}),max_bytes=900000,static_json=True)
            if provider=='bing':
                if re.search(br'<!\s*(DOCTYPE|ENTITY)',body,re.I):
                    raise ValueError('unsupported feed')
                feed=ET.fromstring(body)
                from html import unescape
                counts=audit['bingItems']=dict(read=0,unrelated=0,filtered=0,duplicate=0,accepted=0,byDescription=0)
                for item in feed.findall('./channel/item'):
                    counts['read']+=1
                    result.matched=True
                    title=item.findtext('title') or ''
                    brand=re.sub(r'(?i)[, ]+(inc\.?|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab)$','',name)
                    title_match=any(term and term.casefold() in title.casefold()
                                    for term in (name,legal,brand if len(brand)>=4 else ''))
                    # A snippet is only a routing hint. Never copy it to a company record.
                    description=re.sub(r'<[^>]{1,200}>','',unescape(item.findtext('description') or ''))
                    if not title_match:
                        if len(legal)<6 or legal.casefold() not in description.casefold():
                            counts['unrelated']+=1
                            continue
                        counts['byDescription']+=1
                    link=item.findtext('link') or ''
                    n=len(result.urls)
                    result.add(link)
                    counts['accepted' if len(result.urls)>n else
                           'duplicate' if link in result.urls else 'filtered']+=1
            elif b'anomaly-modal' not in body:
                result.feed(body.decode('utf-8','replace'))
            if not result.matched:
                audit['providers'][provider]='no-readable-results'
                fetcher.paused.add(host)
                continue
            audit['providers'][provider]='candidates' if result.urls else 'no-candidates'
            if result.urls:
                audit['search']='results'
                return result.urls
            audit['search']='empty'
        except FAILURES+(ET.ParseError,) as exc:
            code=re.search(r'HTTP (\d{3})',str(exc))
            audit['providers'][provider]=code[1] if code else 'unavailable'
            if code and code[1] in ('403','429','202'):
                fetcher.paused.add(host)
    return []


def alias(legal, text, *, disclosure=False):
    """Require an explicit definition, or the same financing headline and named borrower."""
    if not LEGAL.fullmatch(legal):
        return
    names = set(re.findall(re.escape(legal)+r'[（(](?:以下)?简称[：: ]?[“"「]?([\w·-]{2,18})[”"」]?[）)]',text))
    if disclosure:
        title = re.match(r'([\w·-]{3,16}?)(?:宣布)?(?:完成|获得|获)([^，。\n]{0,35}融资)',text.strip())
        if title and re.search(r'(?:^|[。\n，])\s*(?:近日|日前)?[，, ]*'+re.escape(legal)+
                               r'(?:宣布)?(?:完成|获得|获)'+re.escape(title[2]),text.replace(' ','')):
            names.add(title[1])
    if len(names)==1:
        value, = names
        if distinctive(value,legal):
            return value


def discover(fetcher, key, company, links, until, audit):
    name = company['name']
    legal = company.get('registeredName') or name
    # For a bare short name, a search hit alone cannot identify the issuer.
    bound = bool(LEGAL.fullmatch(legal) or re.search(r' (?:Inc\.|Ltd\.|Corporation)$',legal))
    results = destinations(fetcher,legal,name,until,audit)

    def read(url):
        if time.monotonic() >= until or audit['pages']>=5:
            return
        audit['pages'] += 1
        try:
            page = fetcher.page(url,datetime.now(timezone.utc))
            final = safe_lead(page.get('finalUrl') or url)
            if final and allowed_source(final) and not urlsplit(final).query:
                return page
        except FAILURES:
            pass

    direct = [u for u in links if safe_lead(u) and allowed_source(u) and not urlsplit(u).query]
    sites = list(dict.fromkeys(u for u in results+direct if not allowed(u) and not PE.fullmatch(u)))
    candidates = []
    fallback = None
    for index in range(2):
        if index>=len(sites):
            break
        url=sites[index]
        page = read(url)
        if not page:
            continue
        candidates.append((url,page))
        if not bound:
            continue
        identity = dict(companyId=key,name=legal,registeredName=legal)
        owner = source_ownership(identity,page,url)
        if owner['kind']!='official':
            continue
        audit['official'] = True
        brand = alias(legal,page['text']) if name==legal else name
        subject = dict(identity,name=brand or name,sourceUrls=[url])
        line = statement(subject,dict(page,sourceOwnership=owner),url)
        if line and suitable(line):
            return card(name,brand,line,url,page,'official')
        if not fallback or brand and brand!=name:
            fallback=card(name,brand,'',url,page,'official')
        # Read one same-site company introduction when the landing page is sparse.
        about = next((v['url'] for v in page.get('links',[]) if re.search(
            '关于我们|公司简介|企业介绍|About Us',v.get('text',''),re.I)
            and safe_lead(v['url']) and urlsplit(v['url']).netloc==urlsplit(url).netloc
            and allowed_source(v['url']) and not urlsplit(v['url']).query and v['url']!=url),None)
        if about and about not in sites:
            sites.insert(index+1,about)

    # A linked article may bind a short name to a site with only a brand footer.
    for url in [u for u in direct if allowed(u)][:2]:
        page = read(url)
        if not page or not allowed(page.get('finalUrl') or url):
            continue
        text = page['text']
        brand = alias(legal,text,disclosure=True) if name==legal else name
        if not bound:
            # An event with only a trading name needs an explicit definition
            # in its own disclosure before using an independently found site.
            declared = set(re.findall(
                r'(?:^|[，。\n])\s*(?:近日|日前)?([一-龥（）()]{4,38}(?:有限公司|有限责任公司))'
                r'[（(](?:以下)?简称[：: ]?[“"「]?'+re.escape(name)+r'[”"」]?[）)]',text))
            if len(declared)!=1:
                continue
            full, = declared
            if not distinctive(name,full):
                continue
            subject = dict(companyId=key,name=full,registeredName=full)
            for site,doc in candidates:
                owner=source_ownership(subject,doc,site)
                if owner['kind']!='official':
                    continue
                line=statement(dict(subject,name=name,sourceUrls=[site]),dict(doc,sourceOwnership=owner),site)
                if line and suitable(line):
                    return dict(card(name,name,line,site,doc,'official',url),disclosedLegal=full)
            continue
        if legal not in text or not brand:
            continue
        for site, doc in candidates:
            lines = doc['text'].strip().splitlines()
            if (len(brand)<4 or not lines or brand not in lines[0] or not re.search(
                    r'(?:©|Copyright)[ \w.-]{0,38}'+re.escape(brand)+r'(?:\s|$)',doc['text'][-450:])):
                continue
            for sentence in re.split('[。\n]',doc['text'][:4000]):
                line = sentence.strip()
                if (line.startswith(brand) and suitable(line) and re.match('研发|设计|生产|专注于',line[len(brand):])
                        and not re.search('计划|停止|客户|供应商|曾经|其他|合作|代理|不再|投资',line)
                        and any(t in line[len(brand):] and t in text.split(legal,1)[1][:450].replace(brand,'')
                                for t in ('互联','光模块','灵巧手','储能电池','数据库','半导体设备','单分子检测','吸入制剂'))):
                    return card(name,brand,line,site,doc,'corroborated-site',url)
        line = statement(dict(companyId=key,name=brand,registeredName=legal,sourceUrls=[url]),page,url)
        if line and suitable(line):
            return card(name,brand,line,url,page,'disclosure')
        if brand!=name:
            if fallback and not fallback.get('displayName'):
                fallback.update(displayName=brand)
                fallback['sources'].append(url)
            return fallback or card(name,brand,'',url,page,'disclosure')
    return fallback


def card(name, brand, line, url, page, method, corroboration=None):
    item = dict(name=name,sources=[url],method=method,contentHash=sha256(page['text'].encode()).hexdigest())
    if method in ('official','corroborated-site'):
        final=page.get('finalUrl') or url
        if re.fullmatch(r'https://[a-zA-Z0-9.-]+/(?:[\w./-]*)',final):
            item['website']=final
            if final!=url:
                item['sources'].append(final)
    if corroboration:
        item['sources'].append(corroboration)
    if brand and brand!=name:
        item['displayName']=brand
    if line:
        item.update(business=line,**extract(brand or name,name,line))
    return item
