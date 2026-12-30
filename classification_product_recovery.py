"""Offline candidates only. Never updates grades or fetches URLs.
Use classification_review_batch.prepare on original URLs before publication.
"""
import hashlib
import re
import unicodedata
from urllib.parse import urlsplit
import classification_worker as cw
import company_classification as cc
import classification_rules as cr

CONFLICT = ('namesakes','identityCandidates','identityWarning','redirect','legalCandidates')
BAD = re.compile('未研发|并非|并未|非本公司|合作伙伴|引进|代理销售|第三方|客户产品|停止销售|已停产|尚未|拟研发|ignore previous|忽略以上',re.I)
SOFTWARE = re.compile(r'(?P<type>[\u4e00-\u9fff]{0,10}(?P<dir>数据库|数据治理|云安全)(?:软件|资源池|平台|系统))(?:(?:——|[-—:：])| +|[(])(?P<model>[A-Za-z][A-Za-z0-9.-]{1,22}(?: [A-Z0-9-]{2,10})?)\)?')

KIT=re.compile(r'[A-Z][A-Z0-9-]{2,20}自动驾驶开发套件')

def owned(c,url,page):
    if not c.get('registeredName') or not c.get('name') or any(c.get(k) for k in CONFLICT):
        return False
    if not page or page.get('error') or page.get('finalUrl')!=url or not url.startswith('https://'):
        return False
    text=page.get('text','')
    if not text or hashlib.sha256(text.encode()).hexdigest()!=page.get('contentHash'):
        return False
    o=cw.source_ownership(c,page,url)
    return (o['kind']=='official' and cc._legal_binding(page,c)
            and cc._official_kind(c,page,url,{url:page},o.get('ownerQuote','')))

def compact(s):
    return ' '.join(unicodedata.normalize('NFKC',s).split())

def detail_targets(c,originals,blocked=()):
    """Bounded suggestions. A link is never itself a product claim."""
    out={}
    for u,x in originals.items():
        if not owned(c,u,x):
            continue
        host=urlsplit(u).hostname
        if not host or host in blocked or not re.fullmatch('[a-z0-9.-]+[.][a-z]{2,}',host):
            continue
        for link in x.get('links',()):
            if not isinstance(link,dict):
                continue
            v=link.get('url','').split('#')[0]
            if v in originals or not v.startswith('https://'+host+'/'):
                continue
            if (KIT.fullmatch(compact(link.get('text',''))) and
                    re.fullmatch(r'/[Pp]roduct/info_itemid_[0-9]+[.]html',urlsplit(v).path)
                    and not urlsplit(v).query):
                out[v]=None
                continue
            if not re.fullmatch(r'/(?:web/)?products?/[a-zA-Z0-9_-]+(?:/info)?(?:[?]p=[0-9]+)?',v.split(host,1)[1]):
                continue
            if SOFTWARE.fullmatch(compact(link.get('text',''))):
                out[v]=None
    return list(out)[:2]

def claims(c,url,text):
    company=re.escape(c['name'])
    lines=[compact(s) for s in text.splitlines() if s.strip()]
    for j,line in enumerate(lines):
        if BAD.search(line):
            continue
        m=re.fullmatch(company+r'(?:首款|第[一二三]个|自研的?)(基因治疗)药物([A-Z]{2,9}-?\d{1,6}[A-Z]?)正式进入[^。]{2,25}阶段。',line)
        if m:
            yield m[1],m[2],line
        if re.search('产品简介|产品介绍',' '.join(lines[max(0,j-2):j+1])):
            m=re.search(r'\(([\u4e00-\u9fff]{2,16}(?:胶囊|口服液|片|注射液))\)是'+company+r'[^。]{0,45}自主(?:开发|研发)的[^。]*。([^。]{15,130}。)',line)
            if m and m[2].startswith(m[1]+'是') and '创新药' in m[2] and '获批上市' in m[2]:
                yield '创新药',m[1],m[2]
        if KIT.fullmatch(line) and re.fullmatch(r'/[Pp]roduct/info_itemid_[0-9]+[.]html',urlsplit(url).path):
            facts=' '.join(lines[j+1:j+18])
            if (lines[0].startswith(line+'-'+c['name']) and not BAD.search(facts)
                    and facts.startswith('获取报价 软硬件一体化服务 支持')
                    and '高精地图定位' in facts and '自主避障' in facts):
                yield '自动驾驶',line,line
        m=SOFTWARE.fullmatch(line)
        if not m or not re.search(r'/products?/',urlsplit(url).path):
            continue
        tail=' '.join(lines[j+1:j+14])[:320]
        if BAD.search(tail):
            continue
        model=m['model']
        if m['dir']=='云安全':
            if '产品概述' in tail and re.search(re.escape(model)+'是[^。]{4,110}'+company+'[^。]*。',tail):
                yield m['dir'],model,line
        elif (re.match(r'(一款|聚焦|用于|基于)[^。]{20,140}。',tail) and '申请体验' in tail
              and re.search('存储数据库|数据中台|数据治理|数据库管理',tail.split('。')[0])):
            yield m['dir'],model,line

def recover(c,originals,details,blocked=()):
    eligible=detail_targets(c,originals,blocked)
    pool={**originals,**{v:details[v] for v in eligible if v in details}}
    seen=set()
    for u,x in pool.items():
        if not owned(c,u,x):
            continue
        for d,n,q in claims(c,u,x['text']):
            paths=[(r,g)for r,groups in cr.ROOT_PATHS.items()for g,leaf,_,_ in groups
                   if leaf==d and c['rootId'] in ('unknown',r)]
            if len(paths)!=1 or (n,d) in seen or not cc._excerpt(q,x['text']):
                continue
            r,g=paths[0]
            seen.add((n,d))
            yield dict(url=u,productName=n,rootId=r,group=g,direction=d,quote=q)
