"""Verify and promote the frozen historical queue within the daily publisher."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

BRANCH = 'codex/history-daily-queue'
SITE = 'https://ethanshang777.github.io/guanshi-pilot/'
DATA_PATH = re.compile(r'historical-financing/[\w.-]+\.(?:csv|json)|(?:institution-fund-(?:lps|managers)|company-display-names)\.json', re.ASCII)
PUBLIC_PATH = re.compile(r'records/(?:capital-(?:fund|lp|gp)|company|deal|institution|search)-[0-9a-z-]+\.json')
QUEUE_FILE = re.compile(r'[0-9]{6}(?:-[0-9]{6})?\.json')
FIELDS = {
    'event_key': 'event_id company_id company_name date date_key round amount valuation investors_json sources_json',
    'company_date_window': 'event_id company_id company_name date date_key round amount valuation investors_json sources_json',
    'fund_facts': 'record_id kind fund_id subject_id as_of source payload',
    'institution_facts': 'record_id kind institution_id company_id as_of source payload',
    'institution_schema': 'name',
    'batch_digest': 'digest filename sources_linked rows_held',
}


def digest_bytes(value):
    return sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def digest(value):
    return digest_bytes(canonical(value))


def git(*args, cwd=None):
    return subprocess.check_output(['git', *args], cwd=cwd, text=True).strip()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.pending')
    temporary.write_bytes(canonical(value) + b'\n')
    temporary.replace(path)


def load(path):
    return json.loads(path.read_bytes())


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def check_key(check):
    return check['template'], canonical(check['key']).decode()


def key_sets(check):
    for phase in ('before', 'after'):
        members = check[phase]
        if not isinstance(members, dict) or any(not valid_hash(value) for value in members.values()):
            raise ValueError(f'Invalid readback fingerprints for {check_key(check)}')
    return check['before'], check['after']


def pending(queue):
    entries = []
    for file in sorted((queue / 'ready').glob('*.json')):
        if not QUEUE_FILE.fullmatch(file.name):
            raise ValueError(f'Invalid queue entry {file.name}')
        raw = file.read_bytes()
        entry = json.loads(raw)
        receipt = queue / 'receipts' / f'{file.stem}-{digest_bytes(raw)}.json'
        if receipt.exists():
            recorded = load(receipt)
            if (recorded['version'] != digest_bytes(raw) or recorded['entry'] != file.stem
                    or recorded['batches'] != entry['batches'] or recorded['status'] != 'accepted'):
                raise ValueError(f'Invalid acknowledgment for {file.stem}')
            continue
        if (entry['schema'] != 1 or entry['replay']['sameInputWrites'] != 0 or not entry['checks']
                or not entry['web'] or not entry['files'] or not entry['batches']):
            raise ValueError(f'Incomplete reviewed version {file.stem}')
        entries.append(entry | {'entry': file.stem, 'version': digest_bytes(raw)})
    return entries


def compile_plan(entries, root, queue):
    files, checks, web, browser = {}, {}, {}, {}
    for entry in entries:
        for name, (before, after) in entry['files'].items():
            if (not DATA_PATH.fullmatch(name) or (before is not None and not valid_hash(before))
                    or not valid_hash(after)):
                raise ValueError(f'Invalid historical data path {name}')
            chain = files.setdefault(name, [before])
            if chain[-1] != before:
                raise ValueError(f'Queued file versions need reconciliation for {name}')
            chain.append(after)
        for check in entry['checks']:
            key = check_key(check)
            before, after = key_sets(check)
            if key not in checks:
                checks[key] = {name: value for name, value in check.items() if name not in ('before', 'after')} | {'states': [before]}
            states = checks[key]['states']
            if states[-1] != before:
                raise ValueError(f'Queued D1 versions need reconciliation for {key}')
            states.append(after)
        verify_batch_scope(entry)
        for scenario in entry['browser']:
            name = scenario['path']
            if not re.fullmatch(r'(?:company|deal|institution|capital)\.html\?[A-Za-z0-9=_&-]+', name):
                raise ValueError(f'Invalid browser route {name}')
            target = browser.setdefault(name, dict(path=name, labels=[], links=[]))
            for key in ('labels', 'links'):
                target[key] = sorted(set(target[key] + scenario[key]))
            if scenario.get('followInstitutionArchive'):
                target['followInstitutionArchive'] = True
        for ref, fingerprint in entry['web'].items():
            name, ident = ref.rsplit(':', 1)
            if not PUBLIC_PATH.fullmatch(name) or not re.fullmatch(r'[a-f0-9]{24}', ident) or (fingerprint is not None and not valid_hash(fingerprint)):
                raise ValueError(f'Invalid public readback target {ref}')
            web[ref] = fingerprint
    for name, versions in files.items():
        target = root / name
        current = digest_bytes(target.read_bytes()) if target.exists() else None
        if current not in versions:
            raise ValueError(f'Main and queued file versions differ for {name}')
        final = versions[-1]
        if digest_bytes((queue / 'blobs' / final).read_bytes()) != final:
            raise ValueError(f'Queued file digest differs for {name}')
    return files, list(checks.values()), web, list(browser.values())


def verify_batch_scope(entry):
    covered = {}
    events = set()
    for check in entry['checks']:
        template, key = check['template'], check['key']
        covered.setdefault(template, set()).add(canonical(key))
        if template in ('event_key', 'company_date_window'):
            events.update(check['after'])
    if (set(entry['perBatch']) != set(map(str, entry['batches'])) or not entry['browser']
            or set(entry['perBatchProof']) != set(entry['perBatch'])):
        raise ValueError(f'Incomplete batch-specific readback in {entry["entry"]}')
    if any(not set(check['newEventIds']) <= events for check in entry['checks'] if check['template'] == 'batch_digest'):
        raise ValueError(f'Incomplete historical journal event scope in {entry["entry"]}')
    for number, scope in entry['perBatch'].items():
        if not set(scope['eventKeys']) <= events or not set(scope['records']) <= set(entry['web']):
            raise ValueError(f'Incomplete fixed event or website readback for {number}')
        for name, template in (('fundKeys', 'fund_facts'), ('institutionKeys', 'institution_facts'),
                               ('journalDigests', 'batch_digest')):
            if not {canonical(key) for key in scope[name]} <= covered.get(template, set()):
                raise ValueError(f'Incomplete {template} readback for {number}')


def fixed_query(template, key):
    columns = ','.join(FIELDS[template].split())
    if template == 'event_key':
        return f'SELECT {columns} FROM financing_events WHERE event_id=? ORDER BY event_id LIMIT 2', [key], 1
    if template == 'fund_facts':
        return f'SELECT {columns} FROM fund_master_facts WHERE fund_id=? ORDER BY record_id LIMIT 201', [key], 200
    if template == 'institution_facts':
        return f'SELECT {columns} FROM institution_evidence_facts WHERE institution_id=? ORDER BY record_id LIMIT 201', [key], 200
    if template == 'institution_schema':
        if key != 'institution_evidence_facts':
            raise ValueError('Unexpected institution schema')
        return 'SELECT name FROM sqlite_master WHERE type=\'table\' AND name=? LIMIT 2', [key], 1
    if template == 'batch_digest':
        return f'SELECT {columns},rows_added,processed_at FROM historical_financing_batches WHERE digest=? ORDER BY digest LIMIT 2', [key], 1
    day = date.fromisoformat(key['day'])
    low, high = day - timedelta(days=14), day + timedelta(days=14)
    partial = json.dumps(sorted({value for d in (low, high) for value in (d.isoformat()[:4], d.isoformat()[:7])}))
    return (f'SELECT {columns} FROM financing_events WHERE company_id=? AND '
            '((date_key>=? AND date_key<=?) OR date_key IN (SELECT value FROM json_each(?)) '
            'OR date IN (SELECT value FROM json_each(?))) ORDER BY event_id LIMIT 201',
            [key['company_id'], low.isoformat(), high.isoformat(), partial, partial], 200)


def fixed_results(queries, select=None):
    if select is not None:
        yield from (select(sql, parameters) for sql, parameters, _ in queries)
        return

    from d1 import api, database
    endpoint = database() + '/query'
    group_size = 16
    for start in range(0, len(queries), group_size):
        group = queries[start:start + group_size]
        result = api(endpoint, {'batch': [
            {'sql': sql, 'params': parameters} for sql, parameters, _ in group
        ]})
        if not isinstance(result, list) or len(result) != len(group):
            raise ValueError(f'D1 returned an incomplete readback for checks {start + 1}–{start + len(group)}')
        yield from result
    print(f'D1 verified {len(queries)} SELECT statements in {(len(queries) + group_size - 1) // group_size} query requests')


def read_database(checks, phase, select=None, pre=None):
    if not checks:
        return []
    queries = [fixed_query(check['template'], check['key']) for check in checks]
    observed = []
    event_ids = set()
    journals = {}
    for check, (_, _, maximum), result in zip(checks, queries, fixed_results(queries, select), strict=True):
        template, key, states = check['template'], check['key'], check['states']
        if not isinstance(result, dict):
            raise ValueError(f'D1 returned an invalid readback for {check_key(check)}')
        meta = result.get('meta') or {}
        if (result.get('success') is not True or type(meta.get('rows_written')) is not int
                or meta['rows_written'] != 0 or meta.get('changed_db') is not False):
            raise ValueError(f'D1 did not confirm a zero-write readback for {check_key(check)}')
        rows = result['results']
        current = {}
        if not isinstance(rows, list) or len(rows) > maximum:
            raise ValueError(f'D1 exceeded fixed readback scope {check_key(check)}')
        cols = FIELDS[template].split()
        for row in rows:
            if template == 'batch_digest':
                added = row.get('rows_added')
                if (not row.get('processed_at') or type(added) is not int
                        or not 0 <= added <= len(check['newEventIds'])):
                    raise ValueError(f'Invalid D1 batch processing evidence for {key}')
                journals[key] = dict(added=added, processedAt=row['processed_at'])
            ident = row[cols[0]]
            if ident in current:
                raise ValueError(f'Duplicate D1 row in {check_key(check)}')
            current[ident] = digest({name: row[name] for name in cols})
        final = current == states[-1]
        if phase == 'post':
            compatible = final
        else:
            # Accept partial writes only when each row is an exact pinned old or new value.
            members = set().union(current, *(set(state) for state in states))
            compatible = all(current.get(ident) in {state.get(ident) for state in states} for ident in members)
        if not compatible:
            raise ValueError(f'D1 differs from the reviewed {phase} scope {check_key(check)}')
        if template in ('event_key', 'company_date_window'):
            event_ids.update(current)
        observed.append(dict(template=template, key=key, rows=len(rows), recordsSha256=digest(current),
                             final=final, writes=0, readRows=meta.get('rows_read')))
    earlier_journals = {row['key']: row for row in pre or [] if row['template'] == 'batch_digest'}
    for row in observed:
        if row['template'] != 'batch_digest':
            continue
        key = row['key']
        check = next(check for check in checks if check['template'] == 'batch_digest' and check['key'] == key)
        missing = sorted(set(check['newEventIds']) - event_ids)
        row.update(missingEventIds=missing, journal=journals.get(key))
        if row['journal'] and missing:
            raise ValueError(f'Historical journal exists with missing fixed event IDs for {key}')
        if phase == 'post':
            old = earlier_journals[key]
            if old['journal'] is None:
                if row['journal']['added'] != len(old['missingEventIds']):
                    raise ValueError(f'Historical journal differs from the preflight missing event IDs for {key}')
            elif old['journal'] != row['journal']:
                raise ValueError(f'Existing historical journal was rewritten for {key}')
    return observed


def synced_binding(original, plan):
    """Bind the live pre-deploy SELECT to this job only. Never used after deploy."""
    scope=('snapshot','files','entries','checks','web')
    if not plan['checks'] or any(original[k]!=plan[k] for k in scope):
        raise ValueError('The frozen publication scope changed')
    for run_field in ('GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT'):
        if not os.environ[run_field].isdigit():
            raise ValueError('Invalid run identity')
    return digest([os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'],
                   original['d1Pre'],{k:plan[k] for k in scope},plan['d1Pre']])


def prepare_database(plan, state):
    # Only ledger_resume can install this original snapshot in a fresh runner.
    # The strict final-state check subsumes preflight's old-or-new check.
    root = os.environ.get('RUNNER_TEMP')
    if root and os.environ.get('GITHUB_ENV') and state == Path(root)/'history-receipt':
        source=Path(root)/'synchronized-history/snapshot.json'
        if source.is_file():
            original=load(source)
            synced_binding(original, plan | {'d1Pre':[]})
            rows=read_database(plan['checks'],'post',pre=original['d1Pre'])
            binding=synced_binding(original,plan | {'d1Pre':rows})
            with open(os.environ['GITHUB_ENV'],'a') as env:
                print('D1_SYNCED_PRECHECK='+binding,file=env)
            return rows
    return read_database(plan['checks'],'pre')


def public_rows(content):
    values = json.loads(content)
    return {row[0]: row for row in values} if isinstance(values, list) else values


def verify_public(web, tag, root=Path('public'), read=None):
    if read is None:
        def read(name):
            with urlopen(SITE + name + '?history=' + tag, timeout=20) as result:
                return result.read()

    expected_manifest = (root / 'records/manifest.json').read_bytes()
    if read('records/manifest.json') != expected_manifest:
        raise ValueError('Public Pages manifest differs from this daily build')
    groups = {}
    for ref, fingerprint in web.items():
        name, ident = ref.rsplit(':', 1)
        groups.setdefault(name, {})[ident] = fingerprint

    def compare(item):
        name, records = item
        current = public_rows(read(name))
        if any((digest(current[ident]) if ident in current else None) != expected
               for ident, expected in records.items()):
            raise ValueError(f'Public Pages fixed records differ in {name}')
        return len(records)

    with ThreadPoolExecutor(max_workers=8) as pool:
        count = sum(pool.map(compare, groups.items()))
    if read('records/manifest.json') != expected_manifest:
        raise ValueError('Public Pages manifest changed during verification')
    return count, digest_bytes(expected_manifest), json.loads(expected_manifest)['events']


def apply_files(files, queue, root=Path('.')):
    with TemporaryDirectory(prefix='.history-', dir=root) as scratch:
        stage = Path(scratch)
        ready = []
        for number, (name, versions) in enumerate(files.items()):
            target = root / name
            prior = target.read_bytes() if target.exists() else None
            value = (queue / 'blobs' / versions[-1]).read_bytes()
            if prior == value:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            new = stage / f'{number}-new'
            new.write_bytes(value)
            old = stage / f'{number}-old' if prior is not None else None
            if old is not None:
                old.write_bytes(prior)
            ready.append((target, new, old))
        applied = []
        try:
            for target, new, old in ready:
                new.replace(target)
                applied.append((target, old))
        except OSError:
            for target, old in reversed(applied):
                if old is None:
                    target.unlink()
                else:
                    old.replace(target)
            raise


def push_receipts(queue, plan, verified):
    for retry in range(4):
        git('fetch', '--no-tags', 'origin', 'refs/heads/' + BRANCH, cwd=queue)
        git('reset', '--hard', 'FETCH_HEAD', cwd=queue)
        for entry in plan['entries']:
            name = entry['entry']
            version = entry['version']
            path = queue / 'receipts' / f'{name}-{version}.json'
            if not path.exists():
                save(path, dict(entry=name, version=version, batches=entry['batches'], status='accepted',
                                replay=entry['replay'], acceptedAt=verified['acceptedAt'], run=verified['run'],
                                attempt=verified['attempt'], queueSnapshot=plan['snapshot'], main=verified['main'],
                                manifestSha256=verified['manifestSha256'], publicChecks=len(entry['web']),
                                browserScenarios=[row['path'] for row in entry['browser']],
                                perBatch=entry['perBatch'], perBatchProof=entry['perBatchProof']))
            current = queue / 'ready' / f'{name}.json'
            if current.exists() and digest_bytes(current.read_bytes()) == version:
                current.unlink()
        git('add', '-A', '--', 'ready', 'receipts', cwd=queue)
        if not git('diff', '--cached', '--name-only', cwd=queue):
            return len([batch for entry in pending(queue) for batch in entry['batches']])
        git('-c', 'user.name=github-actions[bot]', '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
            'commit', '-m', 'Acknowledge exact online history versions', cwd=queue)
        if subprocess.run(['git', 'push', 'origin', 'HEAD:refs/heads/' + BRANCH], cwd=queue).returncode == 0:
            return len([batch for entry in pending(queue) for batch in entry['batches']])
        time.sleep(retry + 1)
    raise RuntimeError('Verified results retained in artifact; queue acknowledgment needs retry')


def report(plan, status, additional=None):
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    batches = ', '.join(str(batch) for entry in plan['entries'] for batch in entry['batches']) or '无'
    if summary:
        with Path(summary).open('a') as stream:
            stream.write(f'\n### 历史补录\n\n快照 `{plan["snapshot"]}`，批次 {batches}。{status}。\n')
            if additional:
                stream.write(additional + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('prepare', 'verify', 'ack'))
    parser.add_argument('queue', type=Path)
    parser.add_argument('state', type=Path)
    parser.add_argument('--read-only', action='store_true')
    args = parser.parse_args()
    began = time.monotonic()
    if args.phase == 'prepare':
        entries = pending(args.queue)
        snapshot = git('rev-parse', 'HEAD', cwd=args.queue)
        plan = dict(snapshot=snapshot, entries=entries)
        save(args.state / 'snapshot.json', plan)
        try:
            files, checks, web, browser = compile_plan(entries, Path('.'), args.queue)
            pre = prepare_database(plan | dict(files=files,checks=checks,web=web),args.state)
        except Exception:
            report(plan, '历史预检失败，所选版本留队')
            raise
        plan |= dict(files=files, checks=checks, web=web, d1Pre=pre, prepareSeconds=round(time.monotonic() - began, 3))
        save(args.state / 'snapshot.json', plan)
        if args.read_only or not entries:
            report(plan, '只读预检通过' if entries else '无待发布版本')
            return
        save(args.state / 'browser-scope.json', browser)
        apply_files(files, args.queue)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print('ready=true', file=output)
        return

    plan = load(args.state / 'snapshot.json')
    if args.phase == 'verify':
        run, attempt = os.environ['GITHUB_RUN_ID'], os.environ['GITHUB_RUN_ATTEMPT']
        post = read_database(plan['checks'], 'post', pre=plan['d1Pre'])
        from history_projection_guard import reviewable
        expected = reviewable(plan['web'],plan['entries'])
        changes = {ref:[plan['web'][ref],value] for ref,value in expected.items() if value!=plan['web'][ref]}
        if changes:save(args.state/'projection-deltas.json',changes)
        for retry in range(3):
            try:
                count, manifest, financings = verify_public(expected, f'{run}-{attempt}-{retry}')
                break
            except (ValueError, OSError):
                if retry == 2:
                    report(plan, '网站回读失败，所选版本留队')
                    raise
                time.sleep(12)
        verified = dict(run=int(run), attempt=int(attempt), d1Post=post, publicChecks=count,
                        publicFinancings=financings, manifestSha256=manifest,
                        verificationSeconds=round(time.monotonic() - began, 3),
                        acceptedAt=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        save(args.state / 'verification.json', verified)
        return

    verified = load(args.state / 'verification.json')
    browser = load(args.state / 'browser.json')
    required = {scenario['path'] for scenario in load(args.state / 'browser-scope.json')}
    if browser['failed'] or len(required) != browser['passed'] or required != {row['path'] for row in browser['checks'] if row['passed']}:
        raise ValueError('Exact Chrome readback scope was not accepted')
    verified['browserChecks'] = browser['passed']
    git('add', '--', *plan['files'])
    if git('diff', '--cached', '--name-only'):
        git('-c', 'user.name=github-actions[bot]', '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
            'commit', '-m', 'Preserve verified history from scheduled financing update [skip ci]')
        from main_publish import publish
        publish('history')
    verified['main'] = git('rev-parse', 'HEAD')
    verified['acceptedAt'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    save(args.state / 'verification.json', verified)
    backlog = push_receipts(args.queue, plan, verified)
    save(args.state / 'acknowledgment.json', verified | {'pendingBatches': backlog, 'snapshot': plan['snapshot']})
    report(plan, f'线上验收通过，剩余 {backlog} 批', f'D1 前检 {len(plan["d1Pre"])} 项、后检 {len(verified["d1Post"])} 项。网站 {verified["publicChecks"]} 项。')


if __name__ == '__main__':
    main()
