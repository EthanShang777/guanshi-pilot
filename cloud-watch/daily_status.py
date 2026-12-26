"""Diagnostic view of existing observer evidence. Never authorizes a retry."""
import page_recovery as pages
import recovery_receipts as recovery

SYNC = 'Sync changed disclosures to financing master'
HISTORY = 'Sync reviewed historical financing batches'
FREEZE = 'Freeze the scheduled history queue'
PREPARE = 'Precheck frozen history and stage reviewed data'
SNAPSHOT = 'Publish full D1 financing snapshot'
HISTORY_READBACK = recovery.POST_CHECKS[:3]
PAGE_READBACK = ('Verify company enrichment on Pages', pages.RECENT_POST, pages.WIDTH,
                 'Verify official sites on Pages')
REQUIRED = (FREEZE, PREPARE, SYNC, 'Save ledger and pages', HISTORY, SNAPSHOT,
            pages.COVERAGE_GATE, pages.UPLOAD)


def gate_reasons(report):
    """Only bounded categories, never company names, IDs or raw evidence."""
    reasons = []
    finance = report.get('financing', {})
    if not isinstance(finance, dict):
        return ['gate_unclassified']
    errors = finance.get('errors', [])
    if not isinstance(errors, list) or not all(isinstance(row, (list, tuple)) for row in errors):
        return ['gate_unclassified']
    splits = ('issuer_legal_split', 'issuer_credit_split')
    for category in splits:
        if any(row and row[0] == category for row in errors):
            reasons.append(category)
    if any(not row or row[0] not in splits for row in errors):
        reasons.append('financing_integrity')
    fields = {field for loss in report['losses'] for field in loss['fields']}
    if 'business' in fields:
        reasons.append('business_regression')
    if fields - {'business'} or report['reducedTotals']:
        reasons.append('coverage_regression')
    return reasons or ['gate_unclassified']


def outcome(run, jobs, release):
    result, steps = jobs.get('update', [None, {}])
    guard = jobs.get('automatic', [None])[0]
    if result == 'skipped' and guard == run['conclusion'] == 'success':
        return 'guard_only'
    if guard != 'success' or not result or result == 'skipped':
        return 'unknown'
    if steps.get(pages.COVERAGE_GATE) == 'failure':
        if (release and run['run_attempt'] == 1 and result == run['conclusion'] == 'failure'
                and recovery.synced_block(steps)):
            return 'recovered'
        if recovery.synced_block(steps):
            return 'synced_blocked'
        return 'gate_blocked'
    if pages.deployed(steps):
        if steps.get(pages.RETRY) not in ('skipped', 'success'):
            return 'unknown'
        if not all(steps.get(k) == 'success' for k in PAGE_READBACK):
            return 'readback_incomplete'
        history = [steps.get(k) for k in HISTORY_READBACK]
        if history not in (['success'] * 3, ['skipped'] * 3):
            return 'history_incomplete'
        if (result == run['conclusion'] == 'success'
                and all(steps.get(k) == 'success' for k in REQUIRED)):
            return 'verified'
        return 'unknown'
    if any(steps.get(k) in ('failure', 'cancelled', 'timed_out') for k in (SYNC, HISTORY)):
        return 'sync_uncertain'
    if steps.get(SYNC) == 'success':
        return 'publication_incomplete'
    if steps.get(SYNC) == 'skipped' and result == 'failure':
        return 'before_sync_failed'
    return 'unknown'


def summarize(day, runs, cache, gates, synced):
    """Runs are scoped by the observer to today's Beijing automatic attempts.

    synced is built by ledger_source after validating the original run, frozen
    snapshot, no-write proof, acknowledgment and versioned receipts.
    """
    attempts, skipped = [], []
    for run in sorted(runs, key=lambda r: r['id']):
        rid = run['id']
        key = f"{rid}-{run['run_attempt']}"
        release = synced.get(rid)
        state = ('running' if not run.get('conclusion') else
                 outcome(run, cache.get(key, {}), release))
        if state == 'guard_only':
            skipped.append(rid)
            continue
        row = dict(run=rid, attempt=run['run_attempt'], status=state)
        if state in ('gate_blocked', 'synced_blocked', 'recovered'):
            row['reasons'] = gates.get(key, ['gate_unclassified'])
        if state == 'recovered':
            row['release'] = release['id']
        attempts.append(row)
    if not attempts:
        status = 'guard_only' if skipped else 'not_started'
    elif len(attempts) == 1:
        status = attempts[0]['status']
    else:
        # Multiple actual updates need reconciliation, even if the newest is green.
        status = 'multiple_attempts'
    # A continuation can finish yesterday's batch. It never counts for today.
    today = {run['id'] for run in runs}
    earlier = [{'run': rid, 'release': release['id']} for rid, release in synced.items()
               if rid not in today]
    return dict(day=str(day), status=status, complete=status in ('verified', 'recovered'),
                attempts=attempts, skipped=skipped, otherRecoveries=earlier)
