"""Read-only reconciliation of investor paths, opening views and event labels."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata


def read(file):
    return json.loads(file.read_bytes())


def verify(ok, cause):
    if not ok:
        raise ValueError('Portfolio mismatch: '+cause)


EXCLUDED = set('股权转让 介绍上市 拟增资 股改折股 资产作价 多轮汇总 母公司上市 架构调整 持股披露'.split())


def portfolio_ids(row):
    events = {}
    if not row.get('evidenceOnly'):
        for event in row.get('events',[]):
            if len(event)<8 or event[3] in EXCLUDED:
                continue
            deal,company = (re.search(r'[?&]id=([a-f0-9]{24})(?:&|$)',event[i] or '') for i in (0,7))
            if deal and company:
                events.setdefault(deal[1],company[1])
    return set(events.values())


def inspect_site(root, chunks=None):
    root = Path(root)
    data, out = root/'records', root/'delivery'
    paths, companies = {}, {}
    for prefix in '0123456789abcdef':
        for field, table in (('primary',paths),('industry-company',companies)):
            shard = read(data/f'{field}-{prefix}.json')
            verify(all(k.startswith(prefix) for k in shard),field)
            table.update(shard)
    verify(paths.keys()==companies.keys(),'fallback')
    mapping = read(out/'classification.json')
    taxonomy = read(data/'industry-taxonomy.json')
    revision = mapping['revision']
    for key in ('primaryVersion','roots','sourceRoots','rows','legacyGroups','eventDirections'):
        verify(mapping.get(key)==taxonomy.get(key),key)
    openings = defaultdict(list)
    for file in out.glob('open-institution-???.json'):
        slot = file.stem[-3:]
        if chunks is None or slot in chunks:
            openings[slot[:2]].append(file)
    if chunks is not None:
        verify(sum(map(len,openings.values()))==len(chunks),'missing opening')
    held, investors, events, stats = set(), {}, {}, Counter()
    similar = defaultdict(set)
    for k,row in companies.items():
        name = unicodedata.normalize('NFKC',row[2]).casefold()
        similar[re.sub(r'[\W_]+','',name)].add(k)
    for i in range(256):
        prefix = f'{i:02x}'
        part = read(out/f'portfolio-{prefix}.json')
        archive = read(data/f'institution-{prefix}.json')
        ids = set()
        raw = {}
        for investor,row in archive.items():
            verify(investor not in investors and investor.startswith(prefix), investor)
            links, keys, records = set(), set(), []
            for event in row.get('events',[]):
                if len(event)<8 or not event[7] or not event[7].startswith('company.html?id='):
                    stats['unlinked'] += 1
                    continue
                cid = event[7].partition('?id=')[2]
                verify(cid in paths,cid)
                links.add(cid)
                key = event[0],cid
                stats['repeatedEventLinks'] += int(key in keys)
                keys.add(key)
                records.append([event[0],cid,event[5],event[6],event[8:]])
            events[investor] = sha256(json.dumps(sorted(records),ensure_ascii=False).encode()).hexdigest()
            ids.update(links)
            raw[investor]=links
            links=portfolio_ids(row)
            held.update(links)
            stats["activeInvestors"]+=bool(links)
            investors[investor] = [row.get('name'),sorted(links)]
            stats['links'] += len(links)
        views = [part]
        for file in openings[prefix]:
            wrapped = read(file)
            if chunks is not None:
                verify(wrapped['revision']==chunks[file.stem[-3:]],file.name)
            views.append(wrapped['data'])
        for view in views:
            subset = ids
            if 'entries' in view:
                subset = set()
                for k,entry in view['entries'].items():
                    verify(entry['row']==archive[k],k)
                    subset.update(raw[k])
                stats['opening'] += 1
                view = view['projection']
                small = view['map']
                verify(small['revision']==revision,'opening revision')
                for label,values in small['rows'].items():
                    verify(all(mapping['rows'][label].get(k)==v for k,v in values.items()),label)
            verify(view['revision']==revision,prefix)
            for name,table in (('companies',companies),('primary',paths)):
                verify(view[name]=={k:table[k] for k in subset},prefix+' '+name)
    unknown = {k for k in held if paths[k][0]=='unknown'}
    stats.update(investors=len(investors),companies=len(held),unknown=len(unknown),
                 unknownLinks=sum(len(unknown.intersection(v)) for _,v in investors.values()))
    return dict(run=read(data/'company-coverage.json')['run'],revision=revision,stats=dict(stats),
                investors=investors,unknown=sorted(unknown),history=events,
                similar={n:sorted(keys) for n,keys in similar.items() if n and len(keys)>1})
