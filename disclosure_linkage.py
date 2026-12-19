"""Screen nearby reports for review. Only reviewed identities can merge events."""
from collections import defaultdict
from datetime import date
import re

from record_identity import normalized_name, stable_id


def brand_key(value):
    name = normalized_name(value)
    # Do not strip a Chinese location or subsidiary designation.
    return ''.join(re.sub(r'\([a-z][a-z0-9. &_-]*\)$', '', name).split())


def candidates(rows, ledger=()):
    evidence = {stable_id('event', 'cv:flash:'+str(e['id'])): e for e in ledger
                if str(e['id']).isdigit()}
    by_name = defaultdict(list)
    pairs = {}
    for row in sorted(rows, key=lambda r:(r[3],r[0])):
        try:
            day = date.fromisoformat(row[3]).toordinal()
        except ValueError:
            continue
        actors = set(row[7])
        report = evidence.get(row[0])
        if report and report['day'] == row[3]:
            actors.update(report.get('investors', ()))
        names = {brand_key(v) for v in (row[1], *row[2]) if isinstance(v,str)}
        for name in names:
            if len(name) < 2:
                continue
            nearby = by_name[name]
            nearby[:] = [x for x in nearby if day-x[0] <= 7]
            for prior, other, prior_actors in nearby:
                if other[11] == row[11] or other[0] == row[0]:
                    continue
                if other[5] and row[5] and other[5] != row[5]:
                    continue
                common = actors & prior_actors
                if len(common) >= 2:
                    pair = (other[0],row[0])
                    pairs[pair] = dict(events=list(pair), days=day-prior, shared=len(common))
            nearby.append((day,row,actors))
    return [pairs[key] for key in sorted(pairs)]


def check_reviewed(rows, identity, decisions, load, *, window=None):
    """Verify both old links and the surviving record against pinned evidence."""
    indexed = {r[0]:r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError('Duplicate financing search ID')
    checked = []
    for rule in decisions:
        if not rule.get('reportPins'):
            continue
        key = stable_id('event',rule['id'])
        expected = rule['reportPins'][rule['id']]
        due = window and window[0] <= expected['day'] <= window[1]
        if not due and key not in indexed and not any(stable_id('event',i) in indexed for i in rule['members']):
            continue
        cid = stable_id('company',rule['companyId'])
        row = indexed.get(key)
        if (not row or row[11] != 'company.html?id='+cid or row[3] != expected['day']
                or row[5] != expected['round'] or row[6] not in ('','未披露')
                or sorted(row[7]) != sorted(rule['namedInvestors'])):
            raise ValueError('Reviewed financing mismatch: '+key)
        deal = load('deal',key)
        if not all(x['url'] in deal['sources'] for x in rule['reportPins'].values()):
            raise ValueError('Reviewed financing source missing: '+key)
        for member in rule['members']:
            old = stable_id('event',member)
            old_cid = stable_id('company',rule['reportPins'][member]['companyId'] or member)
            if (old in indexed or identity['deal'].get(old) != key
                    or (load('deal',old) or {}).get('redirect') != key
                    or (old_cid != cid and (identity['company'].get(old_cid) != cid
                        or (load('company',old_cid) or {}).get('redirect') != cid))):
                raise ValueError('Reviewed financing redirect missing: '+old)
            checked.append(dict(report=old,deal=key,company=cid))
    return checked
