"""Reuse exact loss records from the immediately preceding accepted release.
Never approve a field here. All changes still require the full current preflight.
"""
import json
from pathlib import Path
import subprocess
import tempfile
from classification_scope import MAPS, ID
from history_queue import digest


def projection_version():
    from classification_publish import CODE
    from hashlib import sha256
    return digest({p:sha256(Path(p).read_bytes()).hexdigest() for p in CODE})


def save_holds(path, cached, keys, run, receipt):
    """Record holds only, after the current full preflight. Expire after three uses."""
    if not keys:
        return
    age=cached.get('carryAge',0)+1
    losses=cached['losses']
    if (age>=3 or len(keys)!=len(losses) or set(keys)!={x['id'] for x in losses}
            or cached.get('projectionVersion')!=projection_version()):
        return
    record=dict(run=str(run), age=age, projectionVersion=cached['projectionVersion'],
                losses=losses, candidateSourceHash=receipt['candidateSourceHash'],
                historyScope=receipt['historyScope'])
    path.with_name('preflight-holds.json').write_text(json.dumps(record,sort_keys=True))


def validate_carry(record, receipt, run, version):
    if (record.get('run')!=str(run) or record.get('projectionVersion')!=version
            or record.get('age') not in (1,2)
            or record.get('historyScope')!=receipt['historyScope']
            or record.get('candidateSourceHash')!=receipt['candidateSourceHash']
            or not record.get('losses') or len(record['losses'])!=receipt.get('repeatedLosses')):
        raise ValueError('Missing or expired hold provenance')
    return record['losses']


def repeated(old, candidate, snapshot, history, reserved, receipt, raw, failed, clean, after, run,
             *, carried=()):
    ids = set(receipt['isolatedCompanies'])
    losses = [*carried,*failed['losses']]
    if (not ids or receipt.get('repeatedLosses',0)!=len(carried) or receipt['status'] != 'published'
            or after['run'] != str(snapshot) or receipt['historyScope'] != history
            or not digest(old) == receipt['expectedSourceHash'] == receipt['confirmedSourceHash'] == after['sourceHash']
            or digest(raw) != receipt['candidateSourceHash']
            or receipt['snapshotRun'] == after['run']
            or ids & set(receipt['heldCompanies'])
            or {x['id'] for x in losses} != ids or len(losses) != len(ids)
            or clean['losses'] or clean['reducedTotals']):
        return []
    for report in (failed, clean):
        if (report['baseline'] != receipt['snapshotRun'] or report['run'] != str(run)
                or report['checked'] != len(after['rows'])
                or report['financingErrors'] or report.get('financing') or report.get('conflicts')):
            return []
    def signature(v,k):
        return [(k in v[m],v[m].get(k)) for m in MAPS]
    keep = []
    for loss in losses:
        k = loss['id']
        if (not ID.fullmatch(k) or k != loss['target'] or loss['before'] != after['rows'].get(k)
                or not any(a>b for a,b in zip(loss['before'],loss['after']))):
            return []
        if k not in reserved and signature(old,k) != signature(candidate,k) == signature(raw,k):
            keep.append(loss)
    return keep


def previous(repository, get, old, candidate, snapshot, history, reserved, directory):
    """Optional optimization. Never fall back to an older or untrusted batch."""
    try:
        url = f'repos/{repository}/actions/workflows/company-classification.yml/runs?branch=main&status=success&per_page=1'
        run = get(url)['workflow_runs'][0]
        if (run['path'] != '.github/workflows/company-classification.yml'
                or run['repository']['full_name'] != repository or run['head_branch'] != 'main'
                or run['head_repository']['full_name'] != repository
                or run['event'] not in ('workflow_dispatch','schedule')
                or run['status'] != 'completed' or run['conclusion'] != 'success'
                or run['run_attempt'] != 1 or not str(run['id']).isdigit()):
            return []
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['gh','run','download',str(run['id']),'-R',repository,
                            '-n','company-classification-1','-D',tmp],check=True,timeout=45)
            def read(name):
                return json.loads((Path(tmp)/'company-classification'/(name+'.json')).read_bytes())
            receipt = read('publication-report')
            if not receipt.get('isolatedCompanies'):
                return []
            version=projection_version()
            # Legacy receipts can still take the original one-batch path.
            # Never extend their lifetime without a code fingerprint.
            pin=Path(tmp)/'company-classification'/'preflight-version.json'
            if pin.exists() and read('preflight-version')!=version:
                return []
            carried=[]
            age=0
            if receipt.get('repeatedLosses'):
                if not pin.exists():
                    return []
                trace=read('preflight-holds')
                carried=validate_carry(trace,receipt,run['id'],version)
                age=trace['age']
            failure = read('candidate-preflight')
            # All losses may have been held before rendering. In that case
            # the candidate receipt itself must be a clean full-site check.
            clean=read('isolated-preflight') if failure['losses'] else failure
            losses = repeated(old,candidate,snapshot,history,reserved,receipt,read('company-classifications'),
                              failure,clean,read('efficiency-after'),run['id'],carried=carried)
            if not losses:
                return []
            def tasks(root):
                data=json.loads((Path(root)/'classification-state.json').read_bytes())
                return {x['id']: (data['companies'][x['id']], x['id'] in data.get('primaryReviewPending',{}))
                        for x in losses}
            before=tasks(Path(tmp)/'company-classification-state')
            current=tasks(directory)
            losses=[x for x in losses if current[x['id']]==before[x['id']]]
            if losses:
                return dict(failure, losses=losses,carryAge=age,projectionVersion=version if pin.exists() else None)
            return []
    except (OSError, KeyError, IndexError, TypeError, ValueError, subprocess.SubprocessError) as err:
        print('Using uncached full preflight:', type(err).__name__)
        return []
