"""Read-only measurement of classification releases. Never dispatch or write business data."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen

from classification_publish import source_hash
from company_classification import public_index, VERIFIED
from publication_guard import BASE, live, read, FIELDS

FIXED = {'62c9007ac980d77cf127ee9a': 'c0854e0d1ad932e7051c767c',
         'c4abe2b14779c2c6c571fc3c': '6a6a91fc901c3e340090f181'}


def totals(rows):
    if not rows or any(not re.fullmatch('[0-9a-f]{24}', k) or not isinstance(v, list)
                       or len(v) != 3 or any(type(x) != int or not 0 <= x <= 3 for x in v)
                       for k, v in rows.items()):
        raise ValueError('Malformed stable ID or grade')
    n = Counter(v.count(3) for v in rows.values())
    return dict(companies=len(rows), complete=n[3], single=n[2], remaining=len(rows)-n[3],
                gaps={f: sum(v[i] != 3 for v in rows.values()) for i, f in enumerate(FIELDS)})


def facts(value):
    products, sources = set(), set()
    for k, c in public_index(value).items():
        refs = set()
        for p in c['products']:
            if p.get('factsVerified') or c['status'] in VERIFIED or c['usingLastVerified']:
                products.add((k, p['id']))
                refs.update(p.get('evidenceRefs', []))
        for e in c['evidence']:
            if e.get('id') in refs and e.get('url') and e.get('contentHash'):
                sources.add((k, e['url']))
    return dict(products=sorted(products), productSources=sorted(sources))


def check_projection(expected, token):
    # Only the digest is needed. The publisher independently checks the entire projection.
    url = BASE + 'company-classifications.json?measurement=' + token
    with urlopen(Request(url, headers={'Range':'bytes=0-255'}), timeout=25) as response:
        prefix = response.read(256)
    if not re.match(rb'^\{"schemaVersion":\d+,"sourceHash":"' + expected.encode() + b'",', prefix):
        raise ValueError('Unexpected public classification hash')


def capture(value, get=live, verify=check_projection):
    token = str(time.time_ns())
    marker = get('company-coverage.json', token)
    expected = source_hash(value)
    verify(expected, token)
    run = marker['run']
    def load(name):
        return get(name+'.json', token)
    names = ['publication-coverage', 'recent-financing-company-audit', 'website-progress']
    with ThreadPoolExecutor(4) as pool:
        receipt, recent, web = pool.map(load, names)
        rows = receipt['rows']
        if (not run.isdigit() or marker.get('publicationGuard') != 1 or
                any(x['run'] != run for x in (receipt, recent, web)) or
                marker['companies'] != len(rows) or recent['linkageErrors'] != 0):
            raise ValueError('Inconsistent live receipt')
        totals(rows)
        websites = set()
        for i, shard in zip('0123456789abcdef', pool.map(load, ['website-'+i for i in '0123456789abcdef'])):
            if shard['run'] != run or any(not k.startswith(i) for k in shard['facts']):
                raise ValueError('Stale website shard')
            websites.update(shard['facts'])
        if len(websites) != web['verified'] or not websites <= rows.keys():
            raise ValueError('Website count mismatch')
        for k, eid in FIXED.items():
            item = load('company-'+k[:2])[k]
            if k not in rows or not any(e[0] == 'deal.html?id='+eid for e in item['events']):
                raise ValueError('Missing event '+eid)
    if marker != get('company-coverage.json', str(time.time_ns())):
        raise ValueError('Publication changed during measurement')
    return dict(run=run, rows=rows, websites=sorted(websites), sourceHash=expected, **facts(value))


def delta(before, after):
    a, b = before['rows'], after['rows']
    start, end = totals(a), totals(b)
    if a.keys() != b.keys() or int(after['run']) <= int(before['run']):
        raise ValueError('Requires distinct ordered releases and identical ID sets')
    improved = {k for k in a if any(y > x for x, y in zip(a[k], b[k]))}
    losses = sorted(k for k in a if any(y < x for x, y in zip(a[k], b[k])))
    finished = sorted(k for k in a if a[k].count(3) < 3 and b[k].count(3) == 3)
    added = {f: sum(a[k][i] != 3 and b[k][i] == 3 for k in a) for i, f in enumerate(FIELDS)}
    for field in ('websites', 'products', 'productSources'):
        def items(snapshot):
            return {(x,) if isinstance(x, str) else tuple(x) for x in snapshot[field]}
        new = items(after) - items(before)
        added[field] = len(new)
        improved.update(x[0] for x in new if x[0] in b)
    return dict(baseline=before['run'], run=after['run'], **end, added=added,
                improved=len(improved), newComplete=len(finished), net=end['complete']-start['complete'],
                vs112=end['complete']-5313, degraded=len(losses), lossIds=losses, completedIds=finished)


def product_outcomes(before, after, checked):
    old={tuple(x) for x in before['products']}
    new={(k,p) for k,p in after['products'] if k in checked}-old
    changed={k for k,p in new}
    return dict(newProducts=len(new),improvedProductCompanies=len(changed),
                firstProductCompanies=len(changed-{k for k,p in old}))


def activity(folder, before, after, delivery):
    # Only completed reads with a stable ID are eligible. Never infer a website gain from them.
    result = {'held':len(delivery.get('heldCompanies', [])),
              'isolated':len(delivery.get('isolatedCompanies', []))}
    if not (folder/'report.json').exists():
        return result
    worker = read(folder/'report.json')
    result.update(productAttempts=worker.get('attempted'), fetchErrors=worker.get('fetchErrors'),
                  selectedByLane=worker.get('selectedByLane'), followup=worker.get('followupCounts'))
    sample = folder/'coverage-sample.json'
    if not sample.exists():
        return result
    sample = read(sample)
    if sample.get('run') != before['run']:
        return result
    checked = set(sample['attempted'])
    if not checked <= before['rows'].keys() or any(
            v[1] != before['rows'][k] for k, v in sample['attempted'].items()):
        raise ValueError('Attempted IDs do not match the baseline')
    result['productCheckedIds'] = len(checked)
    # A scheduling lane is not a coverage grade. Count all attempted IDs,
    # including control and protected slots, before joining other checks.
    gaps = Counter(3-before['rows'][k].count(3) for k in checked)
    result['productCheckedByGaps'] = {str(i): gaps[i] for i in range(4)}
    if 'productFunnel' in worker:
        funnel=worker['productFunnel']
        if funnel.get('attempted',0)!=len(checked):
            raise ValueError('Product funnel does not match attempted IDs')
        result['productFunnel'] = dict(funnel,**product_outcomes(before,after,checked))
    result['productCohortNewComplete'] = sum(before['rows'][k].count(3) < 3
                                             and after['rows'][k].count(3) == 3 for k in checked)
    business = folder/'business-report.json'
    if business.exists():
        report = read(business)
        checked.update(r['id'] for r in report['readDecisions'])
        result['reviewEvidence'] = len(set(report['reviewEvidenceIds']))
    sector = folder/'subsector-sample.json'
    if sector.exists():
        sample = read(sector)
        checked.update(sample['projects'])
        checked.update(sample['listed'])
    result['distinctCheckedLowerBound'] = len(checked & before['rows'].keys())
    return result


def update(folder):
    delivery = read(folder/'publication-report.json')
    if delivery['status'] != 'published' or delivery.get('alreadyPublished'):
        print('No confirmed release:', delivery['status'])
        return
    before = read(folder/'efficiency-before.json')
    value = folder/'publication-value.json'
    after = capture(read(value if value.exists() else folder/'company-classifications.json'))
    if (delivery['snapshotRun'] != before['run'] or delivery['confirmedSourceHash'] != after['sourceHash']
            or delivery['expectedSourceHash'] != after['sourceHash']):
        raise ValueError('Delivery mismatch')
    report = delta(before, after)
    report['activity'] = activity(folder, before, after, delivery)
    (folder/'efficiency-after.json').write_text(json.dumps(after))
    (folder/'efficiency.json').write_text(json.dumps(report))
    print('Live classification change', json.dumps({k:v for k,v in report.items() if not k.endswith('Ids')}))
    if report['degraded']:
        raise ValueError('Live grades declined')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--update', action='store_true')
    args = parser.parse_args()
    folder = Path(os.environ['RUNNER_TEMP'])/'company-classification'
    if args.update:
        update(folder)
    else:
        value = read(Path('company-classifications.json'))
        (folder/'efficiency-before.json').write_text(json.dumps(capture(value)))
