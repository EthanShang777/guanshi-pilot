"""Recheck exact new financing links against a fresh build and the public copy."""
from collections import defaultdict
from pathlib import Path
import hashlib,json

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def backlinks(record,links):
    if not isinstance(record,dict) or record.get('redirect') or not record.get('name'):return None
    subset=[row for row in record['events'] if row[0] in links]
    if not subset or len(subset)!=len({row[0] for row in subset}):return None
    return digest([record['name'],sorted(subset,key=lambda row:row[0])])

def registry_fields(record,kind,country):
    if kind=='deal' and record.get('country')==record.get('location')==country:
        return dict(record,country='',location='')
    if kind=='company' and record.get('location')==country:
        return dict(record,location='')
    if kind=='search' and record[10]==country:
        return record[:10]+['']+record[11:]

def selected_records(root, targets):
    """Read each requested shard once, retaining only records in this local projection."""
    groups = defaultdict(set)
    for ref in targets:
        name, ident = ref.split(':')
        groups[name].add(ident)
    loaded = {}
    def records(name):
        if name not in loaded:
            data = json.loads((root/name).read_bytes())
            wanted = groups[name]
            if isinstance(data, list):
                loaded[name] = {row[0]:row for row in data if row[0] in wanted}
            else:
                loaded[name] = {k:data[k] for k in wanted if k in data}
        return loaded[name]
    return records


def reviewable(web,entries,root=Path('public')):
    """Return full new fingerprints only for reviewed representation changes."""
    from record_identity import stable_id
    import csv
    records = selected_records(root, web)
    result=dict(web)
    owners={ref:entry for entry in entries for ref in entry['web']}
    insertions = defaultdict(set)
    for index, entry in enumerate(entries):
        if len(entry['files'])!=1 or not entry['replay'].get('eventInserts'):continue
        path=next(iter(entry['files']))
        if not path.startswith('historical-financing/') or not path.endswith('.csv'):continue
        if '-verified-' not in path:continue
        payload=Path(path).read_bytes()
        if hashlib.sha256(payload).hexdigest()!=entry['files'][path][1]:raise ValueError('Changed queue CSV')
        countries=defaultdict(set)
        links=set()
        for row in csv.DictReader(payload.decode('utf-8-sig').splitlines()):
            eid=stable_id('event',row['event_id'])
            links.add('deal.html?id='+eid)
            if not any(entry['replay'].get(k) for k in ('eventCorrections', 'institutionEvidenceWrites', 'fundEvidenceWrites')):
                cid = stable_id('company', row['company_id'])
                deal = f'records/deal-{eid[:2]}.json:{eid}'
                if entry['web'].get(deal) and owners.get(deal) is entry:
                    insertions[index, cid].add('deal.html?id='+eid)
            if row['company_id'].startswith('co:cn_uscc:'):
                cid=stable_id('company',row['company_id'])
                countries['company'].add(cid)
                countries['deal'].add(eid)
                countries['search'].add(eid)
        for ref,old in entry['web'].items():
            if owners[ref] is not entry or not old:continue
            name,ident=ref.split(':')
            kind=name.split('/')[1].split('-')[0]
            pin=entry.get('pinnedBacklinks',{}).get(ref)
            if not (kind=='institution' and pin or ident in countries[kind]):continue
            item=records(name).get(ident)
            if not item or digest(item)==old:continue
            if kind=='institution':
                if backlinks(item,links)!=pin:continue
            else:
                original=registry_fields(item,kind,'中国')
                if not original or digest(original)!=old:continue
            result[ref]=digest(item)
    source = None
    for ref, old in web.items():
        if not old or not ref.startswith('records/company-') or result[ref] != old:
            continue
        name, ident = ref.split(':')
        item = records(name).get(ident)
        if not item or digest(item) == old or 'classification' not in item:
            continue
        if source is None:
            source = json.loads(Path('company-classifications.json').read_bytes())['companies']
        if classification_delta(item, ident, old, source):
            result[ref] = digest(item)
    source_targets = {}
    for ref, old in web.items():
        owner = owners.get(ref)
        if not owner or not old or not ref.startswith('records/company-') or result[ref] != old:
            continue
        replay = owner['replay']
        if (replay.get('institutionEvidenceWrites') != 1
                or any(replay.get(key) for key in ('eventInserts', 'eventCorrections', 'fundEvidenceWrites'))):
            continue
        name, ident = ref.split(':')
        item = records(name).get(ident)
        if item and digest(item) != old:
            source_targets[ref] = (ident, item, old)
    if source_targets:
        result.update(company_source_deltas(source_targets, entries))
    # The company page uses a brand, but a portfolio link may use its legal name.
    # Prove both records against the frozen pair, changing exactly one label.
    for ref, old in web.items():
        owner = owners.get(ref)
        if not owner or not old or not ref.startswith('records/institution-') or result[ref] != old:
            continue
        replay = owner['replay']
        if (len(owner['web']) != 2 or replay.get('institutionEvidenceWrites') != 1
                or any(replay.get(k) for k in ('eventInserts','eventCorrections','fundEvidenceWrites'))):
            continue
        name, iid = ref.split(':')
        item = records(name).get(iid)
        if not item or digest(item) == old:
            continue
        for other, pin in owner['web'].items():
            if not other.startswith('records/company-') or not pin:
                continue
            shard, cid = other.split(':')
            company = records(shard).get(cid)
            if not company or digest(company) != web.get(other):
                continue
            if owners.get(other) is not owner:
                if not prove_company_inserts(company, other, owner, entries, insertions):
                    continue
            elif digest(company) != pin:
                continue
            if portfolio_label_delta(item, iid, company, cid, old):
                result[ref] = digest(item)
    # Only a specifically pinned empty participant list can be filled. All
    # other company fields, including the incoming batch, must hash identically.
    from record_identity import reviewed_rules
    for spec in reviewed_rules().get('scopeReviews', []):
        if not (pin := spec.get('frozenCompany')):
            continue
        cid = spec['owner']
        name = 'records/company-' + cid[:2] + '.json'
        ref = name + ':' + cid
        if web.get(ref) == result.get(ref) == pin:
            company = records(name).get(cid)
            if participant_delta(company, spec, pin):
                result[ref] = digest(company)
    return result


def prove_company_inserts(company, ref, owner, entries, insertions):
    """Walk later frozen company versions backwards, allowing only CSV-backed additions."""
    cid = ref.split(':')[1]
    start = next(i for i, entry in enumerate(entries) if entry is owner)
    current = company
    for i in range(len(entries)-1, start, -1):
        entry = entries[i]
        if ref not in entry['web']:
            continue
        links = insertions.get((i, cid))
        if not links or digest(current) != entry['web'][ref]:
            return False
        rows = current.get('events', [])
        if any(not isinstance(row, list) or not row for row in rows):
            return False
        removed = [row[0] for row in rows if row[0] in links]
        if len(removed) != len(links) or set(removed) != links:
            return False
        current = current | dict(events=[row for row in rows if row[0] not in links])
    return digest(current) == owner['web'][ref]


def participant_delta(company, spec, frozen):
    from record_identity import stable_id
    if (not company or company.get('redirect') or len(spec['reports']) != 1
            or spec['fields'] or not spec.get('add') or spec['add'] != spec['verifiedInvestors']):
        return False
    report, = spec['reports']
    href = 'deal.html?id=' + report['id']
    parties = [[n, 'institution.html?id='+stable_id('institution', n)] for n in spec['add']]
    events = company['events']
    matches = [i for i, row in enumerate(events) if row[0] == href]
    if len(matches) != 1:
        return False
    i, = matches
    row = events[i]
    if (row[1:4] != report['signature'] or row[4] != parties
            or not spec['sources'] or not set(spec['sources']) <= set(row[5])):
        return False
    original = events[:i]+[row[:4]+[[]]+row[5:]]+events[i+1:]
    return digest(company | dict(events=original)) == frozen


def portfolio_label_delta(item, iid, company, cid, frozen):
    if item.get('redirect') or company.get('redirect') or not item.get('name'):
        return False
    brand, legal = company.get('name'), company.get('registeredName')
    if not brand or not legal or brand == legal:
        return False
    from institution_evidence import disclosure_order
    rows = item.get('portfolioDisclosures', [])
    if rows != sorted(rows, key=disclosure_order, reverse=True):
        return False
    for i, row in enumerate(rows):
        if (row.get('href') != 'company.html?id='+cid or row.get('kind') != 'portfolio'
                or row.get('name') != legal or not row.get('source')):
            continue
        mirror = row | dict(name=item['name'], href='institution.html?id='+iid)
        if mirror not in company.get('portfolioDisclosures', []):
            continue
        proposed = rows[:i]+[row | dict(name=brand)]+rows[i+1:]
        # An alias changes the second sort key even when dates are equal.
        # Reproduce the exact queue projection. Never compare unordered rows.
        proposed.sort(key=disclosure_order, reverse=True)
        if digest(item | dict(portfolioDisclosures=proposed)) == frozen:
            return True
    return False


def company_source_deltas(targets, entries):
    """Rebuild append-only identity provenance from the exact reviewed evidence seed."""
    from company_names import reviewed_names
    from institution_evidence import SEED, compile_evidence

    seed_versions = [entry['files'][str(SEED)][1] for entry in entries if str(SEED) in entry['files']]
    if not seed_versions:
        return {}
    payload = SEED.read_bytes()
    if hashlib.sha256(payload).hexdigest() != seed_versions[-1]:
        raise ValueError('Changed reviewed institution evidence seed')

    labels = reviewed_names()
    sources = defaultdict(list)
    for _, _, _, company, _, url, raw in compile_evidence(json.loads(payload)):
        label = labels.get(company)
        observation = json.loads(raw)
        if label and observation.get('companyKey') and observation['companyName'] == label['registeredName']:
            sources[company].append(url)

    result = {}
    for ref, (ident, item, frozen) in targets.items():
        label = labels.get(ident)
        if (not label or not sources[ident] or item.get('redirect')
                or (item.get('name'), item.get('registeredName')) != (label['name'], label['registeredName'])):
            continue
        base = label['sources']
        if (item.get('nameSources') == list(dict.fromkeys([*base, *sources[ident]]))
                and digest(item | {'nameSources': base}) == frozen):
            result[ref] = digest(item)
    return result


def classification_delta(item, ident, frozen, source):
    """Accept a new non-product status only, with two independent exact fingerprints."""
    if not isinstance(item, dict) or item.get('redirect') or not item.get('name'):
        return False
    status = item.get('classification')
    if not isinstance(status, dict) or status.get('status') not in {'queued', 'identity_conflict'}:
        return False
    if (status.get('companyId') != ident or status.get('name') != item['name']
            or status.get('products') != [] or status.get('evidence') != []
            or status.get('usingLastVerified') or status.get('verifiedAt')
            or digest(source.get(ident)) != digest(status)):
        return False
    return digest({k:v for k,v in item.items() if k != 'classification'}) == frozen
