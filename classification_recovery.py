"""Confirm a classification delivery from Pages. No dispatch, collection or finance access."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.request import urlopen, Request

from classification_deferred import KEY, field_value, unresolved
from classification_scope import MAPS
from history_queue import SITE, digest, load
from release_order import deployment

PENDING = 'pendingClassificationDelivery'
REQUIRED = ('Require classification-only snapshot boundary', 'Restore current public snapshot',
            'Check restored identity version and refresh compatible views',
            'Project company introductions and institution brands',
            'Verify and enrich recent financing company links',
            'Verify frozen historical records stayed unchanged',
            'Check company and sector coverage before upload',
            'Run actions/upload-pages-artifact@v3', 'Verify company enrichment on Pages',
            'Verify recent company financing receipt on Pages', 'Verify the deployed website at three widths')
SKIP = ('Freeze the scheduled history queue', 'Reconcile Dots disclosures and verify D1 replay',
        'Fetch ChinaVenture and supplemental disclosures','Sync changed disclosures to financing master',
        'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
        'Acknowledge verified history versions')


def projection(value, keys):
    return digest({k:[field_value(value,m,k) for m in MAPS] for k in keys})


def delivery_plan(previous, keep, value, snapshot, scope):
    # Only a newly calculated successor may supersede queued diagnostic metadata.
    retiring = previous.keys() - keep.keys()
    if not retiring:
        return None
    for key in retiring:
        changes = previous[key]['changes']
        if not any(digest(field_value(value,field,key)) != change['base']
                   for field,change in changes.items()):
            raise ValueError('No successor for deferred company: '+key)
    if set(value.get('publicationScope',{}).get('heldCompanies',[])) != keep.keys():
        raise ValueError('Inconsistent deferred release scope')
    return dict(snapshot=str(snapshot), scope=scope, ledger=digest(previous | keep),
                keep=sorted(keep), target=projection(value,retiring), candidate=digest(value))


def delivery_log(base, job):
    # Some gh builds reject Actions logs containing coloured setup commands.
    # Never print the raw stream. Keep only the two plain-text receipt fields.
    args = ['gh', 'api', base+'/jobs/'+str(int(job))+'/logs']
    try:
        raw = subprocess.check_output(args, timeout=90, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as error:
        if b'the response contains terminal escape sequences' not in (error.stderr or b''):
            raise
        raw = subprocess.check_output([*args, '--allow-escape-sequences'],
                                      timeout=90, stderr=subprocess.PIPE)
    fields = []
    for line in raw.split(b'\n'):
        if b'CLASSIFICATION_QUEUE:' in line or b'run-id:' in line:
            if any(byte < 32 or byte >= 127 for byte in line.rstrip(b'\r')):
                raise ValueError('Invalid control character in delivery evidence')
            fields.append(line.decode('ascii'))
    return '\n'.join(fields)


def verified_job(run, jobs, plan, log):
    if (run['path']!='.github/workflows/daily.yml' or run['head_branch']!='main'
            or run['status']!='completed' or run['conclusion']!='success'
            or run['event']!='workflow_dispatch' or run['display_title']!='Daily financing update'
            or not deployment(jobs)):
        raise ValueError('Expected successful Pages-only deployment')
    update, = [j for j in jobs if j['name']=='update']
    steps = {s['name']:s['conclusion'] for s in update['steps']}
    if (any(steps.get(k)!='success' for k in REQUIRED)
            or any(steps.get(k)!='skipped' for k in SKIP)):
        raise ValueError('Incomplete Pages acceptance or financing work present')
    raw = log(update['id'])
    scopes = set(re.findall(r'Z +CLASSIFICATION_QUEUE: ([0-9a-f]{64})\s*$',raw,re.M))
    sources = re.findall(r'Z +run-id: (\d+)\s*$',raw,re.M)
    if scopes!={plan['scope']} or sources!=[plan['snapshot']]:
        raise ValueError('Unrelated snapshot or queue scope')
    return update['id']


def verified_value(plan, ledger, value, read, run):
    from company_classification import public_index
    import profile_projection, profile_subsectors
    held = set(value.get('publicationScope',{}).get('heldCompanies',[]))
    retired = ledger.keys()-held
    if (not retired or not held<=ledger.keys() or sorted(held)!=plan['keep']
            or digest(ledger)!=plan['ledger'] or projection(value,retired)!=plan['target']):
        raise ValueError('Ledger, held set or delivered company values changed')
    for k in held:
        for field,change in ledger[k]['changes'].items():
            if digest(field_value(value,field,k))!=change['base']:
                raise ValueError('Outstanding company baseline changed: '+k)
    site = read('company-classifications.json')
    if site['sourceHash']!=digest(value) or public_index(value['companies'])!=site['companies']:
        raise ValueError('Live classification projection mismatch')
    marker = read('company-coverage.json')
    coverage = read('publication-coverage.json')
    recent = read('recent-financing-company-audit.json')
    if (not all(x['run']==str(run) for x in (marker,coverage,recent))
            or marker.get('publicationGuard')!=1 or marker['companies']!=len(coverage['rows'])
            or not ledger.keys()<=coverage['rows'].keys() or recent['linkageErrors'] or recent['sourceRequests']):
        raise ValueError('Missing company coverage or recent financing acceptance')
    for field, module in [('profileDecisions',profile_projection),('subsectorDecisions',profile_subsectors)]:
        if module.verify_index(value.get(field,{}),read)['notConfirmed']:
            raise ValueError('Unverified live index: '+field)
    return retired


def reconcile(state, value, run, repository, get, read, log):
    plan = state[PENDING]
    base = f"repos/{repository}/actions/runs/{run['id']}"
    jobs = get(base+f"/attempts/{int(run['run_attempt'])}/jobs?per_page=100")['jobs']
    job = verified_job(run,jobs,plan,log)
    ledger = state[KEY]
    retired = verified_value(plan,ledger,value,read,run['id'])
    if unresolved({k:ledger[k] for k in retired},repository,get):
        raise ValueError('Missing exact acceptance for deferred companies')
    keep = {k:ledger[k] for k in plan['keep']}
    receipt = dict(release=run['id'], attempt=run['run_attempt'], job=job,
                   snapshot=plan['snapshot'],scope=plan['scope'],sourceHash=digest(value),
                   candidate=plan['candidate'],removed=sorted(retired),remaining=len(keep))
    result = dict(state,lastClassificationDelivery=receipt)
    del result[PENDING]
    if keep:
        result[KEY]=keep
    else:
        del result[KEY]
    return result


def fetch(name, tag):
    req=Request(SITE+'records/'+name+'?classification-confirm='+tag,
                headers={'Cache-Control':'no-cache'})
    with urlopen(req,timeout=35) as stream:
        return json.load(stream)


def finish_delivery(directory, repository, get, delivered, *, timeout=300, pause=time.sleep):
    """Stay in the serial publisher until Pages has completed its independent checks."""
    path = Path(directory) / 'classification-state.json'
    plan = load(path).get(PENDING)
    if not plan:
        return None
    if (delivered.get('status') != 'published' or not plan.get('candidate')
            or plan['candidate'] != delivered.get('confirmedSourceHash')
            or plan['snapshot'] != delivered.get('snapshotRun')
            or plan['scope'] != delivered.get('historyScope')):
        raise ValueError('Unrelated deferred delivery')
    rid = fetch('company-coverage.json', os.environ['GITHUB_RUN_ID'])['run']
    if not re.fullmatch('[1-9][0-9]*',rid):
        raise ValueError('Invalid deployment ID')
    deadline = time.monotonic() + timeout
    while True:
        run = get(f'repos/{repository}/actions/runs/{rid}')
        if run['status'] == 'completed':
            if run['conclusion'] != 'success':
                raise ValueError('Pages acceptance failed; deferred checkpoint retained')
            break
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('Pages acceptance pending; retained for recovery')
        pause(min(12, left))
    # Never retry a write. Re-read live markers, job logs, exact dependencies
    # and both branch tips in the same verifier used by the callback.
    receipt = recover(directory, repository, get, rid)
    if not receipt:
        raise ValueError('Pages changed before classification confirmation')
    return receipt


def recover(directory, repository, get, release=''):
    from classification_checkpoint import checkpoint, git, remote_ref, BRANCH, FILENAME
    from classification_worker import atomic_json
    path=Path(directory)/FILENAME
    if not path.exists():
        return
    raw=path.read_bytes()
    state=json.loads(raw)
    if not state.get(PENDING):
        print('No deferred delivery awaiting confirmation')
        return
    marker=fetch('company-coverage.json',os.environ['GITHUB_RUN_ID'])
    rid=marker['run']
    if not re.fullmatch('[1-9][0-9]+',rid):
        raise ValueError('Invalid deployment ID')
    if release and rid!=release:
        print('Superseded callback, kept all records')
        return
    base=f'repos/{repository}/actions'
    run=get(base+'/runs/'+rid)
    if run['status']!='completed' or run['conclusion']!='success':
        print('Deployment not accepted, kept all records')
        return
    value=load(Path('company-classifications.json'))
    if (str(run['id'])!=rid or not re.fullmatch('[a-f0-9]{40}',run['head_sha']) or
            json.loads(subprocess.check_output(['git','show',run['head_sha']+':company-classifications.json']))!=value):
        raise ValueError('Deployment and main classifications differ')
    def log(job):
        return delivery_log(base,job)
    verified=reconcile(state,value,run,repository,get,lru_cache(None)(lambda name:fetch(name,rid)),log)
    from main_scope import compatible
    if (fetch('company-coverage.json',rid+'-final')!=marker or path.read_bytes()!=raw or
            remote_ref(directory,'refs/heads/'+BRANCH)!=git(directory,'rev-parse','HEAD').stdout.strip() or
            not compatible(Path('.'), git('.','rev-parse','HEAD').stdout.strip(),
                           get('repos/'+repository+'/commits/main')['sha'], 'classification')):
        raise ValueError('State changed during confirmation')
    atomic_json(path,verified)
    checkpoint(directory)
    print('Verified deferred delivery', json.dumps(verified['lastClassificationDelivery']))
    return verified['lastClassificationDelivery']


if __name__=='__main__':
    from classification_publish import api
    recover(os.environ['CLASSIFICATION_STATE_DIR'], os.environ['GITHUB_REPOSITORY'], api,
            os.getenv('ACCEPTED_PAGE',''))
