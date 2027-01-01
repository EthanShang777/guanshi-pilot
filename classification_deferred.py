"""Persist only deferred company changes and release them after exact history receipts."""
from copy import deepcopy
import base64
import json
from pathlib import Path
import os

from classification_scope import MAPS, refresh_coverage
from history_queue import BRANCH, digest

KEY='deferredPublication'


def active_ledger(directory=None):
    directory=directory or os.getenv('CLASSIFICATION_STATE_DIR')
    if not directory:
        return {}
    path=Path(directory)/'classification-state.json'
    return json.loads(path.read_bytes()).get(KEY,{})


def version_key(dep):
    return dep['entry']+'-'+dep['version']


def merge_dependencies(*sources):
    result={}
    for source in sources:
        for cid,deps in source.items():
            existing={version_key(d):d for d in result.get(cid,[])}
            existing.update({version_key(d):d for d in deps})
            result[cid]=[existing[k] for k in sorted(existing)]
    return result


def unresolved(ledger,repository,get):
    """Absence from ready is insufficient; consume only exact accepted receipts."""
    if not ledger:
        return {}
    tree=get(f'repos/{repository}/git/trees/{BRANCH}?recursive=1')
    if tree['truncated']:
        raise ValueError('Incomplete history receipts')
    receipts={x['path']:x['sha'] for x in tree['tree'] if x['path'].startswith('receipts/')}
    checked={}
    batches={}
    outstanding={}
    for cid,record in ledger.items():
        waiting=[]
        if not record['dependencies']:
            raise ValueError('Deferred company without exact history dependency')
        for dep in record['dependencies']:
            key=version_key(dep)
            if batches.setdefault(key,dep['batches'])!=dep['batches'] or not dep['batches']:
                raise ValueError('Conflicting history receipt batches')
            if key not in checked:
                sha=receipts.get('receipts/'+key+'.json')
                checked[key]=False
                if sha:
                    raw=get(f'repos/{repository}/git/blobs/{sha}')
                    receipt=json.loads(base64.b64decode(raw['content']))
                    if (receipt.get('status')!='accepted' or receipt.get('entry')!=dep['entry']
                            or receipt.get('version')!=dep['version'] or receipt.get('batches')!=dep['batches']
                            or not receipt.get('run') or not receipt.get('acceptedAt')):
                        raise ValueError('Invalid exact history receipt')
                    checked[key]=True
            if not checked[key]:
                waiting.append(dep)
        if waiting:
            outstanding[cid]=waiting
    return outstanding


def field_value(value,field,cid):
    mapping=value.get(field,{})
    return {'present':cid in mapping,'value':mapping.get(cid)}


# The full replay 53098650462 lost two published introductions and one
# company path. Only defer the same product-only proposals. An accepted
# history receipt is not evidence that a product change is publishable.
_BLOCKED_PRODUCTS = {
    "00c2ecf595c2efe8417cbc2f": "e25dae173da9ff405c0be8b3453790ef35e2b9828d3f60da468aa61e2677cd7d",
    "a75628bc9d6d12bf6e6e3a0e": "374053d27e441c65397e17ec71d0103c5c6c0c0f2b01e1bc8e9be2fa630ffe4c",
    "d8362a6fefe1376a86e9d62b": "9a2181fbad0e32802eb06c1c6430afa1e69325628a0fce544908bc57b41b5baf"
}


def unchanged_losses(ledger, old, candidate):
    """Retain exact dependencies without blocking a new proposal or evidence."""
    retain = {}
    for key in _BLOCKED_PRODUCTS.keys() & ledger.keys():
        item = ledger[key]
        if digest(item) != _BLOCKED_PRODUCTS[key]:
            continue
        change = item['changes']['companies']
        if digest(field_value(old, 'companies', key)) != change['base']:
            raise ValueError('Changed deferred baseline: '+key)
        if (field_value(candidate, 'companies', key) in (
                change['target'], field_value(old, 'companies', key))
                and all(field_value(candidate, m, key) == field_value(old, m, key)
                        for m in MAPS if m != 'companies')):
            retain[key] = item['dependencies']
    return retain


def record_deferred(partial,candidate,held,dependencies):
    ledger={}
    for cid in sorted(held):
        changes={}
        for field in MAPS:
            before=field_value(partial,field,cid)
            after=field_value(candidate,field,cid)
            if before!=after:
                changes[field]={'base':digest(before),'target':after}
        if changes:
            if not dependencies.get(cid):
                raise ValueError('Deferred change has no exact history dependency')
            ledger[cid]={'dependencies':dependencies[cid],'changes':changes}
    return ledger


def reconstruct(published,ledger):
    result=deepcopy(published)
    for cid,item in ledger.items():
        for field,change in item['changes'].items():
            if field not in MAPS:
                raise ValueError('Unknown deferred classification field')
            current=field_value(result,field,cid)
            target=change['target']
            if current==target:
                continue
            if digest(current)!=change['base']:
                raise ValueError('Deferred classification baseline changed for '+cid)
            target_map=result.setdefault(field,{})
            if target['present']:
                target_map[cid]=deepcopy(target['value'])
            else:
                target_map.pop(cid,None)
    refresh_coverage(result)
    result.pop('publicationScope',None)
    return result


def save_ledger(ledger,directory=None,*,plan=None):
    directory=directory or os.getenv('CLASSIFICATION_STATE_DIR')
    if not directory:
        if plan:
            raise ValueError('Missing durable classification worktree')
        return
    from classification_worker import atomic_json
    from classification_checkpoint import checkpoint, prepare_checkpoint
    path=Path(directory)/'classification-state.json'
    state=json.loads(path.read_bytes())
    from classification_recovery import PENDING
    if state.get(PENDING):
        raise ValueError('Earlier delivery still awaits confirmation')
    if plan:
        if plan['ledger'] != digest(ledger):
            raise ValueError('Stale classification confirmation plan')
        state[PENDING]=plan
    elif state.get(KEY,{})==ledger:
        return
    if ledger:
        state[KEY]=ledger
    else:
        state.pop(KEY,None)
    atomic_json(path,state)
    if plan:
        # The caller must publish both refs together. Neither half can stand alone.
        return prepare_checkpoint(path.parent)
    checkpoint(path.parent)


def prepare_release(directory,output,repository,get,published):
    ledger=active_ledger(directory)
    if not ledger:
        return False
    waiting=unresolved(ledger,repository,get)
    if not set(ledger)-set(waiting):
        return False
    value=reconstruct(published,ledger)
    output.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n')
    return True

def accepted_trigger(repository,run,flow,get):
    if not run or not run.isdigit():
        return False
    paths={'Daily financing update':'.github/workflows/daily.yml',
           'Read-only historical verification':'.github/workflows/history-recheck.yml'}
    if flow not in paths:
        return False
    base=f'repos/{repository}/actions/runs/{run}'
    source=get(base)
    if (source['path']!=paths[flow] or source['head_branch']!='main'
            or source['status']!='completed' or source['conclusion']!='success'):
        return False
    job_name,step_name=('update','Acknowledge verified history versions') if flow=='Daily financing update' else (
        'acknowledge','Archive verified original payload and acknowledge exact versions')
    jobs=get(base+'/jobs?per_page=100')['jobs']
    if flow=='Daily financing update' and source.get('display_title')=='Daily financing update':
        # Manual Pages refreshes share this title. Only a proven read-only
        # continuation with actual historical acknowledgment releases holds.
        from release_order import deployment
        if (source.get('event')!='workflow_dispatch' or source.get('run_attempt')!=1
                or not deployment(jobs)):
            return False
        update,=[j for j in jobs if j['name']=='update']
        steps={s['name']:s['conclusion'] for s in update['steps']}
        return all(steps.get(k)=='success' for k in (
            'Verify saved ledger and original pending history',
            'Verify previously synchronized history without writes',
            'Read back frozen history from D1 and Pages','Read back frozen history in Chrome',
            'Verify company enrichment on Pages','Verify recent company financing receipt on Pages',
            'Verify the deployed website at three widths',step_name)) and all(
            steps.get(k)=='skipped' for k in ('Fetch ChinaVenture and supplemental disclosures',
            'Sync changed disclosures to financing master','Sync reviewed historical financing batches'))
    return any(job['name']==job_name and job['conclusion']=='success'
               and any(step['name']==step_name and step['conclusion']=='success' for step in job['steps'])
               for job in jobs)


if __name__=='__main__':
    import sys
    from classification_publish import api
    if sys.argv[1:]==['check-trigger']:
        eligible=accepted_trigger(os.environ['GITHUB_REPOSITORY'],os.environ.get('SOURCE_RUN',''),os.environ.get('SOURCE_FLOW',''),api)
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('deliver='+str(eligible).lower(),file=out)
        sys.exit(0)
    folder=Path(os.environ['RUNNER_TEMP'])/'company-classification'
    folder.mkdir(parents=True,exist_ok=True)
    result=prepare_release(os.environ['CLASSIFICATION_STATE_DIR'],folder/'company-classifications.json',
                           os.environ['GITHUB_REPOSITORY'],api,json.loads(Path('company-classifications.json').read_bytes()))
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('eligible='+str(result).lower(),file=out)
