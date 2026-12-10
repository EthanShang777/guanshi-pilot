"""Carry sourced ledger amounts into matching public events without replacing master values."""
import json
from pathlib import Path


def publish_amounts(records):
    amounts = {url: item['amount_display'] for item in json.loads(Path('ledger.json').read_text())['events']
               if item.get('amount_display') for url in item['sources']}
    corrected = {}

    def save(path, data):
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))

    for path in records.glob('deal-??.json'):
        shard = json.loads(path.read_bytes())
        changed = False
        for item in shard.values():
            matches = {amounts[url] for url in item.get('sources', []) if url in amounts}
            if not item.get('amount') and len(matches) == 1:
                item['amount'] = matches.pop()
                corrected[item['href']] = item['amount']
                changed = True
        if changed:
            save(path, shard)
    if not corrected:
        return
    for kind, index in [('company', 3), ('institution', 4)]:
        for path in records.glob(kind+'-??.json'):
            shard = json.loads(path.read_bytes())
            changed = False
            for item in shard.values():
                for event in item.get('events', []):
                    if event[0] in corrected and not event[index]:
                        event[index] = corrected[event[0]]
                        changed = True
            if changed:
                save(path, shard)
    for path in records.glob('today-????-??-??.json'):
        rows = json.loads(path.read_bytes())
        changed = False
        for row in rows:
            if row.get('href') in corrected and not row.get('amount'):
                row['amount'] = corrected[row['href']]
                row['detail'] = row.get('detail', '').replace('金额未披露', row['amount'])
                changed = True
        if changed:
            save(path, rows)
