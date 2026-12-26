"""Bind a verified issuer batch to its actual Pages run and verify the served files."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen

import history_queue as queue
from issuer_quarantine import digest
from ledger_resume import require
import publication_guard as guard
import safe_batch

MARKER = 'records/company-coverage.json'
RECEIPTS = ('company-coverage', 'publication-coverage', 'classification-levels',
            'recent-financing-company-audit')
PAGES = ('company.html', 'deal.html', 'answer-work.html')
READING = ('papers.html', 'talent.html', 'briefings.html')


def website_files(records, baseline):
    """The next daily expects the checkpoint and every shard to share the marker run."""
    paths = {p.name for p in records.glob('website-?.json')}
    if not safe_batch.load(records,'company-coverage').get('websiteIndex'):
        require(not paths and not (records/'website-progress.json').exists(), 'Unbound website files')
        return []
    progress = safe_batch.load(records,'website-progress')
    expected = {f'website-{p}.json' for p in '0123456789abcdef'}
    require(progress['run']==baseline and paths==expected==set(progress['shards'])
            and len(progress['shards'])==len(paths),'Incomplete website checkpoint')
    count = 0
    for name in paths:
        shard = guard.read(records/name)
        require(shard['run']==baseline and all(k.startswith(name[8]) for k in shard['facts']),
                'Wrong website shard')
        count += len(shard['facts'])
    require(count==progress['verified'],'Website count changed')
    return ['website-progress',*(Path(name).stem for name in sorted(paths))]


def rebind(site, receipt, run):
    """Only update run fields and record cache keys. Never copy candidate HTML."""
    root = site/'records'
    expected = safe_batch.inventory(site)
    require(queue.valid_hash(receipt['output']) and digest(expected)==receipt['output'],
            'Unverified staged tree')
    baseline = safe_batch.load(root,'company-coverage')['batch']['baseline']
    require(re.fullmatch('[1-9][0-9]*',run) and run not in (baseline,receipt['run']),
            'Invalid deployment number')
    website = website_files(root,baseline)
    for name in [*RECEIPTS,*website]:
        obj = safe_batch.load(root,name)
        require(obj['run']==(baseline if name in website else receipt['run']),'Mixed site receipts')
        safe_batch.write(root,name,dict(obj,run=run))
        path = 'records/'+name+'.json'
        require(guard.read(site/path)==dict(obj,run=run),'Receipt content changed')
        expected[path] = sha256((site/path).read_bytes()).hexdigest()
    for page in PAGES:
        path = site/page
        raw = path.read_bytes()
        tag = b'<meta name="guanshi-release" content="'
        require(raw.count(tag)==1 and tag+baseline.encode()+b'">' in raw, 'Stale page revision')
        updated = raw.replace(tag+baseline.encode()+b'">',tag+run.encode()+b'">')
        preload = b"record(key+'.json?v="
        require(updated.count(preload)==updated.count(preload+baseline.encode()+b"')"),
                'Unexpected record preload')
        updated = updated.replace(preload+baseline.encode()+b"')",preload+run.encode()+b"')")
        path.write_bytes(updated)
        expected[page] = sha256(updated).hexdigest()
    coverage,finance = safe_batch.inspect(root)
    require(coverage==guard.read(root/guard.INDEX) and not finance['errors']
            and website_files(root,run)==website and safe_batch.inventory(site)==expected,
            'Final publication gate failed')
    return expected


def proof(base, site, receipt, run):
    """Use whole shards so same-score changes to neighbours are also detected."""
    inventory = rebind(site,receipt,run)
    original = safe_batch.inventory(base)
    require(digest(original)==receipt['baseline'],'Published baseline changed')
    names = {name for name in inventory if inventory[name]!=original[name]}
    names.update(('index.html',*PAGES,*READING,'records/manifest.json','records/identity.json',
                  'records/financing-profiles.json','records/recent-company-evidence.json'))
    def add(kind, key):
        require(re.fullmatch('[a-f0-9]{24}', key),'Invalid readback identifier')
        names.add(f'records/{kind}-{key[:2]}.json')
    for key in receipt['updated']+receipt['held']:
        add('company',key)
        add('company-overview',key)
    # The older timeline may include events no longer visible in the candidate.
    # Include their published deals and institution backlinks in the live comparison.
    held = set(receipt['held'])
    for prefix in {k[:2] for k in held}:
        rows = safe_batch.load(base/'records','company-'+prefix)
        for key in rows.keys() & held:
            for event in rows[key]['events']:
                add('deal',event[0].removeprefix('deal.html?id='))
                for _,href in event[4]:
                    if href and href.startswith('institution.html?id='):
                        add('institution',href.removeprefix('institution.html?id='))
    for case in receipt['quarantine']:
        for kind,keys in [('company',case['redirects']['company']),('deal',case['redirects']['deal']),
                          ('deal',case['events']),('institution',case['institutions'])]:
            for key in keys:
                # Only published shards can be read back. Candidate-only events stay out.
                if f'records/{kind}-{key[:2]}.json' in original:
                    add(kind,key)
    require(names <= original.keys() and MARKER in names,'Incomplete readback scope')
    return dict(run=run,output=digest(inventory),
                before={name:original[name] for name in sorted(names)},
                after={name:inventory[name] for name in sorted(names)})


def browser_probe(site, receipt):
    # Local only. Do not include these examples in the archived publication status.
    def sample(keys):
        # Prefer a held company with published text even if the first has none.
        prefix, selected, text = None, keys[0], ''
        for key in sorted(keys):
            if prefix != key[:2]:
                prefix = key[:2]
                views = safe_batch.load(site/'records','company-overview-'+prefix)
            intro = views[key].get('intro') or {}
            text = intro.get('title') or '、'.join(intro.get('terms',[]))
            if text:
                selected = key
                break
        row = safe_batch.load(site/'records','company-'+selected[:2])[selected]
        return dict(id=selected,name=row['name'],text=text)
    probe = dict(updated=sample(receipt['updated']),held=sample(receipt['held']))
    require(probe['updated']['text'],'Missing updated business text')
    return probe


def fetch(name, tag):
    url = guard.BASE.removesuffix('records/')+name+'?'+tag
    with urlopen(Request(url,headers={'Cache-Control':'no-cache'}),timeout=20) as response:
        require(response.status==200 and response.geturl()==url,'Unexpected Pages response')
        return response.read()


def match(proof, phase, attempt):
    expected = proof[phase]
    tag = f"issuer={proof['run']}-{phase}-{attempt}"
    def check(name, query=tag):
        if sha256(fetch(name,query)).hexdigest()!=expected[name]:
            raise ValueError('Pages content mismatch')
    check(MARKER,tag+'-start')
    # Use the same record URL as the browser for new or held introductions.
    def verify(name):
        if phase=='after' and name.startswith('records/company-overview-'):
            check(name,'v='+proof['run'])
        else:
            check(name)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(verify, sorted(expected.keys()-{MARKER})))
    check(MARKER,tag+'-end')


def readback(proof):
    for attempt in range(1,6):
        try:
            match(proof,'after',attempt)
            return attempt
        except (OSError, ValueError):
            if attempt==5:
                raise
            time.sleep(12)


def check_marker(proof, phase, tag):
    body = fetch(MARKER,f"issuer={proof['run']}-{phase}-{tag}")
    require(sha256(body).hexdigest()==proof[phase][MARKER],'Pages marker changed')
