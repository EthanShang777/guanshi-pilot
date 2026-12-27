"""Rebuild the proposed Pages view in isolation before releasing any deferred IDs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from classification_scope import snapshots, queue_scope
from history_queue import digest, load, save
import publication_guard as guard


def check_result(before, after, redirects, report):
    diff = guard.compare(before, after, redirects)
    diff['financingErrors'] = after['financing']['errors']
    cases = after['financing'].get('issuerAudit', {}).get('quarantine', [])
    if cases:
        diff['financing'] = {'issuerAudit': {'quarantine': cases}}
    save(report, diff)
    if diff['losses'] or diff['reducedTotals'] or diff['financingErrors']:
        raise ValueError('Deferred publication stopped before commit: ' + str(diff)[:700])
    return diff


def render(state, run, report):
    # This subprocess runs in an isolated copy, never in the publishing checkout.
    root = Path('public/records')
    before = load(root / guard.INDEX)
    from company_enrichment import accepted_intros
    save(Path('approved-intros.json'),accepted_intros(before['rows'],lambda name:load(root/name)))
    frozen = load(Path('frozen.json'))
    code = sys.executable
    evidence = load(root / 'recent-company-evidence.json')
    seed = Path('recent-company-reviewed.json')
    if seed.exists():
        reviewed = load(seed)
        for key in ('facts', 'attempts'):
            evidence[key] = {**reviewed.get(key, {}), **evidence.get(key, {})}
    save(Path('prior.json'), evidence)
    for args in (['refresh_public_views.py'], ['company_enrichment.py', state],
                 ['recent_company.py', '--prior', 'prior.json', '--limit', '0']):
        subprocess.run([code, '-B', *args], check=True, timeout=480, stdout=subprocess.DEVNULL)
    if snapshots(frozen['scope'], Path('public')) != frozen['records']:
        raise ValueError('Deferred release changes frozen historical records')
    recent = load(root / 'recent-financing-company-audit.json')
    if recent['sourceRequests'] or recent['linkageErrors']:
        raise ValueError('Unexpected source request or broken event linkage')
    if load(root / 'company-classifications.json')['sourceHash'] != digest(load(Path('company-classifications.json'))):
        raise ValueError('Wrong candidate projection')
    try:
        after = guard.snapshot(root, run, candidate=True)
    except guard.ProjectionMismatch as error:
        save(Path(report), dict(baseline=before['run'], run=run, conflicts=error.ids))
        raise
    check_result(before, after, load(root / 'identity.json')['company'], Path(report))


def preview(folder, archive, state, value, scope, marker, run, report):
    # Use tracked files only. Never copy the Git credentials, worker state or prior public/.
    files = subprocess.check_output(['git','ls-files','-z']).decode().split('\0')
    import shutil
    for name in filter(None, files):
        dst = folder / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(name, dst)
    root = folder / 'public'
    root.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(root, filter='data')
    records = root / 'records'
    baseline = load(records / guard.INDEX)
    if (load(records / 'company-coverage.json') != marker or marker.get('publicationGuard') != 1
            or baseline['run'] != marker['run'] or len(baseline['rows']) != marker['companies']):
        raise ValueError('Snapshot does not match current Pages baseline')
    save(folder / 'frozen.json', dict(scope=scope, records=snapshots(scope, root)))
    save(folder / 'company-classifications.json', value)
    env = {k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR') if k in os.environ}
    env.update(GITHUB_RUN_ID=run, ACCOUNT='offline', TZ='Asia/Shanghai', GIT_ALLOW_PROTOCOL='file')
    subprocess.run([sys.executable,'-B','classification_preflight.py',str(state.resolve()),run,
                    str(report.resolve())], cwd=folder, env=env, check=True, timeout=900)
    return baseline


def preflight(repository, get, snapshot, value, scope, report):
    run = os.environ['GITHUB_RUN_ID']
    marker = guard.live('company-coverage.json',run)
    state = Path(os.environ['CLASSIFICATION_STATE_DIR']) / 'classification-state.json'
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        subprocess.run(['gh','run','download',str(snapshot),'-R',repository,'-n','github-pages',
                        '-D',tmp], check=True, timeout=300)
        before = preview(folder, folder/'artifact.tar', state, value, scope, marker, run, report)
    if (guard.live('company-coverage.json',run+'-final') != marker
            or guard.live(guard.INDEX,run+'-final') != before
            or scope['fingerprint'] != queue_scope(repository,get)['fingerprint']):
        raise ValueError('Pages or historical versions changed during deferred preflight')
    print('Deferred preflight passed', marker['run'], marker['companies'], 'companies')


if __name__ == '__main__':
    render(*sys.argv[1:])


def isolate(old, value, report, snapshot, run, reserved):
    from classification_scope import partial_result
    if (report.get('baseline') != str(snapshot) or report.get('run') != str(run)
            or report.get('financingErrors') or report.get('financing')):
        raise ValueError('Unrelated or stale preflight failure')
    ids = set(report.get('conflicts', []))
    for loss in report.get('losses', []):
        if loss['id'] != loss.get('target') or not set(loss['fields']) <= set(guard.FIELDS):
            raise ValueError('Cross-company or event regression')
        ids.add(loss['id'])
    if not ids or ids & set(reserved):
        raise ValueError('No independent company changes')
    for key in ids:
        a = old['companies'].get(key, {})
        b = value['companies'].get(key, {})
        if (not key or a.get('companyId') != key or b.get('companyId') != key
                or a.get('name') != b.get('name')):
            raise ValueError('Company identity changed')
    result, changed = partial_result(old, value, ids)
    if changed != ids:
        raise ValueError('Failure outside candidate changes')
    # History holds are tracked separately and must retain their exact scope.
    result.pop('publicationScope', None)
    if 'publicationScope' in value:
        result['publicationScope'] = value['publicationScope']
    return result, sorted(ids)
