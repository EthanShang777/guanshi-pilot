"""Reviewed business activities from public documents, independent of site ownership.

A reader adjudicates the subject, current activity and deliverable in context.
The private probe is only used by audit(). Publication consumes a pinned decision,
never a search hit, product attribution, or unreviewed text from that probe.
"""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re


@lru_cache(maxsize=1)
def reviews():
    return json.loads(Path(__file__).with_name('business-claims.json').read_bytes())


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def audit(probe, key, item):
    from original_audit import canonical, check_document
    data = check_document(probe, key, item['url'], item['digest'])
    if item.get('code'):
        parts = [dict(page=1, context=data['field'])]
    else:
        parts = [data[i] for i in item['rows']]
    if (not parts or digest(parts) != item['context'] or item['page'] != parts[0]['page']
            or not any(canonical(item['witness']) in canonical(r['context']) for r in parts)
            or not item.get('code') and not any(canonical(item['subject']) in canonical(r['context']) for r in parts)):
        raise ValueError('Business witness or subject changed')


def binding(key, row, item, tickers):
    from classification_worker import source_urls
    from site_references import issuer_page
    url = item['url']
    code = item.get('code')
    if code:
        if (tickers.get(key) != code or list(tickers.values()).count(code) != 1
                or issuer_page(code) != url):
            return
        anchor = [x for x in row.get('nameSources', []) if x.startswith(
            ('https://www.szse.cn/', 'https://www.sse.com.cn/'))]
        if anchor:
            return ['exchange', code, sorted(anchor)]
    elif url in source_urls(row):
        if url in source_urls(dict(nameSources=row.get('nameSources', []))):
            return ['name', url]
        for event in row.get('events', []):
            if url in source_urls(dict(events=[event])):
                return ['event', *event[:3]]


def pin(key, item):
    return digest([key, {k:v for k,v in item.items() if k != 'pin'}])


def statement(key, row, task, tickers, item):
    from business_queue import allowed, suitable
    from company_enrichment import clean, product_source_gap
    public = row.get('classification') or {}
    company = task.get('company') or {}
    result = task.get('result') or {}
    status = task.get('status')
    name = row.get('name')
    legal = row.get('registeredName') or name
    root = row.get('primaryId')
    if (not item or pin(key, item) != item.get('pin') or task.get('active') is not True
            or task.get('lastVerified') or task.get('profileHolds') or task.get('quarantinedClassifications')
            or status not in ('fetch_error','identity_conflict','evidence_gap','queued','rule_unmatched')
            or not legal or not row.get('sub') or root in (None,'','unknown')
            or [name, legal, root, row['sub']] != item['identity']
            or company.get('id') != key or company.get('registeredName') not in (None,'',legal)
            or any(x.get(f) for x in (task,company,row,public,result) for f in
                   ('redirect','namesakes','identityCandidates','identityWarning','legalCandidates'))
            or any(x.get('name') != name or x.get('companyId') != key or x.get('rootId') != root
                   for x in (company, public, result))
            or any(x.get('status') != status or x.get('products') or x.get('evidence')
                   or x.get('usingLastVerified') or x.get('verifiedAt')
                   or (x.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                   for x in (public, result))
            or (status != 'queued' and any(public.get(f) != result.get(f)
                                            for f in ('reason','inputFingerprint','checkedAt')))
            or (status == 'queued' and (public.get('inputFingerprint') or result.get('inputFingerprint')
                                       or result.get('reason') != '资料或分类规则更新，等待核查'
                                       or public.get('reason') != '资料或分类规则更新，等待本地规则核查。'))
            or (status == 'identity_conflict' and not product_source_gap(task,row))):
        return
    url = item['url']
    title = item['title']
    if (not clean(title, True) or not suitable(title) or not allowed(url) or not url.startswith('https://')
            or not item.get('binding') or item['binding'] != binding(key,row,item,tickers)
            or item['kind'] not in ('financing','issuer','portfolio','product','profile')
            or not item['subject'] or not item['witness'] or not 1 <= item['page'] <= 280
            or not re.fullmatch('[1-9][0-9]{6,15}', item['run'])
            or any(not re.fullmatch('[a-f0-9]{64}',item[k]) for k in ('context','digest'))):
        return
    for assessment in result.get('sourceAssessments',[]):
        if (assessment.get('companyId') != key or (status=='identity_conflict'
                and assessment.get('kind') not in ('third_party','unresolved'))):
            return
        if assessment.get('url') == url and assessment.get('digest') not in (None,item['digest']):
            return
    if url.partition('?')[0].lower().endswith('.pdf'):
        url += '#page=' + str(item['page'])
    return dict(title=title,url=url,hash=item['digest'])
