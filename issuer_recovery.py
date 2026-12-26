"""Local-only branch of the synchronized recovery planner. Never dispatch."""
from pathlib import Path
from tempfile import TemporaryDirectory

import history_queue as queue
from issuer_quarantine import digest
from ledger_resume import require
import safe_batch


def prepare(env, run, report, verify_history, still_current, transport=None):
    source = str(run['id'])
    root = Path(env.get('ISSUER_RECOVERY_DIR') or Path(env['RUNNER_TEMP'])/'issuer-recovery')
    location = env.get('ISSUER_BATCH_INPUTS')
    if location:
        for name in ('candidate','published'):
            require(not root.resolve().is_relative_to((Path(location)/name).resolve()),
                    'Recovery files cannot go into a site')
    finance = report['financing']
    cases = finance['issuerAudit']['quarantine']
    task = dict(run=source,attempt=run['run_attempt'],status='pending',report=digest(report),
                financing=dict(issuerAudit=dict(quarantine=cases)))
    review = root/'reviews'/(source+'-'+task['report']+'.json')
    # Keep a revision-addressed queue, independent of any attempted batch.
    # This format is accepted directly by issuer_quarantine.py.
    if review.exists():
        require(queue.load(review)==task, 'Review receipt changed')
    else:
        queue.save(review,task)
    errors = finance['errors']
    if not errors or any(not e or e[0] not in ('issuer_legal_split','issuer_credit_split')
                         for e in errors):
        return 'manual_review'
    if transport and report.get('batchInputs'):
        return transport(lambda local: prepare(local,run,report,verify_history,still_current))
    pin = env.get('ISSUER_BASELINE_PIN')
    if not location or not pin or not report.get('batchInputs'):
        return 'batch_waiting_inputs'
    folder = Path(location)
    base, candidate = folder/'published',folder/'candidate'
    statefile = folder/'company-input.json'
    if not (base.is_dir() and candidate.is_dir() and statefile.is_file()):
        return 'batch_waiting_inputs'
    scope = verify_history()
    binding = dict(source=source,sourceHead=run['head_sha'],head=env['GITHUB_SHA'],
                   report=digest(report),history=scope['history_queue_snapshot'],pin=pin)
    bundle = root/'batches'/source
    bundle.parent.mkdir(parents=True,exist_ok=True)
    try:
        state = queue.load(statefile)
        if bundle.exists():
            require(not bundle.is_symlink(), 'Invalid existing bundle')
            receipt = queue.load(bundle/'receipt.json')
            require(receipt['binding']==binding and receipt['quarantine']==cases
                    and receipt['updated'] and not set(receipt['held']).intersection(receipt['updated'])
                    and receipt['run']==safe_batch.load(bundle/'site'/'records','company-coverage')['run']
                    and receipt['baseline']==safe_batch.fingerprint(base)==pin
                    and receipt['candidate']==safe_batch.fingerprint(candidate)==report['batchInputs']['candidate']
                    and receipt['evidence']==digest(state)==report['batchInputs']['evidence']
                    and receipt['output']==safe_batch.fingerprint(bundle/'site')
                    and still_current(), 'Stale batch')
            return 'batch_already_staged'
        # The site and receipt become visible together. Nothing in this branch
        # writes the normal continuation reservation or acknowledges the daily.
        with TemporaryDirectory(dir=bundle.parent) as tmp:
            staged = Path(tmp)/'batch'
            staged.mkdir()
            receipt = safe_batch.stage(base,candidate,staged/'site',state,pin,
                                       env['GITHUB_RUN_ID'],expected_report=report)
            receipt['binding'] = binding
            queue.save(staged/'receipt.json',receipt)
            require(still_current() and digest(queue.load(statefile))==receipt['evidence']
                    and safe_batch.fingerprint(base)==pin
                    and safe_batch.fingerprint(candidate)==receipt['candidate']
                    and queue.load(review)==task and not bundle.exists(), 'Stale batch')
            staged.rename(bundle)
        return 'batch_staged'
    except (ValueError,KeyError,TypeError,OSError):
        # Return a bounded category. The original report remains available for review.
        return 'batch_blocked'
