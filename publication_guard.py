"""Reject per-company losses in the final Pages payload, before upload."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from industry_v2 import level_receipt
from profile_projection import verify_index as verify_profiles
from profile_subsectors import verify_index
from profile_quality import risk

BASE = 'https://ethanshang777.github.io/guanshi-pilot/records/'
INDEX = 'publication-coverage.json'
FIELDS = ('industry', 'company', 'business')


class ProjectionMismatch(ValueError):
    def __init__(self, field, ids):
        self.ids = ids
        super().__init__(field + ' mismatch ' + str(ids[:10]))


def read(path):
    return json.loads(path.read_bytes())


def business_level(row, overview, brief):
    fields = (row.get('research') or {}).get('fields') or {}
    facts = fields.get('business') or []
    intro = overview.get('intro') or {}
    recent = overview.get('recentBusiness') or {}
    if ((facts and facts[0].get('text')) or brief.get('business')
            or (intro.get('title') and intro.get('url'))
            or (recent.get('text') and recent.get('url') and not recent.get('eventOnly'))):
        return 3
    if intro.get('terms') and intro.get('url'):
        return 2
    if recent.get('text') and recent.get('url'):
        return 1
    return 0


def verify_recent_levels(complete, displayed, rows):
    """Check every event against the final company index, including repeated companies."""
    items=complete['items']
    for eid,item in items.items():
        key=item['company']
        if key not in rows or key not in displayed:
            raise ValueError('Unknown financing company '+eid)
        level=rows[key][1]
        if item['levels']!=list(displayed[key][:level]):
            raise ValueError('Financing sector levels disagree '+eid)
        for index,field in enumerate(('industry','secondary','tertiary'),1):
            if (field in item['missing'])!=(level<index):
                raise ValueError('Incorrect financing gap '+eid)
    for field in ('industry','secondary','tertiary'):
        if complete['missing'].get(field)!=sum(field in item['missing'] for item in items.values()):
            raise ValueError('Incorrect financing level total '+field)
    if complete['queue']!=sorted({item['company'] for item in items.values() if item['missing']}):
        raise ValueError('Incomplete financing review queue')


def snapshot(root, run, *, candidate=False, assets_only=False):
    def load(name):
        return read(root / (name + '.json'))

    def shards(pattern):
        return {k:v for f in root.glob(pattern) for k,v in read(f).items()}

    summary = load('company-coverage')
    levels = load('classification-levels')
    recent = load('recent-financing-company-audit')
    for receipt in (summary, recent):
        if receipt['run'] != run:
            raise ValueError('Mixed release receipts')
    if levels['run'] != run and not assets_only:
        raise ValueError('Stale industry receipt')
    inventory = shards('industry-company-?.json')
    primary = shards('primary-?.json')
    index = load('primary-index')
    if not (len(inventory) == summary['companies'] == load('manifest')['companies']
            and inventory.keys() == index['lookup'].keys() == primary.keys()):
        raise ValueError('Incomplete company indexes')
    for key, slot in index['lookup'].items():
        if primary[key][:5] != index['paths'][slot]:
            raise ValueError('Primary shard mismatch ' + key)
    tax = load('industry-taxonomy')
    displayed = {k:(v[0],v[2],v[3]) for k,v in primary.items()}
    expected = level_receipt(inventory, tax, displayed)
    briefs = load('answer-briefs')
    rows = {}
    for shard in root.glob('company-??.json'):
        overview = load('company-overview-' + shard.stem[-2:])
        for key, row in read(shard).items():
            if row.get('redirect'):
                continue
            paths = levels['paths'][levels['lookup'][key]]
            actual = expected['paths'][expected['lookup'][key]]
            if tuple(map(tuple, paths)) != actual:
                raise ValueError('Sector receipt mismatch ' + key)
            if candidate:
                for product in (row.get('classification') or {}).get('products', []):
                    if product.get('pathVerified') and risk(product) == 'battery_manufacturing_equipment':
                        raise ValueError('Equipment misclassified as battery ' + key)
            business = business_level(row, overview[key], briefs.get(key) or {})
            rows[key] = [actual[0][3], actual[1][3], business]
    if (rows.keys() != inventory.keys() or recent['linkageErrors']
            or recent['companies'] != len(recent['items'])
            or not recent['items'].keys() <= rows.keys()):
        raise ValueError('Incomplete company projections')
    if candidate and not assets_only:
        from disclosure_linkage import check_archive_links, check_shared_indexes
        from record_identity import reviewed_rules
        rules = reviewed_rules()
        shared = rules.get('sharedDisclosures', [])
        allocations = rules.get('allocationReviews', [])
        count = check_archive_links(root, read(Path('company-archive-groups.json')), shared=shared,
                                    allocations=allocations, scope=rules.get('scopeReviews', []))
        print('Verified single-party allocations',len(allocations))
        check_shared_indexes(root, shared)
        print('Verified archive pairs',count-len(shared))
        print('Verified shared financings',len(shared))
        source = read(Path('company-classifications.json'))
        def index_file(filename):
            return tax if filename == 'industry-taxonomy.json' else read(root / filename)
        for field, verify in [('profileDecisions', verify_profiles), ('subsectorDecisions', verify_index)]:
            check = verify(source.get(field, {}), index_file)
            if check['notConfirmed']:
                raise ProjectionMismatch(field, check['notConfirmed'])
    covered = sorted(k for k,v in recent['items'].items()
                     if v['status'] in ('existing','verified','event-only'))
    if any(not rows[k][2] for k in covered):
        raise ValueError('Missing recent business content')
    if assets_only:
        # Asset refreshes reuse both sector indexes. Rebind only after checking
        # every path against the actual payload.
        levels['run'] = run
        (root / 'classification-levels.json').write_text(json.dumps(levels,ensure_ascii=False,separators=(',',':')))
    result = dict(run=run, rows=rows, recent=covered, window=sorted(recent['items']),
                introduced=summary['introduced'] + summary['status'].get('existing',0),
                cohort=summary['businessQueue']['covered'])
    complete=recent.get('completeness')
    if complete is not None:
        details=complete['items']
        if len(details)!=complete['events'] or len(details)!=recent['events']:
            raise ValueError('Incomplete rolling financing audit')
        if candidate and not assets_only:
            verify_recent_levels(complete,displayed,rows)
        result['recentLocations']={eid:bool(row['area']) for eid,row in details.items()}
    elif candidate and not assets_only and (root/'financing-profiles.json').exists():
        raise ValueError('Missing rolling financing audit')
    if candidate and not assets_only:
        from financing_review import audit
        result['financing'] = audit(root,rules)
    return result


def compare(before, after, redirects):
    losses = []
    current = after['rows']
    window = set(after['window'])
    covered = set(after['recent'])
    previous = set(before['recent'])
    for key, old in before['rows'].items():
        target = key
        seen = set()
        while target not in current and target in redirects:
            if target in seen:
                raise ValueError('Company redirect cycle')
            seen.add(target)
            target = redirects[target]
        if target not in current:
            losses.append(dict(id=key, fields=['missingCompany']))
            continue
        new = current[target]
        fields = [field for field,a,b in zip(FIELDS,old,new,strict=True) if b < a]
        if key in previous and target in window and target not in covered:
            fields.append('recent')
        if fields:
            losses.append(dict(id=key, target=target, fields=fields, before=old, after=new))
    prior=before.get('recentLocations',{})
    for eid,known in after.get('recentLocations',{}).items():
        if prior.get(eid) and not known:
            losses.append(dict(id=eid,fields=['financingLocation']))
    totals = {k:[before[k],after[k]] for k in ('introduced','cohort') if after[k] < before[k]}
    return dict(baseline=before['run'], run=after['run'], checked=len(before['rows']),
                companies=len(current), losses=losses, reducedTotals=totals)


def live(name, run):
    raw = subprocess.check_output(['curl','-fsSL','--max-time','35','--retry','2',
                                   '--max-filesize','6000000',BASE + name + '?guard=' + run])
    return json.loads(raw)


def baseline(marker, folder):
    run = marker['run']
    if not run.isdigit():
        raise ValueError('Invalid deployment run')
    if marker.get('publicationGuard') == 1:
        data = live(INDEX, run)
        if data['run'] != run or len(data['rows']) != marker['companies']:
            raise ValueError('Incomplete published baseline')
        return data
    # Bootstrap the first guarded deployment from the exact prior Pages artifact.
    archive = Path('snapshot/artifact.tar')
    if not archive.exists():
        subprocess.run(['gh','run','download',run,'-n','github-pages','-D',str(folder)],check=True)
        archive = folder / 'artifact.tar'
    subprocess.run(['tar','-xf',str(archive),'-C',str(folder),'./records'],check=True)
    records = folder / 'records'
    if read(records / 'company-coverage.json') != marker:
        raise ValueError('Prior artifact is not the live deployment')
    return snapshot(records,run)


def bind_batch_inputs(report, site, statefile, marker):
    """Only record hashes. Never put the enrichment state into a public tree."""
    from issuer_quarantine import digest
    from safe_batch import fingerprint
    report['batchInputs'] = dict(candidate=fingerprint(site), evidence=digest(read(statefile)),
                                 marker=digest(marker))


def main():
    run = os.environ['GITHUB_RUN_ID']
    root = Path('public/records')
    marker = live('company-coverage.json',run)
    with tempfile.TemporaryDirectory() as tmp:
        before = baseline(marker, Path(tmp))
    after = snapshot(root,run,candidate=True,assets_only=os.getenv('ASSETS_ONLY') == 'true')
    report = compare(before,after,read(root / 'identity.json')['company'])
    if 'financing' in after:
        report['financing'] = after.pop('financing')
    report_path = Path(os.environ['RUNNER_TEMP']) / 'coverage-preflight.json'
    report_path.write_text(json.dumps(report,ensure_ascii=False))
    if finance := report.get('financing'):
        # Preserve the original receipt even if the optional inputs are unavailable.
        statefile = report_path.parent/'company-input.json'
        if finance.get('issuerAudit',{}).get('quarantine') and statefile.is_file():
            bind_batch_inputs(report,root.parent,statefile,marker)
            report_path.write_text(json.dumps(report,ensure_ascii=False))
        print('Financing review',finance['indexed'],'indexed',finance['reviewed'],'verified',
              finance['candidateEvents'],'flagged events',finance['counts'])
        if finance['errors']:
            raise SystemExit('Financing integrity errors: '+str(finance['errors'][:8]))
    print('Coverage preflight',report['baseline'],run,report['checked'],'companies',
          len(report['losses']),'losses',report['losses'][:8],report['reducedTotals'])
    if report['losses'] or report['reducedTotals']:
        raise SystemExit('Company coverage regression. Pages upload blocked.')
    if live('company-coverage.json',run + '-final') != marker:
        raise ValueError('Live publication changed during preflight')
    (root / INDEX).write_text(json.dumps(after,separators=(',',':')))
    summary = root / 'company-coverage.json'
    summary.write_text(json.dumps(dict(read(summary),publicationGuard=1),separators=(',',':')))


if __name__ == '__main__':
    main()
