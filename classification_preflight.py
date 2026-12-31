"""Rebuild the proposed Pages view in isolation before releasing any deferred IDs."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import shutil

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


def prepare_base():
    # Fail closed if a future base renderer starts consulting candidate data.
    candidate = Path('company-classifications.json').absolute()
    def check(event, args):
        if event == 'open' and isinstance(args[0], (str, bytes)) and os.path.basename(args[0]) in (candidate.name, candidate.name.encode()):
            if Path(os.fsdecode(args[0])).resolve() == candidate:
                raise RuntimeError('Candidate dependency in shared preflight stage')
    sys.addaudithook(check)
    root = Path('public/records')
    before = load(root / guard.INDEX)
    from company_enrichment import accepted_intros
    save(Path('approved-intros.json'),accepted_intros(before['rows'],lambda name:load(root/name)))
    evidence = load(root / 'recent-company-evidence.json')
    seed = Path('recent-company-reviewed.json')
    if seed.exists():
        reviewed = load(seed)
        for key in ('facts', 'attempts'):
            evidence[key] = {**reviewed.get(key, {}), **evidence.get(key, {})}
    save(Path('prior.json'), evidence)
    import runpy
    sys.argv = ['refresh_public_views.py','--base-only']
    runpy.run_path(sys.argv[0],run_name='__main__')


def render(state, run, report):
    root = Path('public/records')
    before = load(root / guard.INDEX)
    frozen = load(Path('frozen.json'))
    for args in (['refresh_public_views.py','--project-only'], ['company_enrichment.py', state],
                 ['recent_company.py', '--prior', 'prior.json', '--limit', '0']):
        start = time.monotonic()
        subprocess.run([sys.executable, '-B', *args], check=True, timeout=480, stdout=subprocess.DEVNULL)
        print('preflight seconds',args[0],round(time.monotonic()-start,2),flush=True)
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
    env = {k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR') if k in os.environ}
    env.update(GITHUB_RUN_ID=run, ACCOUNT='offline', TZ='Asia/Shanghai', GIT_ALLOW_PROTOCOL='file')
    # Cache lifetime is exactly one private preflight_session. No hard links.
    start = time.monotonic()
    base = archive.parent / 'prepared'
    if not base.exists():
        staging = archive.parent / 'staging'
        staging.mkdir()
        prepare_template(staging, archive, scope, marker)
        subprocess.run([sys.executable,'-B','classification_preflight.py','--prepare-base'],
                       cwd=staging, env=env, check=True, timeout=480)
        staging.rename(base)
        print('preflight base seconds',round(time.monotonic()-start,2),flush=True)
    start = time.monotonic()
    shutil.copytree(base, folder, dirs_exist_ok=True, copy_function=shutil.copyfile)
    print('preflight copy seconds',round(time.monotonic()-start,2),flush=True)
    baseline = load(folder / 'public' / 'records' / guard.INDEX)
    save(folder / 'company-classifications.json', value)
    subprocess.run([sys.executable,'-B','classification_preflight.py',str(state.resolve()),run,
                    str(report.resolve())], cwd=folder, env=env, check=True, timeout=900)
    return baseline


def prepare_template(folder, archive, scope, marker):
    # Use tracked files only. Never copy the Git credentials, worker state or prior public/.
    files = subprocess.check_output(['git','ls-files','-z']).decode().split('\0')
    for name in filter(None, files):
        if name == 'company-classifications.json':
            continue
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

@contextmanager
def preflight_session(repository, get, snapshot, scope):
    """Reuse the immutable candidate-free base across isolated renders."""
    run = os.environ['GITHUB_RUN_ID']
    marker = guard.live('company-coverage.json',run)
    state = Path(os.environ['CLASSIFICATION_STATE_DIR']) / 'classification-state.json'
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'artifact.tar'
        subprocess.run(['gh','run','download',str(snapshot),'-R',repository,'-n','github-pages',
                        '-D',tmp], check=True, timeout=300)

        def check(value, report):
            with tempfile.TemporaryDirectory() as work:
                before = preview(Path(work), archive, state, value, scope, marker, run, report)
            if (guard.live('company-coverage.json',run+'-final') != marker
                    or guard.live(guard.INDEX,run+'-final') != before
                    or scope['fingerprint'] != queue_scope(repository,get)['fingerprint']):
                raise ValueError('Pages or historical versions changed during deferred preflight')
            print('Deferred preflight passed', marker['run'], marker['companies'], 'companies')

        yield check


def preflight(repository, get, snapshot, value, scope, report):
    with preflight_session(repository, get, snapshot, scope) as check:
        check(value, report)


if __name__ == '__main__':
    if sys.argv[1:] == ['--prepare-base']:
        prepare_base()
    else:
        render(*sys.argv[1:])


def _reviewed_only_loss(key, old, value, report):
    """A first failed scan may drop a published specialty that predates the worker row."""
    from profile_subsectors import REVIEWED_BUSINESS
    pin = REVIEWED_BUSINESS.get(key)
    if (not pin or old.get('subsectorDecisions', {}).get(key) != pin
            or key in old['companies'] or key in old.get('profileDecisions', {})
            or key in value.get('subsectorDecisions', {}) or key in report.get('conflicts', [])):
        return False
    candidate = value['companies'].get(key, {})
    alias = value.get('profileDecisions', {}).get(key)
    # A rule reset can queue the first scan before it has any product facts.
    # Only discard this empty proposal and restore the exact signed pin.
    reset = (candidate.get('status') == 'queued' and candidate.get('products') == []
             and candidate.get('reason') == '资料或分类规则更新，等待本地规则核查。')
    if (candidate.get('companyId') != key or (not reset and candidate.get('status') != 'identity_conflict')
            or candidate.get('name') != pin['legal'] or candidate.get('rootId') != pin['root']
            or (alias is not None and alias.get('legal') != pin['legal'])):
        return False
    losses = [loss for loss in report.get('losses', []) if loss.get('id') == key]
    if len(losses) != 1 or losses[0].get('fields') != ['industry'] or losses[0].get('target') != key:
        return False
    before, after = losses[0].get('before'), losses[0].get('after')
    return (isinstance(before, list) and isinstance(after, list) and len(before) == len(after) == 3
            and before[0] == 3 and after[0] in (1, 2) and before[1:] == after[1:])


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
        # Drop the entire new scan and any proposed alias for this ID. The
        # original signed decision and all other maps are restored below.
        if key not in old['companies'] and _reviewed_only_loss(key, old, value, report):
            continue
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


def checked_increment(check, old, candidate, path, snapshot, run, reserved):
    """Retry only disjoint, attributable local failures, never a failed global check."""
    from classification_scope import MAPS
    value = candidate
    restored = set()
    for attempt in range(4):
        name = ('candidate-preflight' if not attempt else
                'isolated-preflight' if attempt == 1 else f'isolated-preflight-{attempt}')
        report = path.with_name(name+'.json')
        report.unlink(missing_ok=True)
        try:
            check(value, report)
        except subprocess.CalledProcessError:
            if not report.exists() or attempt == 3:
                raise
            value, keys = isolate(old, value, load(report), snapshot, run, set(reserved) | restored)
            restored.update(keys)
            # Never keep retrying a state-only regression or an empty candidate.
            if all(old.get(field,{}) == value.get(field,{}) for field in MAPS):
                raise ValueError('No independent changes after isolation')
            continue
        return value, sorted(restored)
