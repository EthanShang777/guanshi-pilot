"""Apply daily disclosures or a reviewed historical batch to the D1 master."""
import argparse
import csv
import json
import re
import sqlite3
import unicodedata
from contextlib import closing, redirect_stdout
from datetime import date
from hashlib import sha256
from functools import lru_cache
from io import StringIO
from pathlib import Path
from urllib.parse import urlsplit
import financing_windows
from d1 import FIELDS, database, query as d1_query
from institution_identity import participant
from disclosure_linkage import brand_key
from record_identity import event_decision, reviewed_company_id, normalized_name, stable_id, source_urls, validate_disclosure

GENERIC_ROUNDS = {'', '未知', '未披露', '未公布', '未公开', '融资', '新一轮',
                  '新一轮融资', '股权融资', '首轮融资'}
SPECIFIC_ROUND = re.compile(r'(?:PRE-?)?(?:[A-H]\d*(?:\+{1,4}|-\d+)?|IPO)|(?:天使|种子)\+{0,4}|种子前|战略')

def query(db, sql, params=()):
    if isinstance(db, sqlite3.Connection):
        return [dict(row) for row in db.execute(sql, params)]
    return d1_query(db, sql, params)

def packed(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))

def normalize(value):
    return ''.join(unicodedata.normalize('NFKC', value or '').casefold().split())

def names(row):
    return {name for field in ('company_name', 'raw_company_key')
            for value in re.split(r'[;；]', row[field] or '') if (name := normalize(value))}

def company_relation(incoming, existing, cache=None):
    def identity(row):
        if cache is None:
            return names(row), reviewed_company_id(row)
        key = row['event_id']
        if key not in cache:
            cache[key] = names(row), reviewed_company_id(row)
        return cache[key]
    incoming_names, left_id = identity(incoming)
    existing_names, right_id = identity(existing)
    same_name = bool(incoming_names & existing_names)
    if left_id and left_id == right_id:
        return 'same'
    if same_name:
        return 'conflict' if left_id and right_id else 'same'
    if any(min(len(a), len(b)) >= 2 and (a in b or b in a)
           for a in incoming_names for b in existing_names):
        return 'conflict' if left_id and right_id else 'similar'
    # An English suffix can conceal a brand embedded in the legal name.
    # Hold a new flash for review, never reuse a company from this hint alone.
    if not left_id and incoming['event_id'].startswith('cv:flash:'):
        brand = brand_key(incoming['company_name'])
        if (len(brand) >= 3 and brand != normalize(incoming['company_name'])
                and any(brand in name for name in existing_names)
                and len(investor_names(incoming) & investor_names(existing)) >= 2):
            return 'similar'
    return 'different'

def round_key(value):
    key = normalize(value).upper().removeprefix('SERIES').replace('PRE-', 'PRE').removesuffix('轮')
    if key in {'PRESEED', '前种子', '种子轮前'}:
        return '种子前'
    if key == '战略融资':
        return '战略'
    return '' if key in GENERIC_ROUNDS else key

def investor_names(row):
    return {normalize(actor.name) for item in json.loads(row['investors_json'] or '[]')
            if not isinstance(item, dict) or item.get('side') != 'seller'
            if (actor := participant(item)).status == '具名'}


def event_identity(row):
    return row['event_id'], row['company_id']


def disclosed_sellers(row):
    if not row['event_id'].startswith('public:historical-disclosure:'):
        return set()
    sources = set(json.loads(row['sources_json'] or '[]'))
    return {normalize(actor.name) for item in json.loads(row['investors_json'] or '[]')
            if isinstance(item, dict) and item.get('side') == 'seller'
            and item.get('source') in sources and urlsplit(item['source']).scheme == 'https'
            and (actor := participant(item)).name}


def match_status(incoming, existing, reviewed_ids, distinct_events=frozenset(), *, cache=None):
    relation = company_relation(incoming, existing, cache)
    if relation == 'different':
        return 'different'
    stage = round_key(incoming['round'])
    old_stage = round_key(existing['round'])
    shared_source = bool(set(json.loads(incoming['sources_json'])) &
                         set(json.loads(existing['sources_json'] or '[]')))
    shared_investor = bool(investor_names(incoming) & investor_names(existing))
    different_rounds = stage != old_stage and SPECIFIC_ROUND.fullmatch(stage) and SPECIFIC_ROUND.fullmatch(old_stage)
    reviewed_pair = (event_identity(incoming), event_identity(existing)) in distinct_events
    separate_transfer = '股权转让' in (stage, old_stage) and (
        stage != old_stage or incoming['date_key'] != existing['date_key'])
    if (reviewed_pair and relation == 'same' and shared_source
            and stage == '员工持股增资' and old_stage.endswith('外部股权融资')
            and incoming['event_id'] in reviewed_ids
            and incoming['company_id'] == existing['company_id']
            and incoming['date_key'] == existing['date_key']
            and investor_names(incoming) and investor_names(existing) and not shared_investor
            and incoming['amount'] and existing['amount'] and incoming['amount'] != existing['amount']):
        return 'different'
    if reviewed_pair and relation == 'same' and separate_transfer:
        return 'different'
    if reviewed_pair and relation == 'same' and stage == old_stage == '股权转让':
        incoming_sellers, existing_sellers = disclosed_sellers(incoming), disclosed_sellers(existing)
        if incoming_sellers and existing_sellers and incoming_sellers.isdisjoint(existing_sellers):
            return 'different'
    if reviewed_pair and relation in ('same', 'conflict') and (
            different_rounds or not (shared_source or shared_investor)):
        return 'different'
    if different_rounds:
        # A reviewed batch can explicitly establish that a report contains multiple rounds.
        if relation == 'same' and shared_source and existing['event_id'] in reviewed_ids:
            return 'different'
        if not shared_source and not shared_investor:
            return 'different'
        return 'uncertain'
    if stage and stage == old_stage and relation == 'same':
        # A publisher URL can cover several closings. A spelling change in a round label
        # can be replayed when issuer, date, scope, terms and named investors all agree.
        fields = ('date_key', 'date_kind', 'amount')
        if (shared_investor and reviewed_company_id(incoming) and
                reviewed_company_id(incoming) == reviewed_company_id(existing) and
                normalize(incoming['round']) != normalize(existing['round']) and
                all(incoming[field] == existing[field] for field in fields) and
                investor_names(incoming) == investor_names(existing)):
            return 'match'
    return 'uncertain'

def append_sources(db, event_id, urls):
    # Merge against the current row in SQL so a retry or another source update cannot lose URLs.
    updated = query(db, '''UPDATE financing_events SET sources_json=(
            SELECT json_group_array(url) FROM (
                SELECT value AS url FROM json_each(financing_events.sources_json)
                UNION ALL
                SELECT proposed.value FROM json_each(?) AS proposed
                WHERE NOT EXISTS (SELECT 1 FROM json_each(financing_events.sources_json)
                                  WHERE value=proposed.value)
            ))
            WHERE event_id=? AND EXISTS(
                SELECT value FROM json_each(?) EXCEPT SELECT value FROM json_each(sources_json)
            ) RETURNING event_id''', [urls, event_id, urls])
    return len(updated)

def sync_reviewed_observation(db, row, decision, insert=None):
    """Persist the original report. Publication attaches it to the existing economic event."""
    target = query(db, 'SELECT * FROM financing_events WHERE event_id=?', [decision['id']])
    if not target:
        return None
    if decision.get('reportPins'):
        validate_disclosure(row, decision)
        validate_disclosure(target[0], decision)
    elif target[0]['round'] != decision.get('disclosure', {}).get('round', row['round']):
        return None
    if insert is None:
        insert = (f'INSERT INTO financing_events ({",".join(FIELDS)}) VALUES (' +
                  ','.join('?' for _ in FIELDS) + ') ON CONFLICT(event_id) DO NOTHING RETURNING event_id')
    if query(db, insert, [row[field] for field in FIELDS]):
        return 1
    previous = query(db, 'SELECT * FROM financing_events WHERE event_id=?', [row['event_id']])
    if (not previous or event_decision(previous[0]) != decision or
            round_key(previous[0]['round']) != round_key(row['round'])):
        return None
    return append_sources(db, row['event_id'], row['sources_json'])


@lru_cache(maxsize=1)
def archive_anchors():
    groups = json.loads(Path(__file__).with_name('company-archive-groups.json').read_bytes())
    # Only a full, unambiguous registered name may substitute for a shared URL.
    # Keep short names and explicit IDs on their existing evidence paths.
    labels = json.loads(Path(__file__).with_name('company-display-names.json').read_bytes())
    from record_identity import reviewed_rules
    labels.update({stable_id('company', rule['id']): rule for rule in reviewed_rules()['companies']})
    return build_archive_anchors(groups, labels)


def build_archive_anchors(groups, labels):
    owners = {}
    for key, label in labels.items():
        name = normalized_name(label.get('registeredName'))
        if name.endswith('有限公司'):
            owners.setdefault(name, set()).add(key)
    anchors = []
    for group in groups:
        target = group['canonical']
        label = labels.get(target, {})
        full = label.get('registeredName')
        if (full and owners.get(normalized_name(full)) == {target}
                and label.get('name') == group['name']):
            anchors.append(group | {'intakeLegalName': full})
        elif group.get('sharedSource'):
            anchors.append(group)
    return tuple(anchors)


def archive_owner(db, row):
    """Only reuse a reviewed master key for new, unassigned, independently keyed events."""
    if row['company_id']:
        return None
    name = normalized_name(row['company_name'])
    urls = set(source_urls(row))
    if not name or not urls:
        return None
    groups = [g for g in archive_anchors()
              if normalized_name(g.get('intakeLegalName')) == name
              or (normalized_name(g['name']) == name and g.get('sharedSource') in urls)]
    if len(groups) != 1:
        return None
    group = groups[0]
    if stable_id('event', row['event_id']) in group['archives'].values():
        return None
    target = group['canonical']
    legal = group.get('intakeLegalName')
    exact_legal = normalized_name(legal) == name
    candidates = query(db, """SELECT event_id, company_id, sources_json FROM financing_events
        WHERE company_name IN (?, ?) AND round != '已合并披露'""", [group['name'], legal])
    for item in candidates:
        key = item['company_id'] or item['event_id']
        if (stable_id('company', key) == target
                and stable_id('event', item['event_id']) == group['archives'][target]
                and (exact_legal or group['sharedSource'] in source_urls(item))):
            return key
    return None


def sync_rows(db, rows, *, reviewed=False, distinct_events=frozenset()):
    reviewed_ids = {row['event_id'] for row in rows} if reviewed else set()
    columns = ','.join(FIELDS)
    insert = ('INSERT INTO financing_events (' + columns + ') VALUES (' +
              ','.join('?' for _ in FIELDS) + ') ON CONFLICT(event_id) DO NOTHING RETURNING event_id')
    windows = financing_windows.preload(db, rows, query) if reviewed else None
    additions = linked = held = 0
    for row in rows:
        event_id = row['event_id']
        decision = event_decision(row)
        if decision and event_id != decision['id']:
            windows = None
            change = sync_reviewed_observation(db, row, decision, insert)
            if change is None:
                held += 1
            else:
                linked += change
            continue
        existing = [] if windows else query(db, 'SELECT * FROM financing_events WHERE event_id=?', [event_id])
        if not existing:
            if windows:
                candidates = windows.near(row['date_key'])
            else:
                candidates = query(db, f'''SELECT {financing_windows.COLUMNS} FROM financing_events
                    WHERE date_key BETWEEN date(?,'-14 days') AND date(?,'+14 days')
                    AND {financing_windows.ELIGIBLE}''', [row['date_key'], row['date_key']])
            possible = [(status, candidate) for candidate in candidates
                        if (status := match_status(row, candidate, reviewed_ids, distinct_events,
                                                  cache=windows.identity if windows else None)) != 'different']
            if not possible:
                # A new, unassigned observation can reuse a reviewed issuer. Preserve explicit source IDs.
                new_row=row
                if not row['company_id'] and (company_id:=reviewed_company_id(row) or archive_owner(db, row)):
                    new_row=row|{'company_id':company_id}
                if query(db, insert, [new_row[field] for field in FIELDS]):
                    additions += 1
                    if windows:
                        windows.add(new_row)
                    continue
                windows = None  # A conflicting insert requires fresh reads.
                existing = query(db, 'SELECT * FROM financing_events WHERE event_id=?', [event_id])
            elif len(possible) == 1 and possible[0][0] == 'match':
                windows = None
                linked += append_sources(db, possible[0][1]['event_id'], row['sources_json'])
                continue
        if existing:
            current = existing[0]
            stages = {round_key(row['round']), round_key(current['round'])} - {''}
            if len(stages) <= 1 and company_relation(row, current) not in ('different', 'conflict'):
                linked += append_sources(db, event_id, row['sources_json'])
                continue
        held += 1
        print('Possible existing transaction, preserved for reconciliation:', event_id)
    print(f'D1 additions={additions} source_updates={linked} possible_duplicates={held}')
    return additions, linked, held

def daily_row(event):
    multi=event['id'].startswith('multi-')
    sector = event.get('sector') or '待归类'
    investors = [{'name': n, 'role': None, 'amount': None} for n in event['investors']]
    urls = list(dict.fromkeys(event['sources']))
    if not urls:
        raise ValueError('Missing disclosure URL')
    return dict(date=event['day'], company_name=event['company'], primary_sector=sector,
                secondary_sector='', round=event['round'], investors_json=packed(investors),
                amount=event.get('amount_display', ''), valuation='', date_kind='多来源报道日期' if multi else '投中网报道日期',
                sources_json=packed(urls), event_id=event['id'] if multi else 'cv:flash:'+event['id'], company_id='',
                raw_company_key=event['company'], date_key=event['day'], sector=sector,
                sector_source='多来源待归类' if multi else '投中网快讯分类')

def read_history(path):
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != FIELDS:
            raise ValueError('Expected financing master CSV columns')
        rows = list(reader)
    if not rows or len({row['event_id'] for row in rows}) != len(rows):
        raise ValueError('Expected unique event IDs in a nonempty historical batch')
    for row in rows:
        try:
            if set(row) != set(FIELDS) or any(value is None for value in row.values()):
                raise ValueError('Malformed CSV row')
            if not all(row[field].strip() for field in ('event_id', 'company_id', 'company_name')):
                raise ValueError('Missing event or company identity')
            if date.fromisoformat(row['date_key']).isoformat() != row['date_key']:
                raise ValueError('Expected an ISO date key')
            urls = json.loads(row['sources_json'])
            if not isinstance(urls, list) or not urls or not all(
                    isinstance(url, str) and urlsplit(url).scheme in ('https', 'http')
                    and urlsplit(url).hostname for url in urls):
                raise ValueError('Missing public disclosure URL')
            investors = json.loads(row['investors_json'])
            if not isinstance(investors, list) or not all(isinstance(item, dict) and
                    isinstance(item.get('name'), str) and item['name'].strip() for item in investors):
                raise ValueError('Invalid investor data')
            row['sources_json'] = packed(list(dict.fromkeys(urls)))
        except ValueError as error:
            raise ValueError(f"Historical record {row['event_id']}: {error}") from error
    return rows


def sync_investor_corrections(db, corrections):
    applied = already_applied = held = 0
    for correction in corrections:
        expected = correction['expected']
        remove = set(correction['remove'])
        if not remove or len(expected) != len(set(expected)) or not remove.issubset(expected):
            raise ValueError('Expected a unique set of investors and a nonempty subset to remove')
        remaining = [name for name in expected if name not in remove]
        identity = [correction['event_id'], correction['company_id'], correction['round'], correction['source']]
        guard = '''event_id=? AND company_id=? AND round=?
                   AND EXISTS (SELECT 1 FROM json_each(sources_json) WHERE value=?)'''
        rows = query(db, 'SELECT investors_json FROM financing_events WHERE ' + guard, identity)
        if rows:
            current = rows[0]['investors_json']
            investors = json.loads(current)
            names = [investor['name'] for investor in investors]
            if names == remaining:
                already_applied += 1
                continue
            if names == expected:
                updated = packed([investor for investor in investors if investor['name'] not in remove])
                if query(db, 'UPDATE financing_events SET investors_json=? WHERE ' + guard +
                         ' AND investors_json=? RETURNING event_id', [updated, *identity, current]):
                    applied += 1
                    continue
        held += 1
        print('Reviewed investor correction held:', correction['event_id'])
    print(f'D1 investor corrections applied={applied} already_applied={already_applied} held={held}')
    return applied, already_applied, held


def sync_amount_corrections(db, corrections):
    applied = already_applied = held = 0
    guard = """event_id=? AND company_id=? AND date_key=? AND round=? AND amount=?
               AND EXISTS (SELECT 1 FROM json_each(sources_json) WHERE value=?)"""
    for correction in corrections:
        expected, amount = correction['expected'], correction['amount']
        if not amount.strip() or expected == amount:
            raise ValueError('Expected a distinct corrected amount')
        identity = [correction['event_id'], correction['company_id'],
                    correction['day'], correction['round']]
        source = correction['source']
        if query(db, 'UPDATE financing_events SET amount=? WHERE ' + guard +
                 ' RETURNING event_id', [amount, *identity, expected, source]):
            applied += 1
        elif query(db, 'SELECT event_id FROM financing_events WHERE ' + guard,
                   [*identity, amount, source]):
            already_applied += 1
        else:
            held += 1
            print('Reviewed amount correction held:', correction['event_id'])
    print(f'D1 amount corrections applied={applied} already_applied={already_applied} held={held}')
    return applied, already_applied, held


def sync_round_corrections(db, corrections):
    dated = [correction for correction in corrections if 'date' in correction['corrected']]
    corrections = [correction for correction in corrections if 'date' not in correction['corrected']]
    applied = already_applied = held = 0
    identity_guard = 'event_id=? AND company_id=? AND date_key=?'
    state_guard = 'round=? AND amount=? AND investors_json=?'
    source_guard = 'EXISTS (SELECT 1 FROM json_each(sources_json) WHERE value=?)'
    for correction in corrections:
        identity = [correction['event_id'], correction['company_id'], correction['day']]
        source = correction['source']
        expected = [correction['expected'][field] for field in ('round', 'amount', 'investors_json')]
        corrected = [correction['corrected'][field] for field in ('round', 'amount', 'investors_json')]
        if expected == corrected or not all(value.strip() for value in corrected):
            raise ValueError('Expected distinct, nonempty corrected financing fields')
        if query(db, f'''UPDATE financing_events
                    SET round=?, amount=?, investors_json=?,
                        sources_json=CASE WHEN {source_guard} THEN sources_json
                                          ELSE json_insert(sources_json,'$[#]',?) END
                    WHERE {identity_guard} AND {state_guard} RETURNING event_id''',
                 [*corrected, source, source, *identity, *expected]):
            applied += 1
        elif query(db, f'''SELECT event_id FROM financing_events WHERE event_id=? AND company_id IN (?,?)
                    AND date_key IN (?,?) AND {state_guard} AND {source_guard}''',
                   [identity[0], identity[1], correction.get('final_company_id', identity[1]),
                    identity[2], correction.get('final_day', identity[2]), *corrected, source]):
            already_applied += 1
        else:
            held += 1
            print('Reviewed round correction held:', correction['event_id'])
    print(f'D1 round corrections applied={applied} already_applied={already_applied} held={held}')
    if dated:
        updated, unchanged, deferred = sync_reviewed_metadata(
            db, dated, ('round', 'amount', 'investors_json') + REVIEWED_DATE_FIELDS,
            ('event_id', 'company_id'), 'transaction', optional_fields=('valuation',))
        applied += updated
        already_applied += unchanged
        held += deferred
    return applied, already_applied, held


REVIEWED_DATE_FIELDS = ('date', 'date_key', 'date_kind')


def sync_reviewed_metadata(db, corrections, fields, identity_fields, label, optional_fields=()):
    applied = already_applied = held = 0
    identity_guard = ' AND '.join(f'{field}=?' for field in identity_fields)
    source_guard = 'EXISTS (SELECT 1 FROM json_each(sources_json) WHERE value=?)'
    for correction in corrections:
        active_fields = fields + tuple(field for field in optional_fields if field in correction['corrected'])
        fields_guard = ' AND '.join(f'{field}=?' for field in active_fields)
        assignments = ', '.join(f'{field}=?' for field in active_fields)
        identity = [correction[field] for field in identity_fields]
        source = correction['source']
        additional_sources = correction.get('additional_sources', [])
        if not isinstance(additional_sources, list) or any(
                not isinstance(url, str) or urlsplit(url).scheme not in {'https', 'http'}
                or not urlsplit(url).hostname for url in additional_sources):
            raise ValueError('Expected public additional sources')
        expected = [correction['expected'][field] for field in active_fields]
        corrected = [correction['corrected'][field] for field in active_fields]
        day, key, kind = (correction['corrected'][field] for field in REVIEWED_DATE_FIELDS)
        normalized = date.fromisoformat(day + '-01' if len(day) == 7 else day).isoformat()
        url = urlsplit(source)
        if (day not in {normalized, normalized[:7]} or key != normalized or
                not kind.strip() or expected == corrected or
                url.scheme not in {'https', 'http'} or not url.hostname):
            raise ValueError('Expected a dated correction with matching precision and a public source')
        if query(db, f'''UPDATE financing_events SET {assignments},
                        sources_json=CASE WHEN {source_guard} THEN sources_json
                                          ELSE json_insert(sources_json,'$[#]',?) END
                    WHERE {identity_guard} AND {fields_guard} RETURNING event_id''',
                 [*corrected, source, source, *identity, *expected]):
            applied += 1
        elif query(db, f'SELECT event_id FROM financing_events WHERE {identity_guard} AND {fields_guard} AND {source_guard}',
                   [*identity, *corrected, source]):
            already_applied += 1
        else:
            held += 1
            print(f'Reviewed {label} correction held:', correction['event_id'])
            continue
        if additional_sources:
            append_sources(db, correction['event_id'], packed(list(dict.fromkeys(additional_sources))))
    print(f'D1 {label} corrections applied={applied} already_applied={already_applied} held={held}')
    return applied, already_applied, held


def sync_date_corrections(db, corrections):
    return sync_reviewed_metadata(db, corrections, REVIEWED_DATE_FIELDS,
                                  ('event_id', 'company_id', 'round'), 'date')


def sync_company_corrections(db, corrections):
    company_fields = ('company_id', 'company_name', 'raw_company_key')
    for correction in corrections:
        corrected = correction['corrected']
        investors = json.loads(corrected['investors_json'])
        if (not all(corrected[field].strip() for field in company_fields) or
                not isinstance(investors, list) or
                any(not isinstance(item, dict) or not isinstance(item.get('name'), str) or
                    not item['name'].strip() for item in investors)):
            raise ValueError('Expected a verified company identity and list of investors')
    return sync_reviewed_metadata(db, corrections, company_fields + REVIEWED_DATE_FIELDS + ('investors_json',),
                                  ('event_id', 'round'), 'company',
                                  ('amount', 'primary_sector', 'secondary_sector', 'sector', 'sector_source'))


def sync_country_corrections(db, corrections):
    if not corrections:
        return 0, 0, 0
    for item in corrections:
        source = urlsplit(item['source'])
        if (not all(item[field].strip() for field in ('event_id', 'company_id', 'company_name', 'country'))
                or item['country'] == item['expected_country']
                or source.scheme != 'https' or not source.hostname):
            raise ValueError('Expected a reviewed issuer jurisdiction and a public source')
    columns = {c['name'] for c in query(db, 'PRAGMA table_info(financing_events)')}
    if 'country' not in columns:
        query(db, "ALTER TABLE financing_events ADD COLUMN country TEXT NOT NULL DEFAULT ''")
    if 'country_source' not in columns:
        query(db, "ALTER TABLE financing_events ADD COLUMN country_source TEXT NOT NULL DEFAULT ''")
    applied = already_applied = held = 0
    identity = 'event_id=? AND company_id=? AND company_name=?'
    for item in corrections:
        issuer = [item[field] for field in ('event_id', 'company_id', 'company_name')]
        if query(db, f'UPDATE financing_events SET country=?, country_source=? '
                     f'WHERE {identity} AND country=? RETURNING event_id',
                 [item['country'], item['source'], *issuer, item['expected_country']]):
            applied += 1
        elif query(db, f'SELECT event_id FROM financing_events WHERE {identity} AND country=?',
                   [*issuer, item['country']]):
            already_applied += 1
        else:
            held += 1
            print('Reviewed country correction held:', item['event_id'])
    print(f'D1 country corrections applied={applied} already_applied={already_applied} held={held}')
    return applied, already_applied, held


def pending_historical_corrections(db, batches, *, holds=None):
    """Replay all guards. If any change is possible, recheck the entire event remotely."""
    keys = {item['event_id'] for _, items in batches for item in items}
    if not keys:
        return set()
    rows = query(db, '''SELECT * FROM financing_events
                     WHERE event_id IN (SELECT value FROM json_each(?))''', [packed(sorted(keys))])
    if not rows:
        return keys
    columns = (*FIELDS, *(name for name in ('country', 'country_source') if name in rows[0]))
    if (any(sync is sync_country_corrections for sync, _ in batches)
            and not {'country', 'country_source'}.issubset(columns)):
        return keys  # Let the existing correction handle an older table schema.
    if any(name not in row or (row[name] is not None and not isinstance(row[name], str))
           for row in rows for name in columns):
        return keys
    pending = keys - {row['event_id'] for row in rows}
    schema = ','.join(name + ' TEXT' + (' PRIMARY KEY' if name == 'event_id' else '') for name in columns)
    placeholders = ','.join('?' for _ in columns)
    with closing(sqlite3.connect(':memory:')) as copy, redirect_stdout(StringIO()):
        copy.row_factory = sqlite3.Row
        copy.execute(f'CREATE TABLE financing_events ({schema})')
        copy.executemany(f'INSERT INTO financing_events VALUES ({placeholders})',
                         ([row[name] for name in columns] for row in rows))
        for sync, items in batches:
            for item in items:
                event_id = item['event_id']
                if event_id in pending:
                    continue
                before = copy.total_changes
                applied, unchanged, held = sync(copy, [item])
                if applied or copy.total_changes != before or unchanged + held != 1:
                    pending.add(event_id)
                elif held:
                    if holds is None:
                        pending.add(event_id)
                    else:
                        label = sync.__name__.split('_')[1]
                        if sync is sync_round_corrections and 'date' in item['corrected']:
                            label = 'transaction'
                        holds.setdefault(sync, []).append((event_id, label))
    return pending


def sync_flash_fills(db, path):
    """Only fill the reviewed fields on the original single-source CV event.
    Unassigned daily events use the event key for their public company ID.
    Never infer an attachment to a similarly named historical entity.
    """
    from financing_replay import PINS, DAY
    payload=path.read_bytes()
    if sha256(payload).hexdigest()!='2b6ffed3df42e27673b17553bf7ea85c79f7caaf43c72cf4e6bf161cee76eb3d':
        raise ValueError('Reviewed flash file changed')
    reports=json.loads(payload)
    for item in reports:
        eid=item['event']
        n=eid.removeprefix('cv:flash:')
        url=item['url']
        if (n not in ('90406','90407','90408') or eid!='cv:flash:'+n or item['date']!=DAY
                or url!='https://www.chinaventure.com.cn/flash/20261228-'+n+'.html'
                or PINS[n]!=(item['name'],item['bodyHash'])
                or stable_id('company',eid)!=item['companyKey']
                or item['name'] not in item['legal'] or not item['legal'].endswith('有限公司')):
            raise ValueError('Unbound reviewed flash')
        original=item['expected']
        before=daily_row(dict(id=n,company=item['name'],day=DAY,sources=[url],
                              round=original['stage'],amount_display=original['amount'],investors=original['investors']))
        after=before.copy()
        for field in ('round','amount'):
            if before[field] and before[field]!=item[field]:
                raise ValueError('Refusing to replace an existing disclosure')
            after[field]=item[field]
        if original['investors']:
            if original['investors']!=item['investors']:
                raise ValueError('Existing participants differ')
        else:
            after['investors_json']=packed([dict(name=name,role='领投' if name in item['lead'] else None,
                                                 amount=None) for name in item['investors']])
        if item['sector']:
            after.update(primary_sector=item['sector'],sector=item['sector'],sector_source=url)
        changes=[k for k in FIELDS if before[k]!=after[k]]
        current=query(db,'SELECT * FROM financing_events WHERE event_id=?',[eid])
        if len(current)==1 and all(current[0][k]==after[k] for k in FIELDS):
            print('Flash already covered',eid)
            continue
        if len(current)!=1 or any(current[0][k]!=before[k] for k in FIELDS):
            print('Flash original differs, held',eid)
            continue
        assignments=','.join(k+'=?' for k in changes)
        checks=' AND '.join(k+'=?' for k in FIELDS)
        # The same source or issuer in the disclosure window needs separate review.
        sql=f"""UPDATE financing_events SET {assignments} WHERE {checks}
                AND NOT EXISTS (SELECT 1 FROM financing_events AS other
                    WHERE other.date_key BETWEEN date(?,'-14 days') AND date(?,'+14 days')
                    AND other.event_id<>? AND (other.company_name IN (?,?) OR
                        other.raw_company_key IN (?,?) OR instr(other.sources_json,?)>0))
                RETURNING event_id"""
        names=[item['name'],item['legal']]
        changed=query(db,sql,[*(after[k] for k in changes),*(before[k] for k in FIELDS),
                              DAY,DAY,eid,*names,*names,url])
        print('Flash filled' if changed else 'Flash conflict, held',eid)


def sync_named_parties(db, path):
    """Replay two reviewed source paragraphs only on an exact unassigned daily row."""
    payload=path.read_bytes()
    if sha256(payload).hexdigest()!='232f8927eef32285361842c713cf0235531d9fd395053b06240c316383fe1977':
        raise ValueError('Named participant review changed')
    ledger={e['id']:e for e in json.loads(Path('ledger.json').read_bytes())['events']}
    for item in json.loads(payload):
        source=item['sources'][0]
        event=ledger[item['id']]
        proof=event['disclosureEvidence'][source]
        if (proof['sha256']!=item['bodyHash'] or proof['fields']['investors']!=item['investors']
                or any(event.get(k)!=item[k] for k in ('id','company','day','sources','round','amount_display','investors'))):
            raise ValueError('Reviewed disclosure no longer matches ledger')
        before=daily_row(dict(item,investors=item['before']))
        after=daily_row(item)
        eid=before['event_id']
        rows=query(db,'SELECT * FROM financing_events WHERE event_id=?',[eid])
        if len(rows)==1 and all(rows[0][k]==after[k] for k in FIELDS):
            print('Participants already covered',eid)
            continue
        if len(rows)!=1 or any(rows[0][k]!=before[k] for k in FIELDS):
            print('Participants held for changed row',eid)
            continue
        where=' AND '.join(k+'=?' for k in FIELDS)
        changed=query(db,f"""UPDATE financing_events SET investors_json=? WHERE {where}
            AND NOT EXISTS (SELECT 1 FROM financing_events AS other WHERE other.event_id<>?
            AND (instr(other.sources_json,?)>0 OR (other.company_name=?
            AND other.date_key BETWEEN date(?,'-14 days') AND date(?,'+14 days'))))
            RETURNING event_id""",[after['investors_json'],*(before[k] for k in FIELDS),eid,source,
                                    item['company'],item['day'],item['day']])
        print('Participants corrected' if changed else 'Participants held for conflict',eid)


def sync_historical_corrections(db, directory):
    named=directory/'reviewed-named-parties.json'
    if named.is_file():
        sync_named_parties(db,named)
    flash=directory/'reviewed-flash-fills.json'
    if flash.is_file():
        sync_flash_fills(db,flash)
    batches = []
    for name, sync in (('investor', sync_investor_corrections), ('amount', sync_amount_corrections),
                       ('round', sync_round_corrections), ('date', sync_date_corrections),
                       ('company', sync_company_corrections), ('country', sync_country_corrections)):
        file = directory / f'reviewed-{name}-corrections.json'
        if file.is_file() and (items := json.loads(file.read_text())):
            batches.append((sync, items))
    if not batches:
        return
    holds = {}
    pending = pending_historical_corrections(db, batches, holds=holds)
    count = 0
    for sync, items in batches:
        remaining = [item for item in items if item['event_id'] in pending]
        # A held guard is an unresolved correction, never an unchanged success.
        # Omit cached results for keys that another correction could modify.
        held = [(key, label) for key, label in holds.get(sync, []) if key not in pending]
        count += len(items) - len(remaining) - len(held)
        if held:
            for key, label in held:
                print(f'Reviewed {label} correction held:', key)
            print(f'D1 {sync.__name__} snapshot: applied=0 held={len(held)}')
        if remaining:
            sync(db, remaining)
    print(f'D1 reviewed corrections verified unchanged in batch: {count}; events with individual checks: {len(pending)}')


def load_distinct_events(directory):
    path = directory / 'reviewed-distinct-events.json'
    if not path.is_file():
        return frozenset()
    return frozenset((event_identity(review['incoming']), event_identity(review['existing']))
                     for review in json.loads(path.read_text(encoding='utf-8')))

def sync_history_queue(db, directory):
    batches = sorted(directory.glob('*.csv'))
    if not batches:
        return
    query(db, 'CREATE INDEX IF NOT EXISTS financing_by_company_date ON financing_events(company_id, date_key)')
    query(db, '''CREATE TABLE IF NOT EXISTS historical_financing_batches (
                 digest TEXT PRIMARY KEY, filename TEXT NOT NULL, rows_added INTEGER NOT NULL,
                 sources_linked INTEGER NOT NULL, rows_held INTEGER NOT NULL,
                 processed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    distinct_events = load_distinct_events(directory)
    completed = {row['digest'] for row in query(db, 'SELECT digest FROM historical_financing_batches')}
    for path in batches:
        digest = sha256(path.read_bytes()).hexdigest()
        if digest in completed:
            continue
        print('Historical financing batch:', path.name, flush=True)
        additions, linked, held = sync_rows(db, read_history(path), reviewed=True,
                                              distinct_events=distinct_events)
        query(db, '''INSERT INTO historical_financing_batches
                     (digest, filename, rows_added, sources_linked, rows_held) VALUES (?,?,?,?,?)''',
              [digest, path.name, additions, linked, held])
        completed.add(digest)

def sync(events):
    rows = [daily_row(event) for event in events]
    db=database()
    if 'country' not in {c['name'] for c in query(db,'PRAGMA table_info(financing_events)')}:
        query(db,"ALTER TABLE financing_events ADD COLUMN country TEXT NOT NULL DEFAULT ''")
    # Registry identifiers establish jurisdiction; exchange listings alone do not.
    registries={'cn_uscc':'中国','jp_corporate_number':'日本','gb_companies_house':'英国',
                'fr_siren':'法国','sg_uen':'新加坡','se_orgnr':'瑞典','se_org_number':'瑞典',
                'fi_business_id':'芬兰','be_kbo':'比利时'}
    cases=' '.join('WHEN company_id GLOB ? THEN ?' for _ in registries)
    params=[v for registry,country in registries.items() for v in ('co:'+registry+':*',country)]
    query(db,"UPDATE financing_events SET country=CASE "+cases+" ELSE country END WHERE country='' AND ("+
          ' OR '.join('company_id GLOB ?' for _ in registries)+')',params+params[::2])
    locations=json.loads(Path('country-locations.json').read_text())
    for key,place in locations.items():
        if key.startswith('cv:flash:'):
            query(db,"UPDATE financing_events SET country=? WHERE event_id=? AND country=''",[place[0],key])
    query(db,'CREATE INDEX IF NOT EXISTS financing_by_date ON financing_events(date_key)')
    return sync_rows(db, rows)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous_ledger', type=Path, nargs='?')
    historical = parser.add_mutually_exclusive_group()
    historical.add_argument('--historical-csv', type=Path, help='Apply a reviewed incremental CSV')
    historical.add_argument('--historical-dir', type=Path, help='Apply unprocessed reviewed CSV batches')
    args = parser.parse_args()
    if args.historical_csv or args.historical_dir:
        if args.previous_ledger:
            parser.error('Pass either a previous ledger or historical financing batches')
        if args.historical_csv:
            rows = read_history(args.historical_csv)
            sync_rows(database(), rows, reviewed=True,
                      distinct_events=load_distinct_events(args.historical_csv.parent))
        else:
            db = database()
            sync_history_queue(db, args.historical_dir)
            sync_historical_corrections(db, args.historical_dir)
        return
    current=json.loads(Path('ledger.json').read_text())['events']
    old={e['id']:e for e in json.loads(args.previous_ledger.read_text())['events']} if args.previous_ledger else {}
    sync([e for e in current if old.get(e['id'])!=e])

if __name__=='__main__':
    main()
