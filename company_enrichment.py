"""Project existing evidence onto company pages. No collection, identity or ledger writes."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import sys

from record_identity import normalized_name
from profile_evidence import LEGAL, UNAVAILABLE

ID = re.compile(r'institution\.html\?id=[0-9a-f]{24}')
PROFILE = re.compile(r'https://(?:m\.pedaily\.cn/vc/company/\d+\.html|pitchhub\.36kr\.com/project/\d+)')
ISSUER = 'https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpInfo/stockid/{}.phtml'
HASH = re.compile('[0-9a-f]{64}')
NOISE = re.compile(r'[\x00-\x1f<>{}@]|https?:|[*＊]|电话|联系|微信|邮箱|[0-9]{8}|领先|首家|唯一|最大|第一|顶尖|一流|最早|最佳|知名|领军')
GENERIC = set('控制 制造商 研发生产 租赁 批发 零售 品牌 组装 集成 研发设计 销售业务 研发制造 研发销售 技术开发 研发服务 工程 服务业务 配套 安装调试 检测 研究 技术 设计 生产 研发 制造 加工 运营 经营 销售 开发 研制 服务 咨询 管理 提供 投资 建设 生产销售 贸易 配件 设备 产品 制品 业务 相关产品 相关服务 解决方案 其他 相关业务 技术服务 进出口 发行 安装 维护 维修 原料 原材料 零部件 服务商 供应商 生产商 制造商 研发商'.split())


def clean(value, headline=False):
    if not isinstance(value, str):
        return False
    if not (2 <= len(value) <= (48 if headline else 18)) or NOISE.search(value) or UNAVAILABLE.search(value):
        return False
    if value in GENERIC or not re.search(r'[\u4e00-\u9fffA-Za-z]{2}', value):
        return False
    if headline:
        return len(value) >= 5 and not re.search(r'有限公司|未披露|暂无|成立于|致力于$', value)
    return not re.search(r'^(?:推动|推进|构建|搭建|创新的|打造|促进|致力|引领|实现|助力|之|相关|符合|利用|销售|等|其|以|并|或|为|从事|通过|主要|专业|包括|拥有|提供|生产的|销售的|的|是|一家|公司|在|对|由|着|各类)|[，。；、,;:：“”「」]|基础上|一体化发展|规模生产|打造|为客户|公司|开展|提供|具有|为代表|为基础|为核心|为双主业|一体|主要|涉及|属于|应用于|专注|致力|围绕|企业|领域|范围|为主|以及|(?:的|类|与|和|及|为|等|及其|相关|提供|包括|进行|中的|从事|主要)$', value)


def same_profile_proof(applied, decision):
    left, right = applied.get('proof'), decision.get('proof')
    if not left or not right:
        return False
    if left == right:
        return True
    # One Pedaily profile can be listed by several investors. The bounded
    # three references may rotate, but every distinct row needs a shared citation.
    from profile_evidence import PE, LISTING
    def references(items):
        refs = set()
        for v in items:
            if (not isinstance(v, dict) or set(v) != {'provider','row','url','source'}
                    or v['provider'] != 'pedaily' or not all(isinstance(x,str) for x in v.values())
                    or not LISTING.fullmatch(v['source']) or not PE.fullmatch(v['url'])
                    or not re.fullmatch(r'[0-9]+', v['row'])):
                return set()
            refs.add((v['url'], v['row'], v['source']))
        return refs
    a, b = references(left), references(right)
    identities = lambda refs: {(url,row) for url,row,_ in refs}
    return (len({url for url,_,_ in a|b}) == 1 and bool(a & b)
            and identities(a) == identities(a & b) == identities(b))


def product_source_gap(task, row, *, confirmed_research=False, key=None, decision=None):
    # Product verification requires first-party evidence. A third-party source
    # may still establish the business of an independently bound legal entity.
    result = task.get('result') or {}
    diagnostics = result.get('diagnostics') or {}
    counts = diagnostics.get('counts') or {}
    company = task.get('company') or {}
    legal = row.get('registeredName') or row['name']
    # A product check can predate the public short name. Only bridge that exact
    # transition when the cloud decision and the projected evidence agree.
    decision = decision or {}
    applied = row.get('profileEvidence') or {}
    renamed = (bool(key) and company.get('id') == company.get('companyId') == key
               and company.get('name') == row.get('registeredName') == decision.get('legal')
               and bool(row.get('registeredName')) and bool(row.get('name'))
               and row['name'] == applied.get('name') == decision.get('name')
               and same_profile_proof(applied, decision))
    return (
        result.get('reason') in {
            '已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
            '当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。',
        }
        and (row.get('registeredName') or LEGAL.fullmatch(legal) or confirmed_research)
        and not company.get('namesakes') and not company.get('identityCandidates')
        and not counts.get('ambiguousMatches')
        and not result.get('products')
        and company.get('registeredName') in (None, '', legal)
        and (company.get('name') == row.get('name') or renamed)
    )


def bound_headline(key, row, task, sources):
    """A legal-name matched headline is independent of primary taxonomy review."""
    company=task.get('company') or {}
    result=task.get('result') or {}
    legal=row.get('registeredName') or ''
    return (bool(legal) and task.get('active') is True
            and key==company.get('id')==company.get('companyId')==result.get('companyId')
            and company.get('name') in (legal,row['name'])
            and company.get('registeredName') in (None,'',legal)
            and not company.get('namesakes') and not company.get('identityCandidates')
            and not (result.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
            and len({h for url,(h,_,_) in sources.items() if PROFILE.fullmatch(url) and clean(h,True)})==1)


@lru_cache(maxsize=1)
def introduction_reviews():
    path=Path(__file__).with_name('profile-intro-reviews.json')
    return json.loads(path.read_bytes())['companies'] if path.is_file() else {}


def intro_binding(key, name, legal, url, title, fingerprint):
    return sha256(json.dumps([key,name,legal,url,title,fingerprint],ensure_ascii=False,
                             separators=(',',':')).encode()).hexdigest()


@lru_cache(maxsize=1)
def body_reviews():
    path=Path(__file__).with_name('profile-intro-reviews.json')
    return json.loads(path.read_bytes()).get('bodyCorrections',{}) if path.is_file() else {}


def reviewed_body(key,row,state,url,error,digest):
    """Replace only a known publisher error with a separately reviewed literal excerpt."""
    from profile_evidence import LISTING, PE
    review=body_reviews().get(key)
    if not review or not PE.fullmatch(url) or not UNAVAILABLE.search(error):
        return
    legal=row.get('registeredName')
    decision=state.get('profileDecisions',{}).get(key,{})
    profile=row.get('profileEvidence') or {}
    task=state['companies'].get(key,{})
    title=review.get('title')
    fresh=review.get('contentHash')
    if (not legal or not LEGAL.fullmatch(legal) or not clean(title,True)
            or not HASH.fullmatch(fresh or '') or not task.get('active')
            or key in state.get('deferredPublication',{}) or task.get('quarantinedClassifications')
            or row.get('identityCandidates') or row.get('redirect') or row.get('namesakes') or row.get('legalCandidates')
            or any(x.get('status')=='identity_conflict' for x in
                   (task,task.get('result') or {},row.get('classification') or {}))
            or decision.get('legal')!=legal or decision.get('name')!=row['name']
            or profile.get('name')!=row['name'] or not same_profile_proof(profile,decision)
            or url not in row.get('nameSources',[])
            or any(review.get(f)!=v for f,v in dict(name=row['name'],legal=legal,url=url,
                                                     error=error,archiveHash=digest).items())
            or review.get('pin')!=intro_binding(key,row['name'],legal,url,title,[digest,fresh,error])):
        return
    sources={p['source'] for p in profile['proof'] if p.get('provider')=='pedaily'
             and p.get('url')==url and p.get('source') in row['nameSources']
             and LISTING.fullmatch(p['source']) and str(p.get('row','')).isdigit()}
    if len(sources)<2:
        return
    checks=[state[field][url] for field in ('profileChecks','subsectorChecks') if url in state[field]]
    for check in checks:
        fact=check.get('fact') or {}
        if (check.get('id')!=key or check.get('legal')!=legal or fact.get('provider')!='direct'
                or fact.get('url')!=url or fact.get('source')!=url or fact.get('brand')!=row['name']
                or fact.get('row')!=digest or fact.get('headline')!=error):
            return
    if checks:
        return dict(title=title,url=url,hash=fresh)


@lru_cache(maxsize=1)
def independent_heading_reviews():
    path=Path(__file__).with_name('profile-intro-reviews.json')
    return json.loads(path.read_bytes()).get('queuedHeadings',{}) if path.is_file() else {}


def independent_heading(key,row,state,sources):
    """An explicitly reviewed profile heading authenticates no product or taxonomy."""
    signature=independent_heading_reviews().get(key)
    if not signature or not HASH.fullmatch(signature) or len(sources)!=1:
        return
    task=state['companies'].get(key,{})
    company=task.get('company') or {}
    result=task.get('result') or {}
    public=row.get('classification') or {}
    legal=row.get('registeredName')
    if (not legal or task.get('active') is not True or task.get('profileHolds')
            or task.get('lastVerified') or task.get('quarantinedClassifications')
            or key in state.get('deferredPublication',{})
            or key in state.get('businessQueue',{}).get('facts',{})
            or key in state.get('issuerChecks',{})
            or key in introduction_reviews()
            or key in public_statements() or key in exchange_originals()
            or task.get('status') not in ('queued','evidence_gap','rule_unmatched','fetch_error')
            or not bound_headline(key,row,task,sources)
            or result.get('status')!=task['status'] or public.get('status')!=task['status']
            or company.get('registeredName') not in (None,'',legal)
            or any(x.get(f) for x in (company,row,result,public,task)
                   for f in ('namesakes','identityWarning','identityCandidates','legalCandidates','redirect',
                             'products','usingLastVerified','sourceConflict','identityConflict'))
            or not all(x.get('companyId')==key and x.get('name')==row['name']
                        for x in (company,result,public))
            or any((x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (result,public))):
        return
    return reviewed_introduction(key,row,state,sources,independent=True)


def reviewed_introduction(key,row,state,sources,*,independent=False,retention=False):
    """A direct issuer header with its own listing evidence does not resolve a product."""
    from profile_evidence import PE,LISTING
    pin=(independent_heading_reviews() if independent else introduction_reviews()).get(key)
    if retention:
        pin = RETAINED_PROFILE_PINS.get(key)
    if not pin or len(sources)!=1 or key in state.get('deferredPublication',{}):
        return
    url,(title,_,fingerprint)=next(iter(sources.items()))
    evidence=row.get('profileEvidence') or {}
    binding=state.get('profileDecisions',{}).get(key,{})
    legal=row.get('registeredName')
    if (not legal or binding.get('legal')!=legal or not PE.fullmatch(url)
            or evidence.get('name')!=row['name'] or binding.get('name')!=row['name']
            or not same_profile_proof(evidence,binding)
            or url not in row.get('nameSources',[]) or not clean(title,True)
            or re.search('抱歉|未找到|没有找到|无法回答|无法提供|服务服务|未识别',title)
            or not HASH.fullmatch(fingerprint or '')
            or pin!=intro_binding(key,row['name'],legal,url,title,fingerprint)):
        return
    proof=evidence['proof']
    if (not any(p.get('provider')=='direct' and p.get('url')==p.get('source')==url
                and p.get('row')==fingerprint for p in proof)
            or not any(p.get('provider')=='pedaily' and p.get('url')==url
                       and p.get('source') in row['nameSources'] and LISTING.fullmatch(p.get('source',''))
                       and str(p.get('row','')).isdigit() for p in proof)):
        return
    checks=[state.get(field,{}).get(url) for field in ('profileChecks','subsectorChecks')]
    for check in filter(None,checks):
        fact=check.get('fact') or {}
        if (check.get('id')!=key or check.get('legal')!=legal or fact.get('provider')!='direct'
                or fact.get('url')!=url or fact.get('source')!=url or fact.get('brand')!=row['name']
                or fact.get('row')!=fingerprint or fact.get('headline')!=title):
            return
    if any(checks):
        return dict(title=title,url=url,hash=fingerprint)


# Signed against the profile, direct page hash, brand and legal name.
# These reviews may only preserve the existing public title, never create one.
RETAINED_PROFILE_PINS = {
    '1e4096a02254d0a0599854bd': 'eb08e8b95b1596990d3f02a3128e948361d46d9c11de927f39e00e45ceda1dbd',
    '128c5a4c08d8d16ecd8d9657': '33689f66107f10ab15ca65dbd55e1b9f9a312a0a64fb936fbfc919107d442351',
}


def retained_profile_transition(key, row, task, state, sources, prior, recheck):
    public = row.get('classification') or {}
    result = task.get('result') or {}
    company = task.get('company') or {}
    if (key not in RETAINED_PROFILE_PINS or not bound_headline(key,row,task,sources)
            or task.get('status') != result.get('status')
            or (public.get('status'),task.get('status')) not in {
                ('queued','evidence_gap'), ('evidence_gap','identity_conflict')}
            or task.get('lastVerified') or task.get('profileHolds') or task.get('quarantinedClassifications')
            or key in state.get('issuerChecks',{}) or key in state.get('businessQueue',{}).get('facts',{})
            or any(x.get('name') != row['name'] or x.get('companyId') != key
                   or x.get('rootId') != row['primaryId'] for x in (public,company,result))
            or any(x.get(f) for x in (row,company,task,public,result) for f in
                   ('products','evidence','sourceConflict','identityConflict','identityCandidates',
                    'legalCandidates','identityWarning','namesakes','redirect','usingLastVerified'))
            or (public.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')):
        return
    checks = result.get('sourceAssessments') or []
    if task['status']=='identity_conflict':
        if (not checks or not product_source_gap(task,row)
                or any(x.get('kind') not in ('third_party','unresolved') or x.get('companyId') != key
                       for x in checks)):
            return
    elif checks:
        return
    saved = reviewed_introduction(key,row,state,sources,retention=True)
    if saved:
        if recheck is not None:
            recheck.add(key)
        if (prior or {}).get(key) == dict(title=saved['title'],url=saved['url']):
            return saved


def unchanged_legal_intro(key,row,state,sources):
    """An unchanged legal-name listing can retain only its exact live headline."""
    from profile_evidence import PE
    name=row['name']
    if (row.get('registeredName') or not LEGAL.fullmatch(name) or len(sources)!=1
            or key in state.get('deferredPublication',{}) or row.get('profileEvidence')
            or key in state.get('profileDecisions',{}) or key in state.get('issuerChecks',{})):
        return
    url,(title,terms,fingerprint)=next(iter(sources.items()))
    if (not PE.fullmatch(url) or terms or not clean(title,True) or not HASH.fullmatch(fingerprint)):
        return
    checks=[state.get(f,{}).get(url) for f in ('profileChecks','subsectorChecks')]
    if not any(checks):
        return
    for check in filter(None,checks):
        fact=check.get('fact') or {}
        brand=fact.get('brand') or ''
        if (check.get('legal')!=name or check.get('id')!=key or fact.get('provider')!='direct'
                or fact.get('source')!=url or fact.get('url')!=url or fact.get('row')!=fingerprint
                or len(brand)<4 or brand not in name or fact.get('headline')!=title or fact.get('objects')):
            return
    return dict(title=title,url=url,hash=fingerprint)


def pending_profile_recheck(key, row, task, sources):
    """A failed product lookup need not erase a separately sourced, accepted headline."""
    legal = row.get('registeredName') or row['name']
    public = row.get('classification') or {}
    result = task.get('result') or {}
    company = task.get('company') or {}
    fingerprint = result.get('inputFingerprint') or ''
    empty_retry = (task.get('status') == result.get('status') == 'evidence_gap'
                   and public.get('status') in ('fetch_error','evidence_gap')
                   and not task.get('profileHolds') and not task.get('quarantinedClassifications')
                   and not task.get('lastVerified') and not result.get('usingLastVerified')
                   and not any(x.get(f) for x in (public,result) for f in ('evidence','sourceAssessments'))
                   and all(x.get('companyId')==key and x.get('rootId')==row.get('primaryId')
                           for x in (company,public,result))
                   and not any(x.get(f) for x in (row,company) for f in
                               ('identityWarning','legalCandidates','namesakes','redirect','identityCandidates')))
    unchanged = (task.get('status') in ('fetch_error', 'rule_unmatched')
                 and public.get('status') == task.get('status') == result.get('status'))
    return ((unchanged or empty_retry)
            and public.get('companyId') == key
            and public.get('name') == result.get('name') == company.get('name') == row['name']
            and LEGAL.fullmatch(legal) and not row.get('identityCandidates')
            and not company.get('legalCandidates')
            and HASH.fullmatch(fingerprint) and public.get('inputFingerprint') == fingerprint
            and not public.get('usingLastVerified') and not public.get('products') and not result.get('products')
            and all(((item.get('diagnostics') or {}).get('counts') or {}).get('ambiguousMatches') == 0
                    for item in (public, result))
            and bound_headline(key, dict(row, registeredName=legal), task, sources))


def accepted_official_statement(key, legal, task, fact, previous):
    """Keep a valid original only with the same approved text, URL and current owner."""
    if (task.get('status') != 'rule_unmatched' or not fact or fact.get('method') != 'original'
            or previous.get('url') != fact['url'] or previous.get('title') != fact['text']):
        return False
    matches = [item for item in (task['result'].get('sourceAssessments') or [])
               if fact['url'] in (item.get('sourceUrl'), item.get('url'))]
    if len(matches) != 1:
        return False
    owner = matches[0]
    notice = r'(?:©|Copyright)\s*(?:[0-9]{4}\s*)?' + re.escape(legal) + r'\s*(?:版权所有)?'
    return (owner.get('url') == owner.get('sourceUrl') == fact['url']
            and owner.get('kind') == 'official' and owner.get('method') == 'copyright'
            and owner.get('companyId') == key
            and re.fullmatch(notice, (owner.get('ownerQuote') or '').strip(), re.I) is not None)


def requeued_gap(key, row, task, sources, decision):
    # A new queued job has no diagnosis. Validate the persisted product decision
    # against its own ID and the approved name, without transferring its status.
    previous=row.get('classification') or {}
    applied=row.get('profileEvidence') or {}
    if not (task.get('status')==task.get('result',{}).get('status')=='queued'
            and previous.get('status')=='identity_conflict' and previous.get('companyId')==key
            and previous.get('name')==row.get('registeredName')==decision.get('legal')
            and row['name']==applied.get('name')==decision.get('name')
            and same_profile_proof(applied, decision)
            and not task['result'].get('products') and bound_headline(key,row,task,sources)):
        return False
    return product_source_gap(dict(task,result=previous),row,key=key,decision=decision)


# Pinned to the exact legal owner, published product verdict, approved name
# evidence, cached original and accepted introduction. No new text is authorized.
DEFERRED_HEADLINES = {
    '81b19fee0514f968cf3ff09b': '14b3b57d1eef6c1ff1e599c15ec57d2774886f6b54faf69c56654b1bf8cf5607',  # 久耀电子
}


# The live queue entry is frozen by a pending history version. Its separately
# sourced introduction must be read from the accepted site, never the proposal.
QUEUED_INTROS = {
    'd8362a6fefe1376a86e9d62b': '422bc10129314133062f43bfd925b4b2f3639d926076b00ff1b791104a93db79',
    '00c2ecf595c2efe8417cbc2f': 'debbbb187f92fee04f950ac38beab8f84e2c639ac2f1a921f1103bf26f4e9876',
}


def retained_queued_intro(key, row, task, sources, state, prior, recheck):
    from history_queue import digest
    if key not in QUEUED_INTROS or len(sources)!=1 or task.get('active') is not True:
        return
    url,(title,terms,fingerprint)=next(iter(sources.items()))
    legal=row.get('registeredName')
    old=row.get('classification') or {}
    applied=row.get('profileEvidence') or {}
    company=task.get('company') or {}
    result=task.get('result') or {}
    check=state.get('profileChecks',{}).get(url) or {}
    fact=check.get('fact') or {}
    counts=(result.get('diagnostics') or {}).get('counts') or {}
    if (task.get('status')!='evidence_gap' or result.get('status')!='evidence_gap'
            or not result.get('inputFingerprint') or not result.get('checkedAt')
            or old.get('status')!='queued' or task.get('lastVerified') or task.get('profileHolds')
            or task.get('quarantinedClassifications') or company.get('id')!=key
            or company.get('registeredName') not in (legal,None,'')
            or any(counts.get(f)!=0 for f in ('ambiguousMatches','readablePages','boundPages'))
            or any(v.get('companyId')!=key or v.get('name')!=row['name']
                   or v.get('rootId')!=row.get('primaryId') for v in (company,result,old))
            or any(v.get(f) for v in (row,company,task,result,old) for f in
                   ('redirect','identityWarning','namesakes','legalCandidates','identityCandidates'))
            or any(v.get(f) for v in (result,old) for f in
                   ('products','evidence','sourceAssessments','usingLastVerified','verifiedAt'))
            or state.get('profileDecisions',{}).get(key)!=dict(applied,legal=legal)
            or check.get('legal')!=legal or check.get('id')!=key or not legal
            or not LEGAL.fullmatch(legal) or not PROFILE.fullmatch(url) or not clean(title,True)
            or url not in row.get('nameSources',[]) or fact.get('brand')!=row['name']
            or fact.get('url')!=url or fact.get('source')!=url or fact.get('provider')!='direct'
            or (fact.get('headline'),fact.get('objects'),fact.get('row'))!=(title,terms,fingerprint)
            or digest([key,legal,applied,old,fact])!=QUEUED_INTROS[key]):
        return
    if recheck is not None:
        recheck.add(key)
    if (prior or {}).get(key)==dict(title=title,url=url):
        return dict(title=title,url=url,hash=fingerprint)


def deferred_headline(key, row, task, sources, state, prior, recheck):
    """Preserve a frozen introduction when a product-only recheck was rate-limited."""
    from history_queue import digest
    pin = DEFERRED_HEADLINES.get(key)
    if not pin or len(sources) != 1 or row.get('identityCandidates'):
        return
    url, (title, objects, fingerprint) = next(iter(sources.items()))
    result = task.get('result') or {}
    counts = (result.get('diagnostics') or {}).get('counts') or {}
    old = row['classification']
    legal = row.get('registeredName') or ''
    applied = row.get('profileEvidence') or {}
    decision = state.get('profileDecisions', {}).get(key)
    item = state.get('deferredPublication', {}).get(key) or {}
    changes = item.get('changes') or {}
    errors = result.get('fetchErrors') or []
    if not (item.get('dependencies') and set(changes) == {'companies'}
            and changes['companies'].get('base') == digest(dict(present=True, value=old))
            and task.get('status') == result.get('status') == 'fetch_error'
            and result.get('name') == row['name'] == applied.get('name')
            and old.get('companyId') == key and old.get('name') == legal and LEGAL.fullmatch(legal)
            and decision == dict(applied, legal=legal) and applied.get('proof')
            and all(p.get('url') == url for p in applied['proof'])
            and bound_headline(key, row, task, sources)
            and product_source_gap(dict(task, result=old), row, key=key, decision=decision)
            and not result.get('products') and not result.get('evidence')
            and not task.get('quarantinedClassifications')
            and counts.get('ambiguousMatches') == counts.get('readablePages') == counts.get('boundPages') == 0
            and all(e.get('reason') == 'source paused after rate limit' for e in errors)
            and any(e.get('url') == url for e in errors)):
        return
    check = state['subsectorChecks'].get(url) or {}
    fact = check.get('fact') or {}
    if not (check.get('legal') == legal and check.get('id') == key
            and fact.get('provider') == 'direct' and fact.get('brand') == row['name']
            and fact.get('url') == fact.get('source') == url and fact.get('row') == fingerprint
            and fact.get('headline') == title and fact.get('objects') == objects):
        return
    if recheck is not None:
        recheck.add(key)
    accepted = (prior or {}).get(key)
    if (accepted and digest([key, legal, applied, old, fact, accepted]) == pin
            and accepted.get('title') == title and accepted.get('url') == url
            and all(clean(t) and t in objects for t in accepted.get('terms', []))):
        return dict(accepted, hash=fingerprint)


def held_product_headline(key, row, task, sources):
    # The displayed product verdict can lag a newer mixed-business check.
    # Retain only a separately bound headline, never infer a primary product.
    previous=row.get('classification') or {}
    result=task.get('result') or {}
    return (task.get('status')==result.get('status')=='multi_business'
            and previous.get('status')=='identity_conflict' and previous.get('companyId')==key
            and previous.get('name')==row['name']==task.get('company',{}).get('name')
            and product_source_gap(dict(task,result=previous),row)
            and bound_headline(key,row,task,sources))


def product_recheck(key, row, task):
    """Only recheck an already accepted headline when the product verdict changed."""
    old = row.get('classification') or {}
    result = task.get('result') or {}
    company = task.get('company') or {}
    status = result.get('status')
    if status == 'identity_conflict':
        if not product_source_gap(task, row):
            return False
    elif status != 'rule_unmatched':
        return False
    return (task.get('active') is True and task.get('status') == status
            and old.get('companyId') == result.get('companyId') == key
            and company.get('id') == company.get('companyId') == key
            and old.get('name') == result.get('name') == company.get('name') == row['name']
            and LEGAL.fullmatch(row.get('registeredName') or '')
            and not result.get('products')
            and not (result.get('diagnostics') or {}).get('counts', {}).get('ambiguousMatches')
            and product_source_gap(dict(task, result=old), row))


def requeued_display_name(key, row, task, sources, decision):
    """An unchanged display name can outlive a product-only recheck.
    This only qualifies a prior statement for comparison, never a new one.
    """
    old=row.get('classification') or {}
    current=task.get('result') or {}
    company=task.get('company') or {}
    name=row.get('name')
    legal=row.get('registeredName') or name or ''
    # Full legal display names have no separate alias field. This fallback
    # only qualifies the previously accepted, source-identical headline.
    applied=row.get('profileEvidence') or {}
    if not row.get('registeredName') and not (decision and applied):
        return False
    # A pending short name is not a change of legal entity. Never project
    # that alias here. Only compare an already accepted, exact headline.
    pending_alias = (not applied and name == row.get('registeredName') == decision.get('legal')
                     and bool(decision.get('name')) and bool(decision.get('proof'))
                     and not (current.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches'))
    if (decision or applied) and not pending_alias:
        alias = name if row.get('registeredName') else None
        if not (decision.get('legal')==legal and decision.get('name')==applied.get('name')==alias
                and same_profile_proof(applied,decision)):
            return False
    return (task.get('status')==current.get('status')=='queued'
            and old.get('status')=='identity_conflict' and old.get('companyId')==key
            and name and name==old.get('name')==current.get('name')==company.get('name')
            and LEGAL.fullmatch(legal) and not current.get('products')
            and bound_headline(key,dict(row,registeredName=legal),task,sources)
            and product_source_gap(dict(task,result=old),row,key=key,decision=decision))


# 52437813205. Bind each existing display to its stable ID, both names, full
# public introduction (including URL and term order), and original source hash.
_RECHECK_INTROS = {
    '3680eac948582ce1b22f2608':'54407fb63d1f34bad07a8b7088e892340308383b147eaa1f3af38ab7ae6ef000',
    '158eb1dee154ba6eb0957123':'7978a4dd22b2050531a379253b2ece6ac68c506b22a0bd75578404eaade0866c',
    '1d053f26d9a3df638bcecf04': '2ac302d7de640560b25188cadc9b23fec6ddd72b7d47f6bd0bd90d8f3796539e',
    '1716690ac447f1b61be4ca98': 'f34192e5b93b5b7d0457fb693de27c0bd9d881146a0f279884a3eaeac5eee081',
    'dbf0c4a7797a4eba614f5b74': 'e7a15b620350ecbb986f7a3ba52436418e66e63704db8bbcd118ada2f04f842a',
    '6173e6eed2ead366b07ac815': 'b5b783e005243186aa7a6ef26be960d452dddde4faea963f71ee9d31ad19bdeb',
    '0bd4b0a3ddb3380ca42cfd17': '9e2f7b09fe69c22cf0d7a8670af6809c8fba6ebe066f42ffaa5a3fa12fe1f9a8',
    'a22cc8f47c54cb9ac241efe6': '3190d2d44bc3d8e636d24b7be548c9f1d48ea3010c7b5765e7a7327736b282d4',
    '9d4cfeb9e88b43a2d5af0f86': 'e5a10c48a5408aabe1a5f9301c32faae5a604b61c8a2fa356371cdcda493a392',
    '910136a7cfa3c7b419874de6': 'acc1a5dcc2bf7aaea7357712861190bd674b1bd5466c5755b496f97c0e366386',
    '91df2572e7a2493ade7feecf': 'f5182e1d2822a3de547484094e2ae342daaffacb9550bb22c2a2bd368cc109ec',
    'b6d76b78054aee6b0dee6a19': 'ed537dd0f53b24f8778ea73b3988d88328ee3fad3029cce2cb085edadf1445f9',
}


def retained_h12(k,row,task,state,sources,prior,recheck):
    """Retain the exact published text independently of a new product scan."""
    from daily_profile import identity_conflict
    company=task.get('company') or {}
    current=task.get('result') or {}
    public=row.get('classification') or {}
    if (not task.get('active') or task.get('profileHolds') or task.get('quarantinedClassifications')
            or company.get('id')!=k or not row.get('registeredName') or identity_conflict(row)
            or company.get('registeredName') not in ('',None,row['registeredName'])
            or any(obj.get(f) for obj in (row,company) for f in
                   ('namesakes','redirect','identityCandidates','legalCandidates','identityWarning'))
            or any(x.get('companyId')!=k or x.get('name')!=row['name']
                   or x.get('rootId')!=row.get('primaryId')
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (company,current,public))):
        return
    if k=='3680eac948582ce1b22f2608':
        entry=public_statements().get(k,{})
        checks=current.get('sourceAssessments') or []
        if (sources or task.get('lastVerified') or k in state['primaryReviewPending']
                or task.get('status')!='identity_conflict' or current.get('status')!='identity_conflict'
                or public.get('status') not in ('queued','identity_conflict')
                or row['primaryId']!='robotics-automation' or not product_source_gap(task,row)
                or public.get('products') or current.get('products') or len(checks)!=1
                or checks[0].get('companyId')!=k or checks[0].get('kind')!='unresolved'
                or checks[0].get('url')!='https://www.36kr.com/p/2902650272537473'
                or entry.get('legal')!=row['registeredName'] or entry.get('name')!=row['name']):
            return
        expected=dict(title=entry['title'],url=entry['url'])
        digest=entry['hash']
    elif k=='158eb1dee154ba6eb0957123':
        url=ISSUER.format('688058')
        codes=state['sourceDirectory']['tickers']
        if (set(sources)!={url} or codes.get(k)!='688058' or list(codes.values()).count('688058')!=1
                or row['primaryId']!='software-enterprise' or task.get('status')!='multi_business'
                or current.get('status')!='multi_business' or not current.get('products')
                or public.get('status') not in ('rule_unmatched','multi_business')):
            return
        _,terms,digest=sources[url]
        expected=dict(terms=terms,url=url)
    else:
        return
    payload=[k,row['name'],row['registeredName'],expected,digest]
    if sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!=_RECHECK_INTROS[k]:
        return
    if recheck is not None:
        recheck.add(k)
    if (prior or {}).get(k)==expected:
        return dict(expected,hash=digest)


def retain_directory_title(k,row,task,state,sources,prior,recheck):
    """Only keep a previously displayed, signed title after a product-only hold."""
    import directory_paths as paths
    public=row.get('classification') or {}
    result=task.get('result') or {}
    company=task.get('company') or {}
    checks=result.get('sourceAssessments') or []
    counts=(result.get('diagnostics') or {}).get('counts') or {}
    if (len(sources)!=1 or not bound_headline(k,row,task,sources)
            or task.get('status')!='identity_conflict' or result.get('status')!='identity_conflict'
            or public.get('status')!='queued' or not product_source_gap(task,row)
            or task.get('lastVerified') or task.get('profileHolds') or task.get('quarantinedClassifications')
            or k in state.get('deferredPublication',{}) or not checks
            or any(x.get('companyId')!=k or x.get('kind') not in ('unresolved','third_party') for x in checks)
            or any(counts.get(f)!=0 for f in ('boundPages','matchedProducts','ambiguousMatches'))
            or any(x.get('companyId')!=k or x.get('name')!=row['name']
                   or x.get('rootId')!=row.get('primaryId') for x in (company,public,result))
            or any(o.get(f) for o in (row,task,company,result,public) for f in
                   ('namesakes','redirect','identityWarning','identityCandidates','legalCandidates',
                    'products','usingLastVerified','evidence','sourceConflict','identityConflict'))):
        return
    url,(title,_,fingerprint)=next(iter(sources.items()))
    pin=paths.reviews().get(k)
    legal=row['registeredName']
    if not pin:
        # A signed standalone title can retain an identical published introduction only.
        if (k in state.get('businessQueue',{}).get('facts',{}) or k in state.get('issuerChecks',{})
                or k in introduction_reviews() or k in public_statements() or k in exchange_originals()
                or not reviewed_introduction(k,row,state,sources,independent=True)):
            return
    elif pin[0]!=row['name'] or not paths.literal(k,row['primaryId'],row.get('sub'),
            legal,url,fingerprint,title):
        return
    matched=False
    for field in ('profileChecks','subsectorChecks'):
        check=state.get(field,{}).get(url)
        if not check:
            continue
        fact=check.get('fact') or {}
        if (check.get('id')!=k or check.get('legal')!=legal or fact.get('provider')!='direct'
                or fact.get('url')!=url or fact.get('source')!=url or fact.get('brand')!=row['name']
                or fact.get('headline')!=title or fact.get('row')!=fingerprint):
            return
        matched=True
    if not matched:
        return
    if recheck is not None:
        recheck.add(k)
    # The first pass has no approved introductions. Request the guarded
    # baseline only after binding the source, then compare it on pass two.
    accepted=(prior or {}).get(k) or {}
    if (accepted.get('title')!=title or accepted.get('url')!=url
            or set(accepted)-{'title','url','terms'}):
        return
    terms=accepted.get('terms',[])
    if not isinstance(terms,list) or any(not isinstance(t,str) or not clean(t)
                                         or t not in sources[url][1] for t in terms):
        return
    return dict(accepted,hash=fingerprint)


def retained_scan_intro(k,row,task,sources,prior,recheck):
    from daily_profile import identity_conflict
    current=task.get('result') or {}
    company=task.get('company') or {}
    public=row.get('classification') or {}
    # A held product proposal must not erase the previously displayed issuer
    # terms. Never publish the proposal or upgrade the original terms to a title.
    held_codes={'1716690ac447f1b61be4ca98':'002129','1d053f26d9a3df638bcecf04':'300260'}
    if k in held_codes:
        url=ISSUER.format(held_codes[k])
        holds=task.get('quarantinedClassifications') or []
        # The same archived lastVerified is still isolated after requeue.
        expected_hold={'002129':'cbdd309b350a0d32bb420f19c62a1d3f80bcc071f276fc61e6765b071f164fba',
                       '300260':'925bde4db572e56f2212fe680a184b2076148e4a951353df45bcfa80aa773a46'}
        requeued=(public.get('status')=='queued'
                  and task.get('lastVerified')==current and not task.get('profileHolds')
                  and isinstance(holds,list) and len(holds)==1 and isinstance(holds[0],dict)
                  and holds[0].get('sourceField')=='lastVerified'
                  and holds[0].get('fingerprint')==expected_hold[held_codes[k]])
        if (set(sources)!={url} or task.get('active') is not True
                or task.get('status')!='multi_business' or current.get('status')!='multi_business'
                or (not requeued and (public.get('status')!='fetch_error' or holds))
                or public.get('products') or not current.get('products')
                or company.get('id')!=k or company.get('registeredName') not in ('',None,row.get('registeredName'))
                or identity_conflict(row) or not row.get('registeredName')
                or any(x.get('companyId')!=k or x.get('name')!=row['name']
                       or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                       for x in (company,current,public))
                or any(x.get(f) for x in (row,company) for f in
                       ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))):
            return
        if recheck is not None:
            recheck.add(k)
        intro=(prior or {}).get(k)
        title,terms,digest=sources[url]
        payload=[k,row['name'],row['registeredName'],intro,digest]
        if (title is None and intro==dict(url=url,terms=terms)
                and sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()==_RECHECK_INTROS[k]):
            return dict(intro,hash=digest)
        return
    if (k not in _RECHECK_INTROS or not task.get('active') or task.get('lastVerified')
            or task.get('quarantinedClassifications') or identity_conflict(row)
            or task.get('status') not in ('fetch_error','evidence_gap')
            or task.get('status')!=current.get('status')
            or company.get('id')!=k or company.get('companyId')!=k
            or not row.get('registeredName') or company.get('name')!=row.get('name')
            or any(obj.get(field) for obj in (row,company) for field in
                   ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))
            or any(obj.get('companyId')!=k or obj.get('name')!=row['name']
                   or obj.get('products') or obj.get('evidence') or obj.get('status')=='source_conflict'
                   or (obj.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for obj in (current,public))):
        return
    if recheck is not None:
        recheck.add(k)
    intro=(prior or {}).get(k) or {}
    url=intro.get('url')
    if url not in sources:
        return
    title,terms,fingerprint=sources[url]
    payload=[k,row['name'],row['registeredName'],intro,fingerprint]
    if (sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()==_RECHECK_INTROS[k]
            and intro.get('title')==title and all(t in terms for t in intro.get('terms',[]))):
        return dict(intro,hash=fingerprint)


def accepted_intros(keys, read):
    # Only a guarded release can attest a previously displayed headline.
    marker = read('company-coverage.json')
    coverage = read('publication-coverage.json')
    if (marker.get('publicationGuard') != 1 or not str(marker['run']).isdigit()
            or coverage['run'] != marker['run'] or len(coverage['rows']) != marker['companies']):
        raise ValueError('Missing accepted business baseline')
    groups = defaultdict(list)
    for key in keys:
        if re.fullmatch('[0-9a-f]{24}',key) and (coverage['rows'].get(key,[0,0,0])[2] == 3 or
                key in _RECHECK_INTROS and coverage['rows'].get(key,[0,0,0])[2]==2):
            groups[key[:2]].append(key)
    prior = {}
    for prefix, ids in groups.items():
        data = read('company-overview-'+prefix+'.json')
        for key in ids:
            intro = data[key].get('intro') or {}
            if intro.get('url') and (intro.get('title') or key in _RECHECK_INTROS and intro.get('terms')):
                prior[key] = intro
    if read('company-coverage.json') != marker:
        raise ValueError('Business baseline changed during comparison')
    return prior


def existing_business(row, brief):
    # Match the text requirement in publication_guard.business_level.
    facts = ((row.get('research') or {}).get('fields') or {}).get('business') or []
    return bool((facts and facts[0].get('text')) or brief.get('business'))


def statement_matches_sources(key, legal, task, fact, sources):
    company = task.get('company') or {}
    result = task.get('result') or {}
    counts = (result.get('diagnostics') or {}).get('counts') or {}
    if (company.get('namesakes') or company.get('identityCandidates')
            or company.get('registeredName') not in (None, '', legal)
            or any(obj.get(field) not in (None, key) for obj, field in
                   ((company, 'id'), (company, 'companyId'), (result, 'companyId')))
            or result.get('status') == 'identity_conflict' or counts.get('ambiguousMatches')):
        return False
    # Research and reviewed facts have already been checked against today's
    # documents or reviewed record. Original facts need a current fingerprint.
    source = sources.get(fact['url'])
    if source is None:
        return fact['method'] in ('research', 'reviewed')
    return source[2] == fact['hash'] and not source[0]


@lru_cache(None)
def issuer_reviews():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes())['companies']


@lru_cache(None)
def disclosure_reviews():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes()).get('disclosures',{})


def same_verified_filing(result, public, legal, url, digest):
    if (public.get('usingLastVerified') or public.get('taskState')
            or len(result.get('products') or [])!=1 or len(result.get('evidence') or [])!=1
            or result['products']!=public.get('products') or result['evidence']!=public.get('evidence')):
        return False
    product=result['products'][0]
    proof=result['evidence'][0]
    return (product.get('factsVerified') is True and product.get('pathVerified') is True
            and proof.get('id') and product.get('evidenceRefs')==[proof['id']]
            and proof.get('sourceKind')=='regulatory_filing' and proof.get('url')==url
            and proof.get('sourceCaptureSha256')==digest and proof.get('subjectQuote')==legal
            and bool(proof.get('quote')))


def reviewed_disclosure(key, row, state, sources, *, retaining=False):
    """A manually reviewed filing can explain existing issuer terms, never replace a headline."""
    from business_queue import issuer_statement_current, suitable
    review=disclosure_reviews().get(key)
    if not review or len(sources)!=1:
        return
    legal,code,url,digest,page,term,title,pin=review
    check=state.get('issuerChecks',{}).get(key,{})
    fact=check.get('fact') or {}
    source=ISSUER.format(code)
    task=state['companies'].get(key,{})
    result=task.get('result') or {}
    company=task.get('company') or {}
    public=row.get('classification') or {}
    name=row.get('name','')
    fields=[key,name,legal,code,url,digest,page,term,title]
    if (not LEGAL.fullmatch(legal) or row.get('registeredName')!=legal or not name
            or re.match(r'^(?:\*?ST|退市)',name,re.I) or not re.fullmatch('[03][0-9]{5}',code)
            or 'https://www.szse.cn/market/product/stock/list/index.html' not in row.get('nameSources',[])
            or not re.fullmatch(r'https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.PDF',url)
            or not HASH.fullmatch(digest) or type(page)!=int or page<1
            or sha256(json.dumps(fields,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()!=pin
            or check.get('code')!=code or check.get('identity')!=sha256(normalized_name(legal).encode()).hexdigest()
            or (row.get('subsector') or {}).get('url')!=(None if retaining else source) or fact.get('url')!=source
            or not HASH.fullmatch(fact.get('hash','')) or not fact.get('terms')
            or sources.get(source)!=(None,fact['terms'],fact['hash'])
            or not clean(term) or term not in fact['terms'] or term not in title
            or not clean(title,True) or not suitable(title)
            or not issuer_statement_current(key,row,state,dict(issuerCode=code))
            or company.get('id')!=key or company.get('registeredName') not in ('',None,legal)
            or company.get('legalCandidates') or task.get('status')!=result.get('status')
            or key in state.get('businessQueue',{}).get('facts',{})
            or (retaining and not same_verified_filing(result,public,legal,url,digest))
            or any(v.get('companyId')!=key or v.get('name')!=name
                   or (v.get('status')!='verified' if retaining else
                       v.get('status') not in ('fetch_error','evidence_gap','rule_unmatched') or v.get('products'))
                   or (v.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for v in (result,public))):
        return
    return dict(title=title,url=url,hash=digest)


@lru_cache(maxsize=1)
def paired_reviews():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes()).get('pairedReviews', {})


def pair_pin(key, review):
    values = [key,{k:v for k,v in review.items() if k!='pin'}]
    return sha256(json.dumps(values,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def pair_detail(key):
    """One reviewed business line shared by both captures, on the existing industry branch."""
    item = paired_reviews().get(key)
    if not item or not item.get('direction') or item.get('pin')!=pair_pin(key,item):
        return
    term = item['direction']
    if (not HASH.fullmatch(item.get('original','')) or not HASH.fullmatch(item.get('digest',''))
            or term not in item['title'] or not clean(term) or not item.get('group')):
        return
    return dict(method='issuer_pair',root=item['root'],raw=item['raw'],group=item['group'],
                direction=term,legal=item['legal'],url=ISSUER.format(item['code']),hash=item['original'])


def product_gap_statement(key, state, row, item):
    """Allow only the reviewed issuer statement, never the disputed product or a path."""
    from business_queue import issuer_review_current
    task=state.get('companies',{}).get(key,{})
    public=row.get('classification') or {}
    result=task.get('result') or {}
    checks=result.get('sourceAssessments') or []
    if (not item.get('productReview') or item.get('direction') or item.get('group')
            or not item.get('run') or not checks or not task.get('active')
            or task.get('status')!='identity_conflict' or not product_source_gap(task,row)
            or not issuer_review_current(key,state,dict(issuerCode=item['code']))
            or key in state.get('deferredPublication',{}) or key in state.get('primaryReviewPending',())
            or task.get('profileHolds') or task.get('quarantinedClassifications') or task.get('lastVerified')
            or row.get('registeredName')!=item['legal'] or not result.get('inputFingerprint')
            or not result.get('checkedAt') or not row.get('sub')
            or any(x.get('companyId')!=key or (x.get('kind')!='third_party' and not (x.get('kind')=='regulatory'
                    and x.get('url')==x.get('sourceUrl')=='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'))
                   for x in checks)
            or any(x.get(f) for x in (task,row,public,result,task.get('company') or {}) for f in
                   ('redirect','identityCandidates','identityWarning','namesakes','legalCandidates'))
            or any(x.get('status')!='identity_conflict' or x.get('usingLastVerified')
                   or x.get('verifiedAt') or x.get('products') or x.get('evidence')
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   or any(x.get(f)!=result.get(f) for f in ('reason','checkedAt','inputFingerprint'))
                   for x in (public,result))):
        return False
    return item['productReview']==original_review_pin(key,row,task,{})


def paired_issuer(key, state, row):
    """Revalidate the live ID, legal name, unique exchange symbol and any earlier terms."""
    from business_queue import issuer_statement_current, suitable
    from profile_sources import identity
    item = paired_reviews().get(key)
    if not item or item.get('pin')!=pair_pin(key,item):
        return
    code = item['code']
    task = state['companies'].get(key,{})
    company = task.get('company') or {}
    result = task.get('result') or {}
    legal = item['legal']
    check = state.get('issuerChecks',{}).get(key,{})
    fact = check.get('fact') or {}
    gap=bool(item.get('productReview'))
    if gap and not product_gap_statement(key,state,row,item):
        return
    if (not re.fullmatch('[036][0-9]{5}',code) or not LEGAL.fullmatch(legal)
            or not HASH.fullmatch(item.get('digest','')) or not HASH.fullmatch(item.get('fieldPin',''))
            or item['name']!=row.get('name') or re.match(r'^\*?ST|^退市',item['name'])
            or (not gap and not issuer_statement_current(key,row,state,dict(issuerCode=code)))
            or company.get('id')!=key or company.get('registeredName') not in ('',None,legal)
            or task.get('profileHolds') or task.get('lastVerified')
            or (not gap and task.get('status') not in ('queued','fetch_error','evidence_gap','rule_unmatched'))
            or task.get('status')!=result.get('status')
            or not clean(item['title'],True) or not suitable(item['title'])
            or any(x.get('companyId')!=key or x.get('name')!=item['name'] or x.get('rootId')!=item['root']
                   or any(x.get(f) for f in ('products','evidence','verifiedAt','usingLastVerified',
                                            'identityWarning','identityCandidates','legalCandidates','namesakes','redirect'))
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (company,result))):
        return
    if item.get('original'):
        if (check.get('code')!=code or fact.get('url')!=ISSUER.format(code)
                or check.get('identity')!=identity(legal) or fact.get('hash')!=item['original']
                or not fact.get('terms') or item['termsPin']!=sha256(json.dumps(fact['terms']).encode()).hexdigest()
                or (item.get('direction') and not any(item['direction'] in t for t in fact['terms']))):
            return
    elif check or item.get('direction'):
        return
    return item


def paired_statement(key, state, row, sources):
    item = paired_issuer(key,state,row)
    if not item or (row.get('registeredName'),row.get('primaryId'),row.get('sub'))!=(
            item['legal'],item['root'],item['raw']):
        return
    code = item['code']
    anchor = ('https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
              if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
    current = row.get('classification') or {}
    if (anchor not in (row.get('nameSources') or []) or current.get('name')!=item['name']
            or current.get('companyId')!=key or current.get('rootId')!=item['root']
            or (not item.get('productReview') and current.get('status') not in ('queued','fetch_error','evidence_gap','rule_unmatched'))
            or any(current.get(f) for f in ('products','evidence','verifiedAt','usingLastVerified'))
            or (current.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')):
        return
    previous = {}
    if item.get('original'):
        fact = state['issuerChecks'][key]['fact']
        previous = {fact['url']:(None,fact['terms'],fact['hash'])}
    if previous==sources:
        return dict(title=item['title'],url='https://basic.10jqka.com.cn/'+code+'/company.html',hash=item['digest'])


@lru_cache(maxsize=1)
def original_reviews():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes()).get('originalReviews', {})


def original_review_pin(key, row, task, item):
    """Pin the reviewed evidence, profile, and independent product assessment."""
    result = task['result']
    fields = [key,row['name'],row.get('registeredName'),row['primaryId'],row['sub'],
              {k:v for k,v in item.items() if k!='pin'},result.get('inputFingerprint'),
              result.get('status'),result.get('checkedAt'),result.get('reason'),result.get('sourceAssessments')]
    return sha256(json.dumps(fields,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def original_statement(key, row, task):
    """Review a business statement independently of official product attribution.

    A regulatory filing may cover several companies. Require the reviewed
    legal-name reference and the exact business page, including for aliases.
    Never credit a product, promote a website or clear an unresolved task.
    """
    from business_queue import suitable, allowed
    from classification_worker import source_urls
    item = original_reviews().get(key)
    legal = row.get('registeredName') or row.get('name')
    company = task.get('company') or {}
    result = task.get('result') or {}
    public = row.get('classification') or {}
    status = task.get('status')
    if (not item or task.get('active') is not True or task.get('lastVerified')
            or task.get('profileHolds') or task.get('quarantinedClassifications')
            or status not in ('fetch_error','identity_conflict','evidence_gap','queued','rule_unmatched')
            or company.get('id')!=key or not LEGAL.fullmatch(legal or '')
            or not row.get('sub') or row.get('primaryId') in (None,'','unknown')
            or company.get('registeredName') not in (None,'',legal)
            or item.get('legal')!=legal or not clean(item.get('title'), True) or not suitable(item['title'])
            or any(x.get(f) for x in (row,company,task,public,result) for f in
                   ('redirect','namesakes','legalCandidates','identityCandidates','identityWarning'))
            or any(x.get('name')!=row.get('name') or x.get('companyId')!=key
                   or x.get('rootId')!=row['primaryId'] for x in (company,public,result))
            or any(x.get('status')!=status or x.get('products') or x.get('evidence')
                   or x.get('usingLastVerified') or x.get('verifiedAt')
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (public,result))
            or not result.get('checkedAt') or not result.get('inputFingerprint')
            or any(result.get(f)!=public.get(f) for f in ('checkedAt','inputFingerprint','reason'))):
        return
    if status=='identity_conflict':
        checks = result.get('sourceAssessments') or []
        if (not checks or not product_source_gap(task,row) or any(
                check.get('companyId')!=key or check.get('kind') not in ('third_party','unresolved')
                for check in checks)):
            return
    references = item.get('references') or []
    active = set(source_urls(row))
    if not references or any(
            ref.get('url') not in active or not ref['url'].startswith('https://') or not allowed(ref['url'])
            or not HASH.fullmatch(ref.get('digest','')) or not HASH.fullmatch(ref.get('context',''))
            or not ref.get('pages') or any(type(v)!=int or not 1<=v<=280 for v in ref['pages'])
            for ref in references):
        return
    if item.get('pin')!=original_review_pin(key,row,task,item):
        return
    main = references[0]
    link = main['url']
    if link.partition('?')[0].lower().endswith('.pdf'):
        link += '#page='+str(main['pages'][0])
    return dict(title=item['title'],url=link,hash=main['digest'])


@lru_cache(maxsize=1)
def product_statements():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes()).get('productStatements', {})


def product_statement_pin(key, row, task, check, entry):
    result = task['result']
    fields = [key, row['name'], row['registeredName'], row['primaryId'], row['sub'],
              check['code'], check['identity'], check['fact'], entry['title'], entry['url'],
              result['evidence'], result['products'], result['sourceAssessments']]
    return sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def product_statement(key, row, state, sources):
    """A signed official portfolio can explain an issuer's terms without choosing a SKU."""
    from business_queue import allowed, issuer_statement_current, suitable
    from profile_sources import identity
    entry = product_statements().get(key)
    task = state['companies'].get(key, {})
    company = task.get('company') or {}
    result = task.get('result') or {}
    public = row.get('classification') or {}
    check = state['issuerChecks'].get(key, {})
    fact = check.get('fact') or {}
    code = check.get('code') or ''
    legal = row.get('registeredName')
    root = row.get('primaryId')
    if (not entry or not LEGAL.fullmatch(legal or '') or not root or root=='unknown' or not row.get('sub')
            or not re.fullmatch('[036][0-9]{5}', code) or check.get('identity') != identity(legal)
            or not issuer_statement_current(key, row, state, dict(issuerCode=code))
            or company.get('registeredName') not in ('', None, legal)
            or task.get('profileHolds') or task.get('lastVerified') != result
            or task.get('status') != result.get('status') or task['status'] not in ('multi_business','verified')
            or public.get('status') not in ('queued',task['status']) or public.get('usingLastVerified')
            or any(x.get('name')!=row['name'] or x.get('companyId')!=key or x.get('rootId')!=root
                   or x.get('identityWarning') or x.get('legalCandidates')
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (public,result,company))
            or fact.get('url') != ISSUER.format(code) or not HASH.fullmatch(fact.get('hash',''))
            or not fact.get('terms') or sources != {fact['url']:(None,fact['terms'],fact['hash'])}):
        return
    url, title = entry['url'], entry['title']
    proofs = result.get('evidence') or []
    products = result.get('products') or []
    if (not clean(title,True) or not suitable(title) or not allowed(url) or not url.startswith('https://')
            or not any(t in title for t in fact['terms']) or len(proofs)!=1 or not products):
        return
    proof = proofs[0]
    owner = proof.get('subjectQuote') or ''
    if (not proof.get('id') or not proof.get('quote') or proof.get('url')!=url
            or proof.get('sourceKind')!='official_product' or legal not in owner
            or not HASH.fullmatch(proof.get('contentHash',''))
            or not any(x.get('companyId')==key and x.get('url')==x.get('sourceUrl')==url
                       and x.get('kind')=='official' and x.get('method')=='copyright'
                       and x.get('ownerQuote')==owner for x in result.get('sourceAssessments',[]))
            or any(not p.get('factsVerified') or not p.get('pathVerified') or p.get('rootId')!=root
                   or p.get('evidenceRefs')!=[proof['id']] for p in products)
            or product_statement_pin(key,row,task,check,entry)!=entry.get('pin')):
        return
    return dict(title=title, url=url, hash=proof['contentHash'])


@lru_cache(maxsize=1)
def approved_issuer_fields():
    return json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes()).get('completeFields', {})


def issuer_field_pin(key, row, code, fact, entry):
    binding = [key, row['name'], row['registeredName'], code, fact['url'], fact['hash'],
               fact['terms'], entry['text'], entry['stamp']]
    return sha256(json.dumps(binding, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def complete_issuer_field(key, row, state, sources):
    """A complete, delimited 主营业务 field has its own statement schema.

    Recheck the extraction receipt and the separate review against the current
    issuer and the page behind the visible terms. No expansion from terms.
    """
    from business_queue import issuer_line, issuer_statement_current
    from profile_business import objects
    from profile_sources import identity
    pin = approved_issuer_fields().get(key)
    if not pin or len(sources) != 1:
        return
    task = state['companies'].get(key, {})
    company = task.get('company') or {}
    check = state['issuerChecks'].get(key, {})
    fact = check.get('fact') or {}
    queue = state.get('businessQueue', {})
    entry = queue.get('issuerFieldReviews', {}).get(key, {})
    legal = row.get('registeredName') or ''
    name = row.get('name') or ''
    code = check.get('code') or ''
    url = ISSUER.format(code)
    line = entry.get('text')
    digest = fact.get('hash') or ''
    terms = fact.get('terms')
    anchor = ('https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
              if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
    if (not LEGAL.fullmatch(legal) or not name or re.match(r'^(?:\*?ST|退市)', name.strip(), re.I)
            or not re.fullmatch('[036][0-9]{5}', code) or anchor not in row.get('nameSources', [])
            or check.get('identity') != identity(legal) or not HASH.fullmatch(digest)
            or entry.get('reason') != 'review' or entry.get('hash') != digest or entry.get('code') != code
            or fact.get('url') != url or not terms or sources.get(url) != (None, terms, digest)
            or (row.get('subsector') or {}).get('url') not in (None, '', url)
            or key in queue.get('facts', {}) or key in issuer_reviews() or key in disclosure_reviews()
            or key in public_statements() or task.get('profileHolds') or task.get('lastVerified')
            or company.get('id') != key or company.get('registeredName') not in (None, '', legal)
            or not issuer_statement_current(key, row, state, dict(issuerCode=code))
            or any(obj.get('status') in ('identity_conflict','source_conflict','multi_business','verified')
                   or any(obj.get(f) for f in ('products','evidence','redirect','identityWarning',
                                               'namesakes','legalCandidates','identityCandidates'))
                   for obj in (row, company, task, task.get('result') or {}, row.get('classification') or {}))
            or not line or issuer_line(line) != line or NOISE.search(line) or UNAVAILABLE.search(line)
            or re.search('布局|筹备|预期|有意|拟开展|未披露|成立于|有限公司', line)
            or fact.get('businessCandidate', line) != line or objects(line, True) != terms
            or any(t not in line for t in terms)):
        return
    stamp = sha256(json.dumps([key, legal, code, fact], sort_keys=True).encode()).hexdigest()
    if entry.get('stamp') != stamp or pin != issuer_field_pin(key, row, code, fact, entry):
        return
    claim = dict(text=line, url=url, hash=digest, method='original')
    if statement_matches_sources(key, legal, task, claim, sources):
        return dict(title=line, url=url, hash=digest)


def _issuer_line(key, row, state, sources):
    """Expand keywords only from the same approved issuer and page revision."""
    from business_queue import suitable
    from profile_business import objects
    expected=issuer_reviews().get(key)
    if not expected or len(sources)!=1:
        return
    legal,code,digest,line=expected
    url=ISSUER.format(code)
    check=state.get('issuerChecks',{}).get(key,{})
    fact=check.get('fact') or {}
    task=state.get('companies',{}).get(key,{})
    company=task.get('company') or {}
    result=task.get('result') or {}
    if (not LEGAL.fullmatch(legal) or row.get('registeredName')!=legal
            or (row.get('subsector') or {}).get('url')!=url
            or not re.fullmatch('[036][0-9]{5}',code) or check.get('code')!=code
            or check.get('identity')!=sha256(normalized_name(legal).encode()).hexdigest()
            or not HASH.fullmatch(digest) or fact.get('hash')!=digest or fact.get('url')!=url
            or not fact.get('terms') or fact['terms']!=objects(line,True)
            or any(word not in line for word in fact['terms'])
            or sources.get(url)!=(None,fact['terms'],digest)
            or fact.get('businessCandidate',line)!=line
            or not clean(line,True) or not suitable(line) or re.search('布局|筹备|预期|有意|拟开展',line)
            or task.get('active') is not True or task.get('quarantinedClassifications')
            or company.get('id')!=key or company.get('companyId')!=key or result.get('companyId')!=key
            or key in state.get('deferredPublication',{}) or key in state.get('primaryReviewPending',())
            or any(row.get(field) for field in ('namesakes','identityCandidates','legalCandidates','redirect'))
            or company.get('namesakes') or company.get('identityCandidates')
            or company.get('registeredName') not in (None, '', legal)
            or (result.get('diagnostics') or {}).get('counts', {}).get('ambiguousMatches')):
        return
    return dict(title=line,url=url,hash=digest)


@lru_cache(None)
def registry_business():
    return frozenset(json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes())['registryBusiness'])


@lru_cache(None)
def exchange_originals():
    entries=json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes())['exchangeOriginals']
    if sha256(json.dumps(entries,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!='ddeea8da3a85b96f173d2c351565e55dcf78eacde5dd55cd4a73db150ab9a15d':
        raise ValueError('Exchange originals changed')
    return entries


def exchange_original(key,row,task,state):
    """Review the separate business field only for an empty exchange product scan."""
    from business_queue import suitable
    from profile_business import objects
    entry=exchange_originals()[key]
    code=entry['code']
    legal=entry['legal']
    line=entry['title']
    tickers=state.get('sourceDirectory',{}).get('tickers',{})
    company=task.get('company') or {}
    if (tickers.get(key)!=code or list(tickers.values()).count(code)!=1
            or not re.fullmatch('[036][0-9]{5}',code) or entry['url']!=ISSUER.format(code)
            or not HASH.fullmatch(entry['hash']) or not LEGAL.fullmatch(legal)
            or row.get('registeredName')!=legal or row.get('name')!=entry['name']
            or company.get('registeredName') not in ('',None,legal) or company.get('id')!=key
            or task.get('active') is not True or task.get('quarantinedClassifications')
            or any(o.get(f) for o in (row,company) for f in
                   ('identityCandidates','namesakes','redirect','identityWarning','legalCandidates'))
            or not clean(line,True) or not suitable(line) or not entry['terms']
            or objects(line,True)!=entry['terms'] or any(t not in line for t in entry['terms'])
            or key in state.get('issuerChecks',{}) or not registry_business_only(key,row,task,code)):
        return
    return {f:entry[f] for f in ('title','url','hash')}


def registry_business_only(key,row,task,code):
    """The exchange list is insufficient for products. An independently reviewed
    issuer business field may stand on its own for an exact, pinned identity."""
    if key not in registry_business() and exchange_originals().get(key,{}).get("code")!=code:
        return False
    sha='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'
    sz='https://www.szse.cn/market/product/stock/list/index.html'
    registry=sha if code.startswith('6') else sz
    anchor=sha+'?COMPANY_CODE='+code if code.startswith('6') else sz
    public=row.get('classification') or {}
    result=task['result']
    checks=result.get('sourceAssessments') or []
    if (row.get('nameSources')!=[anchor] or not product_source_gap(task,row)
            or not row.get('primaryId') or task.get('lastVerified') or task.get('profileHolds')
            or task.get('status')!='identity_conflict'
            or not public.get('checkedAt') or public['checkedAt']!=result.get('checkedAt')
            or not public.get('inputFingerprint') or public['inputFingerprint']!=result.get('inputFingerprint')
            or public.get('reason')!=result.get('reason') or public.get('usingLastVerified')
            or len(checks)!=1 or checks[0].get('kind')!='regulatory'
            or checks[0].get('companyId')!=key or checks[0].get('ownerQuote')
            or checks[0].get('url')!=registry or checks[0].get('sourceUrl')!=registry
            or any(x.get('companyId')!=key or x.get('name')!=row['name']
                   or x.get('rootId')!=row['primaryId'] or x.get('identityWarning')
                   or x.get('legalCandidates') or x.get('redirect')
                   for x in (task['company'],public,result))):
        return False
    for x in (public,result):
        counts=(x.get('diagnostics') or {}).get('counts',{})
        if (x.get('products') or x.get('evidence') or x.get('status')!='identity_conflict'
                or counts.get('readablePages')!=1
                or any(counts.get(f)!=0 for f in ('boundPages','ambiguousMatches','matchedProducts'))):
            return False
    return True


def reviewed_issuer(key, row, state, sources):
    """Only unconflicted companies may receive a new issuer statement."""
    proof = _issuer_line(key, row, state, sources)
    if not proof:
        return
    task = state['companies'][key]
    if any(obj.get('status') == 'identity_conflict'
           for obj in (task, task['result'], row.get('classification') or {})):
        if registry_business_only(key,row,task,state['issuerChecks'][key]['code']):
            return proof
        return
    claim = dict(text=proof['title'], url=proof['url'], hash=proof['hash'], method='original')
    if statement_matches_sources(key, row['registeredName'], task, claim, sources):
        return proof


# Exact pre-existing issuer statements and empty exchange scans from 52459198396.
# These pins cannot authorize a new statement or a product classification.
_EXCHANGE_RECHECK = {
    "17403662d8d55219fef9b0e1": "8a775a49b0ae177e396558b848a1b579244c58d4241958d5bc957d5a6acf5fd4",
    "4ca39693fad6e18690973aee": "527157743e770160c03ae8c9155ad42ab7b98f8a12d4d55e8195ede065a113fd",
    "71cedcc2e294f1003dd54a25": "f8f9c763703419e7df314185a03f6e9630bb9d653f23255a12bf14a7ae6b31b1",
    "8934699ade7abd0d1a3f554a": "983f3292970065a3b4e0c70451056a7c9f67770f40333c84ecdb7fa17942fa32",
    "a20226b087b43c863e328b4f": "627d0ce715c3ad7d79d202e892b5fcf974e8b86e15d8e13d90d19b093cd61907",
    "aa8c2eb244d9b1309ee90fcd": "a5b05ca3b0088c0b13847831cae529f24292fa6ebcf21422d266ca694d90eb0e",
    "aec7b1613ff7746a815f70cd": "f644c0ac0763073cd6013774b4225492678c1c2be0c479ecaadd3c33fd7e5a92",
    "cb8a10451e75df3db7bb51b2": "84a3f45e03f025fcdc20f067a9693af0414106deff1e227b5c2093baf17c0762",
    "cbc3cf0c7f53b9200dec0079": "f267e26502319ffd0a60ac32bdff9cdc19bd43bad461307fba4bba21b61ec161",
    "d0f7a9d6c0227e1a56b78f0b": "731a94c7a788dd902a87680c757fce79d5931d8da8df4d4730811040f795d06b",
    "d18257a58619587064dc7ed6": "7748ab33b1df5a2bde6256070996205f82e5000e290982f409862418a06164b9",
    "d30a4117c710d1c66d37142d": "1895891db352467eed0329246b65f8d5424f7ad19206b816f95fe16dea82546c",
    "d3bb3e4470c731e312bf8540": "86fb839bce578e59470c60da2d9b7175a22afb07dd75aabe8a22ab2e3e72e2ed",
    "d3fb0d59baca1b80f7d7e00b": "f0bdf716525db19235fcdd7b095193e39c5177fdd5fd7edb7bb8d33878c53cc5",
    "d5b463d656b9327de74a727e": "34da01f3a97a76294fc6edf1d9aedca173ef9675e9c8fc863c10025f45f070b4",
    "d80ed023aad425d34bc665a6": "8e6367ab33eaf6a173edca342101ffcdfc971401a31b469654fa80297e5237e1",
    "d863756621679d5cf48e4865": "2c4d1cfdca2b1efeb4e8a1705fd0d710c8cb1519a2279d91a7af606bc4005c34",
    "d94f956c764baa4d49177387": "893bbf79a388c8082b2d855e296efcef191d3f8d3b8ae7e6f62f01726aaaa857",
    "e24ba6c27083aa32bd7df85a": "76030413e6e3450e6e5150e926e70a41e047b1b422f89afd0deefd93ccc4ce92"
}


def retained_issuer(key, row, state, sources, prior, recheck):
    """Keep the exact accepted statement after a regulatory-only product scan.

    The classification must already have rolled back to its queued version.
    A third-party product check cannot approve a new issuer statement.
    """
    task = state['companies'].get(key) or {}
    result = task.get('result') or {}
    public = row.get('classification') or {}
    if (task.get('status') != 'identity_conflict' or result.get('status') != 'identity_conflict'
            or public.get('status') not in ('queued','fetch_error') or public.get('products')
            or (public.get('diagnostics') or {}).get('counts', {}).get('ambiguousMatches')
            or not product_source_gap(task, row) or result.get('evidence')
            or not (result.get('diagnostics') or {}).get('counts')
            or result['diagnostics']['counts'].get('ambiguousMatches') != 0
            or result['diagnostics']['counts'].get('matchedProducts') != 0):
        return
    proof = _issuer_line(key, row, state, sources)
    if not proof:
        return
    registry = 'https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'
    code = state['issuerChecks'][key]['code']
    checks = result.get('sourceAssessments') or []
    # An unresolved homepage is not an issuer correction. Preserve only
    # the previously accepted sentence on the independently bound filing.
    if key=='aec7b1613ff7746a815f70cd' and code=='001239':
        tickers=state.get('sourceDirectory',{}).get('tickers',{})
        site='https://www.xtydjx.com/'
        if (public.get('status')!='queued' or public.get('evidence') or task.get('profileHolds')
                or task.get('lastVerified') or tickers.get(key)!=code or list(tickers.values()).count(code)!=1
                or row.get('nameSources')!=['https://www.szse.cn/market/product/stock/list/index.html']
                or any(obj.get(f) for obj in (row,task['company'],public,result) for f in
                       ('identityWarning','redirect','legalCandidates','identityCandidates','namesakes'))
                or row.get('primaryId')!='industrial' or row.get('name')!='永达股份'
                or row['subsector'].get('direction')!='大型专用设备金属结构件'
                or len(checks)!=1 or checks[0].get('kind')!='unresolved'
                or checks[0].get('companyId')!=key or checks[0].get('url')!=site
                or checks[0].get('sourceUrl')!=site or result['diagnostics']['counts'].get('boundPages')!=0
                or any(obj.get('companyId')!=key or obj.get('name')!=row['name']
                       or obj.get('rootId')!=row['primaryId'] for obj in (task['company'],public,result))):
            return
        if recheck is not None:
            recheck.add(key)
        if (prior or {}).get(key)==dict(title=proof['title'],url=proof['url']):
            return proof
        return
    if key in _EXCHANGE_RECHECK and public.get('status')=='fetch_error':
        registry=(registry if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
        counts=(public.get('diagnostics') or {}).get('counts',{})
        data=[key,row['registeredName'],row['name'],row.get('primaryId'),row.get('nameSources'),
              row.get('subsector'),public.get('fetchErrors'),proof]
        if (sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()!=_EXCHANGE_RECHECK[key]
                or public.get('evidence') or public.get('sourceAssessments') or len(checks)!=1
                or any(counts.get(f)!=0 for f in ('readablePages','boundPages','matchedProducts','ambiguousMatches'))
                or checks[0].get('kind')!='regulatory' or checks[0].get('companyId')!=key
                or checks[0].get('url')!=registry or checks[0].get('sourceUrl')!=registry
                or any(x.get('companyId')!=key or x.get('name')!=row['name'] or x.get('rootId')!=row.get('primaryId')
                       for x in (task['company'],public,result))):
            return
        if recheck is not None:
            recheck.add(key)
        if (prior or {}).get(key)==dict(title=proof['title'],url=proof['url']):
            return proof
        return
    direction = row['subsector'].get('direction')
    if not direction:
        return
    if public.get('status')=='fetch_error':
        # A failed exchange GET cannot establish or replace a product. Only
        # allow a previously empty scan of this exact registry endpoint.
        counts=(public.get('diagnostics') or {}).get('counts',{})
        if (public.get('evidence') or public.get('sourceAssessments')
                or public.get('fetchErrors')!=[dict(url=registry,reason='source HTTP 403')]
                or any(counts.get(f)!=0 for f in ('readablePages','boundPages','matchedProducts','ambiguousMatches'))):
            return
    if row['subsector'].get('group') or not proof['title'].startswith(direction) or public.get('status')=='fetch_error':
        # _issuer_line binds the entire accepted sentence and term sequence.
        # Match an exact first term after a tightly scoped verb, not a substring.
        from profile_business import disclosure_product
        from profile_sources import product
        first=state['issuerChecks'][key]['fact']['terms'][0]
        path=row['subsector'].get('group'),direction
        line=re.sub(r'^(?:主要)?从事','',proof['title'])
        if (not re.match(re.escape(first)+r'(?:[、和与及，,]|的|$)',line)
                or not row.get('primaryId') or not path[0]
                or path not in (product(row['primaryId'],first),disclosure_product(row['primaryId'],first))):
            return
    if (registry + '?COMPANY_CODE=' + code not in (row.get('nameSources') or [])
            or len(checks) != 1 or checks[0].get('kind') != 'regulatory'
            or checks[0].get('companyId') != key or checks[0].get('url') != registry
            or checks[0].get('sourceUrl') != registry
            or not row.get('primaryId') or not row.get('name')
            or any(obj.get('companyId') != key or obj.get('name') != row['name']
                   or obj.get('rootId') != row['primaryId']
                   for obj in (task['company'], public, result))):
        return
    if recheck is not None:
        recheck.add(key)
    if (prior or {}).get(key) == {'title': proof['title'], 'url': proof['url']}:
        return proof


def isolated_issuers(rows, profiles):
    from issuer_review import conflicts, disclosed_claims
    from issuer_quarantine import components, timeline
    claims = defaultdict(set)
    disclosed_claims(rows, profiles, claims)
    errors, _ = conflicts(rows, claims)
    if not errors:
        return set()
    groups = components(errors, {k:timeline(row) for k,row in rows.items()})
    return {k for group in groups for k in group}


def pinned_existing_intro(k,row,task,sources,state,prior,recheck):
    """A short-name collision never moves the previously verified legal entity's intro."""
    legal='北京卫蓝新能源科技股份有限公司'
    name='卫蓝新能源'
    url='https://m.pedaily.cn/vc/company/32904.html'
    digest='8dc3f7757b3e3548dd8ed8a91537779005e7397fb149b70023cba92f77fe3d44'
    title='混合固液全固态锂电池制造商'
    solar=k=='a390da8d7c62a29a709f3717'
    if solar:
        legal='安吉光翼创新能源科技有限公司'
        name='光翼创新'
        url='https://m.pedaily.cn/vc/company/714695.html'
        digest='af0eba713b162b6d0297efcdf572b4159ade1a8f9add1430225b379ca1cd4d4c'
        title='新兴能源技术研发商'
        from history_queue import digest as fingerprint
        # The product recheck could not distinguish a namesake. Only restore
        # the prior introduction on the identical queued public record. Never
        # adopt the conflicted product, another alias or another namesake list.
        result=task.get('result') or {}
        unchanged=(task.get('status')==result.get('status')=='queued')
        held=(task.get('status')==result.get('status')=='identity_conflict'
              and (row.get('classification') or {}).get('status')=='queued'
              and fingerprint([k,task.get('company'),result,row['classification'],row.get('namesakes')])
              =='92f949c263facc38585b4d1496e24ad9a9a848fbea674c57329122b7ce26f073')
        if (not (unchanged or held)
                or task.get('lastVerified') or task.get('profileHolds') or row.get('identityWarning')
                or task.get('company',{}).get('registeredName') not in (None,'',legal)
                or row.get('primaryId')!='energy-environment'
                or k in state.get('deferredPublication',{})):
            return
    check=state.get('subsectorChecks',{}).get(url,{})
    fact=check.get('fact') or {}
    if ((not solar and k!='d9a3671499c02c370ed519d7') or row.get('name')!=name or row.get('registeredName')!=legal
            or row.get('identityCandidates') or row.get('legalCandidates') or row.get('redirect')
            or not row.get('namesakes') or any(x[1]==legal for x in row['namesakes'])
            or not task.get('active') or task.get('quarantinedClassifications')
            or task.get('company',{}).get('companyId')!=k or task['company'].get('name')!=name
            or check.get('id')!=k or check.get('legal')!=legal or set(sources)!={url}
            or fact.get('url')!=url or fact.get('source')!=url or fact.get('provider')!='direct'
            or fact.get('brand')!=name or fact.get('row')!=digest or fact.get('headline')!=title
            or sources[url][0]!=title or sources[url][2]!=digest
            or (not solar and not product_source_gap(task,row)) or (row.get('classification') or {}).get('companyId')!=k):
        return
    if recheck is not None:
        recheck.add(k)
    accepted=(prior or {}).get(k,{})
    if solar:
        return dict(accepted,hash=digest) if accepted==dict(title=title,url=url) and not sources[url][1] else None
    if accepted==dict(title=title,url=url,terms=['混合固液电解质锂离子电池','全固态锂电池研发']) and all(
            item in sources[url][1] for item in accepted['terms']):
        return dict(accepted,hash=digest)


@lru_cache(None)
def public_statements():
    """Manually verified, literal statements and hashes of public originals only."""
    entries=json.loads(Path(__file__).with_name('issuer-business-reviews.json').read_bytes())['publicStatements']
    if sha256(json.dumps(entries,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!='f896db60af58aabf19d4700b5e1526241815877be62d749d12292b8756a0200a':
        raise ValueError('Public business review changed')
    return entries


def projected_sector_matches(key,row,task,decision,entry):
    """Bind an older unclassified check to the exact independently reviewed projection."""
    from profile_evidence import sector_review_key, SECTORS
    applied=row.get('profileEvidence') or {}
    result=task.get('result') or {}
    # An independently approved headline can predate product assignment.
    # Match all three empty placeholders and the exact signed archive reference.
    company = task.get('company') or {}
    public = row.get('classification') or {}
    unassigned = (
        row.get('primaryId') not in (None,'','unknown')
        and company.get('rootId') == result.get('rootId') == public.get('rootId') == 'unknown'
        and public.get('reason') == '资料或分类规则更新，等待本地规则核查。'
        and public.get('inputFingerprint') == ''
        and not any(o.get(f) for o in (task,company,result,public,row) for f in
                    ('identityWarning','redirect','legalCandidates','identityCandidates','namesakes',
                     'usingLastVerified','verifiedAt','sourceAssessments','products','evidence'))
        and HASH.fullmatch(entry.get('originalHash',''))
        and entry.get('hash') == sha256(entry['title'].encode()).hexdigest()
        and any(x.get('url')==entry['url'] and x.get('sha256')==entry['originalHash']
                for x in entry.get('support',[])))
    queued=(task.get('status')==result.get('status')=='queued'
            and (company.get('rootId')==result.get('rootId')==row.get('primaryId') or unassigned)
            and result.get('reason')=='资料或分类规则更新，等待核查'
            and not task.get('lastVerified') and not result.get('evidence')
            and not result.get('sourceAssessments'))
    statuses=('fetch_error','evidence_gap','queued') if queued else ('fetch_error','evidence_gap')
    # An exact reviewed company statement does not assert that a SKU was found.
    # Only an independent decision with the same official page may bridge a
    # still-unclassified product snapshot. Keep all ordinary conflict checks.
    if entry.get('officialPageHash') and not queued:
        current=row.get('classification') or {}
        checks=result.get('sourceAssessments') or []
        if (task.get('status')!=result.get('status') or result.get('status')!='rule_unmatched'
                or current.get('status')!='rule_unmatched' or task.get('lastVerified')
                or result.get('rootId')!=row.get('primaryId') or not checks
                or any(c.get('companyId')!=key or c.get('kind') not in ('official','third_party') for c in checks)
                or not any(c.get('kind')=='official' and c.get('method')=='copyright'
                           and c.get('sourceUrl')==c.get('url')==entry['url']
                           and entry['legal'] in (c.get('ownerQuote') or '') for c in checks)
                or sha256(entry['title'].encode()).hexdigest()!=entry['hash']):
            return False
        statuses=('rule_unmatched',)
    if (not decision or task.get('profileHolds') or not same_profile_proof(applied,decision)
            or entry['legal']!=decision.get('legal')
            or entry['name']!=applied.get('name') or entry['name']!=decision.get('name')
            or row.get('primaryId')!=applied.get('root') or applied.get('root')!=decision.get('root')
            or applied.get('label')!=decision.get('label')
            or any(x.get('status') not in statuses or x.get('products') or x.get('evidence')
                   or x.get('usingLastVerified') for x in (task,result,row.get('classification') or {}))):
        return False
    review=json.loads(Path(__file__).with_name('reviewed-archive-sectors.json').read_bytes()).get(key)
    if not review:
        return False
    label,capture,ref,pin=review
    if unassigned and (ref[2]!=entry['title'] or not ref[1].endswith('SHA256 '+entry['originalHash'])):
        return False
    if entry.get('officialPageHash') and (
            not HASH.fullmatch(entry['officialPageHash'])
            or not ref[1].endswith('原文SHA256 '+entry['officialPageHash'])):
        return False
    return (pin==entry['sectorPin'] and ref[0]==entry['url'] and label==decision.get('label')
            and SECTORS.get(label)==decision.get('root')
            and any(proof.get('provider')=='qcc' and all(proof.get(f) for f in ('source','url','row'))
                    and sector_review_key(key,entry['name'],entry['legal'],label,proof,capture,ref)==pin
                    for proof in decision['proof']))


def reviewed_filing_matches(key, row, decision, entry):
    """Check an issuer statement in the same SSE filing as the reviewed industry.
    This does not accept the disputed website, its products, or any other issuer.
    """
    from profile_evidence import sector_review_key
    if (entry['filingHash'] != 'fae2b9c229c535c2e7aae7bf45d62f9e306db66acbaf086f9dea90d175f0f187'
            or key != '716de7478a80023f352596d9' or not decision
            or decision.get('legal') != entry['legal'] or decision.get('name') != entry['name']
            or decision.get('root') != row.get('primaryId') or decision.get('root') != 'energy-environment'
            or decision.get('label') != '光伏' or not same_profile_proof(row.get('profileEvidence') or {}, decision)
            or entry['url'] != 'https://static.sse.com.cn/stock/disclosure/announcement/c/202412/688223_20241213_NIQU.pdf#page=41'
            or sha256(entry['title'].encode()).hexdigest() != entry['hash']):
        return False
    review = json.loads(Path(__file__).with_name('reviewed-archive-sectors.json').read_bytes()).get(key)
    if not review:
        return False
    label, capture, ref, pin = review
    return (pin == entry['sectorPin'] and label == decision['label'] and ref[2] in entry['title']
            and ref[0].partition('#')[0] == entry['url'].partition('#')[0]
            and any(p.get('provider') == 'qcc' and p.get('url') in (row.get('nameSources') or ())
                    and sector_review_key(key, entry['name'], entry['legal'], label, p, capture, ref) == pin
                    for p in decision['proof']))


def bound_public_statement(key,row,task,decision=None):
    return _check_statement(key,row,task,decision,public_statements().get(key))


def _check_statement(key,row,task,decision,entry):
    from business_queue import allowed
    if not entry or task.get('active') is not True or task.get('quarantinedClassifications'):
        return
    legal=entry['legal']
    company=task.get('company') or {}
    if (row.get('registeredName')!=legal or not LEGAL.fullmatch(legal)
            or company.get('registeredName') not in ('',None,legal)
            or row.get('name')!=entry['name'] or company.get('id')!=key
            or not row.get('primaryId') or not clean(entry['title'],True)
            or not HASH.fullmatch(entry['hash']) or not allowed(entry['url'])
            or entry.get('anchor') and entry['anchor'] not in (row.get('nameSources') or [])
            or any(obj.get(flag) for obj in (row,company) for flag in
                   ('redirect','namesakes','identityCandidates','identityWarning','legalCandidates'))):
        return
    result=task.get('result') or {}
    current=row.get('classification') or {}
    conflicted=any(x.get('status')=='identity_conflict' for x in (company,task,result,current))
    filing = bool(entry.get('filingHash'))
    if filing and (not conflicted or not reviewed_filing_matches(key,row,decision,entry)):
        return
    if conflicted:
        from profile_sources import direct_links
        checks=result.get('sourceAssessments') or []
        if (not entry.get('reviewInput') or not entry.get('reviewedAt')
                or task.get('status')!='identity_conflict' or not product_source_gap(task,row)
                or (not filing and entry['url'] not in direct_links(row)) or task.get('lastVerified')
                or task.get('profileHolds') or not checks or not result.get('reason')
                or current.get('reason')!=result['reason']
                or any(c.get('kind') not in ('third_party','unresolved') or c.get('companyId')!=key
                       for c in checks)
                or sha256(json.dumps(checks,sort_keys=True).encode()).hexdigest()!=entry.get('checks')
                or any(x.get('status')!='identity_conflict' or x.get('usingLastVerified')
                       or x.get('products') or x.get('evidence')
                       or x.get('inputFingerprint')!=entry['reviewInput']
                       or x.get('checkedAt')!=entry['reviewedAt'] for x in (current,result))):
            return
    projected=bool(entry.get('sectorPin')) and not filing
    if projected and not projected_sector_matches(key,row,task,decision,entry):
        return
    for x in (company,result,current):
        if (x.get('companyId')!=key or x.get('name')!=entry['name']
                or x.get('rootId')!=row['primaryId'] and not (projected and x.get('rootId')=='unknown')
                or x.get('status')=='source_conflict'
                or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')):
            return
    return {field:entry[field] for field in ('title','url','hash')}


def cached_issuer_review(key,row,task,state,sources,entry):
    # A taxonomy term and the full business sentence must be from the same page.
    from business_queue import issuer_line, issuer_statement_current
    code=entry['cachedTicker']
    check=state.get('issuerChecks',{}).get(key,{})
    fact=check.get('fact') or {}
    url=entry['url']
    terms=entry['terms']
    expected={url:(None,terms,entry['hash'])} if terms else {}
    if (not issuer_statement_current(key,row,state,dict(issuerCode=code))
            or check.get('code')!=code or check.get('identity')!=sha256(normalized_name(entry['legal']).encode()).hexdigest()
            or ISSUER.format(code)!=url or fact.get('url')!=url or fact.get('hash')!=entry['hash']
            or sources!=expected or fact.get('terms')!=terms or any(term not in entry['title'] for term in terms)
            or issuer_line(entry['title'])!=entry['title'] or task.get('profileHolds')
            or fact.get('businessCandidate',entry['title'])!=entry['title']
            or (row.get('subsector') or {}).get('url') not in (None,'',url)):
        return
    return bound_public_statement(key,row,task)


def retained_cached_exchange(k,row,task,state,sources,entry,prior,recheck):
    """An unbound exchange directory may never replace or originate issuer text."""
    from business_queue import issuer_review_current, issuer_line
    public=row.get('classification') or {}
    result=task.get('result') or {}
    co=task.get('company') or {}
    code=entry['cachedTicker']
    base='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'
    checks=result.get('sourceAssessments') or []
    check=state.get('issuerChecks',{}).get(k,{})
    fact=check.get('fact') or {}
    url=entry['url']
    title=entry['title']
    terms=entry['terms']
    if (not code.startswith('6') or not issuer_review_current(k,state,dict(issuerCode=code))
            or row.get('nameSources')!=[base+'?COMPANY_CODE='+code]
            or entry.get('anchor')!=row['nameSources'][0] or task.get('active') is not True
            or task.get('status')!='identity_conflict' or result.get('status')!='identity_conflict'
            or public.get('status')!='fetch_error' or not product_source_gap(task,row)
            or public.get('sourceAssessments') or task.get('lastVerified') or task.get('profileHolds')
            or task.get('quarantinedClassifications') or len(checks)!=1
            or checks[0].get('kind')!='regulatory' or checks[0].get('companyId')!=k
            or checks[0].get('url')!=base or checks[0].get('sourceUrl')!=base
            or not public.get('inputFingerprint') or public['inputFingerprint']!=result.get('inputFingerprint')
            or any(x.get('products') or x.get('evidence') or x.get('usingLastVerified')
                   or any((x.get('diagnostics') or {}).get('counts',{}).get(f)!=0
                          for f in ('ambiguousMatches','matchedProducts','boundPages','productStatements'))
                   for x in (public,result))
            or co.get('id')!=k or row.get('registeredName')!=entry['legal']
            or co.get('registeredName') not in (None,'',entry['legal']) or row['name']!=entry['name']
            or any(x.get('companyId')!=k or x.get('name')!=row['name'] or x.get('rootId')!=row.get('primaryId')
                   for x in (co,result,public))
            or any(x.get(f) for x in (row,co) for f in
                   ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))
            or check.get('code')!=code or check.get('identity')!=sha256(normalized_name(entry['legal']).encode()).hexdigest()
            or url!=ISSUER.format(code) or not terms or fact.get('terms')!=terms
            or fact.get('hash')!=entry['hash'] or fact.get('url')!=url
            or sources!={url:(None,terms,entry['hash'])} or any(t not in title for t in terms)
            or fact.get('businessCandidate',title)!=title or issuer_line(title)!=title
            or (row.get('subsector') or {}).get('url') not in (None,'',url)):
        return
    if recheck is not None:
        recheck.add(k)
    if (prior or {}).get(k)==dict(title=title,url=url):
        return dict(title=title,url=url,hash=entry['hash'])


@lru_cache(maxsize=1)
def reset_reviews():
    path = Path(__file__).with_name('business-reset-reviews.json')
    return json.loads(path.read_bytes()) if path.is_file() else {}


def reset_binding(key, row, task, state, sources, intro, digest):
    # Pin the old projection to both the refreshed source pool and the exact
    # legal identity. A change to the product queue cannot authorize new text.
    fields = ('name','registeredName','primaryId','classification','namesakes',
              'identityCandidates','legalCandidates','redirect','identityWarning','nameSources')
    data = [key, {f:row.get(f) for f in fields}, task.get('company'), task.get('result'),
            task.get('quarantinedClassifications'), task.get('lastVerified'),
            key in state['primaryReviewPending'], state.get('profileDecisions',{}).get(key),
            sources, state.get('issuerChecks',{}).get(key,{}).get('fact'),
            [review().get(key) for review in (introduction_reviews, disclosure_reviews,
                                             exchange_originals, public_statements)],
            intro, digest]
    return sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def retained_reset(key, row, task, state, sources, prior, recheck):
    pin = reset_reviews().get(key)
    if (not pin or task.get('active') is not True or task.get('profileHolds')
            or key in state.get('deferredPublication',{})
            or task.get('status')!='queued' or task.get('result',{}).get('status')!='queued'
            or (row.get('classification') or {}).get('companyId')!=key):
        return
    code = pin.get('code')
    if code:
        tickers = state.get('sourceDirectory',{}).get('tickers',{})
        if tickers.get(key)!=code or list(tickers.values()).count(code)!=1:
            return
    if recheck is not None:
        recheck.add(key)
    intro = (prior or {}).get(key)
    if (intro and intro.get('title') and intro.get('url') and HASH.fullmatch(pin['hash'])
            and reset_binding(key,row,task,state,sources,intro,pin['hash'])==pin['binding']):
        return dict(intro,hash=pin['hash'])


def retained_battery_statement(key,row,task,sources,prior,recheck):
    """Only preserve an already displayed issuer statement after rejecting certificate pages."""
    approved=public_statements().get(key,{})
    public=row.get('classification') or {}
    company=task.get('company',{})
    current=task.get('result') or {}
    quarantine=task.get('quarantinedClassifications') or []
    if (key!='3f4638e3fe20c5366b291739' or sources or task.get('active') is not True
            or task.get('status')!='evidence_gap' or current.get('status')!='evidence_gap'
            or task.get('lastVerified') or public.get('status') not in ('fetch_error','evidence_gap')
            or len(quarantine)!=1 or quarantine[0].get('sourceField')!='lastVerified'
            or quarantine[0].get('fingerprint')!='eaf44fdeea7735f3dc589dbd4574f2b31108488cf10bc301df036441911fe220'
            or {i:v.get('reason') for i,v in task.get('profileHolds',{}).items()}!={
                'f7e64a48a589e5b4':'category_heading','e3031fc2900c1eba':'category_heading',
                'fbae93a0b9027f84':'certification_not_product','53d52262e1dd0b5e':'certification_not_product',
                'f43d9e5a104a9687':'certification_not_product'}
            or not approved or row.get('registeredName')!=approved['legal'] or row.get('name')!=approved['name']
            or company.get('id')!=key or company.get('registeredName') not in ('',None,approved['legal'])
            or approved['anchor'] not in row.get('nameSources',[]) or approved['hash']!=reset_reviews().get(key,{}).get('hash')
            or row.get('primaryId')!='energy-environment'
            or any(x.get(f) for x in (company,row) for f in ('redirect','namesakes','identityWarning','identityCandidates','legalCandidates'))
            or any(x.get('companyId')!=key or x.get('name')!=approved['name'] or x.get('products')
                   or x.get('rootId')!=row['primaryId'] or x.get('usingLastVerified')
                   or x.get('diagnostics',{}).get('counts',{}).get('ambiguousMatches') for x in (company,current,public))):
        return
    if recheck is not None:
        recheck.add(key)
    intro={f:approved[f] for f in ('title','url')}
    if (prior or {}).get(key)==intro:
        return dict(intro,hash=approved['hash'])


def reviewed_pair_matches(key, row, state, sources, entry):
    """Accept only the two original directory records reviewed together."""
    from profile_sources import direct_links
    pin=entry.get('directoryPair')
    if not pin or len(sources)!=2 or entry.get('url') not in sources:
        return False
    if set(direct_links(row))!=set(sources):
        return False
    if not any(candidate_url.startswith('https://m.pedaily.cn/vc/company/') for candidate_url in sources):
        return False
    if not entry['url'].startswith('https://pitchhub.36kr.com/project/'):
        return False
    records={}
    for field in ('profileChecks','subsectorChecks'):
        for url in sources:
            item=state.get(field,{}).get(url)
            if item is None:
                continue
            fact=item.get('fact') or {}
            if (item.get('id')!=key or item.get('legal')!=entry['legal']
                    or fact.get('provider')!='direct' or fact.get('brand')!=entry['name']
                    or not fact.get('headline') or fact.get('source')!=url or fact.get('url')!=url
                    or sources[url]!=(fact['headline'],fact.get('objects',[]),fact.get('row'))
                    or not HASH.fullmatch(fact.get('row',''))):
                return False
            records[url]=fact
    return (set(records)==set(sources) and sha256(json.dumps(records,sort_keys=True,
            ensure_ascii=False).encode()).hexdigest()==pin and sha256(entry['title'].encode()).hexdigest()==entry['hash'])


# Exact previously published issuer statements. A generic exchange listing
# is not a product source and cannot authorize a replacement statement.
_EXCHANGE_PRIOR={
    '2eb0aebc816abf6962991a76':('688787','caca25d99db8d92e64580a9b98492772b7483f2b24dc8cce108870aa8df2e793','f9a26432e8500ca351a4f6b2758361746b15b0a4a297f1210b1396e1e365a022'),
    '91af828d1ae18dbea5a15e16':('688218','9aaa112b12d7c080c8b40113ae35cc67d50bd0a8fb5bbf121fafa3f6681cb1f1','2844d058857ed5434921fdc02ea98cee3481f3af0b6170e5ba43e5d542d6ef6d'),
}


def retained_listing(k,row,task,state,prior,recheck):
    code,digest,binding=_EXCHANGE_PRIOR[k]
    tickers=state.get('sourceDirectory',{}).get('tickers',{})
    anchor='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
    result=task.get('result') or {}
    public=row.get('classification') or {}
    company=task.get('company') or {}
    if (tickers.get(k)!=code or list(tickers.values()).count(code)!=1
            or row.get('nameSources')!=[anchor] or task.get('active') is not True
            or task.get('status')!='identity_conflict' or not product_source_gap(task,row)
            or any(task.get(f) for f in ('profileHolds','lastVerified','quarantinedClassifications'))
            or any(obj.get(f) for obj in (row,company) for f in
                   ('namesakes','identityCandidates','legalCandidates','identityWarning','redirect'))
            or company.get('registeredName') not in (None,'',row.get('registeredName'))
            or company.get('id')!=k or public.get('status') not in ('queued','identity_conflict')
            or any(o.get('companyId')!=k or o.get('name')!=row['name'] for o in (company,result,public))
            or any(o.get('products') or o.get('evidence') or
                   (o.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches') for o in (result,public))
            or [a.get('kind') for a in result.get('sourceAssessments',[])]!=['regulatory']):
        return
    fact=state.get('businessQueue',{}).get('facts',{}).get(k) or {}
    if code=='688787':
        if fact or reset_reviews().get(k,{}).get('hash')!=digest:
            return
    elif (fact.get('hash')!=digest or fact.get('issuerCode')!=code or fact.get('method')!='issuer'
          or fact.get('id')!=k or fact.get('name')!=row['name']):
        return
    if recheck is not None:
        recheck.add(k)
    intro=(prior or {}).get(k)
    payload=[k,row['name'],row.get('registeredName'),intro]
    if (intro and intro.get('url')==ISSUER.format(code)
            and (not fact or (fact.get('url'),fact.get('text'))==(intro['url'],intro.get('title')))
            and sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()==binding):
        return dict(intro,hash=digest)


# Each digest binds the reviewed original, frozen public product row and exact
# conflicting scan. It authorizes no change to either classification or product.
_ORIGINAL_REVIEWS = {
    'a200894486ac48abf8cb1663': 'a42a8b69958d0a0d8077c579d51c728157804c9da44fa86e10977928fd99bd8a',
    '04e4e3c328ac9c4a67cfb7e6': '745a6e29c964fec5bcc2dab06f87903bb7d5ee317b46dd4d138b09db3d15182d',
    'a75628bc9d6d12bf6e6e3a0e': 'f727b7b644bae296faf8d7e22615574fe19d3170492d78e56a2add175cf236d0',
    'b0bfb10d69e6480cbabb6a7b': 'a24c908a8a0e3759d7c187f9959eb910530503385c8195a8f4e211bb989b6d1c',
}


def original_digest(key, entry, public, task):
    payload = [key, entry, public, task['company'], task['result']]
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def original_hold(key,state):
    """Only the exact product-only change in 2237 can reuse its old public intro.
    Keep the deferred classification and its historical dependency intact.
    """
    from history_queue import digest
    ledger=state.get('deferredPublication',{})
    if key not in ledger:
        return False
    return not (key=='a75628bc9d6d12bf6e6e3a0e' and
                digest(ledger[key])=='374053d27e441c65397e17ec71d0103c5c6c0c0f2b01e1bc8e9be2fa630ffe4c')


def retained_public_original(key, row, task, state, sources, prior, recheck):
    """Recover only an identical accepted title after product isolation."""
    from business_queue import allowed, issuer_line, issuer_review_current
    from urllib.parse import urlsplit
    entry = public_statements().get(key)
    company = task.get('company') or {}
    result = task.get('result') or {}
    public = row.get('classification') or {}
    flags = ('identityWarning', 'redirect', 'legalCandidates', 'identityCandidates', 'namesakes')
    if (not entry or key not in _ORIGINAL_REVIEWS or original_hold(key,state)
            or task.get('active') is not True or task.get('profileHolds') or task.get('quarantinedClassifications')
            or public.get('status') != 'queued' or not public.get('checkedAt')
            or public.get('products') or public.get('evidence') or public.get('usingLastVerified')
            or not LEGAL.fullmatch(entry['legal']) or not allowed(entry['url']) or not clean(entry['title'], True)
            or row.get('registeredName') != entry['legal'] or row.get('name') != entry['name']
            or row.get('primaryId') in (None, '', 'unknown') or company.get('id') != key
            or any(obj.get(f) for obj in (row, task, company, public, result) for f in flags)
            or any(obj.get('id', key) != key or obj.get('companyId', key) != key
                   or obj.get('registeredName') not in (None, '', entry['legal']) for obj in (row, task, company, public, result))
            or any(obj.get('companyId') != key or obj.get('name') != entry['name']
                   or obj.get('rootId') != row['primaryId']
                   or (obj.get('diagnostics') or {}).get('counts', {}).get('ambiguousMatches')
                   for obj in (company, public, result))
            or original_digest(key, entry, public, task) != _ORIGINAL_REVIEWS[key]):
        return
    checks = result.get('sourceAssessments') or []
    if (not checks or task.get('status') != result.get('status')
            or any(c.get('companyId') != key or c.get('method') != 'copyright' for c in checks)):
        return
    if task['status'] == 'identity_conflict':
        if (task.get('lastVerified') or result.get('products') or result.get('evidence')
                or len(checks) != 1 or checks[0].get('kind') != 'third_party'):
            return
    elif (task['status'] != 'multi_business' or not result.get('products')
          or task.get('lastVerified') != result or any(c.get('kind') != 'official' for c in checks)
          or not bound_public_statement(key, row, task)):
        return
    url, title, digest = entry['url'], entry['title'], entry['hash']
    if 'cachedTicker' in entry:
        code, terms = entry['cachedTicker'], entry['terms']
        check = state.get('issuerChecks', {}).get(key, {})
        fact = check.get('fact') or {}
        if (key in state.get('primaryReviewPending', ()) or not issuer_review_current(key, state, dict(issuerCode=code))
                or row.get('nameSources') != [entry['anchor']] or check.get('code') != code
                or check.get('identity') != sha256(normalized_name(entry['legal']).encode()).hexdigest()
                or url != ISSUER.format(code) or fact.get('hash') != digest or fact.get('url') != url
                or not terms or fact.get('terms') != terms or sources != {url: (None, terms, digest)}
                or any(t not in title for t in terms) or fact.get('businessCandidate', title) != title
                or issuer_line(title) != title or (row.get('subsector') or {}).get('url') not in (None, '', url)):
            return
    elif (sources or not all(HASH.fullmatch(entry.get(f, '')) for f in ('originalHash', 'rawHash'))
          or sha256(title.encode()).hexdigest() != digest
          or any(urlsplit(c['url']).netloc != urlsplit(url).netloc for c in checks)):
        return
    if recheck is not None:
        recheck.add(key)
    if (prior or {}).get(key) == dict(title=title, url=url):
        return dict(title=title, url=url, hash=digest)


def evidence(state, rows, prior=None, *, recheck=None, isolated=None):
    if isolated is None:
        isolated = isolated_issuers(rows, {})
    # Compare a source binding with today's company, not with an old display alias.
    names = {k:r.get('registeredName') or r['name'] for k,r in rows.items()}
    repeated = Counter(normalized_name(n) for n in names.values())
    pool = defaultdict(dict)
    for field in ('subsectorChecks','profileChecks'):
        for url,d in state[field].items():
            k, fact = d.get('id'), d.get('fact') or {}
            if (k not in names or names[k] != d.get('legal') or url != fact.get('url')
                    or not PROFILE.fullmatch(url) or not HASH.fullmatch(fact.get('row',''))):
                continue
            if fact.get('headline') or fact.get('objects'):
                pool[k][url] = (fact.get('headline'), fact.get('objects',[]), fact['row'])
    for k,d in state['issuerChecks'].items():
        fact = d.get('fact') or {}
        code = str(d.get('code',''))
        if (k in names and fact.get('terms') and re.fullmatch('[036][0-9]{5}',code)
                and fact.get('url') == ISSUER.format(code) and HASH.fullmatch(fact.get('hash',''))
                and d.get('identity') == sha256(normalized_name(names[k]).encode()).hexdigest()):
            pool[k][fact['url']] = (None, fact['terms'], fact['hash'])
    from business_queue import valid_fact, research, issuer_review_current, issuer_statement_current
    statements={}
    for k,entry in state.get('businessQueue',{}).get('facts',{}).items():
        if k not in rows or not valid_fact(k,rows[k],entry):
            continue
        if entry['method']=='reviewed' and not issuer_review_current(k,state):
            continue
        if entry['method']=='issuer' and not issuer_statement_current(k,rows[k],state,entry):
            continue
        if entry['method']=='research' and research(rows[k])!=(entry['text'],entry['url']):
            continue
        statements[k]=entry
        pool.setdefault(k,{})
    import business_claims
    for key in (business_claims.reviews().keys() | paired_reviews().keys() | original_reviews().keys() | public_statements().keys() | exchange_originals().keys() | _EXCHANGE_PRIOR.keys()) & rows.keys():
        if key not in pool and not original_hold(key,state):
            pool[key]={}
    pending = set(state['primaryReviewPending'])
    for k, sources in pool.items():
        row = rows[k]
        task = state['companies'].get(k,{})
        # Research or an explicit reviewed source has already passed the
        # identity and source checks above, independent of product evidence.
        statement_match = statements.get(k,{}).get('method') in ('research','reviewed') and not sources
        product_gap = product_source_gap(task,row,confirmed_research=statement_match,
                                         key=k,decision=state.get('profileDecisions',{}).get(k))
        public=row.get('classification') or {}
        same_gap=(product_gap and public.get('reason')==task['result'].get('reason')
                  and not (public.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                  and not public.get('products'))
        if (k in _EXCHANGE_PRIOR and not sources and k not in statements and k not in pending
                and k not in isolated and k not in state.get('deferredPublication',{})
                and repeated[normalized_name(names[k])]==1):
            saved=retained_listing(k,row,task,state,prior,recheck)
            if saved:
                yield k,'retained',saved
                continue
        if (k=='3f4638e3fe20c5366b291739' and k not in isolated and k not in pending
                and k not in statements and k not in state.get('deferredPublication',{})
                and repeated[normalized_name(names[k])]==1):
            saved=retained_battery_statement(k,row,task,sources,prior,recheck)
            if saved:
                yield k,'retained',saved
                continue
        if (k in ('3680eac948582ce1b22f2608','158eb1dee154ba6eb0957123')
                and k not in isolated and k not in statements and k not in state.get('deferredPublication',{})
                and repeated[normalized_name(names[k])]==1):
            saved=retained_h12(k,row,task,state,sources,prior,recheck)
            if saved:
                yield k,'retained',saved
                continue
        if (k not in isolated and k not in statements and repeated[normalized_name(names[k])]==1
                and task.get('status')=='queued'):
            retained=retained_reset(k,row,task,state,sources,prior,recheck)
            if retained:
                yield k,'retained',retained
                continue
        if (k in ('d9a3671499c02c370ed519d7','a390da8d7c62a29a709f3717') and k not in isolated and k not in pending
                and k not in statements and repeated[normalized_name(names[k])]==1
                and (same_gap or (k=='a390da8d7c62a29a709f3717' and public.get('status')=='queued'))):
            saved=pinned_existing_intro(k,row,task,sources,state,prior,recheck)
            if saved:
                yield k,'retained',saved
                continue
        if (k in _ORIGINAL_REVIEWS and k not in isolated and k not in statements
                and repeated[normalized_name(names[k])] == 1):
            saved = retained_public_original(k, row, task, state, sources, prior, recheck)
            if saved:
                yield k, 'retained', saved
                continue
        if (k in isolated or row.get('namesakes') or row.get('legalCandidates') or repeated[normalized_name(names[k])] > 1
                or (task.get('status') == 'identity_conflict' and not product_gap)
                or task.get('active') is False):
            yield k,'identity',None
            continue
        if (k in business_claims.reviews() and not sources and k not in statements and k not in pending
                and k not in state.get('deferredPublication',{})):
            reviewed_claim = business_claims.statement(k,row,task,state.get('sourceDirectory',{}).get('tickers',{}),
                                                       business_claims.reviews()[k])
            if reviewed_claim:
                yield k,'headline',reviewed_claim
                continue
        if (k in paired_reviews() and k not in statements and k not in pending
                and k not in state.get('deferredPublication',{})):
            supported = paired_statement(k,state,row,sources)
            if supported:
                yield k,'headline',supported
                continue
        if (k in original_reviews() and not sources and k not in statements and k not in pending
                and k not in state.get('deferredPublication',{})):
            original = original_statement(k, row, task)
            if original:
                yield k,'headline',original
                continue
        reviewed=public_statements().get(k,{})
        if reviewed.get('cachedTicker'):
            if k not in statements and k not in pending and k not in state.get('deferredPublication',{}):
                verified=cached_issuer_review(k,row,task,state,sources,reviewed)
                if verified:
                    yield k,'headline',verified
                    continue
                saved=retained_cached_exchange(k,row,task,state,sources,reviewed,prior,recheck)
                if saved:
                    yield k,'retained',saved
                    continue
        elif ((reviewed_pair_matches(k,row,state,sources,reviewed) if reviewed.get('directoryPair') else not sources)
                and k not in statements and k not in pending
                and k not in state.get('deferredPublication',{}) and (k in public_statements() or k in exchange_originals())):
            verified=(exchange_original(k,row,task,state) if k in exchange_originals()
                      else bound_public_statement(k,row,task,state.get('profileDecisions',{}).get(k)))
            ticker=public_statements().get(k,{}).get('ticker')
            if ticker:
                codes=state.get('sourceDirectory',{}).get('tickers',{})
                if (codes.get(k)!=ticker or list(codes.values()).count(ticker)!=1
                        or not verified or verified['url']!=ISSUER.format(ticker)
                        or task.get('profileHolds') or k in state.get('issuerChecks',{})):
                    verified=None
            if verified:
                yield k,'headline',verified
                continue
        decision=state.get('profileDecisions',{}).get(k,{})
        # A queued product recheck leaves independently bound issuer terms intact.
        issuer_recheck = (
            task.get('status') == task.get('result', {}).get('status') == 'queued'
            and public.get('status') == 'identity_conflict' and public.get('companyId') == k
            and public.get('name') == row['name'] and LEGAL.fullmatch(names[k])
            and task.get('active') is True and not task['result'].get('products')
            and task['result'].get('companyId') == k
            and task['company'].get('id') == task['company'].get('companyId') == k
            and product_source_gap(dict(task, result=public), row)
            and not (task['result'].get('diagnostics') or {}).get('counts', {}).get('ambiguousMatches')
        )
        if issuer_recheck and k not in pending and k in state['issuerChecks']:
            url = ISSUER.format(state['issuerChecks'][k].get('code'))
            if url in sources:
                sources = {url: sources[url]}
                same_gap = True
        if k in pending and k not in statements and k not in isolated:
            saved=(retained_profile_transition(k,row,task,state,sources,prior,recheck)
                   or retain_directory_title(k,row,task,state,sources,prior,recheck))
            if saved:
                yield k,'retained',saved
                continue
        if k in _RECHECK_INTROS and k not in statements and (public.get('status')=='identity_conflict' or k in pending):
            saved=retained_scan_intro(k,row,task,sources,prior,recheck)
            if saved:
                yield k,'retained',saved
                continue
        if (public.get('status')=='identity_conflict' and not same_gap
                and not held_product_headline(k,row,task,sources)
                and not requeued_gap(k,row,task,sources,decision)):
            if k not in pending and k not in statements and k in DEFERRED_HEADLINES:
                frozen = deferred_headline(k, row, task, sources, state, prior, recheck)
                if frozen:
                    yield k, 'retained', frozen
                    continue
            if k not in pending and (product_recheck(k, row, task) or
                                     requeued_display_name(k,row,task,sources,decision)):
                if recheck is not None:
                    recheck.add(k)
                accepted=(prior or {}).get(k) or {}
                url,title=accepted.get('url'),accepted.get('title')
                # Pool admission checked the current legal name, ID, URL and source hash.
                if (url in sources and PROFILE.fullmatch(url) and clean(title,True)
                        and title==sources[url][0]):
                    terms=[t for t in accepted.get('terms',[]) if clean(t) and t in sources[url][1]]
                    yield k,'retained',dict(title=title,url=url,terms=terms,hash=sources[url][2])
                    continue
            yield k,'identity',None
            continue
        # A named issuer's own statement does not approve or depend on a taxonomy path.
        if k in statements and not sources:
            fact=statements[k]
            yield k,'headline',dict(title=fact['text'],url=fact['url'],hash=fact['hash'])
            continue
        if k in pending and not (
                task.get('status') in ('verified','multi_business')
                and task.get('status')==task.get('result',{}).get('status')
                and bound_headline(k,row,task,sources)):
            if k not in statements and k not in isolated:
                approved=independent_heading(k,row,state,sources)
                if approved:
                    yield k,'headline',approved
                    continue
            if k in QUEUED_INTROS and k not in statements and k not in isolated:
                saved=retained_queued_intro(k,row,task,sources,state,prior,recheck)
                if saved:
                    yield k,'retained',saved
                    continue
            if pending_profile_recheck(k, row, task, sources):
                if task.get('status')=='evidence_gap':
                    approved=(reviewed_introduction(k,row,state,sources)
                              or unchanged_legal_intro(k,row,state,sources))
                    if approved and k not in statements:
                        if recheck is not None:
                            recheck.add(k)
                        if (prior or {}).get(k)==dict(title=approved['title'],url=approved['url']):
                            yield k,'retained',approved
                            continue
                    yield k,'pending',None
                    continue
                if recheck is not None:
                    recheck.add(k)
                previous = (prior or {}).get(k) or {}
                url, title = previous.get('url'), previous.get('title')
                if (url in sources and PROFILE.fullmatch(url) and clean(title, True)
                        and title == sources[url][0]):
                    yield k, 'retained', dict(title=title, url=url, hash=sources[url][2])
                    continue
                # A new directory source must not displace an accepted official statement.
                # The queue's valid_fact check already bound this record to the current ID and legal name.
                fact = statements.get(k)
                if accepted_official_statement(k, names[k], task, fact, previous):
                    yield k, 'retained', dict(title=title, url=url, hash=fact['hash'])
                    continue
                if not previous and not fact:
                    approved=reviewed_introduction(k,row,state,sources)
                    if approved:
                        yield k,'headline',approved
                        continue
            yield k,'pending',None
            continue
        headlines = {h for h,_,_ in sources.values() if clean(h, True)}
        if not headlines and len(sources)==1 and k not in statements:
            url,(title,_,digest)=next(iter(sources.items()))
            if PROFILE.fullmatch(url) and UNAVAILABLE.search(title or ''):
                replacement=reviewed_body(k,row,state,url,title,digest)
                if replacement:
                    yield k,'headline',replacement
                    continue
                # Preserve only the site's exact previous pair while the owner
                # or body is under review. A failed response is never new proof.
                if recheck is not None:
                    recheck.add(k)
                previous=(prior or {}).get(k) or {}
                if (previous.get('url')==url and previous.get('title')==title
                        and LEGAL.fullmatch(names[k]) and not row.get('identityCandidates')):
                    yield k,'retained',dict(title=title,url=url,hash=digest,terms=previous.get('terms',[]))
                else:
                    yield k,'fragment',None
                continue
        if (not headlines and k not in statements and k not in issuer_reviews()
                and k in disclosure_reviews()):
            summary=reviewed_disclosure(k,row,state,sources)
            old=(prior or {}).get(k) or {}
            if summary and (not old.get('title') or (old['title'],old.get('url'))==(summary['title'],summary['url'])):
                yield k,'headline',summary
                continue
            if not summary and task.get('status')=='verified':
                saved=reviewed_disclosure(k,row,state,sources,retaining=True)
                if saved:
                    if recheck is not None:
                        recheck.add(k)
                    if (old.get('title'),old.get('url'))==(saved['title'],saved['url']):
                        yield k,'retained',saved
                        continue
        if not headlines and k not in statements and k in product_statements():
            reviewed_product = product_statement(k, row, state, sources)
            if reviewed_product:
                yield k, 'headline', reviewed_product
                continue
        if not headlines and k not in statements and k in approved_issuer_fields():
            field = complete_issuer_field(k, row, state, sources)
            previous = (prior or {}).get(k, {})
            if field and (not previous.get('title') or
                          (previous['title'], previous.get('url')) == (field['title'], field['url'])):
                yield k, 'headline', field
                continue
        if not headlines and k not in statements and k in issuer_reviews():
            expansion=reviewed_issuer(k,row,state,sources)
            if expansion:
                yield k,'headline',expansion
                continue
            previous = retained_issuer(k, row, state, sources, prior, recheck)
            if previous:
                yield k,'retained',previous
                continue
        # Keywords alone must not displace an independently verified statement.
        # Keep the accepted text and URL together, without borrowing other terms.
        fact = statements.get(k)
        if (not headlines and fact and k not in pending and not row.get('identityCandidates')
                and task.get('status') != 'identity_conflict' and public.get('status') != 'identity_conflict'
                and statement_matches_sources(k, names[k], task, fact, sources)):
            if recheck is not None:
                recheck.add(k)
            accepted = (prior or {}).get(k) or {}
            if accepted.get('title') == fact['text'] and accepted.get('url') == fact['url']:
                yield k,'retained',dict(title=fact['text'], url=fact['url'], hash=fact['hash'])
                continue
        if len(headlines) > 1:
            # A second description cannot revoke the first by wording alone.
            # Recheck the legal identity, active source and exact prior text.
            previous = (prior or {}).get(k) or {}
            url, title = previous.get('url'), previous.get('title')
            if (title in headlines and url in sources and PROFILE.fullmatch(url)
                    and sources[url][0] == title and LEGAL.fullmatch(names[k])):
                yield k,'retained',dict(title=title,url=url,hash=sources[url][2])
                continue
            yield k,'conflict',None
            continue
        options = []
        for url,(h,terms,digest) in sources.items():
            title = h if h in headlines else ''
            terms = list(dict.fromkeys(t for t in terms if clean(t) and t not in title
                                       and (not title or (4 <= len(t) <= 14 and '的' not in t))))[:5]
            if title or terms:
                options.append((bool(title),len(terms),url,title,terms,digest))
        if not options:
            yield k,'fragment',None
            continue
        _,_,url,title,terms,digest = max(options)
        yield k,'headline' if title else 'terms',dict(title=title,terms=terms,url=url,hash=digest)


def relations(institutions):
    result, ambiguous = {}, set()
    for href, row in institutions.items():
        edges = [e for e in row.get('relatedInstitutions',[]) if e[3]=='管理或品牌关系']
        if not edges:
            continue
        if len(edges)!=1:
            ambiguous.add(href)
            continue
        name, target, source, _ = edges[0]
        other = institutions.get(target) or {}
        if (name and source and ID.fullmatch(target) and name==other.get('name') and href!=target
                and [row['name'],href,source,'关联投资主体'] in other.get('relatedInstitutions',[])):
            result[href] = [row['name'], name, target]
        else:
            ambiguous.add(href)
    return result, ambiguous


def write(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))


def mark_review(info, retained):
    """Preserve the accepted source pair, but never present its error as a claim."""
    info.pop('introUnderReview', None)
    title = (info.get('intro') or {}).get('title')
    if retained and title and UNAVAILABLE.search(title):
        info['introUnderReview'] = True
        return True
    return False


# Original introductions confirmed on Pages 52317961322 before the product batch.
ACCEPTED_FILING_PINS = {'f5bde6197e84e3c9e80518ec': '436f91ea0060e355101b54d347e79e00cc6d84a21af620df790367c6c6fb13f5', '1ff99b4374c58176bd9735bb': 'e5c2f36eb5b2d73bb273335d9e3257c73a2dde92eac4035dee70eb25e54ce437'}


def restore_filing_context(records,rows,state,recheck):
    """Keep the accepted company-wide description ahead of a narrower product quote."""
    changed=defaultdict(set)
    for k in ACCEPTED_FILING_PINS.keys() & recheck:
        row=rows[k]
        spec=disclosure_reviews().get(k)
        if not spec or spec[-1]!=ACCEPTED_FILING_PINS[k]:
            continue
        legal,code,url,digest,page,term,title,pin=spec
        fact=state['issuerChecks'][k]['fact']
        if not reviewed_disclosure(k,row,state,{fact['url']:(None,fact['terms'],fact['hash'])},retaining=True):
            continue
        business=(((row.get('research') or {}).get('fields') or {}).get('business') or [])
        product=row['classification']['products'][0]
        if (len(business)!=1 or not product.get('id') or business[0].get('classificationProductId')!=product['id']
                or business[0].get('sources')!=[url] or business[0].get('text')!=product.get('description')
                or business[0].get('usingLastVerified') or business[0].get('classificationStatus')!='verified'):
            continue
        business.insert(0,dict(business[0],text=title,kind='半年报主营'))
        changed[k[:2]].add(k)
    for prefix,keys in changed.items():
        path=records/('company-'+prefix+'.json')
        shard=json.loads(path.read_bytes())
        for k in keys:
            shard[k]=rows[k]
        write(path,shard)


def project(records, state, audit=None, *, prior=None):
    def read(name):
        return json.loads((records/(name+'.json')).read_bytes())
    def gather(kind):
        for f in sorted(records.glob(kind+'-??.json')):
            for k,r in read(f.stem).items():
                if not r.get('redirect'):
                    yield k,r
    rows = dict(gather('company'))
    inst = {'institution.html?id='+k:{f:r[f] for f in ('name','relatedInstitutions') if f in r}
            for k,r in gather('institution')}
    brands, uncertain = relations(inst)
    by_name = {n:b for n,b,t in brands.values()}
    if len(rows)!=read('manifest')['companies'] or not brands:
        raise ValueError('Incomplete release')
    briefs = read('answer-briefs')
    profiles = read('financing-profiles') if (records/'financing-profiles.json').exists() else {}
    isolated = isolated_issuers(rows, profiles)
    recheck = set()
    candidates = {k:(reason,obj) for k,reason,obj in evidence(state,rows,recheck=recheck,isolated=isolated)}
    restore_filing_context(records,rows,state,recheck)
    conflicts = {k for k,(reason,_) in candidates.items() if reason=='conflict'}
    retained = []
    needed = {k for k in conflicts | recheck if not existing_business(rows[k], briefs.get(k) or {})}
    if needed and prior is not None:
        approved = prior(needed)
        if approved:
            for k,reason,obj in evidence(state,rows,approved,isolated=isolated):
                if reason=='retained' and k in needed:
                    candidates[k] = ('headline',obj)
                    retained.append(k)
    retained_keys = set(retained)
    quarantined = []
    status = Counter()
    from business_queue import cohort
    baseline, progress = cohort(), Counter()
    details, seen, funds, multi, events, companies = {}, set(), set(), set(), set(), set()
    for f in sorted(records.glob('company-overview-??.json')):
        data = read(f.stem)
        for k,info in data.items():
            row = rows[k]
            seen.add(k)
            info.pop('intro',None)
            info.pop('brands',None)
            reason,obj = candidates.get(k,('missing',None))
            if existing_business(row, briefs.get(k) or {}):
                reason = 'existing'
            elif obj:
                info['intro'] = {a:v for a,v in obj.items() if a!='hash' and v}
            if mark_review(info, k in retained_keys):
                quarantined.append(k)
            status[reason]+=1
            if k in baseline:
                progress[reason]+=1
            mapped = {}
            financing = set(info['events'])
            for deal,_,_,_,parties,*_ in row['events']:
                for name,href in parties:
                    included = deal.partition('=')[2] in financing
                    if href in uncertain and included:
                        multi.add(href)
                    if href not in brands or name!=brands[href][0]:
                        continue
                    mapped[href] = brands[href]
                    if included:
                        funds.add(href)
                        companies.add(k)
                        events.add(deal)
            if mapped:
                info['brands'] = mapped
            for p in info.get('peers',[]):
                for field in ('common','investors'):
                    p[field] = list(dict.fromkeys(by_name.get(n,n) for n in p[field]))
            if audit:
                details[k] = dict(name=row['name'],status=reason,source=obj,brands=mapped)
        write(f,data)
    if set(rows)!=seen:
        raise ValueError('Missing company projections')
    summary = dict(companies=len(rows), matched=len(candidates), status=dict(status),
                   introduced=status['headline']+status['terms'], funds=len(funds),
                   brandCompanies=len(companies), events=len(events), ambiguous=len(multi))
    progress['inactive']=len(baseline-seen)
    summary['headlineReview'] = dict(conflicts=len(conflicts),retained=sorted(retained),
                                     quarantined=sorted(quarantined))
    summary['businessQueue']=dict(total=len(baseline),covered=sum(progress[k] for k in ('headline','terms','existing')),
                                  status=dict(progress),checkpoint=state.get('businessQueue',{}).get('report',{}).get('run'))
    if audit:
        write(audit,dict(summary=summary,items=details))
    write(records/'institution-brands.json',brands)
    write(records/'company-coverage.json',dict(summary,run=os.getenv('GITHUB_RUN_ID','local')))
    return summary


if __name__=='__main__':
    base = Path('public/records')
    def prior(keys):
        if os.getenv('GITHUB_ACTIONS')=='true':
            from publication_guard import live
            tag = os.environ['GITHUB_RUN_ID']+'-intro'
            return accepted_intros(keys,lambda name: live(name,tag))
        if os.getenv('ACCOUNT')=='offline' and Path('approved-intros.json').exists():
            return json.loads(Path('approved-intros.json').read_bytes())
        return {}
    result = project(base,json.loads(Path(sys.argv[1]).read_bytes()),
                     Path(sys.argv[2]) if len(sys.argv)>2 else None,prior=prior)
    print(json.dumps(result,ensure_ascii=False))
    if not result['introduced'] or not result['funds']:
        raise SystemExit('Missing business or fund evidence')
