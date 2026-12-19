"""Small, reproducible company-page projections over the already public release."""
from collections import defaultdict
import json
import re

from investor_scope import role_only
from sector_atlas import PARTS


def disclosed(events):
    """Keep undated observations for participation, never order them ahead of dated ones."""
    return sorted(events, key=lambda e: (e[1] or '', e[0]), reverse=True)


def investors(events):
    return {href: name for event in events for name, href in event[4]
            if not role_only(name) and re.fullmatch(r'institution\.html\?id=[0-9a-f]{24}', href)}


def comparisons(key, pool, rows, rounds, paths, parties):
    # Distinct IDs even when companies share a display name. No shared-name matching.
    result = []
    for other in pool:
        if other == key:
            continue
        row = rows[other]
        latest = next((e for e in rounds[other] if e[1]), None)
        shared = [n for href, n in parties[other].items() if href in parties[key]]
        names = list(investors([latest]).values()) if latest else []
        result.append(dict(id=other, name=row['name'], location=row.get('location'),
                           legal=row.get('registeredName'), direction=paths[other][3],
                           last=latest[:4] if latest else [], common=shared[:3],
                           investors=names[:2]))
        if len(result) == 3:
            break
    return result


def project(rows, paths, eligible, topics, values, changes):
    rounds, parties = {}, {}
    directions, groups = defaultdict(list), defaultdict(list)
    for key, row in rows.items():
        seen = {e[0]: e for e in row['events'] if e[0].partition('=')[2] in eligible[key]}
        rounds[key] = disclosed(seen.values())
        parties[key] = investors(rounds[key])
    def rank(key):
        events = rounds[key]
        return ((events[0][1] or '') if events else '', key)
    for key in sorted(rows, key=rank, reverse=True):
        root, _, group, leaf = paths[key][:4]
        if root == 'unknown' or not group or group == '待细分':
            continue
        groups[root, group].append(key)
        if leaf:
            directions[root, group, leaf].append(key)
    # When no comparable product is known, expose actual portfolio links separately.
    portfolios = defaultdict(list)
    for key in sorted(rows):
        for e in rounds[key]:
            if e[1]:
                for href in investors([e]):
                    portfolios[href].append((e[1], key, e[0], e[2]))
    for records in portfolios.values():
        records.sort(reverse=True)
    for key, row in rows.items():
        root, _, group, leaf = paths[key][:4]
        pool = directions.get((root, group, leaf), [])
        exact = len(pool) > 1
        if not exact:
            pool = groups.get((root, group), [])
        item = {'events': [e[0].partition('=')[2] for e in rounds[key]]}
        if len(pool) > 1:
            item.update(exact=exact, count=len(pool)-1,
                        peers=comparisons(key, pool, rows, rounds, paths, parties))
        elif parties[key]:
            alternatives = []
            for href, name in parties[key].items():
                for day, other, deal, stage in portfolios[href]:
                    if (other != key and all(e[0] != deal for e in rounds[key])
                            and all(a[2] != other for a in alternatives)):
                        alternatives.append([href, name, other, rows[other]['name'], day, deal, stage])
                        break
                if len(alternatives) == 3:
                    break
            if alternatives:
                item['portfolio'] = alternatives
        if key in topics:
            item['topics'] = [[PARTS.get(code, code), label, reason, href]
                              for code, label, reason, href in topics[key]]
        if key in changes:
            item['changes'] = changes[key]
        prices = {e[0]: values[e[0]] for e in row['events'] if e[0] in values}
        if prices:
            item['values'] = prices
        yield key, item


def publish(records):
    def read(name):
        return json.loads((records / (name+'.json')).read_bytes())
    paths = {k:v for i in '0123456789abcdef' for k,v in read('primary-'+i).items()}
    eligible = {k:{e[3] for e in events} for root in read('answer-primary')['roots']
                for k, _, _, events, *_ in read('sector-view-'+root)}
    rows = {k:v for path in sorted(records.glob('company-??.json'))
            for k,v in json.loads(path.read_bytes()).items() if not v.get('redirect')}
    if set(rows) != set(paths) or set(rows) != set(eligible):
        raise ValueError('Company and sector snapshots do not match')
    # A shared financing has one sector-index entry and two original profiles.
    for key,row in rows.items():
        eligible[key].update(row.get('sharedEvents', ()))
    topics = {r[0]:r[2] for r in read('sector-view-embodied')}
    values = {v['href']:v['valuation'] for path in sorted(records.glob('deal-??.json'))
              for v in json.loads(path.read_bytes()).values() if v.get('valuation') and v.get('href')}
    # Read only the public company index. Avoid loading whole change shards per browser.
    updates = defaultdict(list)
    index = records / 'investor-changes.json'
    if index.exists():
        for i in range(read('investor-changes')['shards']):
            data = read('investor-changes-'+str(i))
            for tag, ids in data['index'].items():
                if not tag.startswith('company:'):
                    continue
                for signal in ids:
                    r = data['signals'][signal]
                    if r.get('kind') in ('source','disclosure','conflict'):
                        updates[tag[8:]].append({k:r.get(k) for k in
                            ('kind','title','changeDate','sources','observedAt','signalId')})
    buckets = defaultdict(dict)
    for key, item in project(rows, paths, eligible, topics, values, read('industry-business-changes')):
        if key in updates:
            latest = sorted(updates[key], key=lambda s:(s['changeDate'],s['observedAt'] or '',s['signalId']), reverse=True)
            for signal in latest:
                title = signal['title'] or ''
                if signal['kind']=='disclosure' and '融资披露' in title and any(
                    day == signal['changeDate'] and stage and stage in title and
                    (not amount or amount in title or title.endswith('· '+stage))
                    for _, day, stage, amount, *_ in rows[key]['events']):
                    continue
                item['signal'] = {k:signal[k] for k in ('title','changeDate','sources')}
                break
        buckets[key[:2]][key] = item
    for prefix, data in buckets.items():
        (records / f'company-overview-{prefix}.json').write_text(
            json.dumps(data, ensure_ascii=False, separators=(',', ':')))
