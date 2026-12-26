"""Local acknowledgements of offline fixes. Never certify a production release."""
import datetime as dt
import fcntl
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import re
import subprocess

import page_recovery as pages
import recovery_receipts as receipts
import source_followup as followup

PRE = '.github/workflows/history-finance-preflight.yml'
REPLAY = 'Replay against read-only D1 snapshot and verify projections'
COMBINED = 'Replay new funds, LP links and the combined queue'
GATE = '发布前赛道或公司资料检查未通过'
CLASS_ERROR = '运行失败或超时 company-classification.yml'
READ_ERRORS = (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, StopIteration, AttributeError, IndexError)


def manifest(directory):
    """Only explicitly reviewed attempts. A missing or malformed entry cannot mute an alarm."""
    try:
        raw = json.loads((directory/'verified-fixes.json').read_bytes())
    except FileNotFoundError:
        return {}
    return checked(directory,raw)


def checked(directory,raw):
    if raw.get('schema') != 1 or not raw['fixes']:
        raise ValueError('invalid repair manifest')
    items = {}
    for row in raw['fixes']:
        if (not re.fullmatch('[a-f0-9]{40}',row['commit'])
                or not re.fullmatch('[a-f0-9]{64}',row['proof'])
                or not row['attempts'] or dt.datetime.fromisoformat(row['merged']).tzinfo is None):
            raise ValueError('invalid repair proof')
        data=(directory/('repair-'+row['proof']+'.json')).read_bytes()
        proof=json.loads(data)
        if (hashlib.sha256(data).hexdigest()!=row['proof'] or proof['commit']!=row['commit']
                or proof['attempts']!=row['attempts'] or proof['merged']!=row['merged']
                or not isinstance(proof['inputs'],dict) or not proof['inputs']
                or not all(re.fullmatch('[a-f0-9]{64}',v) for v in proof['inputs'].values())
                or type(proof['tests'])!=int or proof['tests']<1):
            raise ValueError('unbound repair proof')
        for old in row['attempts']:
            key = old['attempt']
            if (not re.fullmatch('[1-9][0-9]*-[1-9][0-9]*',key) or key in items
                    or old['path'] not in (PRE, receipts.DAILY, receipts.CLASS)
                    or not re.fullmatch('[a-f0-9]{40}',old['head']) or old['head']==row['commit']):
                raise ValueError('invalid repair attempt')
            items[key] = dict(path=old['path'],head=old['head'],commit=row['commit'],merged=row['merged'])
    return items


def register(directory, proof_file, inputs):
    """After main readback only. Register immutable, locally verified evidence under the routine lock."""
    data=proof_file.read_bytes()
    proof=json.loads(data)
    root=inputs.resolve(strict=True)
    for name,digest in proof['inputs'].items():
        path=(root/name).resolve(strict=True)
        if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError('offline receipt mismatch')
    key=hashlib.sha256(data).hexdigest()
    item={k:proof[k] for k in ('commit','merged','attempts')}
    item['proof']=key
    def replace(path,content):
        with NamedTemporaryFile(dir=directory,delete=False) as f:
            f.write(content)
        Path(f.name).replace(path)
    with (directory/'service.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path=directory/'verified-fixes.json'
        raw=json.loads(path.read_bytes()) if path.exists() else dict(schema=1,fixes=[])
        if item in raw['fixes']:
            checked(directory,raw)
            return False
        raw['fixes'].append(item)
        target=directory/('repair-'+key+'.json')
        if not target.exists():replace(target,data)
        checked(directory,raw)
        replace(path,json.dumps(raw,indent=2).encode())
        return True


def select(s, issues, fixes, incident):
    # Do not use a label, the wall clock or an ID defaulted to attempt 1.
    if not fixes:
        return dict(issues)
    result = {}
    for key,value in issues.items():
        token = incident(s,key,value)
        entry = fixes.get(token)
        if entry and str(value) in s.get('alertAttempts',{}):
            if key.startswith('运行失败或超时 '):
                flow = '.github/workflows/'+key.split(' ',1)[1]
            elif key in ('分类暂缓结果解除失败','分类保存后未验收'):
                flow = receipts.CLASS
            else:
                flow = receipts.DAILY
            if entry['path']==flow:
                continue
        result[key] = value
    return result


def validation(s,run,jobs):
    """Match positive step receipts. Guard-only, cached, and checkpoint-only runs cannot close a fix."""
    path = run['path']
    job = {receipts.CLASS:'classify',receipts.DAILY:'update',PRE:'verify'}[path]
    status,steps = jobs(run).get(job,[None,{}])
    if run['conclusion'] in ('failure','timed_out') and status in ('failure','timed_out'):
        return 'failed'
    if run['conclusion']!='success' or status!='success':
        return
    if path==PRE:
        if steps.get(REPLAY)==steps.get(COMBINED)=='success':
            return 'replay_passed'
    elif path==receipts.DAILY:
        gate=s.get('coverageGate',{})
        if (steps.get(receipts.BOUNDARY)=='success' and gate.get('key')==f"{run['id']}-{run['run_attempt']}" and gate.get('status')=='success'
                and gate.get('losses')==0 and pages.deployed(steps)
                and all(steps.get(k)=='success' for k in (pages.WIDTH,pages.COVERAGE_GATE,
                    pages.RECENT_POST,'Verify company enrichment on Pages'))):
            return 'release_passed'
    else:
        published=s.get('lastPublishedClassification',{})
        if (followup.ordinary(status,steps) and published.get('run')==run['id']
                and published.get('hash') and not s.get('classIssues')):
            return 'publication_passed'


def observe(s,runs,jobs,api,fixes):
    """Keep workflow failures and acceptance metadata intact. No synthetic successes."""
    if not fixes:return
    state=s.setdefault('repairValidation',{})
    verified={}
    for token,entry in fixes.items():
        previous=state.get(token,{})
        if previous.get('commit')!=entry['commit']:
            previous=state[token]=dict(entry,status='pending')
        if previous['status'].endswith('_passed'):continue
        for run in runs:
            if (run['path']!=entry['path'] or run.get('head_branch')!='main'
                    or run['status']!='completed' or run['conclusion'] not in ('failure','timed_out','success')
                    or dt.datetime.fromisoformat(run['created_at']) < dt.datetime.fromisoformat(entry['merged'])):
                continue
            attempt=f"{run['id']}-{run['run_attempt']}"
            if previous.get('validation')==attempt:break
            try:
                status=validation(s,run,jobs)
                if not status:continue
                head=run.get('head_sha','')
                fix=entry['commit']
                if not re.fullmatch('[0-9a-f]{40}',head):continue
                if head!=fix:
                    pair=fix+'...'+head
                    if pair not in verified:
                        proof=api('compare/'+pair+'?per_page=1')
                        verified[pair]=(proof.get('status')=='ahead' and proof['merge_base_commit']['sha']==fix)
                    if not verified[pair]:continue
            except READ_ERRORS:
                # Tracking is advisory. Never defer or clear a real new failure on lookup errors.
                break
            state[token]=dict(entry,status=status,validation=attempt,validationHead=head)
            break


def linked_gates(s,runs,api):
    """A class timeout caused by its own blocked page is one alert, not two."""
    links=s.setdefault('classificationGateLinks',{})
    candidates=[r for r in runs if r['path']==receipts.CLASS and r.get('run_attempt')==1
                and r.get('head_branch')=='main' and r['conclusion']=='failure']
    if not candidates:return
    for child in runs:
        if (child['path']!=receipts.DAILY or child.get('run_attempt')!=1 or child['conclusion']!='failure'
                or not re.fullmatch('[a-f0-9]{40}',child.get('head_sha',''))):continue
        page=str(child['id'])+'-1'
        if page in links.values() or page not in s.get('jobs',{}):continue
        _,steps=s['jobs'][page].get('update',[None,{}])
        if (not pages.interface(child,steps) or steps.get(receipts.BOUNDARY)!='success'
                or {k for k,v in steps.items() if v=='failure'}!={pages.COVERAGE_GATE}
                or steps.get(pages.UPLOAD)!='skipped'):continue
        parents=[r for r in candidates if r['created_at']<child['created_at']
                 and child['updated_at']<=r['updated_at']]
        if len(parents)!=1:continue
        parent=parents[0]
        key=str(parent['id'])+'-1'
        if key in links or key not in s.get('jobs',{}):continue
        _,batch=s['jobs'][key].get('classify',[None,{}])
        if (batch.get(followup.BATCH)!='success' or batch.get('Retain exact run results')!='success'
                or {k for k,v in batch.items() if v=='failure'}!={followup.PUBLISH}):continue
        try:
            commit=api('commits/'+child['head_sha'])
            if (commit['sha']==child['head_sha']
                    and commit['commit']['message'].strip().splitlines()==[
                        'Update source-checked company classifications [skip ci]', '', 'Run: '+str(parent['id'])]
                    and [x['filename'] for x in commit['files']]==['company-classifications.json']):
                links[key]=page
        except READ_ERRORS:
            continue
    while len(links)>96:del links[next(iter(links))]
