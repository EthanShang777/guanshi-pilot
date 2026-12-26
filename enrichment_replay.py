"""Replay a classification-only refresh on an accepted archive, without a publisher."""
from datetime import date
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

from company_enrichment import accepted_intros, project as enrich
from classification_scope import snapshots
from history_queue import digest, load
from issuer_snapshot import unpack
import page_delivery
import publication_guard as guard
import recent_company
import website_index


def offline(event, args):
    # The institution index uses ICU to transliterate names provided on stdin.
    if event == 'subprocess.Popen' and args == (
            'uconv', ['uconv', '-x', 'Han-Latin; Latin-ASCII; Upper'], None, None):
        return
    if (event.startswith(('socket.', 'sqlite3.', 'os.exec', 'os.spawn', 'os.posix_spawn'))
            or event in ('subprocess.Popen', 'os.system')):
        raise RuntimeError('Unexpected external access in enrichment replay: ' + event)


def changes(before, after):
    old, new = before['rows'], after['rows']
    shared = old.keys() & new.keys()
    gains = {field: {k for k in shared if new[k][i] > old[k][i]}
             for i, field in enumerate(guard.FIELDS)}
    return dict(improved=len(set().union(*gains.values())),
                **{field: len(keys) for field, keys in gains.items()},
                newBusiness=sum(old[k][2] == 0 and new[k][2] == 3 for k in shared),
                newCompanies=len(new.keys() - old.keys()))


def replay(archive, state_file, baseline, day, scope):
    if os.getenv('ACCOUNT') != 'offline' or os.getenv('GITHUB_ACTIONS'):
        raise ValueError('Use a clean offline environment')
    run = os.environ['GITHUB_RUN_ID']
    public = Path('public')
    root = public / 'records'
    with archive.open('rb') as stream:
        unpack(stream, public)
    page_delivery.restore(public)
    frozen = snapshots(scope, public)
    before = load(root / guard.INDEX)
    if before['run'] != baseline or load(root / website_index.MARKER)['run'] != baseline:
        raise ValueError('Unexpected archive version')
    approved = accepted_intros(before['rows'], lambda name: load(root / name))
    levels = load(root / 'classification-levels.json')
    old_sites, _ = website_index.previous(root, run)
    evidence = load(root / 'recent-company-evidence.json')
    seed = Path('recent-company-reviewed.json')
    if seed.exists():
        reviewed = load(seed)
        for key in ('facts', 'attempts'):
            evidence[key] = {**reviewed.get(key, {}), **evidence.get(key, {})}
    print('Accepted archive', baseline, 'companies', len(before['rows']))
    runpy.run_path('refresh_public_views.py', run_name='__main__')
    if load(root / 'company-classifications.json')['sourceHash'] != digest(load(Path('company-classifications.json'))):
        raise ValueError('Mismatched classification projection')
    state = load(state_file)
    with TemporaryDirectory() as tmp:
        audit = Path(tmp) / 'audit.json'
        summary = enrich(root, state, audit, prior=lambda keys: {k: approved[k] for k in keys if k in approved})
        statuses = {k: v['status'] for k, v in load(audit)['items'].items()}
    print('Business coverage', summary['status'], 'retained', len(summary['headlineReview']['retained']))
    if not summary['introduced'] or not summary['funds']:
        raise ValueError('Empty business projection')
    recent = recent_company.project(root, day, prior=evidence, limit=0)
    print('Recent financing', {k: recent[k] for k in ('events', 'companies', 'sourceRequests', 'linkageErrors')})
    if recent['sourceRequests'] or recent['linkageErrors']:
        raise ValueError('Unexpected recent-company request or broken linkage')
    website_index.project(root, state, run, scan_live=False)
    new_sites, _ = website_index.previous(root, run)
    print('Website comparison', dict(before=len(old_sites), after=len(new_sites),
          added=len(new_sites.keys() - old_sites.keys()), removed=len(old_sites.keys() - new_sites.keys())))
    if snapshots(scope, public) != frozen:
        raise ValueError('Classification would change protected historical records')
    print('Protected historical records unchanged', len(frozen), 'versions', scope['versions'])
    page_delivery.build(public)
    after = guard.snapshot(root, run, candidate=True)
    diff = guard.compare(before, after, load(root / 'identity.json')['company'])
    errors = after['financing']['errors']
    print('Coverage gains', changes(before, after))
    print('Publication check', dict(checked=diff['checked'], losses=len(diff['losses']),
          reducedTotals=diff['reducedTotals'], financingErrors=len(errors)))
    current = load(root / 'classification-levels.json')
    for loss in diff['losses'][:10]:
        key = loss['id']
        target = loss.get('target', key)
        print('Coverage loss', loss, 'evidence status', statuses.get(target),
              'approved headline', key in approved)
        if 'company' in loss['fields']:
            print('Displayed company path', levels['paths'][levels['lookup'][key]][1],
                  'to', current['paths'][current['lookup'][target]][1])
    if diff['losses'] or diff['reducedTotals'] or errors:
        raise ValueError('Candidate blocked by publication checks')


if __name__ == '__main__':
    sys.addaudithook(offline)
    replay(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], date.fromisoformat(sys.argv[4]),
           load(Path(sys.argv[5])))
