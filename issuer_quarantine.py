"""Offline issuer case triage. No decision here authorizes publication."""
from collections import defaultdict
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def timeline(row):
    return [event[0].removeprefix('deal.html?id=') for event in row.get('events', ())]


def components(errors, events):
    """Join split owners through shared deals, never just a common investor."""
    if not errors:
        return []
    by_event = defaultdict(set)
    links = defaultdict(set)
    for key, ids in events.items():
        for event in ids:
            by_event[event].add(key)
    for _, first, *others in errors:
        for other in others:
            links[first].add(other)
            links[other].add(first)
    remaining = set(links)
    groups = []
    while remaining:
        stack = [remaining.pop()]
        group = set()
        while stack:
            key = stack.pop()
            if key in group:
                continue
            group.add(key)
            stack.extend(links[key])
            for event in events.get(key, ()):
                stack.extend(by_event.pop(event, ()))
        remaining.difference_update(group)
        groups.append(sorted(group))
    return sorted(groups)


def review_queue(errors, companies, claims, events, index, identity, record, bindings=None):
    if not errors:
        return []
    # Include the counted owner even when its timeline is incomplete.
    linked = {k:set(v) for k,v in events.items()}
    for event,row in index.items():
        linked.setdefault(row[11].removeprefix('company.html?id='),set()).add(event)
    cases = []
    for group in components(errors, linked):
        keys = set(group)
        ids = sorted({event for k in group for event in linked.get(k, ())})
        deals = {event:record('deal',event) for event in ids}
        institutions = sorted({href.removeprefix('institution.html?id=')
                               for deal in deals.values() for _,href in deal.get('parties',())
                               if href and href.startswith('institution.html?id=')})
        redirects = {kind:{k:v for k,v in identity[kind].items() if v in scope}
                     for kind,scope in [('company',keys),('deal',set(ids))]}
        case = dict(caseId=digest(['issuer-v1',group]), companies=group, events=ids,
                    institutions=institutions, redirects=redirects,
                    conflicts=sorted(e for e in errors if e[1] in keys))
        evidence = [[k,companies.get(k),sorted(claims.get(k,())),sorted(events.get(k,())),
                     sorted((bindings or {}).get(k,()))] for k in group]
        case['revision'] = digest([case,evidence,deals,[index.get(e) for e in ids]])
        cases.append(case)
    return cases


def assess(case, votes):
    """Validate advisory votes for one case from a freshly generated report."""
    reviewers, choices = set(), set()
    stale = False
    for vote in votes:
        if (not isinstance(vote,dict) or set(vote) != {'caseId','revision','reviewer','decision','evidence'}
                or vote['caseId'] != case['caseId']
                or not isinstance(vote['reviewer'],str)
                or not re.fullmatch('[a-zA-Z0-9-]{1,39}',vote['reviewer'])
                or vote['reviewer'].lower() in reviewers
                or vote['decision'] not in ('merge','separate','correct','hold')
                or not isinstance(vote['evidence'],list) or not vote['evidence']):
            raise ValueError('Invalid or duplicate review')
        for url in vote['evidence']:
            if not isinstance(url,str) or re.search(r'[\s\\]',url):
                raise ValueError('Invalid evidence')
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None:
                raise ValueError('Invalid evidence')
        stale |= vote['revision'] != case['revision']
        reviewers.add(vote['reviewer'].lower())
        choices.add(vote['decision'])
    if stale:
        return 'stale'
    if len(choices)>1:
        return 'disputed'
    if 'hold' in choices:
        return 'hold'
    return 'ready_for_manual_fix' if len(reviewers)>=2 else 'pending'


def main(argv=None):
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('case_id',nargs='?')
    parser.add_argument('votes',type=Path,nargs='*')
    args = parser.parse_args(argv)
    queue = json.loads(args.report.read_bytes())['financing']['issuerAudit']['quarantine']
    if args.case_id is None:
        print(json.dumps(queue))
        return
    matches = [c for c in queue if c['caseId']==args.case_id]
    if len(matches) != 1:
        parser.error('Missing or ambiguous case')
    case = matches[0]
    status = assess(case,[json.loads(p.read_bytes()) for p in args.votes])
    print(json.dumps(dict(case=case,status=status)))


if __name__ == '__main__':
    main()
