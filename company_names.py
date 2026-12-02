"""Apply reviewed display identities to an existing public snapshot without changing identifiers."""
import json
from pathlib import Path

from record_identity import stable_id


def reviewed_names():
    labels = json.loads(Path('company-display-names.json').read_bytes())
    for record in json.loads(Path('historical-financing/reviewed-identities.json').read_bytes())['companies']:
        labels[stable_id('company', record['id'])] = record
    return labels


def refresh_snapshot(records):
    labels = reviewed_names()
    load = lambda path: json.loads(path.read_bytes())
    def save(path, obj):
        path.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))
    changed = {}
    for key, label in labels.items():
        path = records / f'company-{key[:2]}.json'
        rows = load(path)
        row = rows.get(key)
        if not row or row.get('redirect'):
            continue
        if row['name']==label['name'] and set(label['aliases'])<=set(row.get('aliases',[])) and row.get('formerNames',[])==label.get('formerNames',[]) and all(row.get(f)==label.get(f) for f in ('nameReviewedOn','legalCandidates')):
            continue
        changed[key] = label
        row.update(name=label['name'], registeredName=label['registeredName'],
                   aliases=list(dict.fromkeys([*row.get('aliases', []), *label['aliases']])), formerNames=label.get('formerNames',[]), nameSources=label['sources'])
        row.update({f:label[f] for f in ('nameReviewedOn','legalCandidates') if label.get(f)})
        save(path, rows)
    if not changed:
        return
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
                        row['aliases'] = list(dict.fromkeys([row['company'], *label['aliases'], *row.get('aliases', [])]))
                        row['company'] = label['name']
                        dirty = True
            else:
                entries = rows if isinstance(rows,list) else (e for obj in rows.values() for e in obj.get('events', []))
                for e in entries:
                    key = e[11 if isinstance(rows,list) else 7].partition('?id=')[2]
                    if key in changed:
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
                summary[1] = list(dict.fromkeys([summary[0], *filter(None,[label['registeredName']]), *label['aliases'], *summary[1]]))
                row[1] = summary[0] = label['name']
                dirty = True
        if dirty:
            save(path,rows)
    save(records/'company-lookup.json',lookup)
