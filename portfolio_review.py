"""Offline candidate review for a guarded Pages snapshot. Never writes business tables."""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
from unicodedata import normalize
from urllib.parse import urlsplit

from portfolio_audit import inspect_site, read


def normalized(text):
    return ''.join(x for x in normalize('NFKC', text).casefold() if x.isalnum())


def token(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode()).hexdigest()


def candidates(companies, websites):
    groups = defaultdict(set)
    for key, row in companies.items():
        legal = row.get('registeredName') or (row['name'] if row['name'].endswith('公司') else '')
        code = (row.get('registration') or {}).get('creditCode', '')
        if re.fullmatch('[A-Z0-9]{18}', code):
            groups['registration', code].add(key)
        for name in [row['name'], legal, *row.get('formerNames', []), *row.get('aliases', [])]:
            if not isinstance(name, str):
                continue
            for part in [name, *re.split('[/／|、]', name)]:
                label = normalized(part)
                if len(label) >= 3:
                    groups['alias', label].add(key)
                if part.endswith('公司'):
                    stem = re.sub('(?:有限责任公司|股份有限公司|有限公司|股份公司|集团有限公司)$', '', label)
                    if len(stem) >= 5:
                        groups['legalStem', stem].add(key)
        for event in row.get('events', []):
            if event_id(event):
                groups['sharedEvent', event_id(event)].add(key)
        if key in websites:
            host = urlsplit(websites[key]['url']).hostname
            if host:
                groups['website', host.removeprefix('www.')].add(key)
    pairs = defaultdict(set)
    for (reason, _), keys in groups.items():
        for pair in combinations(sorted(keys), 2):
            pairs[pair].add(reason)
    return pairs


def event_id(event):
    match = re.search(r'[?&]id=([a-f0-9]{24})(?:&|$)', event[0] or '')
    return match[1] if match else None


def event_index(companies):
    index = defaultdict(list)
    for key, row in companies.items():
        for event in row.get('events', []):
            eid = event_id(event)
            if not eid or len(event) < 6:
                raise ValueError('Incomplete event on ' + key)
            day, stage, amount = event[1:4]
            if (not re.fullmatch(r'\d{4}-\d\d-\d\d', day or '') or not stage
                    or not amount or '未' in amount):
                continue
            pin = token([key, eid, [row['name'], row.get('registeredName'), event]])
            index[day, stage, amount].append(dict(company=key, name=row['name'], event=eid,
                pin=pin, investors=event[4], sources=event[5]))
    return index


def review(companies, websites, investors):
    links = defaultdict(set)
    for investor, (_, keys) in investors.items():
        for key in keys:
            links[key].add(investor)
    pairs = candidates(companies, websites)
    matches = defaultdict(list)
    groups = []
    # Expand each flagged financing signature to ALL participants, including
    # differently named records. A shared amount alone cannot confirm identity.
    for signature, entries in sorted(event_index(companies).items()):
        found = False
        for x, y in combinations(sorted(entries, key=lambda r: r['company']), 2):
            pair = x['company'], y['company']
            if pair in pairs and x['event'] != y['event']:
                matches[pair].append([x['event'], y['event']])
                found = True
        if found:
            groups.append(dict(signature=signature, members=entries, status='review_only'))
    rows = [dict(ids=[a,b], names=[companies[a]['name'],companies[b]['name']],
                 reasons=sorted(reasons), sharedInvestors=sorted(links[a] & links[b]),
                 matches=matches[a,b]) for (a,b),reasons in sorted(pairs.items())]
    return dict(pairs=rows, financing=groups, distinctCompanies=len({k for p in pairs for k in p}),
                exactPairs=sum(bool(r['matches']) for r in rows),
                exactMatches=sum(len(r['matches']) for r in rows))


def run(root):
    audit = inspect_site(root)
    base = root/'records'
    marker = read(base/'company-coverage.json')
    if marker.get('publicationGuard') != 1 or marker['run'] != audit['run']:
        raise ValueError('Missing guarded release')
    companies, websites = {}, {}
    for i in range(256):
        for k, row in read(base/f'company-{i:02x}.json').items():
            if not k.startswith(f'{i:02x}'):
                raise ValueError('Invalid company shard')
            if not row.get('redirect'):
                companies[k] = row
    for i in range(16):
        page = read(base/f'website-{i:x}.json')
        if page['run'] != marker['run']:
            raise ValueError('Mixed website receipt')
        websites.update(page['facts'])
    if len(companies) != marker['companies'] or not websites.keys() <= companies.keys():
        raise ValueError('Company inventory mismatch')
    return dict(run=marker['run'], stats=audit['stats'], **review(companies, websites, audit['investors']))


if __name__ == '__main__':
    import sys
    print(json.dumps(run(Path(sys.argv[1])), ensure_ascii=False))
