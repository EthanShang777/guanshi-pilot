"""Evidence-backed identity decisions shared by intake and the public projection."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re
import unicodedata

RULES = Path(__file__).parent / "historical-financing" / "reviewed-identities.json"
PUBLIC_ID = re.compile(r"[a-f0-9]{24}")


@lru_cache(maxsize=1)
def reviewed_rules():
    return json.loads(RULES.read_text())


def snapshot_revision(rules):
    """Only the full financing projection can attest to the applied rule set."""
    encoded = json.dumps(rules, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    return {'version': rules['version'], 'reviewHash': sha256(encoded).hexdigest()}


def compatible_snapshot(identity, rules):
    return all(identity.get(k) == v for k, v in snapshot_revision(rules).items())


def stable_id(kind, key):
    return sha256((kind + key).encode()).hexdigest()[:24]


def normalized_name(name):
    return " ".join(unicodedata.normalize("NFKC", name or "").casefold().split())


def flatten(redirects, active):
    """Validate typed redirect targets and emit one hop even for historical chains."""
    resolved = {}
    for old, target in redirects.items():
        visited = {old}
        if old in active or not all(PUBLIC_ID.fullmatch(key) for key in (old, target)):
            raise ValueError(f"Invalid redirect: {old} -> {target}")
        while target in redirects:
            if target in visited:
                raise ValueError(f"Redirect cycle: {old}")
            visited.add(target)
            target = redirects[target]
        if target not in active:
            raise ValueError(f"Missing redirect target: {old} -> {target}")
        resolved[old] = target
    return dict(sorted(resolved.items()))


def source_urls(row):
    return json.loads(row.get("sources_json") or "[]")


def validate_disclosure(row, decision):
    """A cross-date disclosure may omit the stage. Never infer it for another ID."""
    pins = decision.get('reportPins')
    if not pins:
        return
    pin = pins[row['event_id']]
    actors = {p['name'] for p in json.loads(row.get('investors_json') or '[]')}
    if ((row['company_id'] or '') != pin['companyId'] or row['company_name'] != pin['name']
            or row['date_key'] != pin['day'] or (row['round'] or '') != pin['round']
            or row['amount'] not in (None, '', '未披露') or pin['url'] not in source_urls(row)
            or (actors != set(decision['namedInvestors']) and
                (actors or row['event_id'] == decision['id']))):
        raise ValueError('Reviewed disclosure changed: ' + row['event_id'])


def _event_lookup(rules):
    """Skip unrelated IDs, keeping earlier disclosure rules in their original order."""
    direct = {}
    signatures = ()
    for decision in rules['events']:
        candidates = (*signatures, decision)
        for key in (decision['id'], *decision['members']):
            direct.setdefault(key, candidates)
        if decision.get('disclosure'):
            signatures = candidates

    def lookup(row):
        return _match_event(row, direct.get(row['event_id'], signatures))
    return lookup


@lru_cache(maxsize=1)
def _current_event_lookup():
    rules = reviewed_rules()
    return rules, _event_lookup(rules)


def event_decision(row, rules=None):
    """Return a reviewed event only for explicit IDs or a reviewed disclosure signature."""
    if rules is None:
        rules = reviewed_rules()
        snapshot, lookup = _current_event_lookup()
        if rules is snapshot:
            return lookup(row)
    return _match_event(row, rules["events"])


def _match_event(row, candidates):
    for decision in candidates:
        if row["event_id"] in (decision["id"], *decision["members"]):
            validate_disclosure(row, decision)
            return decision
        match = decision.get("disclosure")
        if not match or row["round"] != match["round"] or row["date_kind"] not in match["dateKinds"]:
            continue
        if not match['reportingFrom'] <= row['date_key'] <= match['reportingThrough']:
            continue
        if row["company_id"] and row["company_id"] not in match["companyIds"]:
            continue
        if normalized_name(row["company_name"]) not in map(normalized_name, match["companyNames"]):
            continue
        if set(source_urls(row)) & set(match["urls"]) and row["amount"] in match["amounts"]:
            return decision
    return None


def company_indexes(rules):
    members, legal, disclosures = {}, defaultdict(set), defaultdict(set)
    for group in rules['companies']:
        for key in [group['id'], *group['memberIds']]:
            previous=members.setdefault(key,group)
            if previous['id']!=group['id']:
                raise ValueError(f'Company identity belongs to two reviewed groups: {key}')
        if name:=group.get('registeredName'):
            legal[normalized_name(name)].add(group['id'])
        for url in group.get('issuerEvidence', []):
            for alias in (group['name'], *group.get('aliases',[])):
                disclosures[(normalized_name(alias),url)].add(group['id'])
    return members,legal,disclosures


@lru_cache(maxsize=1)
def current_company_indexes():
    return company_indexes(reviewed_rules())


def company_rule(row, indexes, decision=None):
    members,legal,disclosures=indexes
    key=(decision or {}).get('companyId') or row['company_id'] or row['event_id']
    if key in members:return members[key]
    if row['company_id']:return None
    name=normalized_name(row['company_name'])
    matches=set(legal.get(name,()))
    for url in source_urls(row):
        matches.update(disclosures.get((name,url),()))
    return members[next(iter(matches))] if len(matches)==1 else None


def reviewed_company_id(row):
    group=company_rule(row,current_company_indexes(),event_decision(row))
    return group['id'] if group else row['company_id']


def normalize_rows(rows, rules=None, *, sourced_company_keys=None):
    rules = reviewed_rules() if rules is None else rules
    indexes=company_indexes(rules)
    decide=_event_lookup(rules)
    sourced_keys = {normalized_name(name): key for name, key in (sourced_company_keys or {}).items()}
    active, company_redirects, event_redirects = {}, {}, {}
    observations = defaultdict(list)
    for original in sorted(rows, key=lambda row: row["event_id"]):
        raw_company_id = original["company_id"] or original["event_id"]
        decision = decide(original)
        event_id = decision["id"] if decision else original["event_id"]
        identity = company_rule(original,indexes,decision)
        current = original
        company_key = identity["id"] if identity else None
        if not company_key and not original["company_id"]:
            company_key = sourced_keys.get(normalized_name(original["company_name"]))
        if company_key:
            if raw_company_id != company_key:
                company_redirects[stable_id("company", raw_company_id)] = stable_id("company", company_key)
            current = {**original, "company_id": company_key}
        if decision:
            observations[event_id].append(original)
        if event_id == original["event_id"]:
            active[event_id] = current
        else:
            event_redirects[stable_id("event", original["event_id"])] = stable_id("event", event_id)
    for event_id, originals in observations.items():
        if event_id not in active:
            raise ValueError(f"Missing reviewed transaction: {event_id}")
        preferred = active[event_id]
        decision = decide(preferred)
        originals.sort(key=lambda row: (row["event_id"] != event_id, row["event_id"]))
        if decision.get("disclosure") and any(row["round"] != decision["disclosure"]["round"] for row in originals):
            raise ValueError(f"Reviewed transaction no longer has the expected round: {event_id}")
        urls = list(dict.fromkeys([*decision.get('primarySources', []),
                                  *(url for row in originals for url in source_urls(row))]))
        active[event_id] = {**preferred, "sources_json": json.dumps(urls, ensure_ascii=False),
                            "observations": originals, "identityDecision": decision}
    return active, company_redirects, event_redirects


def reconcile_archives(active, groups, labels=None):
    """Resolve reviewed public IDs to the existing master key, leaving event IDs intact."""
    owners = {}
    for group in groups:
        if group['canonical'] not in group['archives'] or not group['sources']:
            raise ValueError('Incomplete archive review')
        variants = group.get('archiveNames', {})
        if (not set(variants) <= set(group['archives']) - {group['canonical']}
                or any(not isinstance(n, str) or not n.strip() for n in variants.values())):
            raise ValueError('Invalid archive name review')
        for key in group['archives']:
            if key in owners or not PUBLIC_ID.fullmatch(key):
                raise ValueError(f'Invalid or overlapping archive: {key}')
            owners[key] = group
    found = defaultdict(list)
    for event_id, row in active.items():
        key = stable_id('company', row['company_id'] or event_id)
        if key in owners:
            legal = owners[key].get('registeredName')
            label = (labels or {}).get(key, {})
            if legal and label.get('registeredName') != legal:
                raise ValueError(f'Recheck registered name: {key}')
            expected = owners[key].get('archiveNames', {}).get(key, owners[key]['name'])
            pinned = owners[key].get('eventNames', {}).get(key, {})
            if pinned and not label.get('name'):
                expected = pinned.get(stable_id('event', event_id), expected)
            if not legal and normalized_name(label.get('name') or row['company_name']) != normalized_name(expected):
                raise ValueError(f'Reviewed archive name changed: {key}')
            if group_name := label.get('registeredName'):
                target_label = (labels or {}).get(owners[key]['canonical'], {})
                if target_label.get('registeredName') != group_name:
                    review = owners[key].get('registrationEvidence', {}).get(key, {})
                    source = review.get('source', '')
                    if not (target_label.get('registeredName')
                            and review.get('current') == target_label['registeredName']
                            and review.get('previous') == group_name
                            and source.startswith('https://') and source in owners[key]['sources']):
                        raise ValueError(f'Conflicting archive registration: {key}')
            found[key].append(event_id)
    redirects = {}
    resolved = active.copy()
    for group in groups:
        target = group['canonical']
        if not any(key in found for key in group['archives']):
            continue
        for key, evidence in group['archives'].items():
            if not any(stable_id('event', e) == evidence for e in found[key]):
                raise ValueError(f'Recheck archive evidence: {key}')
        # Check the pre-merge owners. After remapping, even a swapped pair
        # would appear to belong to the same legal entity.
        if group.get('reviewedPairs'):
            originals = {stable_id('event', e): key for key in group['archives'] for e in found[key]}
            # Another round may carry the issuer evidence that links both
            # archives. Keep that event independent and scope spelling fixes
            # to its original participants, never to the institution globally.
            if proof := group.get('issuerEvent'):
                eid = proof['id']
                if originals.get(eid) != proof['owner'] or proof['source'] not in group['sources']:
                    raise ValueError('Recheck issuer event owner: ' + eid)
                event = next(e for e in found[proof['owner']] if stable_id('event', e) == eid)
                row = active[event]
                actors = {p['name'] for p in json.loads(row['investors_json'] or '[]')}
                aliases = proof['participantAliases']
                if ([row['date'],row['round']] != proof['signature'] or row.get('identityDecision')
                        or proof['source'] not in source_urls(row)
                        or any(a not in actors or b not in actors or
                               ''.join(normalized_name(a).split()) != ''.join(normalized_name(b).split())
                               for a,b in aliases.items())):
                    raise ValueError('Recheck issuer event evidence: ' + eid)
                resolved[event] = dict(row, archiveParticipantAliases=aliases)
            for pair in group['matchingRecords']:
                ids = [pair['primary'], pair['other']]
                # Earlier reviewed identity rules can put two reports under
                # the canonical ID before this pair is reconciled.
                expected_owners = set(group['archives'])
                if pair.get('sameArchive'):
                    expected_owners = {target}
                    if (pair['signature'][:2] != pair['otherSignature'][:2]
                            or not pair.get('otherSource') or pair['otherSource'] not in pair['reviewSources']):
                        raise ValueError('Recheck same-archive disclosure: ' + str(ids))
                if (set(pair['owners']) != expected_owners
                        or pair['owners'] != [originals.get(e) for e in ids]
                        or not pair.get('reviewSources') or pair.get('additionalReports')
                        or any(not url.startswith('https://') or url not in group['sources']
                               for url in pair['reviewSources'])):
                    raise ValueError('Recheck original owners or evidence: ' + str(ids))
                for name, role in pair.get('participants', {}).items():
                    if (role['source'] not in pair['reviewSources'] or role['name'] != name
                            or role['role'] != '财务顾问'):
                        raise ValueError('Unverified adviser: ' + name)
        primary = found[target][0]
        company_key = active[primary]['company_id'] or primary
        for key in group['archives']:
            if key != target:
                redirects[key] = target
                for event in found[key]:
                    resolved[event] = {**resolved[event], 'company_id': company_key}
    return resolved, redirects


def shared_members(pair):
    """Order raw disclosures independently of the two surviving profile IDs."""
    ids = [pair['primary'], pair['other']]
    owners = list(pair['owners'])
    signatures = [pair['signature'], pair['otherSignature']]
    if prior := pair.get('priorReport'):
        # The first profile already contains a reviewed, redirected archive.
        owners[0] = prior['originalOwner']
        ids.append(prior['id'])
        owners.append(prior['owner'])
        signatures.append(prior['signature'])
    for extra in pair.get('additionalReports', []):
        ids.append(extra['id'])
        owners.append(extra['owner'])
        signatures.append(extra['signature'])
    return list(zip(ids, owners, signatures, pair['reportedInvestors'], strict=True))


def shared_context(pair, reports):
    """Require both reviewed publications and both original issuer names for a role correction."""
    from datetime import date
    from urllib.parse import urlsplit
    from financing_review import money
    a,b = pair['signature'], pair['otherSignature']
    proof = pair['roleEvidence']
    roles = proof['contextOnly']
    left,right = map(set, pair['reportedInvestors'])
    links = proof['sources']
    hosts = {urlsplit(u).hostname for u in links}
    if (len(reports) != 2 or pair.get('priorReport') or pair.get('participantAliases')
            or pair.get('investorCorrection') or pair.get('aggregateOnly')
            or any(pair.get(k) for k in ('roundEvidence','additionalReports'))
            or not b[1] or a[1] == b[1] or not money(a[2]) or money(a[2]) != money(b[2])
            or abs((date.fromisoformat(a[0]) - date.fromisoformat(b[0])).days) > 7
            or [r['company_name'] for r in reports] != proof['issuers']
            or not all(proof['issuers']) or not left & right or not roles
            or not set(roles) <= right-left or not all(roles.values())
            or None in hosts or len(hosts) < 2 or not set(links) <= set(pair['reviewSources'])
            or any(v.get('amount') or v.get('role') or v.get('contribution') or v.get('side')
                   for r in reports for v in json.loads(r['investors_json']))):
        raise ValueError('Recheck shared roles: '+pair['primary'])
    return roles


def shared_reports(active, decisions):
    """Collapse reviewed reports only in the publication view. Never remap their issuers."""
    if not decisions:
        return {}
    keys = {stable_id('event', key): key for key in active}
    used, redirects, replacements = set(), {}, {}
    for pair in decisions:
        first, other = pair['primary'], pair['other']
        owners, sources = pair['owners'], pair['reviewSources']
        members = shared_members(pair)
        ids = [m[0] for m in members]
        prior = pair.get('priorReport')
        required = [key for key in ids if not prior or key != prior['id']]
        if (len(set(ids)) != len(ids) or used.intersection(ids)
                or len(owners) != 2 or owners[0] == owners[1]
                or not sources or not all(u.startswith('https://') for u in sources)
                or not pair['reason'] or not pair['brand']
                or any(r['owner'] not in owners for r in pair.get('additionalReports', []))):
            raise ValueError('Invalid shared financing evidence: ' + first)
        used.update(ids)
        if not any(k in keys for k in ids):
            continue
        if not all(k in keys for k in required):
            raise ValueError('Incomplete shared financing: ' + first)
        primary = active[keys[first]]
        earlier = primary.get('identityDecision', {})
        if prior:
            expected = {first:prior['originalOwner'], prior['id']:prior['owner']}
            if (prior['id'] in keys or prior['owner'] != owners[0]
                    or earlier.get('archiveOwners') != expected
                    or [stable_id('event', r['event_id']) for r in primary['observations']] != list(expected)
                    or any(earlier.get(k) for k in ('fields','participantAliases','participants','participationRoles'))):
                raise ValueError('Prior archive decision changed: ' + first)
        reports = []
        for key, owner, sig, investors in members:
            if prior and key == prior['id']:
                row = primary['observations'][1]
            else:
                row = active[keys[key]]
                expected_owner = owners[0] if key == first else owner
                if (stable_id('company', row['company_id'] or row['event_id']) != expected_owner
                        or ((row.get('observations') or row.get('identityDecision')) and not (prior and key == first))):
                    raise ValueError('Shared disclosure changed: ' + key)
                if prior and key == first:
                    row = primary['observations'][0]
            actors = [v['name'] for v in json.loads(row['investors_json'])]
            if ([row[k] or '' for k in ('date','round','amount')] != sig
                    or sorted(actors) != sorted(investors)):
                raise ValueError('Recheck shared signature or investors: ' + key)
            reports.append(row)
        a,b = pair['signature'], pair['otherSignature']
        actors = pair['reportedInvestors']
        aliases = pair.get('participantAliases', {})
        parties = {aliases.get(n,n) for names in actors for n in names}
        correction = pair.get('investorCorrection')
        if correction:
            # A misattributed round does not make two institutions aliases.
            old, new = correction['reported'], correction['verified']
            evidence = set(correction['sources'])
            if (aliases or not new or old == new or any(names != [old] for names in actors)
                    or len(evidence) < 2 or not evidence <= set(sources)
                    or any(v.get('amount') or v.get('role') or v.get('contribution')
                           for r in reports for v in json.loads(r['investors_json']))):
                raise ValueError('Recheck investor attribution: ' + first)
            parties = {new}
        # A reviewed role correction has independent evidence for both issuer
        # names. Other label changes still need a source on both originals.
        context = {}
        if 'roleEvidence' in pair:
            context = shared_context(pair, reports)
            parties.difference_update(context)
        elif a[1] != b[1]:
            from financing_review import money
            proof = pair.get('roundEvidence')
            if (len(reports) != 2 or not b[1] or a[0] != b[0]
                    or proof not in sources or not all(proof in source_urls(r) for r in reports)
                    or not money(a[2]) or money(a[2]) != money(b[2])
                    or not actors[0] or sorted(actors[0]) != sorted(actors[1])
                    or correction or aliases):
                raise ValueError('Recheck shared round evidence: ' + first)
        if (not all(a[:2])
                or (a[0] != b[0] and pair.get('dateEvidence') not in sources)
                or (a[2] != b[2] and not (
                    (pair.get('aggregateOnly') and not a[2] and b[2])
                    or (pair.get('amountEvidence') in sources and a[2] and a[2] != '未披露')))
                or not set(actors[0]).intersection(actors[1])
                or list(map(len,actors)) != pair['participantCounts']
                or any(old not in actors[1] or new not in actors[0] for old,new in aliases.items())
                or parties != set(pair['reviewedInvestors']) or len(parties) != pair['investorCount']):
            raise ValueError('Recheck shared round or investors: ' + first)
        for extra in pair.get('additionalReports', []):
            if (extra['evidence'] not in sources or not set(actors[0]).intersection(
                    pair['reportedInvestors'][ids.index(extra['id'])])):
                raise ValueError('Unverified additional disclosure: ' + extra['id'])
        urls = list(dict.fromkeys([*sources, *source_urls(primary),
                                  *(url for row in reports for url in source_urls(row))]))
        rule = dict(reason=pair['reason'], sources=sources, primarySources=sources, participantAliases=aliases,
                    archiveOwners={k:o for k,o,_,_ in members}, sharedBrand=pair['brand'])
        if context:
            rule['contextOnly'] = context
        if correction:
            rule['investorCorrection'] = correction
        replacements[keys[first]] = dict(primary, observations=reports, identityDecision=rule,
                                         sources_json=json.dumps(urls, ensure_ascii=False))
        redirects.update({key:first for key in required if key != first})
    for old in redirects:
        del active[keys[old]]
    active.update(replacements)
    return redirects


def review_allocations(active, reviews):
    """Keep single-party prices out of round totals. Only mutate the publication view."""
    if not reviews:
        return
    from fund_master import contribution
    keys = {stable_id('event', key):key for key in active}
    replacements = {}
    for spec in reviews:
        event, owner, name = spec['event'], spec['owner'], spec['investor']
        if event not in keys:
            continue  # subset builds, with full presence verified by the release guard
        key = keys[event]
        row = active[key]
        actors = json.loads(row['investors_json'])
        reported = [v['name'] for v in actors]
        value = spec['contribution']
        sources = [value['source'], spec['corroboration']]
        if (key in replacements or row.get('identityDecision') or row.get('observations')
                or stable_id('company', row['company_id'] or key) != owner
                or [row[f] for f in ('date','round','amount')] != spec['signature']
                or sorted(reported) != sorted(spec['reportedInvestors'])
                or any(v.get('amount') or v.get('contribution') or v.get('side') for v in actors)
                or not name or not spec['reason'] or len(set(sources)) != 2
                or not all(s.startswith('https://') for s in sources)
                or value['basis'] not in ('转让对价','认购金额')
                or contribution(value,sources) != value):
            raise ValueError('Recheck single-party price: ' + event)
        fields = {'amount':'未披露'}
        if value['basis'] == '转让对价':
            fields['round'] = '股权转让'
        rule = dict(reason=spec['reason'], sources=sources, archiveOwners={event:owner},
                    fields=fields, allocation={name:value})
        if name not in reported:
            rule['additionalParticipants'] = [dict(name=name,source=value['source'])]
        urls = list(dict.fromkeys([*sources, *source_urls(row)]))
        replacements[key] = dict(row, observations=[row], identityDecision=rule,
                                 sources_json=json.dumps(urls,ensure_ascii=False))
    active.update(replacements)


def reconcile_disclosures(active, groups, *, review=None):
    """Combine pinned pairs after rechecking the owner and disclosure or archive fields."""
    pairs = [(g['canonical'], g['sameDisclosure']) for g in groups if g.get('sameDisclosure')]
    pairs.extend((g['canonical'], pair) for g in groups for pair in g.get('matchingRecords', []))
    if not pairs:
        return {}
    keys = {stable_id('event', key): key for key in active}
    redirects = {}
    checked = []
    conflicts = []
    evidence = {g['canonical']: g['sources'] for g in groups if g.get('sources')}
    reserved = set()
    for owner, pair in pairs:
        first, other = pair['primary'], pair['other']
        extras = pair.get('additionalReports', [])
        ids = [first, other] + [item['id'] for item in extras]
        if not any(k in keys for k in ids):
            continue
        if not all(k in keys for k in ids) or len(set(ids)) != len(ids) or reserved.intersection(ids):
            conflicts.append(f'{first}, {other} (missing or reused)')
            continue
        reserved.update(ids)
        rows = [active[keys[k]] for k in ids]
        if pair.get('owners'):
            counts = [len(json.loads(row.get('investors_json') or '[]')) for row in rows]
            if (counts != pair['participantCounts'] or not pair.get('investorCount')
                    or pair['signature'][1] != pair['otherSignature'][1]
                    or (not pair['otherSignature'][0] and
                        (not pair.get('otherSource') or pair['otherSource'] not in pair['reviewSources']))):
                raise ValueError('Recheck round or participants: ' + str(ids))
        if extras and pair.get('source'):
            raise ValueError('Additional reports require individual signatures')
        if correction := pair.get('reviewedAmount'):
            source = correction['source']
            if not (source.startswith('https://') and source in evidence.get(owner, ())
                    and source in {url for row in rows for url in source_urls(row)}
                    and correction['value'].strip()):
                raise ValueError('Unverified amount correction')
        def supported(row, index):
            if index == 1 and 'otherSource' in pair:
                url = pair['otherSource']
                if not url or url not in evidence.get(owner, ()) or url not in source_urls(row):
                    return False
            if pair.get('source'):
                return pair['source'] in source_urls(row)
            signature = pair.get('signature')
            if not signature or len(signature) != 3 or not signature[0] or not signature[1]:
                return False
            expected = pair.get('otherSignature', signature) if index else signature
            if index >= 2:
                expected = extras[index - 2]["signature"]
            actual = [row[field] or '' for field in ('date', 'round', 'amount')]
            if not expected or len(expected) != 3 or not (expected[1] or (expected[0] and expected[2])):
                return False
            if actual == expected:
                return True
            # An originally blank amount can be filled from the same pinned
            # report. Only explicitly reviewed amounts are accepted.
            return (index == 1 and bool(pair.get('otherSource'))
                    and actual[:2] == expected[:2] and not expected[2]
                    and actual[2] in pair.get('otherAmounts', []))

        start = len(conflicts)
        signature_only = True
        for index, (key, row) in enumerate(zip(ids, rows)):
            issues = []
            if first == other:
                issues.append('self')
            if row.get('observations'):
                issues.append('already grouped')
            if not supported(row, index):
                issues.append('source or signature')
            if stable_id('company', row['company_id'] or row['event_id']) != owner:
                issues.append('owner')
            if issues:
                signature_only &= issues == ['source or signature']
                conflicts.append(f'{key} ({", ".join(issues)})')
        if review is not None and signature_only and not pair.get('owners') and len(conflicts) > start:
            review.append(dict(owner=owner, events=ids, issues=conflicts[start:]))
            del conflicts[start:]
            continue
        checked.append((first, ids[1:], pair, rows))
    if conflicts:
        raise ValueError('Recheck disclosure pairs: ' + '; '.join(conflicts))
    for first, others, pair, rows in checked:
        sources = pair.get('reviewSources') or ([pair['source']] if pair.get('source') else [])
        rule = dict(id=keys[first], members=[keys[k] for k in others], reason=pair['reason'],
                    sources=sources, primarySources=sources,
                    participantAliases=pair.get('participantAliases', {}),
                    participationRoles=pair.get('participationRoles', {}))
        if pair.get('participants'):
            rule['participants'] = pair['participants']
        if pair.get('owners'):
            rule['archiveOwners'] = dict(zip([first, *others], pair['owners'], strict=True))
        merged, _, links = normalize_rows(rows, {'events':[rule], 'companies':[]})
        if correction := pair.get('reviewedAmount'):
            rule['fields'] = {'amount': correction['value']}
            rule['sources'] = [correction['source']]
        for other in others:
            del active[keys[other]]
        active.update(merged)
        redirects.update(links)
    return redirects
