"""Prove the single reviewed Dec 25 backlink independently of the pending historical batch."""
import json
from history_queue import digest

FUND = '3a34a9b84c8ccd742282ad04'
REF = 'records/institution-3a.json:' + FUND
COMPANY = '62c9007ac980d77cf127ee9a'
EVENT = 'c0854e0d1ad932e7051c767c'
BEFORE = '6ebcae80a2c73ef475d5e47b97dc363f15c5dd0b627243d49ebf147433b2c7f8'
VERSION = 'f4ad2641baa186a18b002e42e81f4f651e6b72075134097bce656fd83053d955'
PARTIES = sorted([['善达投资', 'institution.html?id='+FUND],
                  ['长安汇通', 'institution.html?id=8054dd1288d4b00ec99e9781']])
SOURCES = {'https://www.zhangtongshe.com/article/detail?id=105142',
           'https://cn.investing.com/news/stock-market-news/article-3728269',
           'https://www.dahecube.com/live/915439.html'}


def read(root, path, key):
    return json.loads((root/path).read_bytes())[key]


def prove_append(old, candidate, deal, audited, entry, absent):
    if (entry['version']!=VERSION or entry['entry']!='001966' or entry['batches']!=[1966]
            or len(absent)!=19 or EVENT in absent or digest(old)!=BEFORE
            or old['name']!='善达投资' or len(old['events'])!=40):
        raise ValueError('Unexpected history version or prior investor')
    # No approved link may stand in for a queued deal. The D1 full audit is
    # independent of the Pages build, including its normalization of the parties.
    keys=('key','href','company','companyHref','day','stage','amount','sector','sub',
          'sectorBranches','parties','sources')
    if (any(deal[key]!=audited[key] for key in keys)
            or deal['key']!=EVENT or deal['href']!='deal.html?id='+EVENT
            or deal['companyHref']!='company.html?id='+COMPANY
            or deal['company']!='物科金硅'
            or (deal['day'],deal['stage'],deal['amount'])!=('2026-12-25','B+轮','数亿元人民币')
            or sorted(deal['parties'])!=PARTIES or not SOURCES<=set(deal['sources'])):
        raise ValueError('Unconfirmed materials event')
    link=[deal[k] for k in ('href','company','day','stage','amount','sector','sub','companyHref','sectorBranches')]
    existing={r[0] for r in old['events']}
    if (len(existing)!=40 or existing & {'deal.html?id='+k for k in absent|{EVENT}}
            or candidate!=dict(old,events=[link,*old['events']])):
        raise ValueError('The historical investor must be unchanged except for the exact audited link')
    return dict(candidate,events=candidate['events'][1:])


def checked_history(actual, receipt, root, temp):
    """Return the exact prior projection only after checking the full new row and both endpoints."""
    scope=receipt['scope']
    original=temp/'prior-public-snapshot'
    full=temp/'audited-full-snapshot'
    owners=[e for e in scope['entries'] if REF in e['refs']]
    if len(owners)!=1 or receipt['records'].get(REF)!=BEFORE:
        raise ValueError('Unexpected shared investor scope')
    entry=owners[0]
    inactive=set()
    for ref in entry['refs']:
        path,k=ref.rsplit(':',1)
        if path.startswith('records/deal-'):
            if actual[ref] is not None or receipt['records'][ref] is not None:
                raise ValueError('Pending historical event cannot be released')
            inactive.add(k)
    path=REF.split(':')[0]
    old=read(original,path,FUND)
    new=read(root,path,FUND)
    if actual[REF]!=digest(new):
        raise ValueError('Inconsistent investor shard')
    deal=read(root,'records/deal-c0.json',EVENT)
    audited=read(full,'records/deal-c0.json',EVENT)
    prior=prove_append(old,new,deal,audited,entry,inactive)
    for base in (original,root):
        company=read(base,'records/company-62.json',COMPANY)
        if company['name']!='物科金硅' or company.get('registeredName')!='宁波物科金硅新材料科技有限责任公司':
            raise ValueError('Unconfirmed company name')
        terms=[e for e in company['events'] if e[0]==deal['href']]
        if base==original:
            if terms:
                raise ValueError('Link already published')
        elif (len(terms)!=1 or terms[0][1:4]!=[deal[k] for k in ('day','stage','amount')]
              or sorted(terms[0][4])!=PARTIES or sorted(terms[0][5])!=sorted(deal['sources'])):
            raise ValueError('Company and institutional link disagree')
    print('Checked additive link:',EVENT,'with all 40 prior investor entries intact,',
          len(inactive),'unpublished history entries unchanged. Full investor digest:',actual[REF])
    return {**actual,REF:digest(prior)}
