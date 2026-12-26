"""One explicitly enabled Pages request per failed daily. No ingestion or queue ack."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import history_queue as queue
import issuer_acceptance as acceptance
from issuer_quarantine import digest
import issuer_snapshot as snapshot
from ledger_resume import require
import publication_guard as guard
import safe_batch
import synced_recovery as sr

PLAN = 'synced-recovery.json'
PROOF = 'issuer-proof.json'
RESULT = 'issuer-result.json'


def enabled(env):
    return all(env.get(key)=='true' for key in
               ('GITHUB_ACTIONS','RECOVERY_ENABLED','ISSUER_SNAPSHOTS','ISSUER_PUBLICATION'))


def boundary(env, receiver):
    workflow = sr.DAILY if receiver else sr.WORKFLOW
    require(enabled(env) and env['GITHUB_REPOSITORY']==sr.REPO
            and env['GITHUB_REF']=='refs/heads/main' and env['GITHUB_RUN_ATTEMPT']=='1'
            and env['GITHUB_WORKFLOW_REF']==f'{sr.REPO}/{workflow}@refs/heads/main'
            and env['GITHUB_EVENT_NAME']==('workflow_dispatch' if receiver else 'schedule')
            and re.fullmatch('[1-9][0-9]*',env['GITHUB_RUN_ID'])
            and re.fullmatch('[a-f0-9]{40}',env['GITHUB_SHA']),
            'Invalid issuer publication context')
    if receiver:
        inputs = json.loads(env['INPUTS'])
        require(env['GITHUB_ACTOR']=='github-actions[bot]' and isinstance(inputs,dict)
                and isinstance(inputs.get('issuer_batch_run'),str)
                and re.fullmatch('[1-9][0-9]*',inputs['issuer_batch_run'])
                and all(v is False or v=='' for k,v in inputs.items() if k!='issuer_batch_run'),
                'Expected isolated issuer dispatch')
        return int(inputs['issuer_batch_run'])


def current(env,source,receiver):
    run = sr.latest(datetime.now(timezone.utc),exclude=int(env['GITHUB_RUN_ID']) if receiver else None)
    require(run and run['id']==source and sr.api('commits/main')['sha']==env['GITHUB_SHA']
            and queue.git('rev-parse','HEAD')==env['GITHUB_SHA'],'Superseded publication')
    return run


def offer(env,run,report):
    """Share the existing reservation with ordinary recovery, never the same payload."""
    boundary(env,False)
    source = run['id']
    tmp = Path(env['RUNNER_TEMP'])
    receipt = queue.load(tmp/'issuer-recovery'/'batches'/str(source)/'receipt.json')
    require(receipt['binding']['report']==digest(report) and receipt['binding']['head']==env['GITHUB_SHA']
            and receipt['binding']['source']==str(source) and receipt['updated']
            and receipt['held'] and not set(receipt['held']).intersection(receipt['updated'])
            and sr.reservation(source),'Unbound or duplicate batch')
    record = dict(kind='issuer',owner=int(env['GITHUB_RUN_ID']),source=source,head=env['GITHUB_SHA'],
                  batch=int(receipt['run']),receipt=digest(receipt))
    queue.save(tmp/PLAN,record)
    with Path(env['GITHUB_OUTPUT']).open('a') as out:
        print('issuer='+str(source),file=out)


def reservation(env,source,folder,receiver):
    name = f'synced-recovery-{source}-1'
    data = sr.api('actions/artifacts?name='+name)
    require(data['total_count']==len(data['artifacts'])==1,'Missing or duplicate reservation')
    item, = data['artifacts']
    owner = item['workflow_run']['id']
    require(item['name']==name and not item['expired'] and type(owner) is int and owner>0,
            'Invalid reservation')
    if receiver:
        job = sr.api(f'actions/runs/{owner}')
        require(job['id']==owner and job['path']==sr.WORKFLOW and job['head_branch']=='main'
                and job['head_repository']['full_name']==sr.REPO and job['head_sha']==env['GITHUB_SHA']
                and job['event']=='schedule' and job['run_attempt']==1
                and job['status']=='completed' and job['conclusion']=='success','Invalid coordinator')
    else:
        require(str(owner)==env['GITHUB_RUN_ID'],'Reservation owner changed')
    record = queue.load(sr.check_artifact(owner,name,PLAN,folder))
    require(record==dict(kind='issuer',owner=owner,source=source,head=env['GITHUB_SHA'],
                         batch=record['batch'],receipt=record['receipt'])
            and queue.valid_hash(record['receipt']) and type(record['batch']) is int
            and record['batch']>0,'Invalid issuer plan')
    return record


def dispatch_batch(source):
    require(type(source) is int and source>0,'Invalid issuer source')
    payload = dict(ref='main',inputs=dict(issuer_batch_run=str(source)))
    subprocess.run(['gh','api','--method','POST','repos/'+sr.REPO+'/actions/workflows/daily.yml/dispatches',
                    '--input','-'],input=json.dumps(payload).encode(),check=True)


def send(env):
    boundary(env,False)
    tmp = Path(env['RUNNER_TEMP'])
    path = tmp/PLAN
    saved = queue.load(path)
    source = saved['source']
    require(type(source) is int and source>0,'Invalid daily ID')
    with TemporaryDirectory(dir=tmp) as folder:
        require(saved==reservation(env,source,Path(folder),False),'Reservation changed')
    data = sr.api('actions/artifacts?name=issuer-batch-'+str(source))
    require(data['total_count']==len(data['artifacts'])==1,'Batch artifact unavailable')
    item, = data['artifacts']
    require(not item['expired'] and item['name']=='issuer-batch-'+str(source)
            and item['workflow_run']['id']==saved['batch'],'Wrong staged archive')
    current(env,source,False)
    # Consume before the single POST. An ambiguous response cannot trigger another send.
    path.rename(path.with_suffix('.consumed'))
    dispatch_batch(source)


def rebuild(env,run,plan,folder):
    source = run['id']
    report = sr.blocked_report(run,folder)
    require(report['run']==str(source) and report.get('batchInputs'),'Missing issuer evidence')
    scope = sr.verified_inputs(source,folder,issuer_only=True)
    pin = snapshot.restore_inputs(env,run,report,folder,sr.api,sr.check_artifact,guard.live)
    require(queue.valid_hash(pin),'Inputs missing or expired')
    owner = snapshot.previous(source,sr.api,sr.WORKFLOW,sr.REPO)
    require(owner==plan['batch'],'Staged batch missing or superseded')
    bundle = snapshot.restore_batch(env,run,report,folder,owner,sr.check_artifact)
    receipt = queue.load(bundle/'receipt.json')
    require(digest(receipt)==plan['receipt'] and safe_batch.fingerprint(bundle/'site')==receipt['output'],
            'Staged receipt or site changed')
    inputs = folder/'restored'
    base = inputs/'published'
    site = folder/'replay'
    # Never publish the decrypted directory directly. Replay the exact failed gate,
    # obtain the approved delta from scratch and compare it to the saved decision.
    replay = safe_batch.stage(base,inputs/'candidate',site,queue.load(inputs/'company-input.json'),
                              pin,str(owner),expected_report=report)
    replay['binding'] = dict(source=str(source),sourceHead=run['head_sha'],head=env['GITHUB_SHA'],
                             report=digest(report),history=scope['history_queue_snapshot'],pin=pin)
    require(digest(replay)==plan['receipt'],'Batch no longer reproducible')
    proof = acceptance.proof(base,site,receipt,env['GITHUB_RUN_ID'])
    proof.update(plan=plan,history=scope['history_queue_snapshot'],
                 held=len(receipt['held']),updated=len(receipt['updated']))
    return site,proof,acceptance.browser_probe(site,receipt)


def prepare(env):
    source = boundary(env,True)
    tmp = Path(env['RUNNER_TEMP'])
    run = current(env,source,True)
    with TemporaryDirectory(dir=tmp) as directory:
        folder = Path(directory)
        plan = reservation(env,source,folder,True)
        site,proof,probe = rebuild(env,run,plan,folder)
        acceptance.match(proof,'before',0)
        require(current(env,source,True)==run and not (tmp/'site').exists(),'Release changed')
        queue.save(tmp/PROOF,proof)
        queue.save(tmp/'issuer-probe.json',dict(probe,run=proof['run'],proof=digest(proof)))
        site.rename(tmp/'site')


def load_proof(env):
    source = boundary(env,True)
    proof = queue.load(Path(env['RUNNER_TEMP'])/PROOF)
    require(proof['plan']['source']==source and proof['plan']['head']==env['GITHUB_SHA']
            and proof['run']==env['GITHUB_RUN_ID'],'Unbound release proof')
    return proof


def predeploy(env):
    """Inspect the actual uploaded tar, then recheck the live baseline under the serial lock."""
    proof = load_proof(env)
    source = proof['plan']['source']
    tmp = Path(env['RUNNER_TEMP'])
    with TemporaryDirectory(dir=tmp) as directory:
        folder = Path(directory)
        require(reservation(env,source,folder,True)==proof['plan'],'Plan changed during upload')
        archive = sr.check_artifact(int(proof['run']),'github-pages','artifact.tar',folder)
        with archive.open('rb') as stream:
            snapshot.unpack(stream,folder/'uploaded')
        require(safe_batch.fingerprint(folder/'uploaded')==proof['output'],'Wrong Pages artifact')
        require(sr.verified_inputs(source,folder,issuer_only=True)['history_queue_snapshot']==proof['history'],
                'Pending history changed')
    current(env,source,True)
    acceptance.match(proof,'before',1)
    current(env,source,True)


def verify(env):
    proof = load_proof(env)
    attempts = acceptance.readback(proof)
    tmp = Path(env['RUNNER_TEMP'])
    queue.save(tmp/'issuer-readback.json',dict(proof=digest(proof),attempts=attempts))
    queue.save(tmp/RESULT,dict(run=proof['run'],status='awaiting_browser'))


def finish(env,deployment,readback,browser):
    tmp = Path(env['RUNNER_TEMP'])
    result = dict(run=env['GITHUB_RUN_ID'],status='not_verified',deployment=deployment,
                  readback=readback,browser=browser)
    try:
        if (tmp/PROOF).exists():
            proof = load_proof(env)
            result.update(source=proof['plan']['source'],held=proof['held'],updated=proof['updated'],
                          output=proof['output'])
            if deployment==readback==browser=='success':
                data = queue.load(tmp/'issuer-readback.json')
                require(data['proof']==digest(proof),'Readback proof changed')
                require(queue.load(tmp/'issuer-browser.json')==dict(run=proof['run'],proof=digest(proof),
                            widths=[320,390,1280]),'Missing issuer browser checks')
                acceptance.check_marker(proof,'after','browser')
                result.update(status='verified',attempts=data['attempts'])
    finally:
        queue.save(tmp/RESULT,result)
    return result


if __name__=='__main__':
    env = dict(os.environ)
    os.environ.pop(snapshot.KEY,None)
    phase = sys.argv[1]
    if phase=='finish':
        result = finish(env,*sys.argv[2:])
        print('Issuer batch',result['status'])
        require(result['status']=='verified','Issuer batch not verified')
    else:
        {'send':send,'prepare':prepare,'predeploy':predeploy,'verify':verify}[phase](env)
