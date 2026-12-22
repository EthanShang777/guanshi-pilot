"""Bind business and display hints before the search, sector and company indexes diverge."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import os
import re
import time

from profile_evidence import PE, direct_page, distinctive, key_name
from company_names import refresh_snapshot
from daily_profile import LEGAL, read, extract, today
from recent_company import recent_rows


def profile_card(name, url, page):
    # No brand matching by token alone. The registration block must identify the
    # exact company, and both the title and the project header must agree.
    if not LEGAL.fullmatch(name) or not PE.fullmatch(url):
        return
    data = direct_page(name, url, page)
    if not data or not distinctive(data['brand'], name):
        return
    title = data['headline']
    if not re.fullmatch(r'[\w·+（）() -]{4,42}(?:研发商|制造商|服务商|供应商|生产商|开发商|提供商)', title):
        return
    obj = re.sub(r'(?:研发商|制造商|生产商|开发商|提供商|供应商|服务商)$', '', title)
    if not obj or re.search('计划|拟|领先|第一|最大|融资|投资|客户', obj):
        return
    hints = extract(name, '', name+'专注于'+obj)
    return dict(name=name, displayName=data['brand'], sources=[url], linkedSource=url,
                business=title, **hints)


def eligible(company):
    return not (company.get('redirect') or company.get('namesakes') or company.get('legalCandidates')
                or (company.get('classification') or {}).get('status') == 'identity_conflict')


def prepare(records, reviews):
    """Normal full publication alone may read new issuer cards. UI refreshes only replay."""
    from business_queue import SharedFetcher
    from classification_worker import FetchError
    from publication_guard import live
    from company_names import reviewed_names
    path = records/'financing-profiles.json'
    full = (os.getenv('GITHUB_ACTIONS') == 'true' and 'RESUME_PAGES' in os.environ
            and not os.environ['RESUME_PAGES'] and os.environ.get('ACCOUNT') != 'offline'
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1')
    prior = read(path) if path.exists() else {}
    if not path.exists() and os.environ.get('GITHUB_ACTIONS') == 'true' and 'RESUME_PAGES' in os.environ:
        prior = live('financing-profiles.json', os.environ['GITHUB_RUN_ID'])
    manual = reviewed_names()
    rows = sorted(recent_rows(records,today()),key=lambda r:r[3],reverse=True)
    current = {row[0]:row[11].partition('=')[2] for row in rows}
    for key, value in prior.items():
        if card := value.get('sourceCard'):
            if key == card['company'] and PE.fullmatch(card['linkedSource']):
                reviews.setdefault(card['event'],card)
    owners = defaultdict(set)
    for index in read(records/'company-lookup.json'):
        for name in [index[0], *index[1]]:
            if isinstance(name,str):
                owners[key_name(name)].add(index[0])
    shards = {}
    def get(k):
        if k[:2] not in shards:
            path = records/('company-'+k[:2]+'.json')
            shards[k[:2]] = read(path) if path.exists() else {}
        return shards[k[:2]].get(k)
    count = 0
    seen = set()
    fetcher = SharedFetcher()
    until = time.monotonic()+40
    for row in (rows if full else ()):
        if count>=12 or time.monotonic()>=until:
            break
        eid = row[0]
        key = current[eid]
        if eid in reviews or key in seen or key in manual or not LEGAL.fullmatch(row[1]):
            continue
        company = get(key)
        if not company or not eligible(company) or company['name']!=row[1]:
            continue
        links = {u for e in company['events'] if e[0]=='deal.html?id='+eid for u in e[5] if PE.fullmatch(u)}
        if len(links)!=1:
            continue
        url, = links
        seen.add(key)
        count += 1
        try:
            card = profile_card(company['name'],url,fetcher.page(url,datetime.now(timezone.utc)))
        except (FetchError, OSError, ValueError):
            continue
        if card:
            reviews[eid] = dict(card, event=eid, company=key, day=row[3])
    labels = {}
    proposed = Counter(key_name(v['displayName']) for v in reviews.values() if v.get('displayName'))
    for eid, review in reviews.items():
        if not review.get('displayName'):
            continue
        key, brand, legal = review['company'], review['displayName'], review['name']
        company = get(key)
        if not company or not eligible(company) or key in manual:
            if review.get('event') == eid:
                reviews[eid] = dict(company=key,name=legal,day=review['day'],hold=True,reason='公司身份待复核')
            continue
        matches = [e for e in company['events'] if e[0]=='deal.html?id='+eid]
        if (len(matches)!=1 or matches[0][1]!=review['day'] or review['linkedSource'] not in matches[0][5]
                or (company.get('registeredName') or company['name'])!=legal
                or company['name'] not in (brand,legal) or not distinctive(brand,legal)
                or proposed[key_name(brand)]!=1 or owners[key_name(brand)]-{legal,brand}):
            continue
        if company['name'] == legal and owners[key_name(brand)]-{legal}:
            continue
        labels[key] = dict(name=brand,registeredName=legal,aliases=[legal],sources=review['sources'])
    if labels:
        refresh_snapshot(records,labels)
    print('Issuer cards read',count,'bound display names',len(labels))
    return bool(labels)
