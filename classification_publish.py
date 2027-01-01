"""Publish classification results through an existing, verified Pages snapshot."""
import json
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DATA = 'company-classifications.json'
CODE = ('business_claims.py', 'business-claims.json', 'focus_batch.py', 'focus-cohorts.json', 'site_search.py', 'site_references.py', 'classification_continue.py', '.github/workflows/company-classification.yml', 'classification_repeat.py', 'pages_recheck.py', 'pages-recovery.json', '.github/workflows/pages-recheck.yml', 'main_publish.py', 'main_scope.py', '.github/workflows/daily.yml', 'historical-financing/reviewed-identities.json',
        'directory_paths.py', 'directory-path-reviews.json', 'directory-sector-reviews.json', 'reviewed-archive-sectors.json',
        'profile-heading-holds.json', 'offering-reviews.json', 'profile-path-reviews.json', 'profile-industry-reviews.json', 'business_queue.py', 'business-reviewed.json',
        'profile-intro-reviews.json', 'issuer-business-reviews.json', 'website_index.py', 'official_discovery.py',
        'record_identity.py', 'issuer_review.py', 'issuer_quarantine.py', 'issuer-reviews.json', 'financing_review.py', 'company-display-names.json', 'company-archive-groups.json', 'disclosure_linkage.py', 'recent_company.py',
        'industry_v2.py', 'industry-v2.txt', 'industry-terms.json', 'primary_review.py', 'sector_atlas.py', 'profile_business.py', 'profile_sources.py',
        'profile_subsectors.py', 'answer_work.py', 'answer-work.js', 'industry-layout.js', 'industry-layout.css', 'master-detail.js',
        'industry_disclosures.py', 'industry-disclosures.json', 'sector_taxonomy.py', 'profile_quality.py', 'profile_batch.py', 'profile_evidence.py', 'profile_projection.py', 'company_names.py', 'investor_publication.py', 'release_order.py', 'classification_publish.py', 'classification_scope.py', 'classification_deferred.py', 'classification_recovery.py', 'classification_preflight.py', 'classification_checkpoint.py', 'company_enrichment.py', 'publication_guard.py', 'refresh_public_views.py', 'daily_profile.py', 'daily-profile-review.json', 'daily_source_profiles.py', 'classification_worker.py', 'classification_rules.py', 'company_classification.py', 'industry_taxonomy.py', 'embodied_taxonomy.py')


def publication_fetcher():
    from business_queue import SharedFetcher
    return SharedFetcher()


def source_hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def already_published(value, fetch=urlopen):
    expected = source_hash(value)
    request = Request('https://ethanshang777.github.io/guanshi-pilot/records/company-classifications.json?v=' + expected,
                      headers={'Cache-Control': 'no-cache', 'User-Agent': 'Guanshi-Classification-Publication/1'})
    try:
        with fetch(request, timeout=25) as response:
            data = json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return False
        raise
    return isinstance(data, dict) and data.get('sourceHash') == expected


def newer_publication(value, baseline, check=already_published, fetch=urlopen):
    """Business-only releases can preserve the classification hash."""
    def marker():
        request=Request('https://ethanshang777.github.io/guanshi-pilot/records/company-coverage.json?delivery='
                        +str(time.time_ns()),headers={'Cache-Control':'no-cache'})
        with fetch(request,timeout=25) as response:
            data=json.load(response)
        return str(data.get('run','')) if isinstance(data,dict) and data.get('publicationGuard')==1 else ''
    run=marker()
    return (run.isdigit() and int(run)>int(baseline) and check(value) and marker()==run)


# Restoring the frozen history, checking coverage and uploading Pages can
# take longer than seven minutes. A timeout still leaves the delivery pending.
def wait_for_publication(value, timeout=900, interval=12, check=already_published,
                         monotonic=time.monotonic, pause=time.sleep):
    """A dispatched workflow is complete only when its exact data is live."""
    deadline = monotonic() + timeout
    last_error = ''
    while True:
        try:
            if check(value):
                return source_hash(value)
        except (OSError, URLError, ValueError) as error:
            last_error = type(error).__name__
        remaining = deadline - monotonic()
        if remaining <= 0:
            detail = ('; last read failed: ' + last_error) if last_error else ''
            raise RuntimeError('Classification results are saved, but matching live publication '
                               'was not confirmed before the time limit' + detail)
        pause(min(interval, remaining))


def publication_report(output, value, status, **details):
    report = {'status': status, 'expectedSourceHash': source_hash(value), **details}
    Path(output).resolve().with_name('publication-report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
    return report


def command(*args, input=None, check=True):
    return subprocess.run(args, input=input, check=check, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def api(path, payload=None):
    args = ['gh', 'api', path]
    if payload is not None:
        args += ['--method', 'POST', '--input', '-']
    result = command(*args, input=json.dumps(payload) if payload is not None else None)
    return json.loads(result.stdout) if result.stdout.strip() else {}


def snapshot_run(repository, get=api, recovered=None):
    runs = get(f'repos/{repository}/actions/workflows/daily.yml/runs?branch=main&status=success&per_page=30')
    latest_run, latest_deploy = '', ''
    candidates = sorted(runs.get('workflow_runs', []) + ([recovered] if recovered else []), key=lambda run: run.get('updated_at', ''), reverse=True)
    for run in candidates:
        if run.get('head_branch') != 'main' or run.get('status') != 'completed' or (run is not recovered and run.get('conclusion') != 'success'):
            continue
        if run.get('updated_at') and run['updated_at'] < latest_deploy:
            break
        run_id = str(run.get('id', ''))
        if not run_id.isdigit():
            continue
        jobs = get(f'repos/{repository}/actions/runs/{run_id}/jobs?filter=latest&per_page=100')
        deployed = max((step['completed_at'] for job in jobs.get('jobs', []) for step in job.get('steps', [])
                        if step.get('name') in {'Deploy published pages', 'Retry Pages deployment'}
                        and step.get('conclusion') == 'success' and step.get('completed_at')), default='')
        if deployed <= latest_deploy:
            continue
        artifacts = get(f'repos/{repository}/actions/runs/{run_id}/artifacts?per_page=100')
        if any(a.get('name') == 'github-pages' and not a.get('expired') for a in artifacts.get('artifacts', [])):
            latest_run, latest_deploy = run_id, deployed
    if not latest_run:
        raise RuntimeError('No successfully deployed Pages artifact is available; classification results remain saved')
    return latest_run


def accepted_snapshot(repository, get=api):
    """Allow an independently accepted deployment while its manifest is still live."""
    base = 'repos/' + repository
    pages = Path('pages-recovery.json')
    if pages.exists():
        from pages_recheck import recovered
        receipt = json.loads(pages.read_text())
        import rsi_delivery as delivery
        marker = delivery.parse(delivery.read_site(delivery.MARK))
        if marker['run'] == str(receipt['source']):
            original = recovered(get,repository,receipt)
            if (sha256(delivery.read_site('records/manifest.json')).hexdigest() != receipt['manifestSha256']
                    or delivery.parse(delivery.read_site(delivery.MARK)) != marker
                    or snapshot_run(repository,get,recovered=original) != marker['run']):
                raise RuntimeError('Recovery receipt does not match current deployed artifact')
            return marker['run']
    proof = Path('history-recovery.json')
    if not proof.exists():
        return snapshot_run(repository,get)
    evidence = json.loads(proof.read_text())
    live = urlopen(Request('https://ethanshang777.github.io/guanshi-pilot/records/manifest.json',
                           headers={'Cache-Control':'no-cache'}), timeout=25).read()
    if sha256(live).hexdigest() != evidence['manifestSha256']:
        return snapshot_run(repository,get)
    run = get(base+'/actions/runs/'+str(evidence['recheck']))
    if (run['path'] != '.github/workflows/history-recheck.yml' or
            run['head_branch'] != 'main' or run['conclusion'] != 'success'):
        raise RuntimeError('Recovery receipt unavailable')
    original = get(base+'/actions/runs/'+str(evidence['source']))
    if (original['path'] != '.github/workflows/daily.yml' or original['head_branch'] != 'main'
            or original['run_attempt'] != 1):
        raise RuntimeError('Unexpected original deployment')
    return snapshot_run(repository,get,recovered=original)


def dispatch_payload(run_id, queue_scope=None):
    if not str(run_id).isdigit() or int(run_id) <= 0:
        raise ValueError('A nonempty, existing Pages run is required')
    # No Dots, automatic-day, history-queue or reconciliation inputs are allowed.
    # daily.yml compares this artifact with the live manifest before rebuilding.
    inputs={'published_run': str(run_id)}
    if queue_scope is not None:
        import re
        if not re.fullmatch('[0-9a-f]{64}',queue_scope):
            raise ValueError('Invalid classification history scope')
        inputs['classification_queue']=queue_scope
    return {'ref':'main','inputs':inputs}


def push_delivery(state_head):
    from main_publish import publish as submit
    if not state_head:
        raise ValueError('Missing prepared classification checkpoint')
    return submit('classification', state_head)


def push_result():
    from main_publish import publish as submit
    return submit('classification')


def checkpoint_if_busy(repository, run_id, old, candidate, output, scope_details):
    """Keep a resumable input on contention. Resumption recomputes every hold."""
    from release_order import blocked
    reason = blocked(repository, api, scoped=True)
    if accepted_snapshot(repository) != run_id or not already_published(old):
        raise ValueError('Deployment changed during candidate preflight')
    if not reason:
        return False
    # The archive's original input is the only valid source for saved_run.
    # An isolated projection is tied to this snapshot and cannot be resumed.
    publication_report(output, candidate, 'checkpointed', reason=reason,
                       snapshotRun=run_id, **scope_details)
    return True


def publish(output, repository):
    if repository != 'EthanShang777/guanshi-pilot':
        raise ValueError('Unexpected classification publication repository')
    path = Path(output).resolve()
    if not path.is_file():
        print('No classification output; publication skipped')
        return
    value = json.loads(path.read_text())
    if value.get('schemaVersion') != 1 or not isinstance(value.get('companies'), dict):
        raise ValueError('Invalid classification publication schema')
    original_data = Path(DATA).read_bytes() if Path(DATA).exists() else None
    code = {name: Path(name).read_bytes() for name in CODE}
    command('git', 'fetch', '--no-tags', 'origin', 'main')
    command('git', 'checkout', '-B', 'classification-publish', 'origin/main')
    if any(Path(name).read_bytes() != before for name, before in code.items()):
        publication_report(output, value, 'checkpointed',
                           reason='Classification code changed during the batch; next run will revalidate')
        return
    fresh_data = Path(DATA).read_bytes() if Path(DATA).exists() else None
    if original_data != fresh_data:
        publication_report(output,value,'checkpointed',reason='Classification data changed during scan; revalidate first')
        return
    old = json.loads(fresh_data) if fresh_data is not None else None
    from classification_deferred import active_ledger, unresolved, merge_dependencies, record_deferred, save_ledger
    from classification_recovery import PENDING
    directory=os.environ.get('CLASSIFICATION_STATE_DIR')
    if directory and json.loads((Path(directory)/'classification-state.json').read_bytes()).get(PENDING):
        publication_report(output,value,'checkpointed',reason='Awaiting previous Pages acceptance')
        return
    ledger=active_ledger()
    if old and set(old.get('publicationScope',{}).get('heldCompanies',[]))-set(ledger):
        publication_report(output,value,'checkpointed',reason='Durable exact history dependencies are incomplete')
        return
    if old == value and not ledger and already_published(value):
        publication_report(output, value, 'published', alreadyPublished=True)
        return
    from release_order import blocked
    reason = blocked(repository, api, scoped=True)
    if reason:
        publication_report(output, value, 'checkpointed', reason=reason)
        return
    from classification_scope import MAPS, queue_scope, scope_dependencies, partial_result, live_records
    # A classification-only refresh cannot migrate company or deal IDs.
    # Leave both the public baseline and deferred ledger intact until the
    # normal full snapshot has published the reviewed identity version.
    from record_identity import compatible_snapshot, snapshot_revision
    rules = json.loads(code['historical-financing/reviewed-identities.json'])
    identity = live_records('records/identity.json')
    if not compatible_snapshot(identity, rules):
        publication_report(output, value, 'checkpointed', reason='Waiting for matching public identity version',
                           requiredIdentity=rules['version'], publicIdentity=identity.get('version'),
                           requiredReviewHash=snapshot_revision(rules)['reviewHash'],
                           publicReviewHash=identity.get('reviewHash'))
        return
    scope = queue_scope(repository,api)
    candidate=value
    held = set()
    candidate_hash = source_hash(value)
    from classification_deferred import unchanged_losses
    waiting=unresolved(ledger,repository,api)
    if ledger and old:
        waiting=merge_dependencies(waiting,unchanged_losses(ledger,old,value))
    dependencies={}
    if scope['versions'] or waiting:
        if not old or not already_published(old):
            publication_report(output,value,'checkpointed',reason='Published classification baseline cannot be confirmed')
            return
        dependencies=merge_dependencies(scope_dependencies(scope,live_records,old,value),waiting)
        value,held=partial_result(old,value,set(dependencies))
    next_ledger=record_deferred(value,candidate,held,dependencies)
    # An unrelated scan can return the baseline again. It must not cancel a
    # pending change or silently detach the company from its exact versions.
    missing=waiting.keys()-next_ledger.keys()
    if missing:
        from classification_deferred import field_value, digest
        for key in missing:
            if any(digest(field_value(value,field,key))!=change['base']
                   for field,change in ledger[key]['changes'].items()):
                raise ValueError('Outstanding baseline changed for '+key)
            next_ledger[key]=dict(ledger[key],dependencies=dependencies[key])
        held.update(missing)
        value['publicationScope']={'heldCompanies':sorted(held)}
    deferred_path=path.with_name('deferred-next.json')
    deferred_path.write_text(json.dumps(next_ledger,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    scope_details=dict(candidateSourceHash=candidate_hash,historyScope=scope['fingerprint'],
                       protectedVersions=scope['versions'],heldCompanies=sorted(held),
                       heldDependencies={key:dependencies[key] for key in held})
    if (old and all(old.get(key,{})==value.get(key,{}) for key in MAPS)
            and set(old.get('publicationScope',{}).get('heldCompanies',[]))==held
            and already_published(old)):
        if ledger.keys()-next_ledger.keys():
            raise ValueError('Missing independent confirmation for prior delivery')
        if next_ledger:
            save_ledger(next_ledger)
        path.with_name('publication-value.json').write_text(json.dumps(old,ensure_ascii=False,sort_keys=True,separators=(',',':')))
        publication_report(output,old,'published',alreadyPublished=True,**scope_details)
        return
    path.with_name('publication-value.json').write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    run_id = accepted_snapshot(repository)
    from classification_recovery import delivery_plan
    plan = delivery_plan(ledger,next_ledger,value,run_id,scope['fingerprint'])
    if plan:
        from classification_preflight import preflight
        try:
            preflight(repository,api,run_id,value,scope,path.with_name('unlock-preflight.json'))
            if (blocked(repository,api,scoped=True) or accepted_snapshot(repository)!=run_id
                    or not already_published(old)):
                raise ValueError('Deployment changed during preflight')
        except Exception:
            publication_report(output,value,'unlock_blocked',snapshotRun=run_id,**scope_details)
            raise
    elif old and old != value and already_published(old):
        from classification_preflight import preflight_session, checked_increment, isolate
        from classification_repeat import previous, save_holds, projection_version
        reserved = set(ledger) | held
        cached = previous(repository,api,old,value,run_id,scope['fingerprint'],reserved,directory) if directory else []
        repeated = []
        if cached:
            # Reapply only the old hold, never an old approval. Always render
            # the result from scratch against the current live baseline.
            proposed, keys = isolate(old,value,cached,cached['baseline'],cached['run'],reserved)
            if any(old.get(f,{}) != proposed.get(f,{}) for f in MAPS):
                value, repeated = proposed, keys
                scope_details['repeatedLosses'] = len(keys)
                print('Matched previous isolated proposals',len(keys),flush=True)
        with preflight_session(repository,api,run_id,scope) as check:
            value, isolated = checked_increment(check,old,value,path,run_id,
                                               os.environ['GITHUB_RUN_ID'],reserved | set(repeated))
            if repeated or isolated:
                path.with_name('preflight-version.json').write_text(json.dumps(projection_version()))
            if repeated:
                save_holds(path,cached,repeated,os.environ['GITHUB_RUN_ID'],scope_details)
            isolated = sorted(repeated + isolated)
            if isolated:
                scope_details['isolatedCompanies'] = isolated
                print('Retaining published companies pending review', isolated, flush=True)
                path.with_name('publication-value.json').write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')))
        if checkpoint_if_busy(repository,run_id,old,candidate,output,scope_details):
            return
    # Keep released entries alongside new holds through deployment, including
    # the empty-next-ledger case. Only confirmed Pages acceptance can retire them.
    if next_ledger and not plan:
        save_ledger(ledger|next_ledger)
    if old != value:
        Path(DATA).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n')
        command('git', 'add', '--', DATA)
        if command('git', 'diff', '--cached', '--name-only').stdout.splitlines() != [DATA]:
            raise ValueError('Classification publication may only change its result file')
        command('git', 'commit', '-m', 'Update source-checked company classifications [skip ci]',
                '-m', 'Run: '+os.environ.get('GITHUB_RUN_ID','local'))
        # Fast-forward only. A concurrent data refresh cannot be overwritten.
        saved = push_delivery(save_ledger(ledger|next_ledger,plan=plan)) if plan else push_result()
        if not saved:
            publication_report(output,value,'checkpointed',reason='Identical classification already submitted',**scope_details)
            return
    elif plan:
        raise ValueError('Deferred delivery requires a new reviewed classification commit')
    api(f'repos/{repository}/actions/workflows/daily.yml/dispatches', dispatch_payload(run_id,scope['fingerprint']))
    publication_report(output, value, 'publication_requested', snapshotRun=run_id,**scope_details)
    try:
        confirmed = wait_for_publication(value,check=lambda data:newer_publication(data,run_id))
    except RuntimeError as error:
        publication_report(output, value, 'saved_not_confirmed', snapshotRun=run_id, reason=str(error),**scope_details)
        raise
    publication_report(output, value, 'published', snapshotRun=run_id, confirmedSourceHash=confirmed,**scope_details)
    return bool(plan)


if __name__ == '__main__':
    path = Path(sys.argv[1])
    releasing = publish(path, os.environ['GITHUB_REPOSITORY'])
    if path.exists():
        receipt = path.with_name('publication-report.json')
        delivered = json.loads(receipt.read_bytes())
        published_value = path.with_name('publication-value.json')
        data = json.loads((published_value if published_value.exists() else path).read_bytes())
        if delivered['status'] == 'published':
            from functools import lru_cache
            import profile_projection, profile_subsectors
            from classification_worker import DEFAULT_BASE
            fetcher = publication_fetcher()
            @lru_cache(None)
            def read(f):
                return fetcher.json(DEFAULT_BASE + 'records/' + f + '?verification=' + delivered['expectedSourceHash'])
            failed = False
            for kind, module in (('profile',profile_projection), ('subsector',profile_subsectors)):
                decisions = data.get(kind+'Decisions', {})
                if not decisions:
                    continue
                report = module.verify_index(decisions,read)
                path.with_name(kind+'-site.json').write_text(json.dumps(report))
                print(kind+' readback', json.dumps(report)[:400])
                failed |= bool(report['notConfirmed'])
            if failed:
                publication_report(path,data,'saved_not_confirmed',reason='Public company indexes did not match',
                                   **{k:delivered[k] for k in ('candidateSourceHash','historyScope','protectedVersions','heldCompanies','heldDependencies') if k in delivered})
                raise RuntimeError('Some company IDs did not match the public indexes')
            if releasing:
                from classification_recovery import finish_delivery
                result = finish_delivery(os.environ['CLASSIFICATION_STATE_DIR'],
                                         os.environ['GITHUB_REPOSITORY'], api, delivered)
                if not result:
                    raise RuntimeError('Missing classification delivery plan')
                path.with_name('delivery-receipt.json').write_text(json.dumps(result))
