"""Check the candidate before upload and compare a fresh, pinned Pages readback.

Only disposable delivery/directory-N.json may be replaced in a runner workspace.
No branches, external dispatch, database access or publication credentials.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile
import time

import fast_views

SITE = 'https://ethanshang777.github.io/guanshi-pilot/'
COMPANY = '2a75787510071485a549cd22'
DEAL = '83d2b9d62f2c245603d6a709'
FUND = '67606dab710f930db2f665e4'
EVENTS = {COMPANY: DEAL, '62c9007ac980d77cf127ee9a': 'c0854e0d1ad932e7051c767c',
          'c4abe2b14779c2c6c571fc3c': '6a6a91fc901c3e340090f181'}
MARK = 'records/company-coverage.json'
SAMPLE = ('companies.html', 'records/publication-coverage.json', 'records/manifest.json',
          'records/recent-financing-company-audit.json', 'records/website-progress.json',
          'records/deal-83.json', 'records/institution-67.json',
          *('records/company-'+k[:2]+'.json' for k in EVENTS))
SLOTS = sorted({ord(c) % 256 for c in '美艾物'})
CHUNKS = tuple('delivery/directory-%d.json' % k for k in SLOTS)


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def parse(raw):
    def unique(pairs):
        data = dict(pairs)
        need(len(pairs) == len(data), 'duplicate JSON key')
        return data
    return json.loads(raw, object_pairs_hook=unique)


def versions(html):
    found = re.findall(rb'window\.guanshiNames=(\{[^;]*\});', html)
    need(len(found) == 1, 'missing or ambiguous directory map')
    result = parse(found[0])
    need(set(result) == {str(i) for i in range(256)} and
         all(re.fullmatch('[a-f0-9]{12}', v) for v in result.values()), 'invalid directory map')
    return result


def replace_one(path, raw):
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    tmp = Path(f.name)
    tmp.chmod(0o644)
    tmp.replace(path)


def reconcile(root):
    """Recompute from immutable inputs. Match the separately embedded versions first."""
    rec, out = root/'records', root/'delivery'
    need(not any(p.is_symlink() for p in (root, rec, out, root/'companies.html', rec/'company-lookup.json')),
         'unexpected link')
    html = (root/'companies.html').read_bytes()
    index = versions(html)
    source = rec/'company-lookup.json'
    raw = source.read_bytes()
    rows = parse(raw)
    need(isinstance(rows, list) and rows and len(rows) == parse((rec/'manifest.json').read_bytes())['companies'],
         'directory source count mismatch')
    with TemporaryDirectory() as name:
        stage = Path(name)
        need(fast_views.directory(rec, stage) == index, 'source disagrees with HTML; do not repair')
        expected = {}
        changed = []
        for i in range(256):
            key = 'directory-%d.json' % i
            path = out/key
            need(not path.is_symlink() and (not path.exists() or path.is_file()), 'unexpected shard type')
            data = (stage/key).read_bytes()
            expected[key] = digest(data)
            if not path.exists() or digest(path.read_bytes()) != expected[key]:
                changed.append(key)
        need(source.read_bytes() == raw and (root/'companies.html').read_bytes() == html, 'inputs moved')
        for key in changed:
            replace_one(out/key, (stage/key).read_bytes())
        for key, sha in expected.items():
            need(digest((out/key).read_bytes()) == sha, 'recheck failed: '+key)
        need(source.read_bytes() == raw and (root/'companies.html').read_bytes() == html, 'inputs moved')
    return dict(checked=256, repaired=changed, lookup=digest(raw), companies=len(rows))


def validate(blobs, run):
    need(re.fullmatch('[1-9][0-9]+', run), 'invalid run')
    marker = parse(blobs[MARK])
    def read(key):
        return parse(blobs['records/'+key+'.json'])
    coverage = read('publication-coverage')
    recent = read('recent-financing-company-audit')
    web = read('website-progress')
    need(all(d['run'] == run for d in (marker, coverage, recent, web)), 'mixed publication receipts')
    rows = coverage['rows']
    need(marker['publicationGuard'] == 1 and len(rows) == marker['companies'] == read('manifest')['companies']
         and rows and all(re.fullmatch('[0-9a-f]{24}', k) and isinstance(v, list) and len(v) == 3
                          and all(type(n) is int and 0 <= n <= 3 for n in v) for k,v in rows.items()),
         'invalid stable ID coverage')
    need(recent['linkageErrors'] == 0 and len(recent['items']) == recent['companies']
         and recent['items'].keys() <= rows.keys(), 'financing linkage mismatch')
    for k,eid in EVENTS.items():
        company = read('company-'+k[:2])[k]
        need(k in rows and company['name'] and not company.get('redirect') and
             any(e[0] == 'deal.html?id='+eid for e in company['events']), 'missing company event '+k)
    deal = read('deal-83')[DEAL]
    fund = read('institution-67')[FUND]
    need(deal['key'] == DEAL and deal['companyHref'] == 'company.html?id='+COMPANY
         and any(p[1] == 'institution.html?id='+FUND for p in deal['parties'])
         and any(e[0] == 'deal.html?id='+DEAL and e[7] == deal['companyHref'] for e in fund['events']),
         'missing reverse event link')
    index = versions(blobs['companies.html'])
    for slot, key in zip(SLOTS, CHUNKS):
        shard = parse(blobs[key])
        need(shard['revision'] == index[str(slot)] == digest(fast_views.encode(shard['data']))[:12]
             and shard['data'], 'stale directory shard '+key)
    return dict(run=run, companies=len(rows), complete=sum(v == [3,3,3] for v in rows.values()),
                events=recent['events'], verifiedWebsites=web['verified'], fixedRecords=len(EVENTS)+2,
                hashes={k:digest(v) for k,v in sorted(blobs.items())})


def read_site(route):
    return subprocess.check_output(['curl','-fsS','--max-time','22','--max-filesize','12000000',
        '--proto','=https','-H','Cache-Control: no-cache',SITE+route+'?acceptance='+str(time.time_ns())],
        timeout=25)


def online(run=None, expected=None, get=read_site):
    marker = get(MARK)
    rid = parse(marker)['run']
    need(not run or rid == run, 'requested run is not live')
    paths = SAMPLE + CHUNKS
    with ThreadPoolExecutor(4) as pool:
        files = dict(zip(paths, pool.map(get, paths)))
    files[MARK] = marker
    result = validate(files, rid)
    if expected is not None:
        need(result == expected, 'Pages differs from staged records')
    need(marker == get(MARK), 'release changed during readback')
    return result


def retry(operation, sleep=time.sleep, *, delays=(0,8,24)):
    history = []
    for delay in delays:
        if delay:
            sleep(delay)
        try:
            return dict(result=operation(), retries=history)
        except (ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError, OSError) as err:
            history.append(type(err).__name__)
            print('read-only attempt',len(history),'failed',history[-1],flush=True)
            if len(history) == len(delays):
                raise


def prepare(root, run):
    log = reconcile(root)
    expected = validate({k:(root/k).read_bytes() for k in (MARK, *SAMPLE, *CHUNKS)}, run)
    return dict(directory=log, expected=expected)


if __name__ == '__main__':
    tmp = Path(os.environ['RUNNER_TEMP'])/'rsi-delivery'
    tmp.mkdir(exist_ok=True)
    run = os.environ['GITHUB_RUN_ID']
    mode, = sys.argv[1:]
    if mode == 'prepare':
        data = prepare(Path('public'), run)
    elif mode == 'confirm':
        spec = parse((tmp/'prepare.json').read_bytes())
        need(spec['revision'] == os.environ['GITHUB_SHA'] and spec['attempt'] == os.environ['GITHUB_RUN_ATTEMPT'],
             'different build')
        # CDN propagation can expose the previous marker or a mixed shard set.
        # Re-read the entire pinned candidate, never accept a partial comparison.
        data = retry(lambda: online(run, spec['expected']), delays=(0,8,24,45,75))
    else:
        raise ValueError('unknown mode')
    data.update(revision=os.environ['GITHUB_SHA'], attempt=os.environ['GITHUB_RUN_ATTEMPT'])
    (tmp/(mode+'.json')).write_text(json.dumps(data, sort_keys=True))
    print('RSI',mode,run,data.get('directory',{}).get('checked'),len(data.get('directory',{}).get('repaired',[])),
          'repairs, read retries',len(data.get('retries',[])))
