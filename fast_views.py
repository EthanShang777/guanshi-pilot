"""Small, disposable read models derived solely from final public records.

An ID prefix in the HTML is only a routing hint. Every lookup is checked using
the full ID and the revision of its file. The archive remains authoritative.
"""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
import json
import re


def read(root, name):
    return json.loads((root / (name + '.json')).read_bytes())


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()


def store(out, key, data):
    body = encode(data)
    rev = sha256(body).hexdigest()[:12]
    (out/(key+'.json')).write_bytes(b'{"revision":"' + rev.encode() + b'","data":' + body + b'}')
    return rev


def selected(records, stem, ids, length=2):
    rows = {}
    for slot in sorted({k[:length] for k in ids}):
        for k,v in read(records,stem+'-'+slot).items():
            if k in ids:
                rows[k] = v
    return rows


def bucket(key, split):
    return key[:2]+(str(int(key[2],16)%4) if split else '')


def pack(out, name, items, split=False):
    groups = defaultdict(dict)
    for k,row in items.items():
        if re.fullmatch('[0-9a-f]{24}', k):
            groups[bucket(k, split)][k] = row
    # The page carries only a short hint per active object, never the record.
    # Prefix collisions are resolved by the full-key check in the client.
    chunks = {}
    for slot,rows in sorted(groups.items()):
        chunks[slot] = store(out, 'open-'+name+'-'+slot,rows)
    return dict(name=name,split=split,chunks=chunks,
                keys='.'+'.'.join(sorted({k[:6] for k in items}))+'.')


def deal_context(profile):
    row = profile['row']
    info = profile.get('overview') or {}
    fields = (row.get('research') or {}).get('fields') or {}
    return dict(company=dict(registeredName=row.get('registeredName'),
                             research=dict(fields=dict(business=(fields.get('business') or [])[:1]))),
                overview={k:info[k] for k in ('recentBusiness','intro','introUnderReview','financingProfile') if k in info},
                primary=profile['primary'],brief=profile.get('brief'))


def institution_views(records, out, ids, revision):
    """Keep every historical path needed by a legal investor, including raw labels."""
    taxonomy = read(out,'classification')
    roles = selected(records,'institution-roles',ids)
    facts = selected(records,'investor-facts',ids)
    archive = selected(records,'institution',ids)
    groups = defaultdict(dict)
    for key,row in archive.items():
        if not row.get('redirect'):
            groups[bucket(key,True)][key] = dict(row=row,roles=roles.get(key),facts=facts.get(key))
    versions = {}
    hints = set()
    parts = {}
    for slot,entries in sorted(groups.items()):
        if slot[:2] not in parts:
            parts.clear()
            parts[slot[:2]] = read(out,'portfolio-'+slot[:2])
        part = parts[slot[:2]]
        cids, labels = set(), set()
        for entry in entries.values():
            for event in entry['row'].get('events',[]):
                if len(event)<8 or not event[7]:
                    continue
                cids.add(event[7].partition('?id=')[2])
                labels.add(event[6] or taxonomy.get('eventDirections',{}).get(event[0].partition('?id=')[2]) or '')
        companies = {k:part['companies'][k] for k in sorted(cids) if k in part['companies']}
        primary = {k:part['primary'][k] for k in sorted(cids) if k in part['primary']}
        labels.update(row[1] or '' for row in companies.values())
        # classify() resolves roots using sourceRoots and looks up the exact raw
        # string. Keep the same labels across roots, including the empty label.
        small = dict(taxonomy,rows={k:{s:v for s,v in group.items() if s in labels}
                                   for k,group in taxonomy['rows'].items()})
        projection = dict(map=small,revision=revision,companies=companies,primary=primary)
        versions[slot] = store(out,'open-institution-'+slot,dict(entries=entries, projection=projection))
        hints.update(k[:6] for k in entries)
    return dict(name='institution',split=True,chunks=versions,keys='.'+'.'.join(sorted(hints))+'.')


def build(records,out,revision):
    if not revision or not (records/'today.json').exists():
        return {}
    until = date.fromisoformat(read(records,'today')['through'])
    start = until-timedelta(days=179)
    events = {e[0] for yr in range(start.year,until.year+1)
              if (records/f'search-{yr}.json').exists() for e in read(records,f'search-{yr}')
              if len(e[3] or '')==10 and start.isoformat()<=e[3]<=until.isoformat()}
    deals = selected(records,'deal',events)
    links = read(records,'answer-evidence-links')
    weekly = read(records,'weekly-companies')
    briefs = read(records,'answer-briefs')
    brands = read(records,'institution-brands')
    company_ids = set(weekly) | set(links) | set(briefs)
    institutions = {r[1] for r in read(records,'investor-start')['rows']}
    for path in sorted(records.glob('answer-concept-*.json')):
        company_ids.update(r[0] for r in json.loads(path.read_bytes()).get('players',[]))
    for deal in deals.values():
        m = re.fullmatch(r'company\.html\?id=([a-f0-9]{24})',deal.get('companyHref') or '')
        if m:
            company_ids.add(m[1])
        for _,href in deal.get('parties',[]):
            m = re.fullmatch(r'institution\.html\?id=([a-f0-9]{24})',href or '')
            if m:
                institutions.add(m[1])
    rows = selected(records,'company',company_ids)
    profiles = selected(records,'company-overview',company_ids)
    primary = selected(records,'primary',company_ids,1)
    companies = {k:dict(row=v,overview=profiles[k],primary=primary[k],weekly=weekly.get(k),
                        linked=links.get(k),brief=briefs.get(k))
                 for k,v in rows.items() if k in profiles and k in primary and not v.get('redirect')}
    cases = {}
    for k,v in deals.items():
        cid = (v.get('companyHref') or '').partition('?id=')[2]
        if v.get('redirect') or (cid and cid not in companies):
            continue
        cases[k] = dict(row=v,brands={url:brands[url] for _,url in v.get('parties',[]) if url in brands},
                        context=deal_context(companies[cid]) if cid else None)
    return dict(company=pack(out,'company',companies),deal=pack(out,'deal',cases),
                institution=institution_views(records,out,institutions,revision))


def names(records, out):
    """Keep each full spelling in the existing order, with fewer collisions."""
    import unicodedata

    def normalized(value):
        return unicodedata.normalize('NFKC',value).strip().lower()

    buckets = defaultdict(list)
    # Derive each new slice only from its corresponding published parent.
    for f in sorted(records.glob('answer-suggest-*.json')):
        prior = int(f.stem.rsplit('-',1)[1])
        for row in json.loads(f.read_bytes()):
            initials = {ord(s[0]) for s in (normalized(v) for v in [row[0],*row[1]] if v) if s}
            for key in sorted({n%1024 for n in initials if n%128==prior}):
                buckets[key].append(row)
    if not buckets:
        return ''
    rev=sha256()
    for k in range(1024):
        rev.update(encode(buckets[k]))
    version=rev.hexdigest()[:12]
    for k,rows in buckets.items():
        (out/f'pick-{k}.json').write_bytes(encode(dict(revision=version,rows=rows)))
    return version


def directory(records,out):
    if not (records/'company-lookup.json').is_file():
        return {}
    import unicodedata
    buckets=defaultdict(list)
    for i,(name,aliases,*_) in enumerate(read(records,'company-lookup')):
        seen=defaultdict(set)
        for label in [name,*aliases]:
            text=unicodedata.normalize('NFKC',label).strip().lower()
            for k in {ord(c)%256 for c in text}:
                seen[k].add(text)
        for k,labels in seen.items():
            buckets[k].append([i,sorted(labels)])
    return {str(k):store(out,'directory-'+str(k),buckets[k]) for k in sorted(buckets)}


def week(records):
    if not (records/'today.json').is_file():
        return None
    today=read(records,'today')
    through=today['through']
    first=(date.fromisoformat(through)-timedelta(days=6)).isoformat()
    week=today.get('week') or {}
    days=[d for d in sorted(today['days'],reverse=True) if first<=d<=through]
    if not all(d in week for d in days):
        return None
    # The home page already renders the preview. The personal join uses just
    # title, target IDs and day, not the complete party/transaction payload.
    rows = [dict(r,day=d) for d in days for r in week[d] if r.get('kind')=='融资']
    return dict(through=through, first=rows[:3],
                rows=[dict(title=r['title'],day=r['day'],targets=r['targets']) for r in rows])
