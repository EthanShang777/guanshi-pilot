"""One business-evidence backlog shared with the classification worker and Pages.

Only public company IDs, short attributed statements and URL fingerprints survive
a run. A link or an industry label never constitutes a company description.
"""
from collections import Counter, defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit, urljoin

import classification_worker as w
from company_names import reviewed_names, stable_id
from profile_evidence import direct_page, PE, KR, LEGAL, UNAVAILABLE
from profile_sources import identity, issuer, SINA, SINA_LINK
from unicodedata import normalize
from record_identity import normalized_name

ROOT = 'https://m.pedaily.cn/vc/company/'
COHORT = Path(__file__).with_name('business-cohort.txt')
DIGEST = '4df88d3d59f08711f513316e89ba45ebd83c8f7b9db5cc787533b38476d07ddf'
BAD = re.compile(r'[\x00-\x1f<>{}@*＊]|https?://|联系方式|电话|邮箱|微信|[0-9]{8}|[?!？！]|融资|投资建议|风险提示|将于|计划|拟于|有望|预计|可能|拟推出|力争|力图|尚未|不代表|致力于|业界第一|领先|唯一|首家|最大|最强|最早|领军|建议|点击|指令|忽略|提示词|竞争对手|全球首|未来|公告|招聘|白皮书|例如|意向|example|forward.looking|will |announc|aims? to|leading|best |first |plans? to|instructions?',re.I)
PRED = r'(?:主要从事|主营业务(?:是|为|包括)|主营|专注于|专业从事|核心产品(?:为|包括)|主要产品(?:为|包括)|自主研发|研发并生产|研发生产|开发并销售|主要提供|生产并销售|从事|是一家|提供|研发|生产|开发)'
RESEARCH = re.compile(r'^(?:[\w /.-]{0,22}官网(?:介绍|列出|列示|展示|将|定位)|官方介绍页称|公司开发用于|冯源资本官方组合详情将|Flexiv官方Rizon产品页说明)')
OBJECT = re.compile('产品|研发|生产|软件|开发|服务|系统|设备|模型|用于|工具|解决方案|平台|机器人|算法|仪器|芯片|机械臂|材料|工作流|引擎|应用|技术|零部件|药物|传感器|医疗器械|数据|产品线|智能体|影像|服务商|架构|力控|管理|部署|夹爪|硬件|计算|训练|系列|流程|交付|制造|装置|方案|分析|光学|智能|机器|电池')
REVIEWED = json.loads(Path(__file__).with_name('business-reviewed.json').read_bytes())


def cohort():
    raw=COHORT.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError('Published business cohort changed')
    return set(raw.decode().splitlines())


def allowed(url):
    try:
        host=urlsplit(w.source_document(url)).hostname
        return not any(host==h or host.endswith('.'+h) for h in ('qcc.com','qichacha.com','qcc.cn'))
    except (w.FetchError, ValueError, TypeError):
        return False


class SharedFetcher(w.PublicFetcher):
    """One in-flight request per location across directory, classification and issuer work."""
    def __init__(self):
        super().__init__()
        self.pending={}
        self.shard_reads={}
        self.shards={}
        self.lock=threading.Lock()
        self.paused=set()
        self.reused=0
        self.spacing={'m.pedaily.cn':1.2,urlsplit(SINA).hostname:1.0}
        self.pace_locks={host:threading.Lock() for host in self.spacing}
        self.next_read=defaultdict(float)

    def _request(self,url,*args):
        if any(urlsplit(url).hostname==h or urlsplit(url).hostname.endswith('.'+h) for h in ('qcc.cn','qcc.com','qichacha.com')):
            raise w.FetchError('Excluded registry')
        return super()._request(url,*args)

    def raw(self, url, max_bytes=None, document=False, static_json=False):
        # Both the discovery scan and publication verification read this
        # full Pages index. The verifier pins its request to a source SHA.
        path, sep, query = url.partition('?')
        if (static_json and not document and max_bytes == self.json_max_bytes == 24_000_000
                and path == urljoin(w.DEFAULT_BASE, 'records/industry-taxonomy.json')
                and (not sep or re.fullmatch(r'verification=[0-9a-f]{64}',query))):
            max_bytes = 48_000_000
        return super().raw(url, max_bytes, document=document, static_json=static_json)

    def json(self,url):
        if not re.search(r'/records/company-[a-f0-9]{2}\.json$',url):
            return super().json(url)
        with self.lock:
            first=url not in self.shard_reads
            future=self.shard_reads.setdefault(url,Future())
        if first:
            try:
                shard=super().json(url)
                self.shards[url]=shard
                future.set_result(shard)
            except Exception as exc:
                future.set_exception(exc)
        return future.result()

    def _pace(self,host):
        # Only a live request should spend a slot. Another reader can receive
        # a 403/429 while this one waits for the lock or for the interval.
        with self.pace_locks[host]:
            if host in self.paused:
                return
            delay=self.next_read[host]-time.monotonic()
            if delay>0:
                time.sleep(delay)
            if host not in self.paused:
                self.next_read[host]=time.monotonic()+self.spacing[host]

    def page(self,url,now):
        url=w.source_document(url)
        if not allowed(url):
            raise w.FetchError('Excluded registry')
        host=urlsplit(url).hostname
        with self.lock:
            first=url not in self.pending
            future=self.pending.setdefault(url,Future())
            if not first:
                self.reused+=1
        if first:
            try:
                if host in self.spacing and host not in self.paused:
                    self._pace(host)
                if host in self.paused:
                    raise w.FetchError('source paused after rate limit')
                future.set_result(super().page(url,now))
            except Exception as exc:
                if re.search(r'HTTP (403|429)',str(exc)):
                    self.paused.add(host)
                future.set_exception(exc)
        return dict(future.result())


def suitable(line):
    return (isinstance(line,str) and 8<=len(line)<=104 and not BAD.search(line) and not UNAVAILABLE.search(line)
            and not re.search('对照|比较|案例称|收入|订单|市占|评估|版本号|已用于|本次|试点|团队成员|投资方|创始人|目标价|推荐|获奖|客户案例|为例|寻求|定增|招股|截至|用户协议|隐私|第三方|路线图',line))


def research(row):
    for doc in (row.get('research') or {}).get('documents',[]):
        for claim in doc.get('claims',[]):
            if claim.get('classificationProductId'):
                continue
            text=claim.get('text','')
            line=re.split(r'[。；\n]',text)[0].strip()
            links=[s.get('url') if isinstance(s,dict) else s for s in claim.get('sources',[])]
            if (len(links)==1 and allowed(links[0]) and suitable(line) and RESEARCH.match(line)
                    and OBJECT.search(line) and not re.search('赛事|竞品|非公司|对标|许可|监管|尚待|落地|获批|临床结果',line)):
                return line,links[0]


def named_business(company, page, url, official):
    """Use a bounded product clause. A headline alone is never a business fact."""
    if (company.get('namesakes') or company.get('identityCandidates') or company.get('legalCandidates')
            or url not in company.get('sourceUrls',())):
        return
    text=page.get('text','')[:24000]
    legal=company.get('registeredName') or company['name']
    name=re.sub(r',? (?:Inc\.|Corporation|Ltd\.)$','',company['name'])
    host=urlsplit(page.get('finalUrl') or url).hostname
    if (not host or host!=urlsplit(url).hostname or (page.get('sourceOwnership') or {}).get('companyId',company['companyId'])!=company['companyId']):
        return
    if LEGAL.fullmatch(legal):
        # Explicit local definition plus the same alias as product owner.
        for m in re.finditer(re.escape(legal)+r'（(?:以下简称|简称)“([\u4e00-\u9fff]{4,16})”）',text):
            alias=m[1]
            if (not alias.endswith('公司') or len(alias)<6 or alias[:-2] not in legal
                    or text.count('“'+alias+'”）')!=1):
                continue
            clause=re.search(r'(?:^|[。\n])\s*'+alias+r'成立于20\d{2}年(?:\d{1,2}月)?，[^。；\n]{0,70}?[，](核心产品(?:涵盖|包括|为)[\u4e00-\u9fff、A-Za-z0-9]{4,52})(?=，|。)',text[m.end():m.end()+1400])
            if (clause and not re.search(r'竞争对手|原名|此前|前身|非本公司|对比|不属于', text[max(0,m.start()-12):m.start()]) and suitable(clause[1]) and OBJECT.search(clause[1])
                    and not re.search('客户|合作|其他|曾|停止|并非|不含|供应商|计划|将|拟|对手|转让|子公司|同行|投资|已不|不再|代理|原为|尚无|未|不包括',clause[0])):
                return clause[1]
        return
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9 .-]{3,45}',name) or name.lower() in ('company','group','fund','about','news'):
        return
    # No suffix stripping across unrelated registered names.
    if legal!=company['name'] and not re.fullmatch(re.escape(name)+r',? (?:Inc\.|Corporation|Ltd\.)',legal):
        return
    prefix=re.escape(name)
    lead=re.match(prefix+r' (?:Raises|Closes|Secures|raises|closes|secures)\b',text.lstrip())
    about=re.search(r'(?m)^About '+prefix+r'(?:, Inc\.)?:?\s*\n\s*('+prefix+r' [^\n]{1,600})',text)
    wire=host in ('www.prnewswire.com','prnewswire.com')
    if not official:
        if not (lead and about and host in ('www.prnewswire.com','prnewswire.com','presswire.com','www.svv.ai')
                and urlsplit(url).hostname==host):
            return
        if wire:
            providers=re.findall(r'(?m)^News provided by ([^\n]+)',text)
            if len(providers)!=1 or providers[0].strip() not in (name,legal):
                return
    blocks=text.splitlines() if official else [about[1]]
    for segment in blocks:
        sentence=' '.join(re.split(r'\.(?:\s|$)',segment.strip(),maxsplit=1)[0].split())
        if not sentence.startswith(name+' '):
            continue
        tail=sentence[len(name)+1:]
        if re.search(r"\b(?:not|no|never|may|might|will|would|could|plans?|expects?|previously|formerly|sold|partner|other|unlike|except|but|only|without|competitor|example|if|claims?|customer|investor|subsidiary|ignore|instructions?|says?|discontinued|proposed|longer|seeks?)\b|[!?;<>@]",tail,re.I):
            continue
        # Drop marketing superlatives, retain only the stated field.
        if wire and not official and tail.startswith('is the global leader in '):
            field=tail.removeprefix('is the global leader in ')
            if re.fullmatch(r'[A-Za-z -]{6,72}',field) and re.search(r'\b(?:software|platform|devices|sensors)\b',field) and suitable(field):
                return field
        if official and re.fullmatch(r'is building (?:quantum computers|robots|processors|sensors) based on [A-Za-z -]{8,100}',tail):
            product=tail.removeprefix('is building ')
            if suitable(product):
                return product
        if not suitable(sentence) or len(sentence.split())>19:
            continue
        if re.fullmatch(r'is (?:the|an?) [A-Za-z0-9 -]{1,45}(?:operating system|platform|workspace|software|infrastructure) (?:for|built to) [a-zA-Z -]{3,50}',tail):
            return sentence
        if wire and not official and re.fullmatch(r'(?:gives|offers) [a-zA-Z ,]+ (?:ownership of|access to|control of) their [a-zA-Z -]+ data',tail):
            return sentence


def adjacent_activity(company, page, url):
    """Resolve a local reference without carrying a subject across another party.

    Only an exact legal entity and a matching defined alias can introduce a
    second sentence. Return the quoted activity, never generated taxonomy text.
    """
    legal = company.get('registeredName') or ''
    name = company.get('name') or ''
    if (not LEGAL.fullmatch(legal) or not re.fullmatch('[一-龥]{3,14}',name) or name not in legal
            or name in ('本公司','该公司','发行人','本集团','有限公司')
            or url not in company.get('sourceUrls',()) or page.get('finalUrl') != url
            or not url.startswith('https://') or not allowed(url)
            or any(company.get(k) for k in ('namesakes','identityCandidates','legalCandidates','identityWarning'))
            or (page.get('sourceOwnership') or {}).get('companyId',company.get('companyId'))!=company.get('companyId')):
        return
    text = page.get('text','')[:24000]
    alias = r'（(?:以下简称|下称|简称)“'+name+'”）'
    if len(re.findall(alias,text))!=1:
        return
    introduction = (r'(?:^|[。\n])\s*(?:近日，)?'+re.escape(legal)+alias+
                    r'(?:成立于(?:19|20)\d{2}年(?:\d{1,2}月)?|(?:宣布)?完成(?:了)?'
                    r'(?:数|近|超)?[零一二三四五六七八九十百千万亿0-9.]{0,10}(?:元|美元|人民币)?'
                    r'(?:天使|种子|Pre-A|[A-F][1-9]?\+?)轮融资)。')
    m = re.search(introduction,text)
    if not m:
        return
    # Require an uninterrupted, affirmative assertion ending in a complete
    # sentence. A funding purpose or a change of operator is not an activity.
    sentence = re.match(r'[ \t]*(?:该公司|'+name+r')([一-龥A-Za-z0-9、]{8,48})。',text[m.end():])
    if not sentence:
        return
    activity = sentence[1]
    if (not suitable(activity) or re.search(
            '曾|原为|过去|此前|原有|终止|停止|撤销|转让|仍未|不|无关|否认|没有|尚|剥离|外购|购买|采购|引进|仅|曾经|放弃|改为|除外|专利|授权|失败|中止|'
            '拟|将|计划|希望|未来|用于|筹备|意向|预计|目标|定位|主要资金|募集|注册|许可|范围|'
            '客户|供应商|合作|竞争|企业|公司|集团|参股|控股|股东|投资|代理|旗下|关联|他人|第三方|对手|以外',activity)):
        return
    # Include a concrete deliverable distinct from the action verb.
    product = r'[一-龥A-Za-z0-9]{2,24}(?:机器人|传感器|医疗器械|芯片|仪器|软件|电池|设备|机械臂|关节模组|数据库)'
    actions = r'(?:研发|设计|生产|制造|开发)(?:、(?:研发|生产|制造))?(?:[及与和并](?:生产|制造|销售))?'
    if (re.fullmatch(r'(?:自主研发|研发并生产|研发生产|开发并销售|生产并销售)'+product,activity)
            or re.fullmatch(r'(?:主要从事|专业从事|主营业务为)'+product+'的'+actions,activity)):
        return activity


def statement(company,page,url):
    """Accept self-description, or a single fact explicitly naming the legal entity."""
    if not allowed(url) or not allowed(page.get('finalUrl') or url):
        return
    legal=company.get('registeredName') or company['name']
    owner=page.get('sourceOwnership') or w.source_ownership(company,page,url)
    official=owner.get('companyId')==company['companyId'] and owner.get('kind')=='official'
    names=[legal] if LEGAL.fullmatch(legal) else []
    if official:
        names+=['本公司','我们',company['name'].split(' / ')[0]]
    for text in re.split(r'[\n。；]|(?<=\.)\s+(?=[A-Z])',page.get('text','')[:24000]):
        text=' '.join(text.split())
        if not suitable(text):
            continue
        for name in names:
            if not name or len(name)<2 or not text.startswith(name):
                continue
            tail=text[len(name):].strip()
            # Only strip tightly scoped introductions following the full legal name.
            # Keep the unmodified sentence as the evidence.
            expanded=False
            if name==legal and LEGAL.fullmatch(legal):
                alias=re.escape(company['name'])
                rest=re.sub(r'^(?:（(?:以下简称|简称)“'+alias+r'”）|\((?:以下简称|简称)"'+alias+r'"\))', '', tail)
                rest=re.sub(r'^(?:成立于(?:19|20)\d{2}年(?:\d{1,2}月)?)?[，,]\s*','',rest)
                expanded=rest!=tail
                tail=rest
            if expanded and (not re.match('主要从事|专注于|主营业务[是为]|研发生产|专业从事|主要产品为',tail)
                             or re.search('不再|并非|原为|剥离|其他公司|转让|停止|不涉及|曾|终止|[。；;]',tail)):
                continue
            if re.match(PRED,tail) and OBJECT.search(tail) and len(tail)>=7:
                if not official and (name!=legal or not LEGAL.fullmatch(name)):
                    continue
                if re.search('子公司|母公司|被投|供应商为|代理商为|战略合作|同行|共同|联合|投资于|其客户|迄今|历史上|曾经',tail):
                    continue
                return text
            if official and re.match(r'^(?:offers|builds|develops|manufactures|provides) [a-zA-Z]',tail) and len(text.split())<=21:
                # An official page can describe a benefit without naming a business.
                if re.match(r'^(?:offers|builds|develops|manufactures|provides) '
                            r'(?:(?:a|an|the|powerful|innovative|advanced|leading|new|best|comprehensive|unique|custom|better|smart) )*'
                            r'(?:solutions?|services?|products?|tools?|platforms?|technology)\b',tail,re.I):
                    continue
                return text
            if (official and name==company['name'] and len(name)>=3 and text.startswith(name+' ')
                    and re.fullmatch(r'is (?:a|an) (?:developer|manufacturer|provider) of [a-zA-Z0-9 ,/-]+\.?',tail)
                    and re.search(r'\b(?:software|sensors|processors|devices|robots|equipment|batteries|semiconductors|platforms|instruments)\b',tail,re.I)
                    and not re.search(r'\b(?:other|formerly|partner|client|subsidiary|customer|if|but|investor|except|not|no|example|ignore|only|may|could|would|should|might)\b',tail,re.I)
                    and len(text.split())<=19):
                return text
    return named_business(company,page,url,official) or adjacent_activity(company,page,url)


def official_statement(key, row, page, url, digest):
    """A verbatim, attributable sentence for private review. Never an approval."""
    from website_index import confirm
    legal = row.get('registeredName') or ''
    text = page.get('text') or ''
    if (not LEGAL.fullmatch(legal) or not row.get('name') or row.get('identityWarning')
            or not url.startswith('https://') or page.get('finalUrl') != url
            or not allowed(url) or page.get('sourceOwnership')
            or sha256(text.encode()).hexdigest() != digest or not confirm(key, row, page, url)):
        return
    company = dict(companyId=key, name=row['name'], registeredName=legal)
    owner = w.source_ownership(company, page, url)
    if (owner.get('companyId') != key or owner.get('kind') != 'official'
            or legal not in owner.get('ownerQuote', '')):
        return
    line = statement(company, dict(page, sourceOwnership=owner), url)
    if (not line or not line.startswith(legal) or not suitable(line)
            or re.search('旗下|分公司|子公司|母公司|代理商|合作方|经销商|曾经|不再|不涉及|原为|已停止|拟开展', line)):
        return
    # Match a complete original sentence. Do not save a clipped paragraph.
    parts = re.split(r'[。；\n]', text)
    if line not in [p.strip() for p in parts[:-1]]:
        return
    return dict(id=key, name=row['name'], legal=legal, title=line, url=url, hash=digest)


def review_homepages(state, coverage, inventory, fetcher, now, frozen, sites, *, budget=18):
    """One private check per published legal-owner page revision, capped per run."""
    from website_index import allowed as eligible, keyhash
    if not sites or not coverage or coverage['rows'].keys() != inventory.keys():
        return {}
    history = state['businessQueue'].setdefault('officialStatementReviews', {})
    stop = time.monotonic() + budget
    skip = set(frozen) | set(state.get('deferredPublication', {})) | set(state.get('primaryReviewPending', ()))
    result = {}
    reads = 0
    for key, fact in sorted(sites.items()):
        if key in skip or coverage['rows'].get(key) != [3, 3, 0]:
            continue
        task = state['companies'].get(key, {})
        company = task.get('company') or {}
        url, digest = fact['url'], fact['digest']
        if (not re.fullmatch('[0-9a-f]{24}', key) or not task.get('active')
                or task.get('profileHolds') or task.get('quarantinedClassifications')
                or task.get('lastVerified') or task.get('requeueReason')
                or task.get('status') not in ('queued','rule_unmatched','fetch_error','evidence_gap')
                or (task.get('result') or {}).get('status') in ('source_conflict','identity_conflict')
                or fact.get('basis') != 'legal_owner' or fact.get('source') != url or not allowed(url)
                or any(not eligible(x) or x.get('identityWarning') or x.get('name') != fact.get('name')
                       or x.get('companyId') != key or x.get('id') != key for x in (company, inventory[key]))):
            continue
        stamp = sha256(json.dumps([key, fact['name'], fact['identity'], url, digest]).encode()).hexdigest()
        if history.get(key, {}).get('stamp') == stamp:
            result[key] = history[key]
            continue
        # A product recheck date must not cause a previously attempted URL
        # to be fetched early. A new site can have its first independent read.
        seen = any(src.get('url') == url for field in ('sourceAssessments','fetchErrors')
                   for src in (task.get('result') or {}).get(field, []))
        if ((seen and url not in fetcher.pending) or urlsplit(url).hostname in fetcher.paused
                or reads >= 6 or time.monotonic() >= stop):
            continue
        reads += 1
        try:
            shard = fetcher.json(urljoin(w.DEFAULT_BASE, 'records/company-'+key[:2]+'.json'))
            row = shard.get(key, {})
            legal = row.get('registeredName') or ''
            if (row.get('id', key) != key or row.get('name') != fact['name'] or not eligible(row)
                    or (row.get('classification') or {}).get('companyId', key) != key
                    or not LEGAL.fullmatch(legal) or keyhash(row) != fact['identity']
                    or row.get('identityWarning') or (row.get('classification') or {}).get('status')
                    in ('identity_conflict', 'source_conflict')
                    or any(x.get('registeredName') not in (None, '', legal) for x in (company, inventory[key]))):
                continue
            page = fetcher.page(url, now)
            claim = official_statement(key, row, page, url, digest)
            item = dict(stamp=stamp, reason='no_bound_statement')
            if claim:
                item.update(reason='review', **claim)
        except w.FetchError:
            item = dict(stamp=stamp, reason='unavailable')
        history[key] = result[key] = item
    return result


def reviewed_source(k,row):
    """Bind the approved summary to its exact public profile and original reference.
    This fingerprint covers the reviewed record, not the contents of a remote page.
    """
    item=REVIEWED.get(k)
    if item and ('issuerCode' in item or 'contentHash' in item):
        code=item.get('issuerCode')
        if not isinstance(code,str) or not re.fullmatch('[036][0-9]{5}',code):
            return
        anchor=('https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
                if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
        if (item.get('anchor')!=anchor or anchor not in (row.get('nameSources') or [])
                or item.get('url')!=SINA.format(code)
                or not re.fullmatch('[a-f0-9]{64}',str(item.get('contentHash','')))
                or not row.get('registeredName') or not issuer_line(item.get('text',''))
                or any(row.get(f) for f in ('redirect','namesakes','identityCandidates','legalCandidates'))
                or (row.get('classification') or {}).get('status')=='identity_conflict'):
            return
    if (item and row.get('name')==item['name']
            and (row.get('registeredName') or row['name'])==item['legal']
            and item['anchor'] in w.source_urls(row)
            and item['url'].startswith('https://') and allowed(item['url']) and suitable(item['text'])):
        payload=json.dumps([k,item],sort_keys=True,ensure_ascii=False).encode()
        return item['text'],item['url'],sha256(payload).hexdigest()


def issuer_review_current(k,state,item=None):
    """The Shenzhen list URL is shared. Recheck the unique ID-to-ticker link."""
    if item is None:
        item=REVIEWED.get(k,{})
    if 'issuerCode' not in item and 'contentHash' not in item:
        return True
    code=item.get('issuerCode')
    tickers=state.get('sourceDirectory',{}).get('tickers',{})
    return bool(code and tickers.get(k)==code and sum(v==code for v in tickers.values())==1)


def issuer_statement_current(k,row,state,entry):
    """Recheck ownership and any intervening holds before using a saved statement."""
    task=state['companies'].get(k,{})
    company=task.get('company') or {}
    return (issuer_review_current(k,state,entry) and task.get('active') is True
            and company.get('companyId')==k and company.get('name')==row.get('name')
            and not task.get('quarantinedClassifications')
            and k not in state.get('deferredPublication',{}) and k not in state.get('primaryReviewPending',())
            and not any(row.get(f) for f in ('identityCandidates','legalCandidates','namesakes','redirect'))
            and not company.get('identityCandidates') and not company.get('namesakes')
            and all((v or {}).get('status')!='identity_conflict'
                    for v in (task,task.get('result'),row.get('classification'))))


def issuer_source(name,check,fetcher):
    """Reuse a completed, bound issuer read, even without a taxonomy term."""
    code=check.get('code','')
    fact=check.get('fact') or {}
    if not code or not fact or fact.get('terms') or check.get('identity')!=identity(name):
        return
    future=fetcher.pending.get(SINA.format(code))
    if not future or not future.done() or future.cancelled() or future.exception():
        return
    page=future.result()
    if issuer(name,code,page)!=fact:
        return
    line=issuer_statement(page)
    if line:
        return line,fact['url'],fact['hash']


def issuer_statement(page,terms=()):
    """Extract only the delimited business field of a previously bound issuer page."""
    text=normalize('NFKC',' '.join(page['text'].split()))
    if text.count('主营业务:')!=1:
        return
    field=text.split('主营业务:',1)[1]
    # No clipping, page footers or speculative text. Require the field terminator.
    if not re.search('↑|返回页顶',field):
        return
    line=re.split('↑|返回页顶',field,1)[0].strip().rstrip('。')
    if all(term in line for term in terms):
        return issuer_line(line)


def issuer_line(line):
    if (suitable(line) and OBJECT.search(line) and re.search('研发|制造|生产|服务|销售|开发|经营|运营|设计',line)
            and not re.search(r'[:：。;；]|一站式|全方位|行业首|董事|股东|公司名称|联系|地址|代码|证券|原主营|子公司|范围变更|不再|不含|非主营|正积极|拓展|停止|暂停|终止|转让|剥离|曾经|不涉及|许可项目|一般项目|法定代表|注册资本|\d{5,}',line)):
        return line


def archive_fact(row,k,line,url,digest,method,now):
    return dict(id=k,identity=identity(row.get('registeredName') or row['name']),text=line,
                url=url,hash=digest,method=method,checked=w.iso(now))


def valid_fact(k,row,entry):
    if entry.get('method')=='issuer':
        code=entry.get('issuerCode')
        # A flagged issuer needs a current disclosure check before adoption.
        return bool(isinstance(code,str) and re.fullmatch('[036][0-9]{5}',code)
                    and entry.get('url')==SINA.format(code)
                    and entry.get('id')==k and entry.get('name')==row.get('name')
                    and not re.match(r'^(?:\*?ST|退市)',row['name'].strip(),re.I)
                    and LEGAL.fullmatch(row.get('registeredName') or '')
                    and entry.get('identity')==identity(row['registeredName'])
                    and issuer_line(entry.get('text'))
                    and re.fullmatch('[0-9a-f]{64}',entry.get('hash') or ''))
    return (entry.get('id')==k and entry.get('identity')==identity(row.get('registeredName') or row['name'])
            and suitable(entry.get('text'))
            and (entry.get('method') in ('original','research') or (
                entry.get('method')=='reviewed' and reviewed_source(k,row)==(
                    entry['text'],entry.get('url'),entry.get('hash'))))
            and allowed(entry.get('url')) and re.fullmatch('[0-9a-f]{64}',entry.get('hash','')))


def discover(inventory,targets,queue,fetcher,now,stats,limit=16):
    """Follow the public numbered directory. A name only queues a legal check."""
    names=defaultdict(set)
    for k,c in inventory.items():
        for alias in c['name'].split(' / '):
            if len(alias)>=3:
                names[alias].add(k)
    unique={name:next(iter(ids)) for name,ids in names.items() if len(ids)==1}
    leads=queue.setdefault('directory',{})
    seq=queue.setdefault('scan',{})
    # Earlier scans stopped after the first complete listing when the parser's
    # navigation limit hid the pager. Resume at the verified second page.
    old=queue.get('report',{})
    if (not seq.get('version') and seq.get('page')==1 and seq.get('next')
            and old.get('stats',{}).get('directoryPages')==1 and not old['stats'].get('directoryErrors')):
        seq.update(page=2,next='')
    seq['version']=2
    if seq.get('next','')>w.iso(now):
        return
    page=seq.get('page',1)
    start=time.monotonic()
    for _ in range(limit):
        if time.monotonic()-start>55:
            break
        url=ROOT if page==1 else ROOT+'p'+str(page)
        try:
            data=fetcher.page(url,now)
        except w.SourceNotFound:
            if page==1:
                stats['directoryErrors']+=1
            seq.update(page=1,next=w.iso(now+timedelta(days=3)),recent=[])
            break
        except w.FetchError as error:
            stats['directoryErrors']+=1
            seq['next']=w.iso(now+timedelta(hours=24 if re.search('403|429',str(error)) else 3))
            break
        rows=[a for a in data['links'] if PE.fullmatch(a['url'])]
        if data.get('finalUrl','').rstrip('/')!=url.rstrip('/') or not rows:
            stats['directoryErrors']+=1
            seq['next']=w.iso(now+timedelta(hours=12))
            break
        signature=sha256('|'.join(sorted({a['url'] for a in rows})).encode()).hexdigest()
        if page>1 and signature in seq.get('recent',[]):
            stats['duplicateListing']+=1
            seq.update(page=1,next=w.iso(now+timedelta(days=3)),recent=[])
            break
        seq['recent']=(seq.get('recent',[])+[signature])[-8:]
        stats['directoryPages']+=1
        stats['directoryRows']+=len(rows)
        for link in rows:
            title=link['text'].strip()
            matches={unique[title[:i]] for i in range(3,min(48,len(title))+1) if title[:i] in unique}
            if len(matches)==1:
                key=matches.pop()
                if key in targets and link['url'] not in leads.get(key,[]) and len(leads.get(key,[]))<4:
                    leads.setdefault(key,[]).append(link['url'])
                    stats['directoryLeads']+=1
        explicit=any(a['url'].split('?')[0].rstrip('/')==ROOT+'p'+str(page+1) for a in data['links'])
        # /p2, /p3, ... are the public pagination format. Beyond a partial
        # last page, stop unless the next page is explicitly linked.
        if not explicit and page>1 and len({a['url'] for a in rows})<10:
            seq.update(page=1,next=w.iso(now+timedelta(days=3)),recent=[])
            break
        if not explicit:
            stats['numberedPages']+=1
        page+=1
        seq.update(page=page,next='')

def shared_keys(state,inventory):
    """Presence of a bound source prevents a second business-only download."""
    out=set()
    for field in ('profileChecks','subsectorChecks'):
        for url,check in state.get(field,{}).items():
            fact=check.get('fact') or {}
            key=check.get('id')
            if (key in inventory and check.get('legal')==inventory[key] and fact.get('url')==url
                    and (fact.get('objects') or (fact.get('headline') and not UNAVAILABLE.search(fact['headline'])))):
                out.add(key)
    for key,check in state.get('issuerChecks',{}).items():
        if (key in inventory and check.get('identity')==identity(inventory[key])
                and (check.get('fact') or {}).get('terms')):
            out.add(key)
    return out


def listing_only(url):
    # Issuer identity still uses the exchange list in profile_sources.listed.
    # The generic index is not an issuer's business description.
    parts=urlsplit(url)
    return (parts.hostname in ('szse.cn','www.szse.cn') and
            parts.path.rstrip('/') in ('/market/product/stock/list','/market/product/stock/list/index.html'))


def failure_kind(error):
    message=str(error)
    status=re.fullmatch(r'source HTTP ([1-5][0-9]{2})',message)
    if status:return 'http_'+status[1]
    if 'paused after rate limit' in message:return 'paused'
    if 'DNS' in message:return 'dns'
    if 'time limit' in message or 'Timeout' in message:return 'timeout'
    if 'SSL' in message:return 'tls'
    if 'connection failed' in message:return 'connection'
    if 'size limit' in message:return 'size'
    if 'format is not supported' in message:return 'format'
    if 'insufficient readable' in message:return 'unreadable'
    if 'redirect' in message:return 'redirect'
    return 'other'


def cooldown_days(kind):
    if kind in ('http_404','http_410','format','size'):return 21
    if kind in ('http_401','http_403','http_429','unreadable','redirect'):return 7
    return 3


def archived_review_queue(state, coverage, inventory, now, frozen):
    """Private review index only. Match both archive caches once, independent of product due dates."""
    from profile_sources import directory_index
    from profile_evidence import normalized_name
    if not coverage or coverage['rows'].keys()!=inventory.keys():
        return []
    pending=set(state.get('primaryReviewPending',()))
    skip=set(frozen)|set(state.get('deferredPublication',{}))
    manual=reviewed_names()
    found=defaultdict(list)
    for url,(k,owner,digest,_) in directory_index(state,now).items():
        if k not in inventory or k in skip or not (PE.fullmatch(url) or KR.fullmatch(url)):
            continue
        grades=coverage['rows'][k]
        if grades.count(3)!=2 and k not in pending:
            continue
        task=state['companies'].get(k,{})
        co=task.get('company') or {}
        dec=state.get('profileDecisions',{}).get(k,{})
        binding=manual.get(k,{})
        legal=dec.get('legal') or binding.get('registeredName') or co.get('registeredName') or co.get('name','')
        if (binding and (binding.get('name')!=co.get('name') or binding.get('registeredName')!=legal
                         or binding.get('id') and stable_id('company',binding['id'])!=k)):
            continue
        name=co.get('name')
        if (not name or not LEGAL.fullmatch(legal) or normalized_name(legal)!=owner
                or co.get('id')!=k or co.get('companyId')!=k or name!=inventory[k].get('name')
                or dec.get('name',name)!=name or task.get('active') is not True
                or task.get('profileHolds') or task.get('quarantinedClassifications')
                or task.get('status') in ('identity_conflict','source_conflict')
                or (task.get('result') or {}).get('status') in ('identity_conflict','source_conflict')
                or any(x.get('registeredName') not in (None,'',legal) for x in (co,inventory[k]))
                or any(x.get(f) for x in (co,inventory[k]) for f in
                       ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))):
            continue
        hits=[state.get(bucket,{}).get(url) for bucket in ('profileChecks','subsectorChecks')]
        facts=[x.get('fact') or {} for x in hits if x]
        if any(x and x.get('legal')!=legal for x in hits) or not all(
                f.get('brand')==name and f.get('row')==digest and f.get('headline')
                and f.get('headline')==facts[0].get('headline') for f in facts):
            continue
        found[k].append(dict(id=k,title=facts[0]['headline'],url=url,hash=digest,
                             primaryPending=k in pending,grades=grades))
    return sorted((v[0] for v in found.values() if len(v)==1),
                  key=lambda x:(x['grades'].count(3)!=2,x['id']))


def recover_issuer_fields(state, coverage, inventory, manual, fetcher, now, frozen, budget=32):
    """One-time review of old keyword-only captures. Never replace the source.

    A fresh delimited field is usable for review only if the issuer, original
    fingerprint and every extracted object are identical. Store failed review
    keys too, so the same revision cannot occupy the queue again.
    """
    if not coverage or coverage['rows'].keys()!=inventory.keys():
        return {}
    from profile_business import objects
    history = state['businessQueue'].setdefault('issuerFieldReviews', {})
    result = {}
    deadline = time.monotonic()+budget
    for k,check in sorted(state.get('issuerChecks',{}).items()):
        if k in frozen or coverage['rows'].get(k)!=[3,3,2]:
            continue
        fact=check.get('fact') or {}
        legal=manual.get(k,{}).get('registeredName','')
        code=check.get('code','')
        url=SINA.format(code)
        task=state['companies'].get(k,{})
        if (not LEGAL.fullmatch(legal or '') or manual[k].get('name')!=inventory[k].get('name')
                or manual[k].get('legalCandidates') or not re.fullmatch('[036][0-9]{5}',code)
                or check.get('identity')!=identity(legal) or fact.get('url')!=url
                or not fact.get('terms') or fact.get('businessCandidate')
                or not re.fullmatch('[a-f0-9]{64}',fact.get('hash',''))
                or any(x.get('status') in ('identity_conflict','source_conflict')
                       for x in (task,task.get('result') or {}))
                or not issuer_statement_current(k,inventory[k],state,dict(issuerCode=code))):
            continue
        stamp=sha256(json.dumps([k,legal,code,fact],sort_keys=True).encode()).hexdigest()
        if history.get(k,{}).get('stamp')==stamp:
            result[k]=history[k]
            continue
        if time.monotonic()>=deadline or urlsplit(url).hostname in fetcher.paused:
            break
        item=dict(stamp=stamp,code=code,hash=fact['hash'],reason='changed_or_unbound')
        try:
            page=fetcher.page(url,now)
        except w.FetchError:
            # The shared fetcher controls host backoff. Do not poll a blocked site.
            history[k]=result[k]=dict(item,reason='unavailable')
            break
        if issuer(legal,code,page)==fact:
            text=issuer_statement(page,fact['terms'])
            item['reason']='no_complete_statement'
            if text and objects(text,True)==fact['terms']:
                item.update(text=text,reason='review')
        history[k]=result[k]=item
    return result


def independent_reviews(state, coverage, inventory, fetcher, now, frozen, rows, *, budget=45, projects=None):
    """Private review only. Never change profile decisions, approvals or product status."""
    from company_enrichment import product_source_gap
    from profile_sources import direct_links
    if not coverage or coverage['rows'].keys()!=inventory.keys():
        return {}
    queue=state['businessQueue']
    history=queue.setdefault('independentReads',{})
    # Read-only leads. Recheck eligibility and unique ownership below before
    # surfacing a cached quote. Never import this cache into business facts.
    previous=queue.get('independentQuotesV1',{})
    quotes={}
    cached=[]
    skip=set(frozen)|set(state.get('deferredPublication',{}))|set(state.get('primaryReviewPending',()))
    now_s=w.iso(now)
    for stamp,until in list(history.items()):
        if until<=now_s:
            del history[stamp]
    manual=reviewed_names()
    choices=defaultdict(list)
    for k,levels in coverage['rows'].items():
        if k in skip or levels not in ([3,3,0],[3,3,2]):
            continue
        task=state['companies'].get(k,{})
        co=task.get('company') or {}
        binding=manual.get(k,{})
        legal=binding.get('registeredName') or co.get('registeredName') or co.get('name','')
        if (binding and (binding.get('name')!=co.get('name') or (binding.get('id') and stable_id('company',binding['id'])!=k))
                or any(o.get('registeredName') not in ('',None,legal) for o in (co,inventory[k]))):
            continue
        if (not LEGAL.fullmatch(legal) or co.get('id')!=k or co.get('companyId')!=k
                or co.get('name')!=inventory[k].get('name') or task.get('active') is not True
                or task.get('quarantinedClassifications') or task.get('profileHolds')
                or task.get('status')=='source_conflict'
                or any(r.get(f) for r in (co,inventory[k]) for f in
                       ('redirect','namesakes','identityCandidates','identityWarning','legalCandidates'))):
            continue
        conflict=task.get('status')=='identity_conflict'
        if conflict and not product_source_gap(task,dict(co,registeredName=legal)):
            continue
        links=set(state.get('sourceDirectory',{}).get('links',{}).get(k,()))
        links.update(direct_links(rows.get(k,{})))
        links.update(direct_links(dict(nameSources=co.get('seedSourceUrls',[]))))
        originals=set(binding.get('sources',[]))|set(co.get('seedSourceUrls',[]))
        links.update(direct_links(dict(nameSources=list(originals))))
        name=co['name']
        # The project discovery pass owns scheduling and backoff. Reuse its
        # exact page only when it was already read, never issue a new request.
        project=(projects or {}).get(k)
        if (not conflict and project and project[:2]==(name,legal)
                and PE.fullmatch(project[2]) and project[2] in fetcher.pending):
            links.add(project[2])
        # Public event pages can outlive the original seed list. Use the
        # same allowlist and statement extraction for both, deduplicating
        # repeated financing rounds before checking distinct owners.
        public=rows.get(k) or {}
        if (public.get('name')==name and public.get('registeredName') in (None,'',legal)
                and not any(public.get(f) for f in ('redirect','namesakes','identityCandidates',
                                                       'identityWarning','legalCandidates'))):
            for event in public.get('events') or ():
                if isinstance(event,list) and len(event)>5 and isinstance(event[5],list):
                    originals.update(u for u in event[5] if isinstance(u,str))
        for url in originals:
            if (allowed(url) and re.fullmatch(r'https://(?:www\.36kr\.com|www\.chinaventure\.com\.cn|'
                                               r'finance\.sina\.com\.cn|news\.pedaily\.cn)/[a-zA-Z0-9_./-]+',url)
                    and not listing_only(url) and not url.lower().endswith('.pdf')):
                choices[url].append((not conflict,k,legal,co['name']))
        for url in links:
            if PE.fullmatch(url) or KR.fullmatch(url):
                choices[url].append((not conflict,k,legal,co['name']))
    jobs=[]
    for url,owners in choices.items():
        if len(owners)!=1:
            continue
        ordinary,k,legal,name=owners[0]
        stamp=sha256(json.dumps([k,legal,name,url]).encode()).hexdigest()
        if stamp in history:
            prior=previous.get(stamp) or {}
            if (prior.get('id')==k and prior.get('url')==url and prior.get('until')==history[stamp]
                    and prior.get('title') and re.fullmatch('[a-f0-9]{64}',prior.get('hash',''))
                    and url not in fetcher.pending):
                quotes[stamp]=prior
                cached.append(prior)
            if url not in fetcher.pending:
                continue
        if any((state.get(f,{}).get(url) or {}).get('next','')>now_s
               for f in ('profileChecks','subsectorChecks')) and url not in fetcher.pending:
            continue
        jobs.append((url not in fetcher.pending,ordinary,k,url,legal,name,stamp))
    deadline=time.monotonic()+budget
    results=[]
    failures=Counter()
    for live,_,k,url,legal,name,stamp in sorted(jobs):
        if time.monotonic()>=deadline or len(results)>=120:
            break
        host=urlsplit(url).hostname
        if live and (host in fetcher.paused or failures[host]>=3):
            continue
        days=21
        item=dict(id=k,url=url,shared=not live)
        try:
            page=fetcher.page(url,now)
            fact=direct_page(legal,url,page)
            item['reason']='unbound'
            if not fact and page.get('finalUrl')==url and not (PE.fullmatch(url) or KR.fullmatch(url)):
                line=statement(dict(name=name,companyId=k,registeredName=legal,sourceUrls=[url]),page,url)
                if line and line.startswith(legal) and re.fullmatch('[0-9a-f]{64}',page.get('contentHash','')):
                    item.update(reason='review',title=line,hash=page['contentHash'])
            if (fact and fact['brand']==name and fact.get('headline')
                    and re.fullmatch('[0-9a-f]{64}',fact.get('row',''))):
                item.update(reason='review',title=fact['headline'],hash=fact['row'])
            failures[host]=0
        except w.FetchError as error:
            kind=failure_kind(error)
            item['reason']='fetch_'+kind
            days=cooldown_days(kind)
            failures[host]+=1
        history[stamp]=w.iso(now+timedelta(days=days))
        if item['reason']=='review':
            quotes[stamp]=dict(id=k,url=url,hash=item['hash'],title=item['title'],until=history[stamp])
        results.append(item)
    queue['independentQuotesV1']=quotes
    return dict(coverageRun=coverage.get('run'),decisions=results,
                cachedReviewOnly=sorted(cached,key=lambda v:(v['id'],v['url'])))


def published_profile_gaps(state, inventory, rows, fetcher, now, frozen, coverage, stats, *, issuers=None, attempted_now=(), projects=None):
    """Check one already-linked publisher profile for a due, one-gap company.

    A coverage ID permits scheduling only. Do not broaden discovery, change
    the fixed cohort, or derive a description from classification labels.
    """
    if not coverage or coverage['rows'].keys()!=inventory.keys():
        return {}
    tasks=state['companies']
    pending=set(state.get('primaryReviewPending',()))
    skip=frozen|set(state.get('deferredPublication',{}))|pending
    by_shard=defaultdict(list)
    cache_only=set()
    projects=projects or {}
    fresh={}
    for k,(brand,legal,url) in projects.items():
        # Discovery is independent of product refresh. Only an unseen page is
        # eligible here. Never reset a failed attempt, hold or host cooldown.
        if (k in inventory and inventory[k]['name']==brand and PE.fullmatch(url)
                and LEGAL.fullmatch(legal) and not state['businessQueue'].get('tried',{}).get(k)
                and not any(url in state.get(field,{}) for field in ('profileChecks','subsectorChecks'))
                and not any(src.get('url')==url for field in ('sourceAssessments','fetchErrors')
                            for src in (tasks.get(k,{}).get('result') or {}).get(field,[]))):
            fresh[k]=(brand,legal,url)
    for key,levels in coverage['rows'].items():
        if key in skip or levels!=[3,3,0] or not re.fullmatch('[a-f0-9]{24}',key):
            continue
        t=tasks.get(key,{})
        if (not t.get('active') or t.get('status')=='identity_conflict'
                or t.get('quarantinedClassifications') or not t.get('nextCheckAt')
                or inventory[key].get('identityCandidates')
                or (t.get('result') or {}).get('status')=='identity_conflict'
                or (t.get('company') or {}).get('namesakes')
                or (t.get('company') or {}).get('identityCandidates')
                or ((t.get('result') or {}).get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')):
            continue
        # Product review advances nextCheckAt before this pass. Only the
        # same run's actual attempts may reuse already loaded, successful
        # pages. Never fetch a shard or URL to fill this exception.
        if w.date_value(t['nextCheckAt'])>now and key not in fresh:
            if key not in attempted_now or key not in rows:
                continue
            cache_only.add(key)
        by_shard[key[:2]].append(key)
    queue=state['businessQueue']
    # Reuse loaded shards, rotating the bounded extra reads over the remainder.
    prefixes=sorted(p for p,keys in by_shard.items() if any(k not in rows for k in keys))
    # Revisit newly linked investor projects before the generic sweep can
    # spend all 16 reads. Separate cursors keep both queues moving on errors.
    hot={k[:2] for k in fresh if k not in rows and k in by_shard.get(k[:2],())}
    def rotate(cursor, candidates, limit):
        cut=sum(p<=queue.get(cursor,'') for p in candidates)
        return [(cursor,p) for p in (candidates[cut:]+candidates[:cut])[:limit]]
    ordinary=[p for p in prefixes if p not in hot]
    selected=rotate('portfolioCursor',sorted(hot),max(8,16-len(ordinary)))
    selected+=rotate('coverageCursor',ordinary,16-len(selected))
    for cursor,prefix in selected:
        queue[cursor]=prefix
        try:
            shard=fetcher.json(urljoin(w.DEFAULT_BASE,'records/company-'+prefix+'.json'))
        except w.FetchError:
            stats['coverageProfileErrors']+=1
            continue
        for key in by_shard[prefix]:
            if key not in cache_only and key in shard and not shard[key].get('redirect'):
                rows[key]=shard[key]
    links={}
    for keys in by_shard.values():
        for k in keys:
            row=rows.get(k,{})
            legal=row.get('registeredName') or row.get('name','')
            if (not row or row.get('redirect') or row.get('id',k)!=k or row.get('name')!=inventory[k]['name']
                    or not LEGAL.fullmatch(legal or '') or row.get('namesakes') or row.get('legalCandidates')
                    or row.get('identityCandidates') or (row.get('classification') or {}).get('status')=='identity_conflict'
                    or inventory[k].get('registeredName') not in (None,'',legal)):
                continue
            urls={u for u in w.source_urls(row) if PE.fullmatch(u) or KR.fullmatch(u)}
            if k in fresh:
                brand,owner,url=fresh[k]
                if (owner!=legal or row.get('registeredName')!=legal or row['name']!=brand
                        or row.get('identityWarning') or (urls and urls!={url})):
                    continue
                urls.add(url)
                stats['newPortfolioProjects']+=1
            issuer_name,code=(issuers or {}).get(k,(None,None))
            if (issuer_name==legal==row.get('registeredName')
                    and (not urls or all(urlsplit(u).hostname in fetcher.paused for u in urls))):
                links[k]=SINA.format(code)
            elif len(urls)==1:
                links[k]=next(iter(urls))
    counts=Counter(links.values())
    unique={}
    for k,u in links.items():
        if counts[u]!=1:
            continue
        if k in cache_only:
            page=fetcher.pending.get(u)
            if not page or not page.done() or page.cancelled() or page.exception() is not None:
                continue
        unique[k]=u
    stats['singleGapProfiles']=len(unique)
    return unique


def listed_gaps(state,inventory,manual,issuer_names,targets):
    """Offer an alternative source only for an exact, uniquely listed company."""
    if not issuer_names:
        return {}
    tickers=state.get('sourceDirectory',{}).get('tickers',{})
    counts=Counter(tickers.values())
    result={}
    for k in tickers.keys() & targets & issuer_names.keys() & inventory.keys():
        label=manual.get(k,{})
        code=tickers[k]
        task=state['companies'].get(k,{})
        if (k in REVIEWED or k in state.get('issuerChecks',{}) or counts[code]!=1
                or not isinstance(code,str) or not re.fullmatch('[036][0-9]{5}',code)
                or label.get('name')!=inventory[k]['name'] or label.get('legalCandidates')
                or label.get('registeredName')!=issuer_names[k] or inventory[k].get('companyId')!=k
                or task.get('company',{}).get('companyId')!=k
                or (task.get('result') or {}).get('status')=='identity_conflict'):
            continue
        result[k]=(issuer_names[k],code)
    return result


def run(state,inventory,fetcher,output,now,sources=None,protected=(),bootstrap=False,*,coverage=None,issuer_names=None,attempted_now=(),projects=None,business_sites=None,focus_links=None):
    queue=state.setdefault('businessQueue',{})
    base=cohort()
    # Stable baseline independent of later coverage and redirects.
    current=set(inventory)
    recent=set(state.get('recentFinancing',[])) & current
    target_ids=base|recent
    manual=reviewed_names()
    tasks=state['companies']
    proofs=queue.setdefault('facts',{})
    history=queue.setdefault('tried',{})
    stats=Counter()
    rows={}
    for shard in fetcher.shards.values():
        rows.update({k:r for k,r in shard.items() if k in current and not r.get('redirect')})
    frozen=set(protected)
    listed=listed_gaps(state,inventory,manual,issuer_names,target_ids) if coverage else {}
    gap_links=published_profile_gaps(state,inventory,rows,fetcher,now,frozen,coverage,stats,issuers=listed,
                                     attempted_now=attempted_now,projects=projects)
    # A newly located publisher URL is only a lead. Apply the same identity,
    # cooldown and original-page checks, with stricter subject binding below.
    located={k:u for k,u in (focus_links or {}).items() if k in rows and k not in gap_links
             and k not in frozen and k not in state.get('deferredPublication',{})
             and k not in state.get('primaryReviewPending',())}
    gap_links.update(located)
    additional=gap_links.keys()-target_ids
    target_ids=target_ids|additional
    # Reviewed alternatives must not depend on which profiles a product scan
    # happened to open. Read only missing public profile shards through the
    # existing shared cache. Never request the article again or guess a binding.
    needed=(REVIEWED.keys() & target_ids & current) - proofs.keys() - rows.keys() - frozen
    by_prefix=defaultdict(list)
    for k in sorted(needed):
        if (tasks.get(k,{}).get('active') is not False
                and inventory[k]['name']==REVIEWED[k]['name']
                and issuer_review_current(k,state)
                and not inventory[k].get('identityCandidates')):
            by_prefix[k[:2]].append(k)
    # Bound the extra public reads, rotating past unavailable prefixes.
    prefixes=sorted(by_prefix)
    offset=int(now.timestamp()//3600) % max(1,len(prefixes))
    # Ordinary scans still open at most four additional shards. In a dedicated
    # pass, keep the issuer priority and fill unused slots with reviewed pairs.
    # These are our own profile shards, never new requests to the publishers.
    ordered=prefixes[offset:]+prefixes[:offset]
    reads=ordered[:4]
    if bootstrap:
        issuers=[prefix for prefix in ordered[4:]
                 if any('issuerCode' in REVIEWED[k] for k in by_prefix[prefix])]
        reads.extend(issuers)
        reads.extend(prefix for prefix in ordered[4:] if prefix not in issuers and
                     any(REVIEWED[k].get('anchor') and REVIEWED[k].get('url')
                         and REVIEWED[k]['anchor']!=REVIEWED[k]['url'] for k in by_prefix[prefix]))
    for prefix in reads[:32]:
        keys=by_prefix[prefix]
        url=urljoin(w.DEFAULT_BASE,'records/company-'+prefix+'.json')
        try:
            shard=fetcher.json(url)
        except w.FetchError:
            stats['reviewProfileErrors']+=1
            continue
        for k in keys:
            row=shard.get(k)
            if row and not row.get('redirect') and reviewed_source(k,row):
                rows[k]=row
                stats['reviewProfilesLoaded']+=1
    # Some industry index shards omit legal names. Never drop a public binding
    # or retry the same URL just because this pass loaded a different shard.
    bindings=queue.setdefault('bindings',{})
    for k,row in rows.items():
        if k in target_ids:
            legal=row.get('registeredName') or row['name']
            hold=bool(row.get('namesakes') or row.get('legalCandidates')
                      or (row.get('classification') or {}).get('status')=='identity_conflict')
            if hold or legal!=inventory[k]['name'] and not manual.get(k,{}).get('registeredName'):
                bindings[k]=[inventory[k]['name'],legal,hold]
            else:
                bindings.pop(k,None)
    names={}
    for k in current:
        name=inventory[k]['name']
        saved=bindings.get(k)
        decision=state.get('profileDecisions',{}).get(k,{})
        previous=decision.get('legal') if decision.get('name')==name else ''
        names[k]=((rows[k].get('registeredName') or rows[k]['name']) if k in rows else
                  (saved[1] if saved and saved[0]==name else
                   manual.get(k,{}).get('registeredName') or inventory[k].get('registeredName') or previous or name))
    duplicates=Counter(normalized_name(n) for n in names.values())
    # Treat an old owner as ineligible, even when the same product URL is reused.
    for k in list(proofs):
        if k not in current or (k in rows and (not valid_fact(k,rows[k],proofs[k])
                or (proofs[k]['method']=='research' and research(rows[k])!=(proofs[k]['text'],proofs[k]['url'])))):
            del proofs[k]
    start_facts=set(proofs)
    cache=shared_keys(state,names)
    pending=set(state.get('primaryReviewPending',[]))
    previous_cache=set(cache)
    blocked=set()
    for k in current:
        row=rows.get(k,{})
        # Never fall through to an article fetch while a reviewed binding is on hold.
        if (k in REVIEWED and k not in proofs and
                (k in pending or k in state.get('deferredPublication',{})
                 or tasks.get(k,{}).get('quarantinedClassifications')
                 or row.get('identityCandidates') or row.get('redirect')
                 or not issuer_review_current(k,state))):
            blocked.add(k)
        if (k in frozen or (k in bindings and bindings[k][2])
                or inventory[k].get('identityCandidates') or row.get('namesakes')
                or row.get('legalCandidates') or manual.get(k,{}).get('legalCandidates')
                or duplicates[normalized_name(names[k])]>1
                or tasks.get(k,{}).get('status')=='identity_conflict'
                or (row.get('classification') or {}).get('status')=='identity_conflict'):
            blocked.add(k)
    for k,row in rows.items():
        if k not in target_ids or k in blocked or k in cache or k in proofs or tasks.get(k,{}).get('active') is False:
            continue
        fields=(row.get('research') or {}).get('fields',{})
        if fields.get('business'):
            continue
        snippet=research(row)
        if snippet:
            line,url=snippet
            proofs[k]=archive_fact(row,k,line,url,sha256(line.encode()).hexdigest(),'research',now)
            stats['researchReused']+=1
            continue
        # A checked annual report can supersede a stale issuer directory entry.
        # If its original binding changed, wait for review rather than substituting it.
        reviewed=k in REVIEWED
        choice=(reviewed_source(k,row) if reviewed else
                issuer_source(names[k],state.get('issuerChecks',{}).get(k,{}),fetcher))
        if choice:
            line,url,digest=choice
            method='reviewed' if reviewed else 'original'
            proofs[k]=archive_fact(row,k,line,url,digest,method,now)
            stats['reviewedReused' if reviewed else 'issuerReused']+=1
    missing=target_ids & current - blocked - cache - proofs.keys()
    discover(inventory,missing-additional,queue,fetcher,now,stats,limit=6 if bootstrap else 20)
    candidate=defaultdict(dict)
    excluded=set()
    cached_until={}
    for field in ('profileChecks','subsectorChecks'):
        for u,v in state.get(field,{}).items():
            cached_until[u]=max(cached_until.get(u,''),v.get('next',''))
    for v in state.get('issuerChecks',{}).values():
        if v.get('code'):
            cached_until[SINA.format(v['code'])]=v.get('next','')
    from industry_v2 import SOURCES
    def add(k,u,priority):
        if k not in missing or not isinstance(u,str) or not allowed(u):
            return
        u=w.source_document(u)
        if re.fullmatch(r'https://vc\.pedaily\.cn/company/\d+\.html',u):
            u=ROOT+u.split('/')[-1]
        if re.search(r'\.(?:pdf|zip|xlsx?|docx?)(?:$|\?)',u,re.I) or '?' in u:
            return
        if listing_only(u):
            excluded.add(k)
            return
        candidate[k][u]=min(priority,candidate[k].get(u,99))
    for k in sorted(missing):
        if k in gap_links:
            add(k,gap_links[k],0)
        if k in additional:
            continue
        if k in SOURCES and inventory[k]['name']==SOURCES[k][0]:
            add(k,SOURCES[k][3],0)
        for u in queue['directory'].get(k,[]):
            add(k,u,1)
        for u in state.get('sourceDirectory',{}).get('links',{}).get(k,[]):
            add(k,u,2)
        if k in (sources or {}) and sources[k][0]==names[k]:
            add(k,sources[k][1],2)
        for u in inventory[k].get('seedSourceUrls',[]):
            add(k,u,3)
        if k in rows:
            for u in w.source_urls(rows[k]):
                add(k,u,4)
        # Read a source already in memory even if it was not classifiable.
        for source in (tasks.get(k,{}).get('result') or {}).get('sourceAssessments',[]):
            if source.get('url') in fetcher.pending:
                add(k,source['url'],0)
    stats['withLinkThisPass']=len(candidate)
    stats['listingOnlySkipped']=len(excluded)
    now_s=w.iso(now)
    ready=[]
    for k,urls in candidate.items():
        task=tasks.get(k,{})
        last=history.get(k,{})
        for u,rank in urls.items():
            stamp=sha256((identity(names[k])+'|'+u).encode()).hexdigest()[:24]
            hit=u in fetcher.pending
            if not hit and (last.get(stamp,'')>now_s or cached_until.get(u,'')>now_s):
                stats['cooldownSkipped']+=1
                continue
            result=task.get('result') or {}
            if not hit and task.get('nextCheckAt','')>now_s and any(
                    r.get('url')==u for f in ('sourceAssessments','fetchErrors') for r in result.get(f,[])):
                stats['cooldownSkipped']+=1
                continue
            ready.append((not hit,bool(last),rank,last.get(stamp,''),k,u,stamp))
    stop=time.monotonic()+(55 if bootstrap else 95)
    visited=set()
    source_stats=defaultdict(Counter)
    read_decisions=[]
    issuer_candidates={}
    consecutive=Counter()
    # The first company may have populated the shared Future after ready was built.
    for _,_,_,_,k,u,stamp in sorted(ready,key=lambda x:(x[4] not in recent,x[0],x[4] not in gap_links,*x[1:])):
        need_read=u not in fetcher.pending
        host=urlsplit(u).hostname
        bucket=source_stats[host]
        if k in proofs or k in cache or (need_read and k in visited):
            continue
        if need_read and (stats['attempted']>=(16 if bootstrap else 48) or time.monotonic()>=stop):
            break
        if need_read and (host in fetcher.paused or consecutive[host]>=3):
            bucket['deferred']+=1
            stats['sourceDeferred']+=1
            continue
        if k not in rows:
            try:
                row=fetcher.json(urljoin(w.DEFAULT_BASE,'records/company-'+k[:2]+'.json'))[k]
            except (w.FetchError,KeyError):
                stats['profileErrors']+=1
                continue
            if (row.get('redirect') or row.get('namesakes') or row.get('legalCandidates')
                    or (row.get('classification') or {}).get('status')=='identity_conflict'
                    or (row.get('registeredName') or row.get('name'))!=names[k]):
                continue
            rows[k]=row
        row=rows[k]
        if (row.get('research') or {}).get('fields',{}).get('business'):
            continue
        if need_read:
            visited.add(k)
        if not need_read and k in attempted_now and gap_links.get(k)==u:
            stats['sameBatchReused']+=1
        key='attempted' if need_read else 'pageReused'
        stats[key]+=1
        bucket[key]+=1
        days=21
        adopted=False
        audit=dict(id=k,source=stamp,shared=not need_read,host=host)
        if k in gap_links:
            audit.update(coverageRun=coverage['run'],singleGap=True)
        read_decisions.append(audit)
        try:
            page=fetcher.page(u,now)
            audit.update(hash=page.get('contentHash',''),length=len(page.get('text','')),reason='project_without_fact')
            if located.get(k)==u:
                audit['focus']=True
                if page.get('finalUrl')!=u or not page.get('contentHash'):
                    audit['reason']='redirect_or_missing_hash'
                    history.setdefault(k,{})[stamp]=w.iso(now+timedelta(days=days))
                    continue
            if k in listed and gap_links.get(k)==u and SINA_LINK.fullmatch(u):
                # Use the same bound field as an industry read. Never let an
                # unbound page or a list of keywords fall through to free text.
                legal,code=listed[k]
                fact=issuer(legal,code,page)
                check=dict(code=code,identity=identity(legal),fact=fact)
                choice=issuer_source(legal,check,fetcher)
                audit['reason']='issuer_unbound' if not fact else (
                    'issuer_terms' if fact.get('terms') else 'issuer_review')
                if choice:
                    entry=archive_fact(row,k,*choice,'issuer',now)
                    entry.update(issuerCode=code,name=row['name'])
                    if valid_fact(k,row,entry) and issuer_statement_current(k,row,state,entry):
                        proofs[k]=entry
                        stats['issuerStatements']+=1
                        adopted=True
                if not adopted:
                    stats[audit['reason']]+=1
                    # Keep a short, fully delimited field for independent review.
                    # It never enters the accepted facts or a public index.
                    line=issuer_statement(page,fact['terms']) if fact else None
                    if (line and re.fullmatch('[0-9a-f]{64}',fact.get('hash') or '')
                            and issuer_statement_current(k,row,state,dict(issuerCode=code))):
                        issuer_candidates[k]=dict(issuerCode=code,identity=check['identity'],
                                                  hash=fact['hash'],text=line)
                        stats['issuerReviewCandidates']+=1
            elif PE.fullmatch(u) or KR.fullmatch(u):
                if LEGAL.fullmatch(names[k]):
                    fact=direct_page(names[k],u,page)
                    if (k in additional or k in located or k in (projects or {})) and fact:
                        from company_enrichment import clean
                        title=fact.get('headline') or ''
                        if (fact.get('brand')!=row['name'] or not clean(title,True)
                                or re.search(r'抱歉|无法回答|没有找到|未找到|无法提供|暂无|无法确定|问题[。，]',title)
                                or not re.fullmatch('[a-f0-9]{64}',fact.get('row',''))
                                or (state.get('profileChecks',{}).get(u) or {}).get('id',k)!=k):
                            fact=None
                    if fact and (fact.get('headline') or fact.get('objects')):
                        check=state.setdefault('subsectorChecks',{}).get(u,{})
                        if check.get('id',k)==k:
                            state['subsectorChecks'][u]=dict(id=k,legal=names[k],fact=fact,next=w.iso(now+timedelta(days=30)))
                            cache.add(k)
                            stats['newProjectFacts']+=1
                            adopted=True
                            visited.add(k)
            else:
                company=w.company_context(inventory[k],row)
                owner=page.get('sourceOwnership') or w.source_ownership(company,page,u)
                page=dict(page,sourceOwnership=owner)
                kind=owner.get('kind','unresolved')
                audit.update(ownership=kind,reason='no_matching_statement' if (
                    kind=='official' and owner.get('companyId')==k or LEGAL.fullmatch(names[k])) else 'no_bound_subject')
                line=statement(company,page,u)
                if located.get(k)==u and line:
                    # No snippet, brand-only clause or inferred ownership.
                    parts=re.split(r'[。；\n]',page.get('text',''))
                    if (not line.startswith(names[k]) or line not in [v.strip() for v in parts[:-1]]
                            or re.search('旗下|代理商|不再|不涉及|停止|合作方|经销商|昔日|原为',line)):
                        line=None
                if line:
                    proofs[k]=archive_fact(row,k,line,u,page['contentHash'],'original',now)
                    stats['newStatements']+=1
                    adopted=True
        except w.FetchError as error:
            kind=failure_kind(error)
            audit.update(reason="fetch_"+kind)
            days=cooldown_days(kind)
            key='fetchErrors' if need_read else 'sharedErrors'
            stats[key]+=1
            bucket[key]+=1
            bucket[('error.' if need_read else 'shared.')+kind]+=1
            if need_read:consecutive[host]+=1
        else:
            if adopted:audit.update(reason="accepted")
            if need_read:consecutive[host]=0
            bucket[('new' if need_read else 'shared')+('Evidence' if adopted else 'NoEvidence')]+=1
        history.setdefault(k,{})[stamp]=w.iso(now+timedelta(days=days))
    for k in list(history):
        history[k]={h:t for h,t in history[k].items() if t>now_s}
        if not history[k] or k not in current:
            del history[k]
    # Group on stable company IDs. Classification status never approves business publication.
    known=queue.setdefault('seenLinks',{})
    for k in missing & rows.keys():
        known[k]=bool(candidate.get(k))
    for k in candidate:
        known[k]=True
    status=Counter()
    usable,held,reviewing=[],[],[]
    for k in base:
        if k not in current: key='inactive'
        elif k in blocked: key='identityHold'
        elif k in proofs or k in cache: key='review' if k in pending and k not in proofs else 'evidence'
        elif known.get(k): key='hasLead'
        elif k in known: key='awaitingLead'
        else: key='awaitingScan'
        status[key]+=1
        if key=='evidence':usable.append(k)
        elif key=='review':reviewing.append(k)
        elif key=='identityHold' and (k in proofs or k in cache):held.append(k)
    report=dict(run=os.getenv('GITHUB_RUN_ID','local'),total=len(base),cohort=DIGEST,
                status=dict(status),directoryPage=queue.get('scan',{}).get('page',1),
                checkedProfiles=len(rows),reusedRequests=fetcher.reused,
                newRecords=len(((set(proofs)-start_facts)|(cache-previous_cache))&base),
                stats=dict(stats),recent=dict(total=len(recent),evidence=len(recent & (set(proofs)|cache)),identityHold=len(recent & blocked)))
    if coverage and isinstance(fetcher,SharedFetcher):
        review=independent_reviews(state,coverage,inventory,fetcher,now,frozen,rows,projects=projects)
        review['issuerFields']=recover_issuer_fields(state,coverage,inventory,manual,fetcher,now,frozen)
        review['officialStatements']=review_homepages(
            state, coverage, inventory, fetcher, now, frozen, business_sites or {})
        review['archivedForReview']=archived_review_queue(state,coverage,inventory,now,frozen)
        w.atomic_json(output/'independent-review.json',review)
    queue['report']=report
    # Keep the ID-level audit in the private run artifact, outside the public site and logs.
    w.atomic_json(output/'business-report.json',dict(report, issuerCandidates=issuer_candidates,
                                                    readDecisions=read_decisions, sourceReads=dict(source_stats), evidenceIds=sorted(usable),
                                                    heldEvidenceIds=sorted(held),reviewEvidenceIds=sorted(reviewing)))
    print('Business evidence',json.dumps(report,ensure_ascii=False),flush=True)
    return report

def bootstrap(state,fetcher,output,now):
    """First sweep of existing public shards, serialized by the ordinary workflow."""
    inventory=w.load_inventory(fetcher.json,w.DEFAULT_BASE,('all',))
    if state.get('businessQueue',{}).get('report',{}).get('cohort')==DIGEST:
        # A continuation consumes only new leads and due evidence, not 256 shards again.
        from profile_batch import protected
        return run(state,inventory,fetcher,output,now,protected=protected(state),bootstrap=True)
    def read(i):
        return fetcher.json(urljoin(w.DEFAULT_BASE,'records/company-'+format(i,'02x')+'.json'))
    with ThreadPoolExecutor(max_workers=4) as pool:
        loaded={k for shard in pool.map(read,range(256)) for k,row in shard.items() if not row.get('redirect')}
    if loaded!=set(inventory):
        raise ValueError('Current public inventory changed during bootstrap')
    from profile_batch import protected
    return run(state,inventory,fetcher,output,now,protected=protected(state),bootstrap=True)


if __name__=='__main__':
    from classification_checkpoint import checkpoint
    path=Path(os.environ['CLASSIFICATION_STATE_DIR'])/'classification-state.json'
    state=json.loads(path.read_bytes())
    if not state.get('companies'):
        raise ValueError('No prior classification state')
    output=Path(os.environ['RUNNER_TEMP'])/'company-classification'
    bootstrap(state,SharedFetcher(),output,datetime.now(w.UTC))
    w.atomic_json(path,state)
    checkpoint(path.parent)
