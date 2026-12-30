"""One fixed follow-up inside the existing serialized classification job."""
import base64
import json
import os
import sys
from pathlib import Path
from datetime import datetime
from urllib.request import urlopen
from classification_checkpoint import checkpoint
from classification_publish import api, source_hash, already_published, accepted_snapshot
from classification_review_batch import prepare, merge
from classification_worker import UTC, PublicFetcher, atomic_json, rule_version
from company_classification import public_index, classification_catalog
from record_identity import reviewed_rules
from release_order import blocked

REPO = 'EthanShang777/guanshi-pilot'
PLAN = Path('classification-reviews/49186550839.json')
LOCK = PLAN.with_suffix('.lock.json')
TAG = 'review49186550839'
# 52619203168 is the pre-detail-navigation checkpoint. Keep the fixed plan and product locks unchanged.
PREVIOUS = 'fa9ab8f248ff7393a0cc1abd'
DETAIL_NAVIGATION = '0c4b29c2529aa24abc83133f'
CURRENT = 'bc56942c6822d9a698543e85'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def identity(task):
    return source_hash({f: task['company'].get(f) for f in ('companyId','name','registeredName')})


def products(row):
    refs = {e['id']:e['url'] for e in row['evidence']}
    result = {}
    for p in row['products']:
        require(p['pathVerified'] and p['factsVerified'] and p['evidenceRefs'], p['id'])
        item = {key:p[key] for key in ('id','productName','rootId','group','direction')}
        item['urls'] = sorted({refs[r] for r in p['evidenceRefs']})
        result[p['id']] = item
    require(len(result) == len(row['products']), 'duplicate product')
    return result


def verify_history(versions, get):
    require(set(versions) == {f'{i:06}' for i in range(1655,1683)}, 'history set')
    base = f'repos/{REPO}'
    tip = get(base+'/git/refs/heads/codex/history-daily-queue')['object']['sha']
    receipts = {}
    for key, sha in versions.items():
        path = f'{base}/contents/receipts/{key}-{sha}.json?ref={tip}'
        receipt = json.loads(base64.b64decode(get(path)['content']))
        require(receipt['entry'] == key and receipt['version'] == sha and
                receipt['status'] == 'accepted' and receipt['batches'] == [int(key)]
                and receipt['acceptedAt'] and receipt['run'], key)
        receipts[key] = dict(version=sha, run=receipt['run'])
    return dict(queue=tip, receipts=receipts)


def verify_identity(key, task, signature, read):
    company = task['company']
    require(task['active'] and company['companyId'] == key, 'inactive or mismatched '+key)
    if identity(task) == signature:
        return
    # The compact industry index may omit the legal name. Only the same
    # canonical profile can supply it, and the original lock must still match.
    require(not company.get('registeredName'), 'identity changed '+key)
    row = read('company-'+key[:2]+'.json').get(key)
    require(row and not row.get('redirect') and row.get('name') == company['name']
            and row.get('registeredName'), 'missing canonical identity '+key)
    restored = dict(company, registeredName=row['registeredName'])
    require(identity({'company':restored}) == signature, 'identity changed '+key)


def validate(plan, lock, state, read):
    require(source_hash(plan) == lock['plan'] and plan['sourceRun'] == 49186550839
            and plan['targetCount'] == 157, 'unexpected fixed plan')
    ids = set(lock['companies'])
    require(len(ids) == 39 and ids == {r['id'] for r in plan['cases']}, 'company set')
    require(rule_version(classification_catalog()) == CURRENT and
            state['ruleVersion'] in (plan['ruleVersion'], PREVIOUS, DETAIL_NAVIGATION, CURRENT), 'unknown validator')
    for key in ids:
        task = state['companies'][key]
        verify_identity(key, task, lock['companies'][key]['identity'], read)
    # The same checked-in rules can already have migrated the inventory.
    # Keep each original attempt timestamp and run the complete source check.
    return dict(plan, ruleVersion=state['ruleVersion'])


def expected(value, lock):
    rows = public_index(value['companies'])
    companies = {}
    for key, spec in lock['companies'].items():
        require(products(rows[key]) == spec['products'], 'changed product or evidence '+key)
        companies[key] = dict(name=rows[key]['name'], products=list(spec['products'].values()))
    require(len(companies)==39 and sum(len(c['products']) for c in companies.values())==42, 'scope')
    return dict(sourceHash=source_hash(value), companies=companies)


def live(file):
    with urlopen('https://ethanshang777.github.io/guanshi-pilot/records/'+file+
                 '?review16='+os.environ['GITHUB_RUN_ID'],timeout=30) as response:
        return json.load(response)


def complete_review(lock,updates,receipts):
    expected_ids=set(lock['companies'])
    require(len(expected_ids)==39 and set(receipts)==expected_ids, 'fixed receipt scope')
    failed={k for k,r in receipts.items() if isinstance(r,dict) and r.get('status')=='verification_failed'}
    require(set(updates)==expected_ids-failed and all(receipts[k]=='verified' for k in updates),
            'unexpected fixed review outcome')
    return not failed


def main(mode):
    require(os.environ['GITHUB_REPOSITORY']==REPO, 'repository')
    folder = Path(os.environ['RUNNER_TEMP'])/'company-classification'
    directory = Path(os.environ['CLASSIFICATION_STATE_DIR'])
    path = directory/'classification-state.json'
    state = load(path)
    mark = state.setdefault(TAG,{})
    lock = load(LOCK)
    def save():
        atomic_json(path,state)
        checkpoint(directory)
    def select(action):
        print('Fixed review 49186550839:',action)
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('action='+action,file=out)
    if mode=='finish':
        result = load(folder/'site.json')
        require(result['passed']==39 and result['checkedProductCount']==42 and
                result['sourceHash']==mark['hash'] and
                {r['id'] for r in result['results'] if r['passed']}==set(lock['companies']), 'readback')
        mark['acceptedRun']=os.environ['GITHUB_RUN_ID']
        save()
        return
    if mark.get('acceptedRun') or (mark.get('attempts',0)>=3 and not mark.get('hash')) or mark.get('readRetries',0)>=3:
        return select('normal')
    if blocked(REPO,api):
        return select('normal')
    if not mark.get('hash'):
        plan = validate(load(PLAN),lock,state,live)
    field = 'readRetries' if mark.get('hash') else 'attempts'
    mark[field] = mark.get(field,0)+1
    save()
    history = verify_history(lock['history'], api)
    atomic_json(folder/'history.json',history)
    prior = load(Path('company-classifications.json'))
    if mark.get('hash'):
        require(source_hash(prior)==mark['hash'] and already_published(prior),
                'Checkpoint exists. Inspect publication receipt before any further write.')
        atomic_json(folder/'expected.json',expected(prior,lock))
        atomic_json(folder/'baseline.json',mark['baseline'])
        return select('read')
    baseline = live('manifest.json')
    require(live('identity.json')['version']==reviewed_rules()['version'], 'identity revision')
    updates, receipts = prepare(plan,state,prior,PublicFetcher(timeout=24,max_bytes=1600000),datetime.now(UTC))
    atomic_json(folder/'report.json',dict(reviewed=receipts,sourceRun=49186550839,
        newlyVerified=len(updates),ruleVersion=plan['ruleVersion'],validator=CURRENT,
        officialSourceCaptures={k:[f['url'] for f in v['evidence'] if f.get('sourceCaptureSha256')]
        for k,v in updates.items() if any(f.get('sourceCaptureSha256') for f in v['evidence'])}))
    if not complete_review(lock,updates,receipts):
        # No partial merge. The normal path keeps every unaccepted fixed ID protected.
        atomic_json(folder/'fixed-incomplete.json',load(folder/'report.json'))
        print('::warning::Fixed review isolated before merge. See fixed-incomplete.json')
        return select('normal')
    value=merge(state,prior,updates)
    before, after=prior['companies'],value['companies']
    require({k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)}==set(lock['companies']), 'diff')
    proof=expected(value,lock)
    require(prepare(plan,state,value,None,datetime.now(UTC))[0]=={}, 'nonempty replay')
    require(not blocked(REPO,api) and accepted_snapshot(REPO), 'release gate')
    require(live('manifest.json')==baseline, 'snapshot moved')
    atomic_json(folder/'expected.json',proof)
    atomic_json(folder/'baseline.json',baseline)
    atomic_json(folder/'company-classifications.json',value)
    mark.update(hash=proof['sourceHash'],baseline={k:baseline[k] for k in ('events','companies','institutions')},run=os.environ['GITHUB_RUN_ID'])
    save()
    select('publish')


if __name__=='__main__':
    main(sys.argv[1])
