"""Bind business and display hints before the search, sector and company indexes diverge."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import os
import re
import time

from profile_evidence import PE, direct_page, distinctive, key_name
from company_names import refresh_snapshot
from daily_profile import LEGAL, read, extract, today, linked, identity_conflict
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
                or identity_conflict(company))


def held_companies():
    from pathlib import Path
    result=Path(__file__).with_name('company-classifications.json')
    ledger=read(result)
    held=set(ledger.get('publicationScope',{}).get('heldCompanies',[]))
    # A live search card has no authority to replace a manually reviewed
    # sector and product. Keep existing reviews and normal replay checks.
    # A change to either evidence binding reopens discovery.
    from directory_paths import literal, reviews
    for key, review in read(result.with_name('reviewed-company-sectors.json')).items():
        detail=ledger.get('subsectorDecisions',{}).get(key)
        if (detail and detail==review.get('decision') and key in reviews()
                and reviews()[key][0]==review.get('name')
                and literal(key,detail['root'],detail['raw'],detail['legal'],detail['url'],
                            detail['hash'],detail['headline'])==(detail['group'],detail['direction'])):
            held.add(key)
    return held


def prepare(records, reviews, checks):
    """Normal full publication alone may read new issuer cards. UI refreshes only replay."""
    from official_discovery import discover
    from hashlib import sha256
    from datetime import timedelta
    from business_queue import SharedFetcher
    from classification_worker import FetchError
    from publication_guard import live
    from company_names import reviewed_names
    path = records/'financing-profiles.json'
    full = (os.getenv('GITHUB_ACTIONS') == 'true' and 'RESUME_PAGES' in os.environ
            and not os.environ['RESUME_PAGES'] and os.environ.get('ACCOUNT') != 'offline'
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1')
    prior = read(path) if path.exists() else {}
    if (not path.exists() and os.environ.get('GITHUB_ACTIONS') == 'true'
            and ('RESUME_PAGES' in os.environ or os.getenv('REPLAY_ACCEPTED_PROFILES')=='true')):
        prior = live('financing-profiles.json', os.environ['GITHUB_RUN_ID'])
    held=held_companies() if full else set()
    manual = reviewed_names()
    rows = sorted(recent_rows(records,today()),key=lambda r:r[3],reverse=True)
    current = {row[0]:row[11].partition('=')[2] for row in rows}
    for key, value in prior.items():
        if card := value.get('sourceCard'):
            if key == card['company'] and (PE.fullmatch(card.get('linkedSource','')) or
                    (card.get('method') in ('official','corroborated-site','disclosure')
                     and re.fullmatch('[0-9a-f]{64}',card.get('contentHash','')) and card.get('linkedSourceHash'))):
                existing=reviews.get(card['event'],{})
                if not existing or (set(existing)=={'company','name','day'} and
                                    all(card.get(f)==value for f,value in existing.items())):
                    reviews[card['event']]=card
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
    fetcher.timeout = 4
    until = time.monotonic()+45
    cutoff = (today()-timedelta(days=3)).isoformat()
    for row in rows:
        eid, name = row[:2]
        key = current[eid]
        if key in seen:
            continue
        seen.add(key)
        previous = prior.get(key,{}).get('officialCheck',{})
        if previous.get('event')==eid and ('providers' in previous or previous.get('search')!='unavailable'):
            checks[key]=previous
        # A new display name would sever the current legal-name evidence on
        # a held company. Existing accepted cards still replay through the
        # ordinary identity and source checks below.
        if not full or key in held or count>=8 or time.monotonic()>=until:
            continue
        review = reviews.get(eid,{})
        if (review.get('hold') or key in manual
                or review and not review.get('event') and any(review.get(f) for f in ('business','code','displayName'))
                or review.get('business') and review.get('displayName')
                or checks.get(key,{}).get('day','')>cutoff):
            continue
        company = get(key)
        if not company or not eligible(company) or company['name']!=name:
            continue
        if not LEGAL.fullmatch(name) and (review.get('business') or prior.get(key,{}).get('business')
                or (company.get('research') or {}).get('fields',{}).get('business')):
            continue
        matches=[e for e in company['events'] if e[0]=='deal.html?id='+eid and e[1]==row[3]]
        if len(matches)!=1 or not matches[0][5]:
            continue
        links = matches[0][5]
        count += 1
        check = checks[key] = dict(event=eid,day=today().isoformat())
        card = discover(fetcher,key,company,links,until,check)
        if card:
            pin=next((u for u in card['sources'] if u in links),links[0])
            card['linkedSourceHash']=sha256(pin.encode()).hexdigest()
        pe = {u for u in links if PE.fullmatch(u)}
        if len(pe)==1 and LEGAL.fullmatch(name) and time.monotonic()<until and (
                not card or not card.get('business') or not card.get('displayName')):
            url, = pe
            try:
                extra = profile_card(name,url,fetcher.page(url,datetime.now(timezone.utc)))
            except (FetchError, OSError, ValueError):
                extra = None
            if extra and not card:
                card = extra
            elif extra and card and card.get('displayName',extra['displayName'])==extra['displayName']:
                if not card.get('business'):
                    extra['sources'].extend(card['sources'])
                    if card.get('website'):
                        extra['website']=card['website']
                    card=extra
                else:
                    card.update(displayName=extra['displayName'],linkedSourceHash=sha256(url.encode()).hexdigest())
                    card['sources'].append(url)
        if card and not review.get('reason') and not (review.get('business') and not card.get('business')):
            reviews[eid] = dict(card,event=eid,company=key,day=row[3])
            check['result']=card.get('method','issuer-card')
        else:
            check['result']='unresolved'
    if count:
        print('Official site checks',count,'search',dict(Counter(c['search'] for c in checks.values())),
              'result',dict(Counter(c['result'] for c in checks.values())))
    labels = {}
    proposed = Counter(key_name(v['displayName']) for v in reviews.values() if v.get('displayName'))
    for eid, review in reviews.items():
        if review.get('event') and not eligible(get(review['company']) or {'redirect':True}):
            reviews[eid]=dict(company=review['company'],name=review['name'],day=review['day'],hold=True,reason='公司身份待复核')
            continue
        if not review.get('displayName'):
            continue
        key, brand, legal = review['company'], review['displayName'], review['name']
        company = get(key)
        if not company or not eligible(company) or key in manual:
            if review.get('event') == eid:
                reviews[eid] = dict(company=key,name=legal,day=review['day'],hold=True,reason='公司身份待复核')
            continue
        matches = [e for e in company['events'] if e[0]=='deal.html?id='+eid]
        if (len(matches)!=1 or matches[0][1]!=review['day'] or not linked(review,matches[0][5])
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
