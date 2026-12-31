"""Read original websites cited in financing and investor records for review.

Only reviewed identities and public source channels are eligible. An excerpt
is a lead, never an ownership decision or an input to the publication worker.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.parse import urlsplit, urljoin

from business_queue import SharedFetcher, allowed, w

BUSINESS = re.compile(r'主营业务|主要业务|主要从事|核心产品|主要产品|专注于|业务概览|公司概况|主要提供|是一家|研发和|研发、|提供商|服務商|主營業務|主要從事|(?:develops|provides|specializes in|is an?|builds|our platform)\b', re.I)
DENIED = re.compile(r'access denied|captcha|just a moment|请完成验证|访问过于频繁', re.I)


def eligible(k, identity, row, plan):
    name, legal, sites = identity
    cur = row.get('classification') or {}
    if (sites or cur.get('companyId') != k or row.get('name') != name
            or (row.get('registeredName') or name) != legal
            or re.match(r'^\*?ST|^退市', name)
            or cur.get('status') == 'source_conflict'
            or any(row.get(x) for x in ('redirect','namesakes','identityCandidates','legalCandidates','identityWarning'))):
        return False
    if 'unboundProduct' in plan:
        # Additional original references for independent inspection only.
        # Keep the product attribution conflict and its original version intact.
        if (cur.get('status') != 'identity_conflict' or row.get('registeredName') != legal
                or not cur.get('checkedAt') or not cur.get('inputFingerprint')
                or [cur['checkedAt'],cur['inputFingerprint']] != plan['unboundProduct']
                or any(cur.get(f) for f in ('products','evidence','usingLastVerified','verifiedAt'))
                or (cur.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                or cur.get('reason') not in (
                    '当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。',
                    '已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')):
            return False
    elif cur.get('status') == 'identity_conflict':
        return False
    if plan.get('anchor') and plan['anchor'] not in (row.get('nameSources') or ()):
        return False
    return True


def issuer_page(code):
    if re.fullmatch('[036][0-9]{5}',code):
        return 'https://basic.10jqka.com.cn/'+code+'/company.html'


def issuer_field(legal, text):
    """Store only explicitly delimited business and products, never contact data."""
    from unicodedata import normalize
    text=normalize('NFKC',' '.join(text.split()))
    matches=re.findall(r'公司名称: *(.{3,100}?) *所属地域:',text)
    fields=re.findall(r'主营业务: *(.{3,260}?) *产品名称:',text)
    products=re.findall(r'产品名称: *(.{1,500}?) *控股股东:',text)
    if matches!=[normalize('NFKC',legal)] or len(fields)!=1:
        return {}
    def clean(s):
        if not re.search(r'电话|地址|邮箱|董事|股东|注册资本|证件|https?://|[@<>]|\d{8}',s):
            return s.strip().rstrip('。')
    return dict(field=clean(fields[0]),products=clean(products[0]) if len(products)==1 else None)


def links(k, identity, row, plan):
    if not eligible(k,identity,row,plan):
        return []
    if 'disclosureCode' in plan:
        code = plan['disclosureCode']
        url = issuer_page(code)
        anchor = ('https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code
                  if code.startswith('6') else 'https://www.szse.cn/market/product/stock/list/index.html')
        if url and row.get('registeredName')==identity[1] and anchor in (row.get('nameSources') or ()):
            return [url]
        return []
    direct = {u for u in w.source_urls(row) if sha256(u.encode()).hexdigest() in plan['allowed']}
    return sorted(u for u in direct.union(plan['links']) if u.startswith('https://') and allowed(u))


def excerpts(pages, name, legal, cited=()):
    """Co-locate names and predicates but retain context, page and attribution."""
    items = []
    for index, text in enumerate(pages, 1):
        text = re.sub(r'(?<=[一-龥])\s+(?=[一-龥])', '', ' '.join(text.split()))
        positions = [text.casefold().find(t.casefold()) for t in (legal, name)]
        has_legal, has_brand = [pos >= 0 for pos in positions]
        matches = [x.start() for x in BUSINESS.finditer(text)][:18]
        if not (has_legal or has_brand or matches or index in cited):
            continue
        anchor = next((p for p in positions if p >= 0), 0)
        close = min(matches, key=lambda p: abs(p-anchor), default=anchor)
        rank = 3*(index in cited) + 5*has_legal + 2*has_brand + 3*bool(matches) + 4*(bool(matches) and abs(close-anchor)<200 and (has_brand or has_legal))
        for pos in sorted(set([anchor, close] + matches[:2])):
            if pos != anchor and abs(pos-anchor)<110:
                continue
            quote = text[max(0,pos-105):pos+260]
            if '@' in quote or re.search(r'(?:电话|联系电话|手机|联系方式|传真|電子郵件|郵箱)[:： ]|1[3-9]\d{9}', quote):
                continue
            items.append((rank + (pos in (anchor,close)), index, quote))
    return [dict(page=i,context=q) for _,i,q in sorted(items,key=lambda a:-a[0])[:10]]


def pdf_pages(body):
    # Bound parser time and output independently of the HTTP transfer.
    if not body.startswith(b'%PDF-') or not shutil.which('pdftotext'):
        raise ValueError('unreadable PDF')
    proc = subprocess.run(['pdftotext','-f','1','-l','280','-layout','-','-'],
                          input=body, capture_output=True, timeout=20, check=True)
    return proc.stdout[:5_000_000].decode('utf8','replace').split('\f')


def fetch(reader, url):
    if urlsplit(url).path.lower().endswith('.pdf'):
        final, _, body = reader.raw(url, 22_000_000, document=True)
        if final != url:
            raise ValueError('redirect')
        return sha256(body).hexdigest(), pdf_pages(body)
    page = reader.page(url, datetime.now(timezone.utc))
    if page['finalUrl'] != url:
        raise ValueError('redirect')
    if DENIED.search(page['text'][:800]):
        raise w.FetchError('challenge')
    return page['contentHash'], [page['text']]


# Only established direct project, press and disclosure pages. Results of
# discovery are private leads, never parsed as ownership evidence themselves.
PUBLISHERS = ('pedaily.cn','36kr.com','chinaventure.com.cn','itjuzi.com','iyiou.com',
              'lieyunwang.com','stcn.com','yicai.com','jiemian.com','huxiu.com',
              'cyzone.cn','eeo.com.cn','cninfo.com.cn','sse.com.cn','szse.cn',
              'hkexnews.hk','cnstock.com','news.cn','people.com.cn','prnasia.com',
              'thepaper.cn','cs.com.cn','caixin.com','vbdata.cn',
              'leiphone.com','qimingvc.com','matrixpartners.com.cn','gov.cn',
              'finance.sina.com.cn','jjckb.cn','eastmoney.com','tmtpost.com')


def discover(names, plan, until, excluded):
    from site_cloud import Channel
    channel = Channel('naver')
    result = {}
    for k, (name,legal,_) in names.items():
        stamp = sha256(json.dumps([k,name,legal],ensure_ascii=False).encode()).hexdigest()
        if plan[k].get('discovery') != stamp or len(legal)>45 or len(name)<3:
            continue
        found = channel.lookup(dict(name=legal,legal=legal),until)
        docs = []
        for title,url,context,_ in found['pages']:
            if (not url.startswith('https://') or not allowed(url) or not urlsplit(url).path.strip('/')
                    or (legal not in context and name not in title) or url in docs):
                continue
            host = urlsplit(url).hostname
            if host in excluded or not any(host==h or host.endswith('.'+h) for h in PUBLISHERS):
                continue
            docs.append(url)
            if len(docs)>=3:
                break
        result[k]=dict(status=found['status'], documents=docs)
    return result


def collect(data):
    reader = SharedFetcher()
    plan = json.loads(Path('site-reference-review.json').read_bytes())
    if not data.keys() <= plan.keys() or len(data) > 280 or (
            len(data)>160 and not all('disclosureCode' in plan[k] for k in data)):
        raise ValueError('unreviewed batch')
    discovery = {}
    def check(k):
        shard = urljoin(w.DEFAULT_BASE,'records/company-'+k[:2]+'.json')
        row = reader.json(shard).get(k,{})
        if 'discovery' in plan[k]:
            # Verify that this exact profile is still qualified before searching.
            if eligible(k,data[k],row,plan[k]):
                return k, None
            return k, []
        return k, links(k, data[k], row, plan[k])
    citations = defaultdict(set)
    lanes = defaultdict(lambda: defaultdict(set))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for k, urls in pool.map(check, data):
            if urls is None:
                discovery[k] = data[k]
                continue
            for url in urls:
                doc, _, page = url.partition('#')
                lanes[urlsplit(url).hostname][doc].add(k)
                if re.fullmatch(r'page=[1-9][0-9]{0,3}',page):
                    citations[doc,k].add(int(page[5:]))
    excluded = set(plan.get('_pausedHosts',[]))
    leads = discover(discovery,plan,time.monotonic()+440,excluded) if discovery else {}
    for k, result in leads.items():
        for url in result['documents']:
            lanes[urlsplit(url).hostname][url.partition('#')[0]].add(k)
    until = time.monotonic()+700
    def lane(host):
        paused = False
        output = {}
        for url, keys in lanes[host].items():
            row = output[url] = dict(companies=sorted(keys),
                needsOwnershipReview=sorted(k for k in keys if 'unboundProduct' in plan[k]),
                cited={k:sorted(citations[url,k]) for k in keys})
            if paused or time.monotonic() >= until:
                row['reason'] = 'paused' if paused else 'budget'
                continue
            try:
                digest, pages = fetch(reader,url)
                row.update(digest=digest, reviews={})
                for k in keys:
                    name, legal, _ = data[k]
                    if 'disclosureCode' in plan[k]:
                        row['reviews'][k] = issuer_field(legal,pages[0])
                    else:
                        row['reviews'][k] = excerpts(pages,name,legal,citations[url,k])
            except (OSError, ValueError, w.FetchError, subprocess.SubprocessError) as exc:
                paused = any(reason in str(exc) for reason in ('403','429','challenge','paused'))
                row['reason'] = next((tag for tag in ('403','429','404','challenge','size limit','redirect','time limit','unreadable PDF','connection failed') if tag in str(exc)), type(exc).__name__)
            time.sleep(1.2)
        return output
    with ThreadPoolExecutor(max_workers=6) as pool:
        documents = {u:v for results in pool.map(lane,lanes) for u,v in results.items()}
    return dict(documents=documents, discoveries=leads, parser=bool(shutil.which('pdftotext')), requested=sorted(data))
