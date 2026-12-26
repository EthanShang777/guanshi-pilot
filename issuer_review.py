"""Explicit issuer decisions for the public projection. Never mutate the ledger."""
from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path

from record_identity import stable_id, reconcile_disclosures, normalized_name


def reviews():
    return json.loads(Path(__file__).with_name('issuer-reviews.json').read_bytes())


def project(active, labels, groups):
    owners, records, originals = {}, defaultdict(set), {}
    for raw_id, row in active.items():
        raw = row['company_id'] or raw_id
        owner, event = stable_id('company', raw), stable_id('event', raw_id)
        owners[owner] = raw
        records[owner].add(event)
        originals[event] = raw_id, owner
    links, pairs = {}, []
    for group in groups:
        target = group['canonical']
        if target not in owners:
            continue  # partial builds; the final gate requires all reviewed groups
        if group.get('portfolioName'):
            for old in group['archives']:
                if records[old]:
                    raise ValueError('Portfolio acquired financing records: '+old)
                links[old] = target
            continue
        label = labels[target]
        if (group['registeredName'] != label['registeredName'] or group['name'] != label['name']
                or not group['sources']):
            raise ValueError('Unverified issuer '+target)
        for old, events in group['archives'].items():
            if records[old] - set(events) or old == target or old in links:
                raise ValueError('Unexpected issuer history '+old)
            for event in events:
                raw_id, owner = originals[event]
                row = active[raw_id]
                if owner not in (old, target) or row.get('identityDecision', {}).get('sharedBrand'):
                    raise ValueError('Issuer changed '+event)
                if normalized_name(row['company_name']) not in {
                        normalized_name(n) for n in (label['registeredName'], label['name'], *label['aliases'])}:
                    raise ValueError('Unreviewed issuer name '+event)
                active[raw_id] = dict(row, company_id=owners[target])
            links[old] = target
        if pair := group.get('duplicate'):
            pairs.append(dict(canonical=target, sameDisclosure=dict(pair, reason=group['reason'],
                              reviewSources=group['sources']), sources=group['sources']))
        if fix := group.get('correction'):
            raw_id, owner = originals[fix['id']]
            row = active[raw_id]
            if (row.get('identityDecision') or [row[f] for f in ('date','round','amount')] != fix['before']
                    or stable_id('company',row['company_id']) != target):
                raise ValueError('Recheck standalone amount '+fix['id'])
            decision = dict(reason=group['reason'], sources=group['sources'],
                            fields=dict(zip(('round','amount'),fix['after'],strict=True)),
                            archiveOwners={fix['id']:owner})
            active[raw_id] = dict(row, identityDecision=decision, observations=[row])
    merged = reconcile_disclosures(active, pairs)
    for item in pairs:
        pair = item['sameDisclosure']
        result = active[originals[pair['primary']][0]]
        decision = result['identityDecision']
        decision['archiveOwners'] = {k:originals[k][1] for k in (pair['primary'], pair['other'])}
        # Reuse the institution resolver for obsolete role-decorated names.
        # An institution still active elsewhere must keep its own identity.
        decision['participantAliases'] = pair.get('obsoleteRoles', {})
        decision['localAliases'] = pair.get('aliases', {})
    return links, merged


def conflicts(companies, claims):
    """An alias may describe a co-issuer. Only owner-bound identifiers can block."""
    import re
    credits, legal = defaultdict(set), defaultdict(set)
    for key, row in companies.items():
        registration = row.get('registration') or {}
        code = (registration.get('creditCode') or '').strip().upper()
        if re.fullmatch('[0-9A-HJ-NPQRTUWXY]{18}', code):
            credits[code].add(key)
        for name in (registration.get('registeredName'), row.get('registeredName'),
                     row.get('name'), *claims.get(key, ())):
            value = normalized_name(name)
            if value and len(value) > 5 and value.endswith((
                    '公司','合伙企业(有限合伙)','株式会社',' inc.',' corp.',' ltd.',' limited',' gmbh',' llc')):
                legal[value].add(key)
    errors, pending = set(), set()
    for owners in credits.values():
        if len(owners)>1:
            errors.add(('issuer_credit_split', *sorted(owners)))
    for name, owners in legal.items():
        if len(owners)<2:
            continue
        ids = tuple(sorted(owners))
        # Historical offshore listing and mainland operating vehicle need issuer evidence.
        if (name == '优酷影视有限公司' and ids == ('43270ed50e22fabe4d7ee2c4','e449476b0eca1058918ee1da')):
            pending.add(('listing_vehicle', *ids))
        elif not name.endswith(('公司','合伙企业(有限合伙)')):
            pending.add(('jurisdiction_required', *ids))
        else:
            errors.add(('issuer_legal_split', *ids))
    return errors, pending


def namesake_review(companies, index):
    """Review hints only. Compare counted events, not shared company timelines."""
    from disclosure_linkage import brand_key
    from financing_review import money
    groups, events = defaultdict(list), defaultdict(list)
    for k, company in companies.items():
        if company.get('name') and not company.get('redirect'):
            name = brand_key(company['name'])
            if name:
                groups[name].append(k)
    owners = {k for ids in groups.values() if len(ids)>1 for k in ids}
    for row in index.values():
        owner = row[11].removeprefix('company.html?id=')
        if owner in owners:
            actors = {normalized_name(n).replace(' ', '') for n in row[7]
                      if n and n not in ('未披露', '未列明', '未知')}
            events[owner].append((row, actors, money(row[6] or '')))
    results = []
    for name, ids in sorted(groups.items()):
        for left, right in combinations(sorted(ids), 2):
            signals = []
            for a, first, price in events[left]:
                for b, second, other in events[right]:
                    common = len(first & second)
                    day = bool(a[3] and a[3] == b[3])
                    stage = bool(a[5] and a[5] == b[5])
                    amount = bool(price and price == other)
                    undated = not a[3] or not b[3]
                    if day or (common and amount) or (undated and stage and (common or amount)):
                        signals.append([a[0], b[0], day, stage, amount, common])
            results.append(dict(name=name, owners=[left,right], signals=sorted(signals)))
    return results


def disclosed_claims(companies, profiles, claims):
    """Read both verified profile fields. Do not promote tentative profile hints."""
    for k, profile in profiles.items():
        if k in companies and not profile.get('pending'):
            for field in ('legal', 'disclosedLegal'):
                if profile.get(field):
                    claims[k].add(profile[field])


def audit(root, index, identity, record, groups):
    """Verify the actual shards, including previously reviewed redirects, before upload."""
    from issuer_quarantine import digest, review_queue, timeline
    companies, claims = {}, defaultdict(set)
    events, bindings = {}, defaultdict(set)
    for path in root.glob('company-??.json'):
        for k, row in json.loads(path.read_bytes()).items():
            if not row.get('redirect'):
                events[k] = timeline(row)
                companies[k] = {f:row.get(f) for f in ('name','registeredName','registration')}

    def bind(event, name, expected=None, source=None):
        event = identity['deal'].get(event, event)
        if name and event in index:
            owner = index[event][11].removeprefix('company.html?id=')
            if expected is None or identity['company'].get(expected, expected) == owner:
                claims[owner].add(name)
                bindings[owner].add(digest([event, name, source]))

    for event in json.loads(Path('ledger.json').read_bytes())['events']:
        bind(stable_id('event','cv:flash:'+str(event['id'])), event.get('registered_name'), source=event.get('sources'))
    for k, fact in json.loads((root/'recent-company-evidence.json').read_bytes())['facts'].items():
        bind(fact.get('eventId'), fact.get('declaredName'), k, fact)
    profiles = json.loads((root/'financing-profiles.json').read_bytes())
    disclosed_claims(companies, profiles, claims)
    errors, pending = conflicts(companies, claims)
    for k, profile in profiles.items():
        if k in claims:
            bindings[k].add(digest(profile))
    quarantine = review_queue(errors, companies, claims, events, index, identity, record, bindings)
    # Reviewed profile pins must follow a redirect in the same release.
    for event, review in json.loads(Path('daily-profile-review.json').read_bytes()).items():
        if not review.get('disclosedLegal') or review.get('hold'):
            continue
        k = review['company']
        if (k not in companies or event not in index or index[event][11] != 'company.html?id='+k
                or index[event][3] != review['day']
                or normalized_name(companies[k].get('registeredName') or companies[k]['name'])
                    != normalized_name(review['disclosedLegal'])
                or profiles.get(k, {}).get('disclosedLegal') != review['disclosedLegal']):
            errors.add(('issuer_profile_binding',k,event))
    for g in groups:
        k = g['canonical']
        co = record('company', k)
        if k not in companies or normalized_name(co.get('registeredName') or co.get('name')) != normalized_name(g['registeredName']):
            errors.add(('issuer_registration',k))
        for old in g['archives']:
            if identity['company'].get(old)!=k or record('company',old).get('redirect')!=k:
                errors.add(('issuer_redirect',old))
        if g.get('portfolioName') and not co.get('portfolioDisclosures'):
            errors.add(('issuer_portfolio',k))
        if g.get('pending'):
            pending.add(('separate_until_confirmed',k))
        timeline = [e[0] for e in co.get('events',())]
        for event in g['financings']:
            if (event not in index or index[event][11]!='company.html?id='+k
                    or timeline.count('deal.html?id='+event)!=1):
                errors.add(('issuer_timeline',k,event))
        if fix := g.get('correction'):
            item = record('deal',fix['id'])
            history = item.get('observations') or []
            if ([item.get('stage'),item.get('amount')] != fix['after']
                    or len(history)!=1 or history[0]['id']!=fix['id']
                    or [history[0]['raw'].get(f) for f in ('date','round','amount')] != fix['before']):
                errors.add(('issuer_amount',fix['id']))
        if not (pair := g.get('duplicate')):
            continue
        primary, old = pair['primary'], pair['other']
        deal = record('deal', primary)
        if (old in index or identity['deal'].get(old)!=primary or record('deal',old).get('redirect')!=primary
                or 'deal.html?id='+old in timeline
                or [deal.get(f) for f in ('day','stage','amount')] != pair['signature']
                or [x['id'] for x in deal.get('observations',())] != [primary,old]
                or sorted(deal.get('investors',()))!=pair['investors']):
            errors.add(('issuer_duplicate',primary,old))
        for _, url in deal.get('parties',()):
            if not url:
                continue
            inst = url.removeprefix('institution.html?id=')
            back = [e for e in record('institution',inst).get('events',())
                    if e[0] in ('deal.html?id='+primary,'deal.html?id='+old)]
            if len(back)!=1 or back[0][0]!=deal['href'] or back[0][7]!=deal['companyHref']:
                errors.add(('issuer_backlink',primary,inst))
    return dict(quarantine=quarantine, companies=len(companies), reviewed=len(groups), pending=sorted(pending),
                namesakes=namesake_review(companies,index),
                retained=sum(len(g['financings']) for g in groups),
                redirects=sum(len(g['archives']) for g in groups),
                duplicates=sum('duplicate' in g for g in groups)), errors


def sector_basis(preferred, visible, basis):
    """Keep a reviewed company-level basis without rewriting any dated sector."""
    if not basis or not preferred:
        return preferred
    def signature(event):
        return [event['key'], event['sectorId'], event['sub']]
    if signature(preferred) == basis[0]:
        return next((event for event in visible if signature(event)==basis[1]), preferred)
    return preferred
