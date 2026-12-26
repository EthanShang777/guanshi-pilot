"""Apply reviewed display identities to an existing public snapshot without changing identifiers."""
from collections import defaultdict
import json
from pathlib import Path

from record_identity import stable_id


def reviewed_names():
    labels = json.loads(Path('company-display-names.json').read_bytes())
    for record in json.loads(Path('historical-financing/reviewed-identities.json').read_bytes())['companies']:
        labels[stable_id('company', record['id'])] = record
    return labels


def name_strings(*groups):
    """Project names into string-only indexes, retaining source records elsewhere."""
    result = []
    seen = set()
    for group in groups:
        values = group if isinstance(group, (list, tuple)) else [group]
        for value in values:
            if isinstance(value, dict):
                value = value.get('name')
            if not isinstance(value, str):
                continue
            value = value.strip()
            if value and value not in seen:
                result.append(value)
                seen.add(value)
    return result


def refresh_snapshot(records, labels=None):
    if labels is None:
        labels = reviewed_names()
    load = lambda path: json.loads(path.read_bytes())
    def save(path, obj):
        path.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))
    changed = {}
    by_shard = defaultdict(list)
    for key, label in labels.items():
        by_shard[key[:2]].append((key, label))
    for prefix, entries in by_shard.items():
        path = records / f'company-{prefix}.json'
        rows = load(path)
        dirty = False
        for key, label in entries:
            row = rows.get(key)
            if not row or row.get('redirect'):
                continue
            # The full projection also binds portfolio disclosures to the issuer.
            portfolio = {case.get('source') for case in row.get('portfolioDisclosures', [])}
            retained = [url for url in row.get('nameSources', []) if url and url in portfolio]
            fields = {
                'name': label['name'],
                'registeredName': label['registeredName'],
                'aliases': name_strings(row.get('aliases', []), label['aliases']),
                'formerNames': label.get('formerNames', []),
                'nameSources': list(dict.fromkeys([*label['sources'], *retained])),
            }
            fields.update({field: label[field] for field in ('nameReviewedOn', 'legalCandidates', 'archiveEvidence') if label.get(field)})
            if all(row.get(field) == value for field, value in fields.items()):
                continue
            row.update(fields)
            changed[key] = label
            dirty = True
        if dirty:
            save(path, rows)
    years=set(load(records/'manifest.json')['years'])
    for pattern in ['deal-??.json', 'institution-??.json', 'search-*.json']:
        for path in records.glob(pattern):
            if pattern.startswith('search') and path.stem[7:] not in years:
                continue
            rows = load(path)
            dirty = False
            if pattern.startswith('deal'):
                for row in rows.values():
                    key = row.get('companyHref', '').partition('?id=')[2]
                    if key in changed:
                        label = changed[key]
                        row['aliases'] = name_strings(row['company'], label['aliases'], row.get('aliases', []))
                        row['company'] = label['name']
                        dirty = True
            else:
                entries = rows if isinstance(rows,list) else (e for obj in rows.values() for e in obj.get('events', []))
                for e in entries:
                    key = e[11 if isinstance(rows,list) else 7].partition('?id=')[2]
                    if key in labels and isinstance(rows, list):
                        label = labels[key]
                        aliases = [alias for alias in name_strings(
                            e[2], e[1], label['registeredName'], label['aliases'], label.get('formerNames', []))
                            if alias != label['name']]
                        if aliases != e[2] or e[1] != label['name']:
                            e[1], e[2] = label['name'], aliases
                            dirty = True
                    elif key in changed:
                        e[1] = changed[key]['name']
                        dirty = True
            if dirty:
                save(path,rows)
    lookup = load(records/'company-lookup.json')
    for path in records.glob('company-summary-*.json'):
        offset = int(path.stem.split('-')[-1])*30
        rows = load(path)
        dirty = False
        for i,row in enumerate(rows):
            if row[0] in changed:
                label = changed[row[0]]
                summary = lookup[offset+i]
                summary[1] = name_strings(summary[0], label['registeredName'], label['aliases'], summary[1])
                row[1] = summary[0] = label['name']
                dirty = True
        if dirty:
            save(path,rows)
    save(records/'company-lookup.json',lookup)
