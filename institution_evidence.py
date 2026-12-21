"""Reviewed institution registrations and ownership disclosures."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
import json
import re

from fund_master import https, token
from record_identity import PUBLIC_ID


SEED = Path('historical-financing/reviewed-institution-evidence.json')
FIELDS = ('record_id', 'kind', 'institution_id', 'company_id', 'as_of', 'source', 'payload')
TABLE = 'institution_evidence_facts'
COMMON = {'kind', 'institution', 'asOf', 'source'}
REGISTRATION = COMMON | {'jurisdiction', 'registrationNumber'}
CASE = COMMON | {'companyId'}
CASE_DATES = {'publishedOn', 'observedOn'}
AMOUNT = {'reportedAmount', 'reportedCurrency', 'amountBasis'}
COMPANY_IDENTITY = {'companyKey', 'companyName'}
COMPANY_KEY = re.compile(r'co:(?:full_legal_name:[0-9a-f]{32}|cn_uscc:[0-9A-HJ-NP-RT-UW-Y]{18})')


def valid_date(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def compile_evidence(entries):
    if not isinstance(entries, list):
        raise ValueError('Expected a list of reviewed institution evidence')
    facts = {}
    for item in entries:
        if not isinstance(item, dict) or any(not isinstance(value, str) for value in item.values()):
            raise ValueError('Expected institution evidence with string fields')
        kind, source = item.get('kind'), item.get('source', '')
        name, as_of = item.get('institution', ''), item.get('asOf', '')
        company_id = item.get('companyId', '')
        if name != name.strip() or not name or not https(source):
            raise ValueError('Institution evidence requires an exact name and HTTPS source')
        institution_id = token('institution'+name)
        if kind == 'registration':
            observed_on = item.get('observedOn')
            valid_registration_date = (as_of == '' and valid_date(observed_on)
                                       if 'observedOn' in item else valid_date(as_of))
            if (set(item) - {'observedOn'} != REGISTRATION or not valid_registration_date
                    or not item['jurisdiction'].strip() or not item['registrationNumber'].strip()):
                raise ValueError('Invalid registration evidence')
        elif kind in {'holding', 'portfolio'}:
            required = CASE | ({'percent'} if kind == 'holding' else set())
            recorded_dates = CASE_DATES.intersection(item)
            recorded_on = item.get('publishedOn', item.get('observedOn', ''))
            if (len(recorded_dates) != 1 or set(item) - AMOUNT - COMPANY_IDENTITY - CASE_DATES != required
                    or not PUBLIC_ID.fullmatch(company_id) or not valid_date(recorded_on)
                    or (as_of and (not valid_date(as_of) or as_of > recorded_on))):
                raise ValueError('Invalid investment evidence')
            if kind == 'holding':
                if (not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,8})?', item['percent'])
                        or Decimal(item['percent']) > 100):
                    raise ValueError('Invalid shareholding disclosure')
            if AMOUNT.intersection(item) and (
                    not AMOUNT.issubset(item)
                    or not re.fullmatch(r'[0-9]{1,13}(?:\.[0-9]{1,2})?', item['reportedAmount'])
                    or Decimal(item['reportedAmount']) <= 0
                    or not re.fullmatch(r'[A-Z]{3}', item['reportedCurrency'])
                    or not item['amountBasis'].strip()):
                raise ValueError('Invalid reported investment amount')
            if COMPANY_IDENTITY.intersection(item) and (
                    not COMPANY_IDENTITY.issubset(item)
                    or not COMPANY_KEY.fullmatch(item['companyKey'])
                    or token('company'+item['companyKey']) != company_id
                    or not item['companyName'].strip() or item['companyName'] != item['companyName'].strip()):
                raise ValueError('Invalid sourced company identity')
        else:
            raise ValueError('Unknown institution evidence kind')
        identity = (kind, institution_id, company_id, as_of, source)
        if not as_of and 'observedOn' in item:
            identity += ('observedOn', item['observedOn'])
        key = token('|'.join(identity))
        if key in facts:
            raise ValueError('Duplicate institution evidence key')
        payload = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        facts[key] = (key, kind, institution_id, company_id, as_of, source, payload)
    return [facts[key] for key in sorted(facts)]


def read_facts(db, query):
    facts = []
    last = ''
    while chunk := query(db, f'SELECT * FROM {TABLE} WHERE record_id>? ORDER BY record_id LIMIT 500', [last]):
        facts.extend(tuple(row[key] for key in FIELDS) for row in chunk)
        last = chunk[-1]['record_id']
    return facts


def prepare_cloud(db, query, entries=None):
    records = compile_evidence(json.loads(SEED.read_text()) if entries is None else entries)
    query(db, f'''CREATE TABLE IF NOT EXISTS {TABLE} (
        record_id TEXT PRIMARY KEY, kind TEXT NOT NULL, institution_id TEXT NOT NULL,
        company_id TEXT NOT NULL, as_of TEXT NOT NULL, source TEXT NOT NULL,
        payload TEXT NOT NULL CHECK(json_valid(payload)))''')
    query(db, f'CREATE INDEX IF NOT EXISTS institution_evidence_by_institution ON {TABLE}(institution_id, record_id)')
    existing = read_facts(db, query)
    current = {row[0]: row for row in existing}
    changes = [row for row in records if current.get(row[0]) != row]
    for start in range(0, len(changes), 12):
        chunk = changes[start:start+12]
        placeholders = ','.join(['(?,?,?,?,?,?,?)'] * len(chunk))
        writes = query(db, f'''INSERT INTO {TABLE} VALUES {placeholders}
            ON CONFLICT(record_id) DO UPDATE SET payload=excluded.payload
            WHERE {TABLE}.payload IS NOT excluded.payload RETURNING record_id''',
            [item for row in chunk for item in row])
        if {row['record_id'] for row in writes} != {row[0] for row in chunk}:
            raise ValueError('Institution evidence changed during import')
    facts = read_facts(db, query) if changes else existing
    saved = {row[0]: row for row in facts}
    if not all(saved.get(row[0]) == row for row in records):
        raise ValueError('Institution evidence readback differs')
    print(f'Institution evidence verified {len(records)} reviewed facts, {len(changes)} writes')
    return facts


def disclosure_order(item):
    return (item['asOf'] or item.get('publishedOn', item.get('observedOn', '')), item['name'], item['source'])


def project(facts, companies, institutions, company_redirects=None):
    redirects = company_redirects or {}
    registrations = defaultdict(list)
    holdings = defaultdict(list)
    shareholders = defaultdict(list)
    for key, kind, institution_id, company_id, as_of, source, payload in facts:
        observation = json.loads(payload)
        person = institutions.get(institution_id)
        if not person or person['name'] != observation['institution']:
            raise ValueError(f'Unknown institution in evidence: {key}')
        if kind == 'registration':
            timing = {'observedOn': observation['observedOn']} if 'observedOn' in observation else {'date': as_of}
            registrations[institution_id].append(timing | {
                'source': source, 'jurisdiction': observation['jurisdiction'],
                'registrationNumber': observation['registrationNumber'],
            })
            continue
        company_id = redirects.get(company_id, company_id)
        recipient = companies.get(company_id)
        if kind not in {'holding', 'portfolio'} or recipient is None:
            raise ValueError(f'Unknown company in institution evidence: {key}')
        public_fields = ('asOf', 'publishedOn', 'observedOn', 'percent', 'source', 'reportedAmount', 'reportedCurrency', 'amountBasis')
        facts_for_site = {field: observation[field] for field in public_fields if field in observation}
        if kind == 'portfolio':
            facts_for_site['kind'] = kind
        holdings[institution_id].append(facts_for_site | {'name': recipient['name'], 'href': recipient['href']})
        shareholders[company_id].append(facts_for_site | {'name': person['name'], 'href': person['href']})
    for group in (holdings, shareholders):
        for observations in group.values():
            observations.sort(key=disclosure_order, reverse=True)
    for observations in registrations.values():
        observations.sort(key=lambda item: (item.get('observedOn', item.get('date', '')), item['source']), reverse=True)
    return registrations, holdings, shareholders
