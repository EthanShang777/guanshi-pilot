"""Canonical fund evidence and review state in the financing master database."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import json
import re

SEED = Path('institution-fund-lps.json')
FIELDS = ('record_id', 'kind', 'fund_id', 'subject_id', 'as_of', 'source', 'payload')
BASES = ('认购金额', '实际出资', '转让对价')
CONTRIBUTION_AMOUNTS = ('amountFen', 'amountUsdCents')
USD_STAT_FIELDS = ('grossAssetsUsd', 'minimumCommitmentUsd', 'offeredUsd', 'soldUsd', 'offeringRemainingUsd',
                   'minimumAcceptedUsd', 'approximateBeneficialOwners', 'investorCount')
CNY_STAT_FIELDS = ('paidInCny', 'registeredCapitalCny', 'reportedContributionCny')
JPY_STAT_FIELDS = ('initialCapitalJpy', 'targetJpy')

def token(value):
    return sha256(value.encode()).hexdigest()[:24]

def clean_partner_identity(partner):
    """Trim only self-keyed public names. Never override an explicit cross-entity link."""
    raw = partner['name']
    clean = raw.strip()
    if not clean or raw == clean or partner.get('existingInstitution') != token('institution'+raw):
        return partner
    return dict(partner, name=clean, existingInstitution=token('institution'+clean))


def https(url):
    parsed = urlsplit(url)
    return parsed.scheme == 'https' and bool(parsed.hostname)

def contribution(value, sources):
    if not isinstance(value, dict):
        return None
    amounts = [field for field in CONTRIBUTION_AMOUNTS if field in value]
    if len(amounts) != 1 or type(value.get('amountIsApproximate', False)) is not bool:
        return None
    field, = amounts
    amount = value[field]
    basis = value.get('basis')
    if type(amount) is not int or not 0 <= amount < 2**53 or basis not in BASES:
        return None
    if amount == 0 and (basis != '转让对价' or value.get('amountIsApproximate', False)):
        return None
    if value.get('source') not in sources or not https(value['source']):
        return None
    return {key: value[key] for key in (field, 'basis', 'source', 'amountIsApproximate') if key in value}

def fact(kind, fund_id, subject_id, as_of, source, payload):
    key = token('|'.join((kind, fund_id, subject_id, as_of, source)))
    return (key, kind, fund_id, subject_id, as_of, source,
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')))

def iso_date(value):
    return isinstance(value, str) and date.fromisoformat(value).isoformat() == value


def validate_counts(record, fields):
    for key in fields:
        if key in record and (type(record[key]) is not int or not 0 <= record[key] < 2**53):
            raise ValueError(f'Invalid fund disclosure value: {key}')


def validate_partner_identity(identity):
    if identity is None:
        return
    fields = (('region', 'regionSource'), ('stateCapital', 'stateCapitalSource'), ('affiliation', 'affiliationSource'))
    if not isinstance(identity, dict) or not identity or not identity.keys() <= {key for pair in fields for key in pair}:
        raise ValueError('Invalid partner identity evidence')
    for name, source in fields:
        if (name in identity or source in identity) and (
                not isinstance(identity.get(name), str) or not identity[name].strip()
                or not isinstance(identity.get(source), str) or not https(identity[source])):
            raise ValueError('Expected individual evidence for partner identity')


def validate_registered_interest(interest):
    if interest is None:
        return
    if not isinstance(interest, dict):
        raise ValueError('Invalid registered interest')
    percent = interest.get('percent', '')
    if (not isinstance(percent, str) or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,8})?', percent)
            or float(percent) > 100 or not iso_date(interest.get('observedOn'))
            or not https(interest.get('source', ''))):
        raise ValueError('Expected a dated and sourced registered interest')
    for name, evidence in (('region', 'regionSource'), ('stateCapital', 'stateCapitalSource')):
        if (name in interest or evidence in interest) and (
                not isinstance(interest.get(name), str) or not interest[name].strip()
                or not https(interest.get(evidence, ''))):
            raise ValueError('Expected individual evidence for partner region or state capital')


def seed_facts(seed):
    records = []
    for fund in seed:
        fund_id = fund['fundId']
        as_of = fund['source']['date']
        url = fund['source']['url']
        if token('institution'+fund['fundName']) != fund_id or not https(url):
            raise ValueError('Fund seed requires an exact legal identity and HTTPS source')
        header = {key: fund[key] for key in ('fundId','fundName','managerId','managerName',
            'sizeCny','capitalBasis','otherLpCount','source')}
        foreign_sizes = [key for key in ('sizeUsd', 'sizeJpy') if key in fund]
        validate_counts(fund, foreign_sizes)
        if foreign_sizes:
            if len(foreign_sizes) != 1 or not fund[foreign_sizes[0]] or fund['sizeCny'] is not None:
                raise ValueError('Expected one positively stated fund size')
            field, = foreign_sizes
            header[field] = fund[field]
        if adviser := fund.get('adviser'):
            if (not adviser.get('name') or adviser.get('id') != token('institution'+adviser['name'])
                    or not iso_date(adviser.get('filedOn')) or not https(adviser.get('source', ''))
                    or not adviser.get('crd') or not adviser.get('secNumber')):
                raise ValueError('Expected a verified fund adviser and its filing')
            header['adviser'] = adviser
        if references := fund.get('regulatoryReferences'):
            for ref in references:
                if (not ref.get('authority') or not ref.get('number') or not https(ref.get('source', ''))
                        or not iso_date(ref.get('publishedOn'))
                        or ('registeredOn' in ref and not iso_date(ref['registeredOn']))):
                    raise ValueError('Expected a verified, dated fund regulatory reference')
            header['regulatoryReferences'] = references
        for relation in fund['source'].get('entityRelationships', ()):
            if (not all(isinstance(relation.get(field), str) and relation[field].strip()
                        for field in ('name', 'relatedName', 'role', 'reverseRole'))
                    or relation['name'] == relation['relatedName'] or not https(relation.get('source', ''))):
                raise ValueError('Expected verified entity relationship')
        if balance := fund.get('reportedBalance'):
            if not https(balance['source']) or not balance['asOf'] or balance['amountCny'] < 0:
                raise ValueError('Reported balance requires a date, non-negative amount, and source')
            header['reportedBalance'] = balance
        for gp in fund['source'].get('generalPartners') or fund['source'].get('gpList', ()):
            validate_registered_interest(gp.get('registeredInterest'))
        records.append(fact('fund', fund_id, fund['managerId'], as_of, url, header))
        for p in fund['partners']:
            identity = token('institution'+p['name'])
            validate_counts(p, ('disclosedCommitmentUsd',))
            if 'disclosedPaidCny' in p and (
                    type(p['disclosedPaidCny']) not in (int, float)
                    or not 0 <= p['disclosedPaidCny'] <= (2**53 - 1) / 100
                    or not iso_date(p.get('paidKnownBy'))
                    or not https(p.get('paidEvidence', ''))):
                raise ValueError('Expected a dated source for disclosed LP payments')
            if 'disclosedCommitmentUsd' in p and (not iso_date(p.get('signedOn')) or not https(p.get('source', ''))):
                raise ValueError('Expected a dated source for LP commitment')
            validate_registered_interest(p.get('registeredInterest'))
            validate_partner_identity(p.get('partnerIdentity'))
            role = p.get('role')
            if role not in (None, '有限合伙人', '合伙人类别待核'):
                raise ValueError('Invalid disclosed partner role')
            kind = 'partner' if role == '合伙人类别待核' else 'lp'
            records.append(fact(kind, fund_id, identity, as_of, url, p | {'public': True}))
        for s in fund.get('publishedStatistics', []):
            stat_fields = (*USD_STAT_FIELDS, *CNY_STAT_FIELDS, *JPY_STAT_FIELDS)
            validate_counts(s, stat_fields)
            if any(key in s for key in stat_fields) and (
                    not iso_date(s.get('asOf')) or not https(s.get('source', ''))):
                raise ValueError('Expected a dated source for fund statistics')
            records.append(fact('stat', fund_id, fund_id, s['asOf'], s['source'], s))
        for a in fund.get('reviewedInvestments', []):
            records.append(fact('allocation', fund_id, a['eventId'], '', a['source'], a))
    if len({r[0] for r in records}) != len(records):
        raise ValueError('Duplicate fund evidence key in reviewed seed')
    return records

def ensure_schema(db, query):
    query(db, """CREATE TABLE IF NOT EXISTS fund_master_facts (
        record_id TEXT PRIMARY KEY, kind TEXT NOT NULL, fund_id TEXT NOT NULL,
        subject_id TEXT NOT NULL, as_of TEXT NOT NULL, source TEXT NOT NULL,
        payload TEXT NOT NULL CHECK(json_valid(payload)))""")
    query(db, """CREATE INDEX IF NOT EXISTS fund_master_by_fund
                ON fund_master_facts(fund_id, kind, as_of)""")
    query(db, """CREATE INDEX IF NOT EXISTS fund_master_by_subject
                ON fund_master_facts(subject_id, kind, fund_id)""")

def read_facts(db, query):
    rows = []
    last = ''
    while chunk := query(db, """SELECT * FROM fund_master_facts WHERE record_id>?
                                ORDER BY record_id LIMIT 500""", [last]):
        rows.extend(tuple(row[key] for key in FIELDS) for row in chunk)
        last = chunk[-1]['record_id']
    return rows

def save_facts(db, query, records, current):
    existing = {r[0]: r for r in current}
    changes = [r for r in records if existing.get(r[0]) != r]
    for start in range(0, len(changes), 12):
        chunk = changes[start:start+12]
        placeholders = ','.join(['(?,?,?,?,?,?,?)'] * len(chunk))
        writes = query(db, '''INSERT INTO fund_master_facts VALUES ''' + placeholders + '''
            ON CONFLICT(record_id) DO UPDATE SET payload=excluded.payload
            WHERE fund_master_facts.payload IS NOT excluded.payload RETURNING record_id''',
            [item for row in chunk for item in row])
        if len(writes) != len(chunk):
            raise ValueError('Fund master changed during import; retry against the latest copy')
    return len(changes)

def prepare_cloud(db, query):
    ensure_schema(db, query)
    prior = read_facts(db, query)
    records = seed_facts(json.loads(SEED.read_text()))
    changed = save_facts(db, query, records, prior)
    current = read_facts(db, query) if changed else prior
    saved = {row[0]: row for row in current}
    assert all(saved.get(row[0]) == row for row in records)
    print(f'Fund master verified {len(records)} imported evidence facts, {changed} writes')
    return current

def snapshot(rows):
    funds, allocations = {}, defaultdict(dict)
    partners, stats = defaultdict(list), defaultdict(list)
    advisers, regulatory = defaultdict(dict), defaultdict(dict)
    for _, kind, fund_id, subject_id, as_of, url, payload in rows:
        p = json.loads(payload)
        if kind == 'fund':
            if adviser := p.pop('adviser', None):
                key = (adviser['id'], adviser['filedOn'], adviser['source'])
                advisers[fund_id][key] = adviser
            for ref in p.pop('regulatoryReferences', ()):
                key = (ref['publishedOn'], ref['authority'], ref['number'], ref['source'])
                regulatory[fund_id][key] = ref
            previous = funds.get(fund_id)
            if previous is None or (as_of, url) > (previous['source']['date'], previous['source']['url']):
                funds[fund_id] = p
        elif kind in ('lp', 'partner') and p['public']:
            partners[(fund_id, as_of, url)].append(p)
        elif kind == 'stat':
            stats[fund_id].append(p)
        elif kind == 'allocation':
            key = (subject_id, fund_id)
            existing = allocations[subject_id].get(fund_id)
            if existing and existing != p:
                raise ValueError(f'Conflicting allocation evidence for {key}')
            allocations[subject_id][fund_id] = p
    published = []
    partner_fields = ('name', 'disclosedContributionCny', 'disclosedPercent', 'existingInstitution',
                      'disclosedCommitmentUsd', 'signedOn', 'source', 'aliases', 'role',
                      'disclosedPaidCny', 'paidKnownBy', 'paidEvidence', 'registeredInterest', 'partnerIdentity')
    for fund_id, fund in funds.items():
        observed_partners = partners[(fund_id, fund['source']['date'], fund['source']['url'])]
        observed_partners.sort(key=lambda p: (p['disclosedContributionCny'] is None,
            -(p['disclosedContributionCny'] or 0), p['name']))
        row = fund | {'partners': [{k: p[k] for k in partner_fields if k in p} for p in observed_partners],
            'publishedStatistics': sorted(stats[fund_id], key=lambda value: value['asOf'], reverse=True)}
        if fund_id in advisers:
            row['advisers'] = [advisers[fund_id][key] for key in sorted(advisers[fund_id])]
        if fund_id in regulatory:
            row['regulatoryReferences'] = [regulatory[fund_id][key] for key in sorted(regulatory[fund_id])]
        published.append(row)
    return published, allocations

def register_coverage(funds, institutions):
    output = {}
    for fund in funds:
        i = fund['fundId']
        items = institutions.get(i, {}).get('events', [])
        cases = []
        for deal in items:
            for p in deal.get('partyAllocations', []):
                if p['institutionId'] == i:
                    cases.append({k:deal[k] for k in ('key','company','day','href','stage')} |
                                 {k:p[k] for k in ('basis','source','amountIsApproximate',*CONTRIBUTION_AMOUNTS) if k in p})
        indexed = {record['key'] for record in cases}
        totals = {basis: sum(x.get('amountFen', 0) for x in cases if x['basis'] == basis)
                  for basis in BASES}
        known_lp = any(partner.get('role') != '合伙人类别待核' for partner in fund['partners'])
        lp_status = ('已核验公开披露' if known_lp or fund['otherLpCount']
                     else '已披露合伙人，LP待核' if fund['partners'] else '待核验')
        output[i] = dict(totalEvents=len(items), disclosedEvents=len(indexed), cases=cases,
            totalsFen=totals, missingEventIds=[d['key'] for d in items if d['key'] not in indexed],
            sizeStatus='已核验' if fund['sizeCny'] or fund.get('sizeUsd') or fund.get('sizeJpy') else '待核验',
            lpStatus=lp_status,
            balanceStatus='已核验公开披露' if fund.get('reportedBalance') else '缺当前可投余额披露')
    return output

def coverage_facts(coverage):
    rows = []
    for fund_id, state in coverage.items():
        rows.append(fact('coverage', fund_id, fund_id, '', '', {k: v for k,v in state.items() if k != 'cases'}))
        for record in state['cases']:
            rows.append(fact('deal_link', fund_id, record['key'], '', '', record))
        for event_id in state['missingEventIds']:
            rows.append(fact('deal_link', fund_id, event_id, '', '', {'status':'缺本基金出资明细'}))
    return rows

def replace_derived(db, query, built, current):
    changed = save_facts(db, query, built, current)
    active = {r[0] for r in built}
    obsolete = [r[0] for r in current if r[1] in ('coverage','deal_link') and r[0] not in active]
    for start in range(0, len(obsolete), 80):
        ids = obsolete[start:start+80]
        query(db, "DELETE FROM fund_master_facts WHERE kind IN ('coverage','deal_link') AND record_id IN ("
              + ','.join('?' for _ in ids) + ')', ids)
    # The serial publisher already read this snapshot. Re-read after any mutation.
    verified = read_facts(db, query) if changed or obsolete else current
    saved = {r[0]: r for r in verified if r[1] in ('coverage','deal_link')}
    assert saved == {r[0]: r for r in built}
    return changed, len(obsolete)
