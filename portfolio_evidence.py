"""Local page-level inventory of public leads and archived evidence metadata.

Never a source of publication approvals. A URL, an identity and a stored
fingerprint are separate signals. The original publisher/owner checks still
run on the underlying evidence. Never store page bodies or registry exports.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from portfolio_review import token
from portfolio_audit import read

VERSION = 1
PRIVATE = ('qichacha.com','qcc.com','qcc.cn','qccdata.com','shuidi.cn',
           'shuidiapp.com','tianyancha.com','aiqicha.baidu.com','linkedin.com')
WARNINGS = ('identityWarning','identityCandidates','legalCandidates','redirect','namesakes')


def page(url):
    if not isinstance(url,str) or len(url)>2048 or re.search(r'[\s\\\x00-\x1f]',url):
        return None
    try:
        p=urlsplit(url)
        host=(p.hostname or '').rstrip('.')
        if (p.scheme not in ('http','https') or '.' not in host or p.username is not None
                or p.port not in (None,80,443) or any(host==h or host.endswith('.'+h) for h in PRIVATE)):
            return None
        if re.search(r'(?:^|&)(?:token|signature|access_token|key|auth)=',p.query,re.I):
            return None
        # Keep query parameters, document pages and hash routes distinct.
        return url
    except ValueError:
        return None


def directory(url):
    host=urlsplit(url).hostname.rstrip('.')
    return host=='pedaily.cn' or host.endswith('.pedaily.cn')


def entries(key, company, overview, website, profile, state, checks):
    task=state.get('companies',{}).get(key,{})
    source=task.get('company',{})
    result=task.get('result') or {}
    published=company.get('classification') or {}
    legal=company.get('registeredName') or ''
    warnings=set()
    for row in (company,published,task,source,result):
        warnings.update(f for f in WARNINGS if row.get(f))
        if row.get('status') in ('identity_conflict','source_conflict'):
            warnings.add(row['status'])
        if row.get('companyId',key)!=key or row.get('name',company['name'])!=company['name']:
            warnings.add('identity')
        if legal and row.get('registeredName') and row['registeredName']!=legal:
            warnings.add('legal')
    pages=defaultdict(lambda:defaultdict(set))
    def add(kind,url,pin=''):
        u=page(url)
        if u:
            h=pin if isinstance(pin,str) and re.fullmatch('[0-9a-f]{64}',pin) else ''
            pages[u][h].add(kind)
    for event in company.get('events',[]):
        for url in event[5]:
            add('event',url)
    for url in company.get('nameSources',[]):
        add('name',url)
    for url in profile.get('sources',[]):
        add('financingProfile',url)
    for fact in (company.get('profileEvidence') or {}).get('proof',[]):
        add('profile',fact.get('url'),fact.get('row'))
    for field,row in (('industry',company.get('subsector')),('intro',overview.get('intro'))):
        if isinstance(row,dict):
            add(field,row.get('url'),row.get('hash'))
    if website:
        add('site',website.get('url'))
        add('siteProof',website.get('source'),website.get('digest'))
    for row,kind in ((published,'publicProduct'),(result,'scan')):
        if row.get('companyId')==key and row.get('name')==company['name']:
            for fact in row.get('evidence',[]):
                add(kind,fact.get('url'),fact.get('contentHash'))
            for fact in row.get('sourceAssessments',[]):
                if fact.get('companyId')==key:
                    add('assessment',fact.get('url'))
    for url in source.get('seedSourceUrls',[]):
        add('seed',url)
    for field in ('links','press'):
        for url in state.get('sourceDirectory',{}).get(field,{}).get(key,[]):
            add(field,url)
    queue=state.get('businessQueue',{})
    for url in queue.get('directory',{}).get(key,[]):
        add('businessLead',url)
    business=queue.get('facts',{}).get(key,{})
    if business.get('id')==key:
        add('business',business.get('url'),business.get('hash'))
    issuer=state.get('issuerChecks',{}).get(key,{}).get('fact') or {}
    add('issuer',issuer.get('url'),issuer.get('hash'))
    for kind,url,row in checks:
        if legal and row.get('legal') and row['legal']!=legal:
            warnings.add('archiveLegal')
            continue
        fact=row.get('fact') or {}
        add(kind,url)
        if fact.get('url')==url:
            add(kind,url,fact.get('row') or fact.get('hash'))
            add('directorySite',fact.get('website'))
    return sorted(warnings), {u:{h:sorted(tags) for h,tags in sorted(by_hash.items())}
                              for u,by_hash in sorted(pages.items())}


def refresh(db, run, records, version=VERSION):
    """Replace changed company partitions atomically, including withdrawals."""
    db.execute('CREATE TABLE IF NOT EXISTS inventory (id TEXT PRIMARY KEY, digest TEXT, result TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS receipt (run TEXT, version INTEGER)')
    old=dict(db.execute('SELECT id,digest FROM inventory'))
    stats=Counter()
    seen=set()
    with db:
        for key,name,legal,warnings,pages in records:
            if key in seen or not re.fullmatch('[a-f0-9]{24}',key):
                raise ValueError('Duplicate or invalid company')
            seen.add(key)
            identity=[version,key,name,legal,warnings]
            digest=token([identity,pages])
            stats['companies']+=1
            stats['pages']+=len(pages)
            stats['withIndependentLead']+=any(not directory(u) for u in pages)
            if old.get(key)==digest:
                stats['unchanged']+=1
                continue
            facts=[dict(url=u, directory=directory(u), signals=tags, fingerprint=h,
                        cacheKey=token([*identity,u,h,tags]) if h else None)
                   for u,hashes in pages.items() for h,tags in hashes.items()]
            result=dict(name=name,legal=legal,warnings=warnings,facts=facts)
            db.execute('INSERT OR REPLACE INTO inventory VALUES (?,?,?)',
                       (key,digest,json.dumps(result,ensure_ascii=False)))
            stats['refreshed']+=1
        if not seen:
            raise ValueError('Empty snapshot')
        removed=old.keys()-seen
        db.executemany('DELETE FROM inventory WHERE id=?',[(k,) for k in removed])
        stats['removed']=len(removed)
        db.execute('DELETE FROM receipt')
        db.execute('INSERT INTO receipt VALUES (?,?)',(str(run),version))
    return dict(stats)


def build(root, folder, target):
    data=root/'records'
    marker=read(data/'company-coverage.json')
    receipt=read(folder/'company-classification/efficiency-after.json')
    if marker['run']!=receipt['run'] or marker.get('publicationGuard')!=1:
        raise ValueError('Unconfirmed release')
    state=read(folder/'company-classification-state/classification-state.json')
    checks=defaultdict(list)
    for field in ('subsectorChecks','profileChecks','pressChecks'):
        for url,row in state.get(field,{}).items():
            checks[row.get('id')].append((field,url,row))
    profiles=read(data/'financing-profiles.json')
    def records():
        ids=set()
        for n in range(256):
            if n%16==0:
                sites=read(data/f'website-{n//16:x}.json')
                if sites['run']!=marker['run']:
                    raise ValueError('Mixed site receipt')
            overview=read(data/f'company-overview-{n:02x}.json')
            for k,c in read(data/f'company-{n:02x}.json').items():
                if c.get('redirect'):
                    continue
                ids.add(k)
                yield k,c['name'],c.get('registeredName',''),*entries(k,c,overview.get(k,{}),
                    sites['facts'].get(k),profiles.get(k,{}),state,checks[k])
        if ids!=receipt['rows'].keys() or len(ids)!=marker['companies']:
            raise ValueError('Incomplete inventory')
    db=sqlite3.connect(target)
    try:
        return refresh(db,marker['run'],records())
    finally:
        db.close()


if __name__=='__main__':
    import sys
    print(build(*map(Path,sys.argv[1:])))
