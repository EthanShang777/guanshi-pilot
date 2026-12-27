"""Keep recent financing disclosures connected to their company profiles.

Read publication records and the public articles already attached to those events.
Only enrich the display projection. No new identity, deal, taxonomy or D1 writes.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from investor_scope import role_only
from sector_atlas import eligible as financing_eligible
import argparse
import json
import os
import re
import time

BASE = 'https://ethanshang777.github.io/guanshi-pilot/records/'
ID = re.compile(r'[a-f0-9]{24}')
SOURCES = {
    'finance.eastmoney.com': r'/a/\d{14,22}\.html',
    'www.chinaventure.com.cn': r'/(?:flash/\d{8}-\d+|news/\d+-\d{8}-\d+)\.html',
    'm.chinaventure.com.cn': r'/news/\d+-\d{8}-\d+\.html',
    'm.pedaily.cn': r'/(?:first/\d+\.shtml|news/\d+)',
    'news.pedaily.cn': r'/\d{6}/\d+\.shtml',
    'www.36kr.com': r'/p/\d+',
    '36kr.com': r'/p/\d+',
    'eu.36kr.com': r'/(?:zh|en)/p/\d+',
    'www.prnewswire.com': r'/news-releases/[A-Za-z0-9-]+\.html',
    'www.globenewswire.com': r'/news-release/[^?#]+\.html',
    'techcrunch.com': r'/\d{4}/\d{2}/\d{2}/[^?#]+/?',
    'www.jiemian.com': r'/article/\d+\.html',
    'm.jiemian.com': r'/article/\d+\.html',
    'www.crux.com': r'/blog/[^?#]+',
    'www.databricks.com': r'/company/newsroom/press-releases/[^?#]+',
    'www.terraytx.ai': r'/news/[^?#]+/?',
    'www.businesswire.com': r'/news/home/\d+/en/?',
    'stock.stockstar.com': r'/RB\d+\.shtml',

    'www.justraised.io': r'/rounds/\d+',
    'justraised.io': r'/rounds/\d+',

}
BUSINESS = re.compile(r'主营|专注|聚焦|从事|研发|开发|生产|制造|提供|构建|运营|致力|核心产品|业务涵盖|是一家|是专门')
OBJECT = re.compile(r'产品|平台|技术|系统|服务|设备|材料|芯片|软件|机器人|智能体|药物|工具|解决方案|模型|安全|电池|器件|业务|制造|开发')
UNSAFE = re.compile(r'融资|投资方|投资机构|投资人|估值|募资|资金|投资于|客户包括|客户为|股东|融资后|投后|本轮|本次|计划|拟|将|有望|预计|领先|首家|最大|全球第一|历史上|曾经|曾从事|曾任|加快产品|共同探索|共同开发|创始人|联合创立|团队成员|首席|个人经历|(?<![A-Za-z])CEO|董事长|表示|认为|称|以下简称|财务顾问|其竞争|对标|竞争对手|子公司|母公司|联合研发|参与研发|共同研发')
LEGAL = re.compile(r'[\u4e00-\u9fffA-Za-z0-9（）()·]{4,50}(?:股份有限公司|有限责任公司|有限公司)')


def read(root, name):
    return json.loads((root/(name+'.json')).read_bytes())


def write(root, name, data):
    (root/(name+'.json')).write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))


def identifier(href, kind):
    match = re.fullmatch(kind+r'\.html\?id=([a-f0-9]{24})', href or '')
    if not match:
        raise ValueError('Invalid '+kind+' link')
    return match[1]


def allowed(url):
    u = urlsplit(url)
    return u.scheme=='https' and not u.query and not u.fragment and u.hostname in SOURCES and bool(re.fullmatch(SOURCES[u.hostname],u.path))


ENGLISH = re.compile(r'\b(?:develops|builds|provides|offers|manufactures|operates|specializes in|is a provider of|is a developer of|is a company focused on)\b',re.I)
ENGLISH_OBJECT = re.compile(r'\b(?:platform|software|service|technology|product|system|tool|device|model|drug|robot|infrastructure|security|material|solution|manufactur|develop)',re.I)
ENGLISH_UNSAFE = re.compile(r'\b(?:funding|financing|valuation|investor|investment|plans to|will|aims to|leading|largest|first|partnered|customers include)\b',re.I)

def safe_lead(url):
    # Only already published event sources. Registry/cookie gated sources and
    # downloads do not enter the automated company acquisition path.
    from classification_worker import source_document, FetchError
    try:
        value=source_document(url)
        host=urlsplit(value).hostname or ''
        if any(host==h or host.endswith('.'+h) for h in ('qcc.com','qichacha.com','qcc.cn','linkedin.com','tianyancha.com')):
            return None
        if re.search(r'\.(?:pdf|zip|xlsx?|docx?|pptx?)(?:$|\?)',value,re.I):
            return None
        return value
    except (FetchError,ValueError,TypeError):
        return None


class Article(HTMLParser):
    """Extract only the article body. Navigation and related news are excluded."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.skip = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.depth:
            if tag not in ('br','img','hr','input','meta','link','source','wbr'):
                self.depth += 1
            if tag in ('script','style','nav','footer','aside','noscript') and not self.skip:self.skip=self.depth
            if not self.skip and tag in ('p','br','div'):
                self.parts.append('\n')
        elif tag=='article' or tag in ('div','section','main') and (a.get('id') in ('news-content','article-content','ContentBody') or
                set((a.get('class') or '').split()) & {'fastinfo_slice_pc','news-content','article-content','article-body','kr-rich-text-wrapper','article-detail-content','release-body','article__content','article-text','article_content','articleContent'}):
            self.depth = 1
    def handle_endtag(self, tag):
        if self.depth and tag not in ('br','img','hr','input','meta','link','source','wbr'):
            if self.skip==self.depth:self.skip=0
            self.depth -= 1
            if not self.skip and tag in ('p','div'):
                self.parts.append('\n')
    def handle_data(self, text):
        if self.depth and not self.skip:
            self.parts.append(text)


class ArticleRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError('Unexpected source redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def article(url):
    if not allowed(url):
        raise ValueError('Unsupported source')
    with build_opener(ArticleRedirect()).open(Request(url,headers={'User-Agent':'Mozilla/5.0 Guanshi public disclosure verification'}), timeout=8) as response:
        if not allowed(response.geturl()):
            raise ValueError('Unexpected source redirect')
        raw=response.read(650001)
    if len(raw)>650000:
        raise ValueError('Source too large')
    parser=Article()
    parser.feed(raw.decode('utf-8','replace'))
    text=' '.join(''.join(parser.parts).split())
    if not text:
        raise ValueError('Article body unavailable')
    return text,sha256(raw).hexdigest()


def statement(name, registered, text):
    # Names must be explicit in the article, and a legal name must match an existing
    # binding or start with the unique published trade name. No company merge here.
    if not name or (len(name)<3 and not registered) or not text:
        return None
    names=[registered,name] if registered and registered!=name else [name]
    legal=''
    # Explicit abbreviated-name clause is a report-level identity binding.
    # It does not edit the company registry or join any other record.
    if not registered:
        alias=re.search(r'([\u4e00-\u9fffA-Za-z0-9（）()·]{4,55}(?:股份有限公司|有限责任公司|有限公司))[（(](?:以下)?简称[：: ]?[“"「]?'+re.escape(name)+r'[”"」]?[）)]',text)
        if alias:
            legal=re.sub(r'^(?:近日|日前)','',alias[1])
            legal=re.split(r'企业|厂商|服务商|制造商',legal)[-1]
    for match in LEGAL.finditer(text):
        value=match.group()
        for prefix in names:
            if prefix and value.startswith(prefix):
                if registered and value!=registered:
                    continue
                legal=value
                break
        if legal:
            break
    if legal and (not LEGAL.fullmatch(legal) or registered and legal!=registered):legal=''
    subjects=sorted(set(names+[legal]) - {''},key=len,reverse=True)
    anchored=False
    for sentence in re.split(r'[。！？；\n]',text)[:30]:
        line=sentence.strip()
        # A reference is allowed only once the exact company has been established
        # in this same article, and only for an explicit subject at sentence start.
        lead=re.sub(r'^(?:近日，?|日前，?|据悉，?|据了解，?|目前，?|\d{1,2}\s*月\s*\d{1,2}\s*日(?:消息)?[，、 ]?|投中网获悉[，：]?)+','',line)
        primary=next((s for s in subjects if lead.startswith(s)),None)
        # Reported descriptive noun phrase immediately preceding the named
        # financing subject (not a customer or investor description).
        if not primary and not anchored:
            for subject in subjects:
                descriptor=re.match(r'^([^，,。；:：]{3,34}(?:企业|公司|平台|研发商|服务商|制造商|供应商|厂商))'+re.escape(subject)+r'(?=（|\(|宣布|近日|完成|获得|获|[，, ])',lead)
                if descriptor:
                    value=descriptor[1].strip()
                    if OBJECT.search(value) and not UNSAFE.search(value):
                        return dict(text=value,declaredName=legal or None)
        if primary:
            tail=lead[len(primary):].lstrip(' ，,：:')
            if tail.startswith(('（简称','(简称')):
                tail=re.sub(r'^[（(]简称[：: ]?[^）)]{1,40}[）)]','',tail)
            if tail.startswith(('有限公司','（','(', '旗下','的投资')):
                continue
            anchored=True
        elif anchored and lead.startswith(('该公司','公司')):
            tail=lead[3:] if lead.startswith('该公司') else lead[2:]
        else:
            anchored=False
            continue
        clauses=[]
        for part in re.split(r'[，,]',tail):
            part=part.strip(' ：:、')
            if UNSAFE.search(part):
                if clauses:break
                continue
            if len(part)<4 or len(part)>72:continue
            if part.count('（')!=part.count('）') or part.count('(')!=part.count(')'):
                continue
            if re.fullmatch(r'(?:为)?多类行业场景提供服务支撑',part):continue
            # Skip financial context, establishment dates and promotional statements.
            if BUSINESS.search(part) and OBJECT.search(part):
                clauses.append(part)
                if sum(map(len,clauses))>=92:break
            elif clauses:
                break
        if clauses:
            value='，'.join(clauses)
            if 8<=len(value)<=120:
                return dict(text=value,declaredName=legal or None)
    # English publisher descriptions are tied to the explicit displayed name.
    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 .,&+-]{1,70}',name):
        for content in re.split(r'(?<=[.!?])\s+|[\n。；]',text)[:40]:
            content=content.strip()
            if not re.match(re.escape(name)+r'(?=\s|[,:(])',content,re.I):continue
            tail=content[len(name):].strip(' ,:')
            if ENGLISH.match(tail) and ENGLISH_OBJECT.search(tail) and not ENGLISH_UNSAFE.search(tail) and 18<=len(tail)<=170:
                return dict(text=tail,declaredName=registered or None)
    return dict(declaredName=legal) if legal else None


def company_business_eligible(company, fact, reviewed):
    if company.get('namesakes') or company.get('legalCandidates'):
        return False
    product=company.get('classification') or {}
    if product.get('status')!='identity_conflict':
        return True
    # Explicitly reviewed financing evidence binds business to its own company,
    # independently of an unsuccessful official product search.
    from daily_profile import identity_conflict
    counts=(product.get('diagnostics') or {}).get('counts',{})
    return bool(fact and fact==reviewed and fact.get('declaredName') and fact.get('text')
                and not fact.get('eventOnly') and not identity_conflict(company)
                and not counts.get('ambiguousMatches') and not product.get('products')
                and product.get('name')==company.get('name'))


def recent_rows(root, today):
    cutoff=today-timedelta(days=29)
    manifest=read(root,'manifest') if (root/'manifest.json').exists() else {}
    years=manifest.get('years',[])
    return [r for year in sorted({cutoff.year,today.year})
            if (root/('search-'+str(year)+'.json')).exists() or str(year) in years
            for r in read(root,'search-'+str(year))
            if cutoff.isoformat()<=r[3]<=today.isoformat()]


def linkage_differences(row, deal, events, combined, nonfinancing, info):
    """Report only the broken links, never the underlying company or investor data."""
    differences=[]
    if deal.get('companyHref')!=row[11]:differences.append('companyHref')
    if len(events)!=1:differences.append('eventCount')
    if [p[0] for p in deal.get('parties',[])]!=row[7]:differences.append('partyNames')
    if deal.get('investors',row[7])!=row[7]:differences.append('investors')
    if [deal.get('day'),deal.get('stage')]!=[row[3],row[5]]:differences.append('dayStage')
    if (deal.get('amount') or '')!=(row[6] or '') and not combined:differences.append('indexAmount')
    if len(events)==1:
        event=events[0]
        if event[1:4]!=[row[3],row[5],deal.get('amount')]:differences.append('companyTerms')
        if event[4]!=deal.get('parties'):differences.append('companyParties')
        if event[5]!=deal.get('sources'):differences.append('companySources')
    if row[0] not in info['events'] and not nonfinancing:differences.append('overview')
    return differences


def project(root, today, fetch=article, prior=None, limit=90, seconds=120):
    from disclosure_linkage import candidates, check_reviewed
    from record_identity import reviewed_rules
    rows=recent_rows(root,today)
    cache={}
    def load(kind,key,n=2):
        shard=kind+'-'+key[:n]
        if shard not in cache:cache[shard]=read(root,shard)
        return cache[shard].get(key)
    briefs=read(root,'answer-briefs')
    profiles=read(root,'financing-profiles') if (root/'financing-profiles.json').exists() else {}
    grouped=defaultdict(list)
    errors=[]
    scope_notes=[]
    backlinks=0
    for r in rows:
        deal=load('deal',r[0])
        company_id=identifier(r[11],'company')
        company=load('company',company_id)
        info=load('company-overview',company_id)
        path=load('primary',company_id,1)
        if not all((deal,company,info is not None,path)):
            errors.append([r[0],'missing record']);continue
        events=[e for e in company['events'] if e[0]=='deal.html?id='+r[0]]
        amount=deal.get('amount') or ''
        combined=bool(not r[6] and re.search(r'合计|累计|首批交割|首次交割|首关',amount))
        nonfinancing = r[0] not in info['events'] and not financing_eligible(r[5])
        differences=linkage_differences(r,deal,events,combined,nonfinancing,info)
        if differences:
            errors.append([r[0],'company/deal/index mismatch',differences]);continue
        for name,href in deal.get('parties',[]):
            if role_only(name):continue
            iid=identifier(href,'institution')
            inst=load('institution',iid)
            seen_ids={iid}
            while inst and inst.get('redirect'):
                iid=inst['redirect']
                if iid in seen_ids or not ID.fullmatch(iid):raise ValueError('Institution redirect cycle')
                seen_ids.add(iid)
                inst=load('institution',iid)
            links=[e for e in (inst or {}).get('events',[]) if e[0]=='deal.html?id='+r[0]]
            if not any(e[2:5]==[deal['day'],deal['stage'],deal['amount']] and e[7]==r[11] for e in links):
                errors.append([r[0],'institution backlink mismatch',iid])
            else:backlinks+=1
        if combined or nonfinancing:scope_notes.append([r[0],'combined amount' if combined else 'non-financing'])
        if nonfinancing:continue
        grouped[company_id].append((r,deal))
    if errors:
        raise ValueError('Recent financing linkage: '+json.dumps(errors[:15],ensure_ascii=False))
    identity=read(root,'identity') if (root/'identity.json').exists() else {}
    window=((today-timedelta(days=29)).isoformat(),today.isoformat()) if identity else None
    links=check_reviewed(rows,identity,reviewed_rules()['events'],load,window=window)
    duplicates=candidates(rows)
    prior=prior or {}
    attempts=dict(prior.get('attempts',{}))
    prior=prior.get('facts',prior)
    seed=Path('recent-company-reviewed.json')
    reviewed=json.loads(seed.read_bytes()).get('facts',{}) if seed.exists() else {}
    def trusted(fact,cid):
        if not fact.get('evidenceUrl'):return True
        if fact!=reviewed.get(cid) or fact.get('method')!='reviewed-disclosure':return False
        value={k:v for k,v in fact.items() if k!='hash'}
        return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()==fact.get('hash')
    facts={}
    deadline=time.monotonic()+seconds
    run_today=today.isoformat()
    retry_cutoff=(today-timedelta(days=3)).isoformat()
    report={}
    requests=0
    fetched={}
    failed=0
    paused_hosts=set()
    last_host={}
    for cid,events in sorted(grouped.items(),key=lambda pair:max(e[0][3] for e in pair[1]),reverse=True):
        company=load('company',cid)
        info=load('company-overview',cid)
        info.pop('recentBusiness',None)
        profile=company.get('research') or {}
        intro=info.get('intro') or {}
        has_business=bool(profile.get('fields',{}).get('business') or (briefs.get(cid) or {}).get('business') or intro.get('title') or intro.get('terms'))
        name=company['name']
        registered=company.get('registeredName') or ''
        urls={u:r[0] for r,d in events for u in d.get('sources',[]) if allowed(u)}
        eligible=company_business_eligible(company,None,None)
        existing=prior.get(cid,{})
        correction = reviewed.get(cid, {})
        # Replace stale extraction only with a signed-off fact for this exact disclosure.
        if (correction.get('eventOnly') or
                (correction.get('method') == 'reviewed-disclosure' and correction.get('evidenceUrl')
                 and correction.get('declaredName') == registered and registered
                 and correction.get('registeredName') == registered and correction.get('name') == name
                 and correction.get('url') in urls and urls[correction['url']] == correction.get('eventId')
                 and trusted(correction, cid))):
            existing=reviewed[cid]
        if (existing.get('name')==name and existing.get('registeredName','')==registered
                and trusted(existing,cid) and existing.get('url') in urls and existing.get('eventId')==urls[existing['url']] and (existing.get('text') or existing.get('declaredName')) and re.fullmatch('[a-f0-9]{64}',existing.get('hash',''))):
            fact=existing
        else:
            fact=None
        reviewed_profile=profiles.get(cid,{})
        if not has_business and not reviewed_profile.get('business') and not (fact and fact.get('text')):
            # Prefer a richer mobile article over a short flash; each location is
            # fetched at most once per invocation, and transient failures are reported.
            for url in sorted(urls,key=lambda u:(urlsplit(u).hostname=='www.chinaventure.com.cn',u)):
                host=urlsplit(url).hostname
                if host in paused_hosts:continue
                if attempts.get(url,'')>retry_cutoff and url not in fetched:continue
                if url not in fetched:
                    if requests>=limit or time.monotonic()>=deadline:break
                    if fetch is article:
                        time.sleep(max(0,1.2-(time.monotonic()-last_host.get(host,0))))
                        last_host[host]=time.monotonic()
                    requests+=1
                    attempts[url]=run_today
                    try:fetched[url]=fetch(url)
                    except (OSError,URLError,ValueError) as exc:
                        fetched[url]=None;failed+=1
                        if isinstance(exc,HTTPError) and exc.code in (403,429):paused_hosts.add(host)
                if not fetched[url]:continue
                text,digest=fetched[url]
                item=statement(name,registered,text)
                if item and (item.get('text') or item.get('declaredName')):
                    candidate=dict(item,name=name,registeredName=registered,url=url,hash=digest,checked=today.isoformat(),eventId=urls[url])
                    if item.get('text'):
                        fact=candidate
                        break
                    if fact is None:fact=candidate
        eligible=company_business_eligible(company,fact,reviewed.get(cid))
        if fact:
            facts[cid]=fact
        if fact and not has_business:
            info['recentBusiness']={k:fact[k] for k in ('text','url','declaredName','eventId') if fact.get(k)}
            eligible=eligible and not fact.get('eventOnly')
            info['recentBusiness']['eventOnly']=not eligible
            if fact.get('evidenceUrl'):info['recentBusiness']['url']=fact['evidenceUrl']
        if reviewed_profile.get('business') and not has_business and not (fact and fact.get('text') and eligible):
            source=reviewed_profile.get('businessSource') or reviewed_profile['sources'][0]
            info['recentBusiness']={'eventId':reviewed_profile['businessEvent'],
                                    'url':source,'text':reviewed_profile['business'],'eventOnly':False}
        # Publish bounded, already public source leads even if this pass had
        # no extractable description; the existing verifier owns source triage.
        leads=sorted({value for _,d in events for u in d.get('sources',[]) if (value:=safe_lead(u))},
                     key=lambda u:(not allowed(u),u))[:4]
        if reviewed_profile.get('sources'):
            checked=[value for u in reviewed_profile['sources'] if (value:=safe_lead(u))]
            leads=list(dict.fromkeys([*leads[:2],*checked,*leads[2:]]))[:4]
        report[cid]=dict(name=name,events=len(events),latest=max(r[3] for r,_ in events),sourceLeads=leads,
                         latestEvent=max(events,key=lambda e:(e[0][3],e[0][0]))[0][0],
                         evidenceEvent=(info.get('recentBusiness') or fact or {}).get('eventId'),
                         status='existing' if has_business else 'verified' if reviewed_profile.get('business') else ('verified' if eligible else 'event-only') if fact and fact.get('text') else 'declared-only' if fact else 'identity-pending' if not eligible else 'pending',
                         sector=load('primary',cid,1)[0])
        # Match the evidence actually rendered, including reviewed profiles
        # which may supersede an older name-only observation.
        if report[cid]['status'] in ('verified','event-only'):
            proof=info.get('recentBusiness') or {}
            eid=report[cid]['evidenceEvent']
            if (not proof.get('text') or not proof.get('url') or not eid or proof.get('eventId')!=eid
                    or not any(e[0]=='deal.html?id='+eid for e in company['events'])
                    or (load('deal',eid) or {}).get('companyHref')!='company.html?id='+cid):
                raise ValueError('Business evidence linkage mismatch '+cid)
    # A company does not lose its proven business description when it leaves
    # the rolling window. Validate the same source against its canonical old event.
    for cid,fact in prior.items():
        if cid in grouped or not ID.fullmatch(cid) or not isinstance(fact,dict) or not trusted(fact,cid):
            continue
        path=root/('company-'+cid[:2]+'.json')
        if not path.exists():continue
        company=load('company',cid)
        if not company or company.get('redirect'):
            continue
        if (company['name']!=fact.get('name') or (company.get('registeredName') or '')!=fact.get('registeredName','')
                or not (fact.get('text') or fact.get('declaredName')) or not re.fullmatch('[a-f0-9]{64}',fact.get('hash','')) or not allowed(fact.get('url',''))
                or not any(fact['url'] in e[5] and e[0]=='deal.html?id='+str(fact.get('eventId')) for e in company['events'])):
            continue
        info=load('company-overview',cid)
        if info is None:continue
        intro=info.get('intro') or {}
        if not ((company.get('research') or {}).get('fields',{}).get('business') or (briefs.get(cid) or {}).get('business') or intro.get('title') or intro.get('terms')):
            info['recentBusiness']={k:fact[k] for k in ('text','url','declaredName','eventId') if fact.get(k)}
            info['recentBusiness']['eventOnly']=bool(fact.get('eventOnly') or not company_business_eligible(company,fact,reviewed.get(cid)))
            if fact.get('evidenceUrl'):info['recentBusiness']['url']=fact['evidenceUrl']
        facts[cid]=fact
    for cid,profile in profiles.items():
        info=load('company-overview',cid)
        if info is None:continue
        info['financingProfile']=profile
        # Replace only the stale directory sentence reviewed with this path.
        edit=profile.get('introReview')
        # For reviews pinned to a specific directory entry, keep new or changed evidence untouched.
        if (edit and (info.get('intro') or {}).get('title')==edit['prior']
                and ('priorIntro' not in edit or info['intro']==edit['priorIntro'])):
            from industry_v2 import PATHS
            path=load('primary',cid,1)
            if tuple(path[2:4])==(PATHS[profile['code']][1],profile['leaf']) and path[0]==PATHS[profile['code']][0]:
                info['intro']=dict(title=edit['title'],url=edit['url'])
        if profile.get('business') and cid not in grouped and not (info.get('recentBusiness') or {}).get('text'):
            info['recentBusiness']=dict(text=profile['business'],url=profile.get('businessSource') or profile['sources'][0],
                                        eventId=profile['businessEvent'],eventOnly=False)
    for shard,data in cache.items():
        if shard.startswith('company-overview-'):
            write(root,shard,data)
    attempts={u:d for u,d in attempts.items() if d>retry_cutoff and allowed(u)}
    write(root,'recent-company-evidence',dict(facts=facts,attempts=attempts))
    counts=Counter(x['status'] for x in report.values())
    summary=dict(run=os.getenv('GITHUB_RUN_ID','local'),asOf=today.isoformat(),windowDays=30,events=len(rows),financingEvents=sum(map(len,grouped.values())),companies=len(grouped),
                 status=dict(counts),sourceRequests=requests,sourceFailed=failed,unclassified=sum(x['sector']=='unknown' for x in report.values()),
                 linkageErrors=0,institutionBacklinks=backlinks,scopeNotes=scope_notes,items=report,
                 reviewedLinks=links,duplicateCandidates=duplicates)
    if (root/'financing-profiles.json').exists():
        from daily_profile import audit
        summary['completeness']=audit(root,rows,load,profiles,report)
    write(root,'recent-financing-company-audit',summary)
    # Company display projections can change independently of the search index.
    revision=os.getenv('GITHUB_RUN_ID') or sha256(json.dumps(summary,sort_keys=True).encode()).hexdigest()[:16]
    for name in ('company.html','deal.html','answer-work.html'):
        page=root.parent/name
        if not page.exists():continue
        content=page.read_text()
        content=re.sub(r'<meta name="guanshi-release" content="[^"]+">','',content)
        tag='<meta name="guanshi-release" content="'+revision+'">'
        if '</head>' in content:
            content=content.replace('</head>',tag+'</head>',1)
        else:
            # Older static pages use HTML's implicit head. Insert immediately
            # after their existing charset declaration, before the body starts.
            content,n=re.subn(r'(<meta\s+charset=[^>]+>)',lambda m:m[1]+tag,content,count=1,flags=re.I)
            if n!=1:raise ValueError('Missing page metadata '+name)
        page.write_text(content)
    return summary


def previous():
    try:
        with urlopen(BASE+'recent-company-evidence.json',timeout=12) as response:
            data=json.loads(response.read(3000000))
        return data if isinstance(data,dict) else {}
    except (OSError,URLError,ValueError):
        return {}


def reviewed_previous():
    """Restore the same verified evidence for both read-only and release builds."""
    data=previous()
    seed=Path('recent-company-reviewed.json')
    if seed.exists():
        verified=json.loads(seed.read_bytes())
        if isinstance(data,dict) and 'facts' in data:
            data=dict(facts={**verified.get('facts',{}),**data['facts']},
                      attempts={**verified.get('attempts',{}),**data.get('attempts',{})})
        elif not data:
            data=verified
    return data


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--records',default='public/records')
    p.add_argument('--date',default=date.today().isoformat())
    p.add_argument('--limit',type=int,default=90)
    p.add_argument('--seconds',type=int,default=120)
    p.add_argument('--prior')
    args=p.parse_args()
    root=Path(args.records)
    data=json.loads(Path(args.prior).read_bytes()) if args.prior else reviewed_previous()
    # A post-sync recovery may reuse accepted evidence but must not crawl again.
    receipt=Path(os.environ.get('RUNNER_TEMP','.'))/'history-receipt/continuation.json'
    if os.getenv('GITHUB_ACTIONS')=='true' and receipt.exists():
        continuation=json.loads(receipt.read_bytes())
        if (continuation['mode']!='synced_pages_only'
                or str(continuation['release'])!=os.environ['GITHUB_RUN_ID']):
            raise ValueError('Mismatched continuation receipt')
        args.limit=0
    # A classification-only release reuses this exact snapshot's financing evidence.
    if (os.getenv('GITHUB_ACTIONS')=='true' and
            (Path(os.environ['RUNNER_TEMP'])/'classification-scope.json').is_file()):
        args.limit=0
    event_path=os.getenv('GITHUB_EVENT_PATH')
    if event_path and (json.loads(Path(event_path).read_bytes()).get('inputs') or {}).get('published_run'):
        args.limit=0
    result=project(root,date.fromisoformat(args.date),prior=data,limit=args.limit,seconds=args.seconds)
    print(json.dumps({k:v for k,v in result.items() if k!='items'},ensure_ascii=False))
