"""Compare a public review set with the existing read-only D1 snapshot before projection.

Emit public event hashes and diagnostics only. No database keys, evidence text,
query parameters or authority to combine records. A shared event can appear
on two company pages, so count events separately from company associations.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path

from portfolio_review import token
from record_identity import stable_id


def pins():
    return json.loads(Path(__file__).with_name('event-review-pins.json').read_bytes())


def reconcile(rows, groups):
    expected = defaultdict(list)
    for day, stage, amount, members in groups:
        for company, event, sources, investors in members:
            expected[event].append((company, day, stage, amount, sources, investors))
    seen = {}
    for row in rows:
        event = stable_id('event', row['event_id'])
        if event not in expected:
            continue
        if event in seen:
            raise ValueError('Non-unique event in read-only snapshot')
        seen[event] = row
    summary = Counter(expected=len(expected), present=len(seen), links=0)
    result = {}
    for event, records in sorted(expected.items()):
        row = seen.get(event)
        if row is None:
            result[event] = dict(missing=True)
            continue
        sources = json.loads(row['sources_json'] or '[]')
        investors = json.loads(row['investors_json'] or '[]')
        key = row.get('company_id')
        checks = []
        for company, day, stage, amount, source_hash, count in records:
            flags = dict(company=bool(key) and stable_id('company',key)==company,
                         date=row['date_key']==day, stage=row['round']==stage,
                         amount=row['amount']==amount, sources=token(sorted(sources))==source_hash,
                         investorCount=len(investors)==count)
            checks.append([k for k,v in flags.items() if not v])
            summary['links'] += 1
            summary['exactFields'] += int(all(flags.values()))
        summary['withoutSources'] += int(not sources)
        result[event] = dict(rowDigest=token(row), sourceCount=len(sources),
                             hasCompanyKey=bool(key),
                             eventDerivedLink=not key and any(stable_id('company',row['event_id'])==r[0]
                                                            for r in records),
                             differed=checks, shared=len(records)>1)
    return dict(counts=dict(summary), events=result)
