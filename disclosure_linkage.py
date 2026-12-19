"""Screen nearby reports for review. Only reviewed identities can merge events."""
from collections import defaultdict
from datetime import date
from functools import lru_cache
import json
import re

from record_identity import normalized_name, shared_members, stable_id


def brand_key(value):
    name = normalized_name(value)
    # Do not strip a Chinese location or subsidiary designation.
    return ''.join(re.sub(r'\([a-z][a-z0-9. &_-]*\)$', '', name).split())


def candidates(rows, ledger=()):
    evidence = {stable_id('event', 'cv:flash:'+str(e['id'])): e for e in ledger
                if str(e['id']).isdigit()}
    by_name = defaultdict(list)
    pairs = {}
    for row in sorted(rows, key=lambda r:(r[3],r[0])):
        try:
            day = date.fromisoformat(row[3]).toordinal()
        except ValueError:
            continue
        actors = set(row[7])
        report = evidence.get(row[0])
        if report and report['day'] == row[3]:
            actors.update(report.get('investors', ()))
        actors = {''.join(normalized_name(v).split()) for v in actors
                  if isinstance(v,str) and v.strip() and v.strip() not in ('未披露','未列明','未知')}
        names = {brand_key(v) for v in (row[1], *row[2]) if isinstance(v,str)}
        for name in names:
            if len(name) < 2:
                continue
            nearby = by_name[name]
            nearby[:] = [x for x in nearby if day-x[0] <= 7]
            for prior, other, prior_actors in nearby:
                if other[11] == row[11] or other[0] == row[0]:
                    continue
                if other[5] and row[5] and other[5] != row[5]:
                    continue
                common = actors & prior_actors
                # A one-investor disclosure is common at seed stage. Exact
                # day and round qualify it for review only, never a union.
                same_slot = day == prior and row[5] and row[5] == other[5]
                if len(common) >= 2 or (common and same_slot):
                    pair = (other[0],row[0])
                    pairs[pair] = dict(events=list(pair), days=day-prior, shared=len(common))
            nearby.append((day,row,actors))
    return [pairs[key] for key in sorted(pairs)]


def check_reviewed(rows, identity, decisions, load, *, window=None):
    """Verify both old links and the surviving record against pinned evidence."""
    indexed = {r[0]:r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError('Duplicate financing search ID')
    checked = []
    for rule in decisions:
        if not rule.get('reportPins'):
            continue
        key = stable_id('event',rule['id'])
        expected = rule['reportPins'][rule['id']]
        due = window and window[0] <= expected['day'] <= window[1]
        if not due and key not in indexed and not any(stable_id('event',i) in indexed for i in rule['members']):
            continue
        cid = stable_id('company',rule['companyId'])
        row = indexed.get(key)
        if (not row or row[11] != 'company.html?id='+cid or row[3] != expected['day']
                or row[5] != expected['round'] or row[6] not in ('','未披露')
                or sorted(row[7]) != sorted(rule['namedInvestors'])):
            raise ValueError('Reviewed financing mismatch: '+key)
        deal = load('deal',key)
        if not all(x['url'] in deal['sources'] for x in rule['reportPins'].values()):
            raise ValueError('Reviewed financing source missing: '+key)
        for member in rule['members']:
            old = stable_id('event',member)
            old_cid = stable_id('company',rule['reportPins'][member]['companyId'] or member)
            if (old in indexed or identity['deal'].get(old) != key
                    or (load('deal',old) or {}).get('redirect') != key
                    or (old_cid != cid and (identity['company'].get(old_cid) != cid
                        or (load('company',old_cid) or {}).get('redirect') != cid))):
                raise ValueError('Reviewed financing redirect missing: '+old)
            checked.append(dict(report=old,deal=key,company=cid))
    return checked


def check_shared_indexes(root, shared):
    """Check derived views after both the daily build and later classification refreshes."""
    if not shared:
        return
    expected = {p['primary']:p['owners'][0] for p in shared}
    wanted = {key for p in shared for key, *_ in shared_members(p)}
    seen = {}
    for path in root.glob('industry-current-events-*.json'):
        for event in json.loads(path.read_bytes()):
            if event[0] in wanted:
                if event[0] in seen:
                    raise ValueError('Duplicate shared sector event: ' + event[0])
                seen[event[0]] = event[8]
    if seen != expected:
        raise ValueError('Shared financing totals changed')
    @lru_cache(maxsize=12)
    def overview_for(prefix):
        return json.loads((root/f'company-overview-{prefix}.json').read_bytes())

    for pair in shared:
        for owner in pair['owners']:
            overview = overview_for(owner[:2])
            links = overview[owner]['events']
            if links.count(pair['primary']) != 1 or any(k in links for k,*_ in shared_members(pair)[1:]):
                raise ValueError('Missing shared company history: ' + owner)


def check_archive_links(root, groups, *, shared=(), allocations=(), scope=()):
    """Read final search, detail and reverse links, including years outside the daily window."""
    reviewed = [g for g in groups if g.get('reviewedPairs')]
    reviewed.extend(dict(canonical=p['owners'][0], archives={}, shared=True, matchingRecords=[p])
                    for p in shared)
    if not reviewed and not allocations:
        return 0

    @lru_cache(maxsize=12)
    def shard(stem):
        return json.loads((root / (stem + '.json')).read_bytes())

    def record(kind, key):
        return shard(kind + '-' + key[:2]).get(key, {})

    identity = shard('identity')
    extensions = {p['primary']:p for p in shared if p.get('priorReport')}
    wanted = {p[field] for g in reviewed for p in g['matchingRecords'] for field in ('primary','other')}
    wanted.update(key for p in shared for key,*_ in shared_members(p))
    wanted.update(p['event'] for p in allocations)
    rows = {}
    for year in shard('manifest')['years']:
        for row in json.loads((root / f'search-{year}.json').read_bytes()):
            if row[0] in wanted:
                if row[0] in rows or year != row[3][:4]:
                    raise ValueError('Duplicate or misplaced search result: ' + row[0])
                rows[row[0]] = row
    for spec in allocations:
        key, owner = spec['event'], spec['owner']
        extension = next((v for v in scope if v.get('extendAllocation') and v['reports'][0]['id']==key), {})
        extra = extension.get('reports', [])[1:]
        deal = record('deal', key)
        price = spec['contribution']
        transfer = price['basis'] == '转让对价'
        day, stage, _ = spec['signature']
        displayed = [day, '股权转让' if transfer else stage, '未披露']
        href = 'deal.html?id='+key
        target = 'company.html?id='+owner
        names = list(dict.fromkeys([*spec['reportedInvestors'],
                    *(n for p in extra for n in p['investors']), spec['investor']]))
        parties = [[n,'institution.html?id='+stable_id('institution',n)] for n in names]
        allocation = dict(price, institutionId=stable_id('institution', spec['investor']))
        prices = [allocation] + [dict(v,institutionId=stable_id('institution',n))
                                 for n,v in extension.get('allocations',{}).items()]
        reports = deal.get('observations', [])
        originals = [p['rawName'] for p in deal.get('participation', []) if p.get('observationId') == key]
        row = rows.get(key)
        if (deal.get('href') != href or deal.get('companyHref') != target
                or [deal['day'], deal['stage'], deal['amount']] != displayed
                or deal['parties'] != parties or deal['investors'] != names
                or sorted(deal.get('partyAllocations', []), key=lambda p:p['institutionId'])
                   != sorted(prices, key=lambda p:p['institutionId']) or deal.get('allocationConflicts')
                or not {price['source'], spec['corroboration']} <= set(deal['sources'])
                or len(reports) != 1+len(extra) or reports[0]['id'] != key or reports[0]['companyId'] != owner
                or [reports[0]['raw'][f] for f in ('date','round','amount')] != spec['signature']
                or sorted(originals) != sorted(spec['reportedInvestors'])
                or (row is None) != transfer
                or row and (row[11] != target or [row[3],*row[5:7]] != displayed or row[7] != names)):
            raise ValueError('Single-party allocation mismatch: ' + key)
        events = [e[:6] for e in record('company',owner)['events'] if e[0] == href]
        if events != [[href, *displayed, parties, deal['sources']]]:
            raise ValueError('Allocation timeline mismatch: ' + key)
        for name in names:
            events = record('institution',stable_id('institution',name))['events']
            if [[*e[2:5],e[7]] for e in events if e[0] == href] != [[*displayed,target]]:
                raise ValueError('Allocation backlink mismatch: ' + key)
    for group in reviewed:
        cid = group['canonical']
        company = record('company',cid)
        for old in group['archives'].keys() - {cid}:
            if identity['company'].get(old) != cid or record('company',old).get('redirect') != cid:
                raise ValueError('Missing company redirect: ' + old)
        for pair in group['matchingRecords']:
            key, old = pair['primary'], pair['other']
            row = rows.get(key)
            deal = record('deal',key)
            # The two original signatures stay immutable, even when a
            # reviewed source supplies an amount for the displayed round.
            displayed = list(pair['signature'])
            if correction := pair.get('reviewedAmount'):
                if correction['source'] not in deal.get('sources', []):
                    raise ValueError('Missing reviewed amount source: ' + key)
                displayed[2] = correction['value']
            if (not row or old in rows or identity['deal'].get(old) != key
                    or record('deal',old).get('redirect') != key
                    or deal.get('href') != 'deal.html?id='+key
                    or row[11] != deal['companyHref'] or row[11] != 'company.html?id='+cid
                    or row[1] != deal['company'] or row[1] != company['name']
                    or [row[3],row[5],row[6] or ''] != displayed
                    or [deal['day'],deal['stage'],deal['amount'] or ''] != displayed):
                raise ValueError('Broken archive link: ' + key)
            reports = deal.get('observations', [])
            prior = not group.get('shared') and key in extensions
            if prior:
                # Recheck the initial pair before checking the extended round below.
                if old != extensions[key]['priorReport']['id']:
                    raise ValueError('Unexpected prior report: ' + old)
                reports = [r for r in reports if r['id'] in (key,old)]
            members = (shared_members(pair) if group.get('shared') else
                       [(key,pair['owners'][0],pair['signature'],[]),
                        (old,pair['owners'][1],pair['otherSignature'],[])])
            if ([(r['id'],r.get('companyId')) for r in reports] != [(k,o) for k,o,_,_ in members]
                    or not set(pair['reviewSources']) <= set(deal['sources'])):
                raise ValueError('Missing original disclosure: ' + key)
            for report, (event, _, signature, _) in zip(reports, members, strict=True):
                if group.get('shared') and event != key and (event in rows or identity['deal'].get(event) != key
                        or record('deal',event).get('redirect') != key or not record('deal',event).get('observation')):
                    raise ValueError('Lost original event link: ' + event)
                raw = report['raw']
                if ([raw.get(f) or '' for f in ('date','round','amount')] != signature
                        or not {url for url in json.loads(raw.get('sources_json') or '[]')
                                if isinstance(url,str) and url.startswith(('https://','http://'))} <= set(deal['sources'])):
                    raise ValueError('Changed original disclosure: ' + report['id'])
            names = [n for n,_ in deal['parties']]
            observed = ({r['name'] for r in deal['participation'] if r['observationId'] in (key,old)}
                        if prior else set(names))
            if (len(observed) != pair['investorCount'] or not observed <= set(names) or len(names) != len(set(names))
                    or names != row[7] or names != deal['investors']
                    or ('reviewedInvestors' in pair and sorted(observed) != sorted(pair['reviewedInvestors']))
                    or set(names).intersection(pair.get('participants',{}))):
                raise ValueError('Changed investors: ' + key)
            links = {'deal.html?id='+k for k,*_ in members}
            for actor, role in pair.get('roleEvidence', {}).get('contextOnly', {}).items():
                inst = record('institution',stable_id('institution',actor))
                if (actor in names or any(e[0] in links for e in inst.get('events', []))
                        or not any(p.get('rawName') == actor and not p.get('name') and p.get('status') == role
                                   and p.get('observationId') == old for p in deal['participation'])):
                    raise ValueError('Incorrect archived participant role: ' + key)
            if correction := pair.get('investorCorrection'):
                old_id = stable_id('institution',correction['reported'])
                old_inst = record('institution',old_id)
                if (old_id in identity['institution'] or old_inst.get('redirect')
                        or any(e[0] in links for e in old_inst.get('events', []))):
                    raise ValueError('Investor correction escaped its round: ' + key)
            events = [e for e in company['events'] if e[0] in links]
            if len(events) != 1 or events[0][:6] != [deal['href'], *displayed, deal['parties'], deal['sources']]:
                raise ValueError('Company event mismatch: ' + key)
            if group.get('shared'):
                if (deal.get('sharedBrand') != pair['brand'] or not record('deal',old).get('observation')
                        or len(set(pair['owners'])) != 2):
                    raise ValueError('Missing shared disclosure anchor: ' + key)
                if [p[0] for p in deal.get('sharedProfiles', [])] != ['company.html?id='+k for k in pair['owners']]:
                    raise ValueError('Lost shared profile links: ' + key)
                for event, _, _, actors in members:
                    originals = [r['rawName'] for r in deal.get('participation', [])
                                 if r.get('observationId') == event]
                    if sorted(originals) != sorted(actors):
                        raise ValueError('Lost original investors: ' + event)
                for owner in pair['owners']:
                    profile = record('company', owner)
                    visible = [e[:6] for e in profile.get('events', []) if e[0] in links]
                    if (owner in identity['company'] or profile.get('redirect')
                            or profile.get('sharedEvents', []).count(key) != 1
                            or visible != [events[0][:6]]):
                        raise ValueError('Lost shared profile or participants: ' + owner)
            for _,href in deal['parties']:
                inst = record('institution',href.partition('?id=')[2])
                back = [e for e in inst['events'] if e[0] in links]
                if (len(back) != 1 or back[0][0] != deal['href'] or back[0][7] != row[11]
                        or back[0][2:5] != displayed):
                    raise ValueError('Investor backlink mismatch: ' + key)
    # A prior archive pair and a new cross-profile group can share a primary.
    return sum(len(g['matchingRecords']) for g in reviewed)
