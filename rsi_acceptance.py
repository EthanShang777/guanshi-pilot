"""Independent, read-only audit. All new output is confined to the audit job."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zipfile

from rsi_delivery import (MARK, need, parse, digest, online, read_site, retry)
from release_order import deployment

REPO = 'EthanShang777/guanshi-pilot'
DAILY = 'daily.yml'
CLASSIFY = 'company-classification.yml'
PREPARE = 'Check and repair disposable directory shards'
CONFIRM = 'Compare deployed records with pinned candidate'


def request(route):
    return subprocess.check_output(['gh', 'api', '--method','GET','repos/'+REPO+'/actions/'+route],
                                   timeout=90)


def api(route):
    return parse(request(route))


class SourceFailure(RuntimeError):
    """A terminal upstream result must not be retried as a transient GET."""


def details(run, source):
    need(re.fullmatch('[1-9][0-9]+',run), 'invalid source ID')
    route = 'runs/'+run
    meta = api(route)
    need(str(meta['id']) == run and meta['path'] == '.github/workflows/'+source
         and meta['head_branch'] == 'main' and meta['head_repository']['full_name'] == REPO
         and meta['status'] == 'completed',
         'source not successful on main: '+run)
    jobs = api(route+'/attempts/'+str(meta['run_attempt'])+'/jobs?per_page=100')
    if meta['conclusion'] != 'success':
        failed = ['job '+str(int(j['id']))+' step '+str(int(step['number']))
                  for j in jobs['jobs'] for step in j['steps']
                  if step.get('conclusion') in ('failure','timed_out','cancelled')]
        phase = next((step['name'] for j in jobs['jobs'] for step in j.get('steps',[])
                      if step.get('conclusion')=='failure' and 'name' in step), 'unknown')
        issue = SourceFailure('Upstream '+run+' did not pass. '+', '.join(failed[:5]))
        issue.incident = dict(run=run,workflow=source,stage=phase[:120],attempt=meta['run_attempt'],
            key=digest(json.dumps([source,run,phase,meta['conclusion']],ensure_ascii=False).encode()),
            conclusion=meta['conclusion'])
        raise issue
    artifacts = api(route+'/artifacts?per_page=100')
    need(len(jobs['jobs']) == jobs['total_count'] and len(artifacts['artifacts']) == artifacts['total_count'],
         'truncated receipt list')
    return meta, jobs['jobs'], artifacts['artifacts']


def find(meta, artifacts, name):
    matches = [a for a in artifacts if a['name']==name and not a['expired']]
    need(len(matches)==1, 'missing or ambiguous artifact: '+name)
    a, = matches
    need(a['workflow_run']['id']==meta['id'] and a['workflow_run']['head_sha']==meta['head_sha']
         and a['size_in_bytes']>0 and re.fullmatch('sha256:[0-9a-f]{64}',a['digest']),
         'artifact provenance mismatch')
    return a


def files(item, allowed):
    need(0 < item['size_in_bytes'] <= 100_000_000,'artifact over budget')
    body = request('artifacts/'+str(int(item['id']))+'/zip')
    need('sha256:'+digest(body)==item['digest'],'artifact digest mismatch')
    out = {}
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for entry in z.infolist():
            name = Path(entry.filename).name
            if name not in allowed:
                continue
            need(entry.filename in (name, 'company-classification/'+name) and
                 name not in out and entry.file_size <= 32000000,'unexpected file in receipt')
            out[name] = z.read(entry)
    return out


def verify_preflight(proof, live):
    need(proof['run']==live['run'] and proof['companies']==live['companies']
         and proof['checked']>0 and proof['losses']==[] and proof['reducedTotals']=={}
         and ('financing' not in proof or proof['financing']['errors']==[]), 'coverage preflight disagrees')


def milestones(steps):
    """Do not infer a master sync or a queue acknowledgement from a deployed UI."""
    history = ('Read back frozen history from D1 and Pages','Read back frozen history in Chrome',
               'Acknowledge verified history versions')
    checks = [steps.get(k,'skipped') for k in history]
    need(checks in (['success']*3,['skipped']*3),'partial history acceptance')
    full = steps.get('Publish full D1 financing snapshot')=='success'
    return dict(build='D1 snapshot' if full else 'snapshot refresh',
                restored=steps.get('Restore current public snapshot','skipped'),
                syncStep=steps.get('Sync changed disclosures to financing master','skipped'),
                historyReadback='workflow verified' if checks[0]=='success' else 'not attested',
                coverage=steps['Check company and sector coverage before upload'],
                widths=[320,390,1280], deployed=True)


def audit_page(live):
    meta, jobs, arts = details(live['run'], DAILY)
    need(deployment(jobs), 'deployment not accepted')
    steps = {s['name']:s['conclusion'] for j in jobs if j['name']=='update' for s in j['steps']}
    required = ['Check company and sector coverage before upload','Verify company enrichment on Pages',
                'Verify recent company financing receipt on Pages','Verify official sites on Pages',
                'Verify the deployed website at three widths']
    need(all(steps.get(k)=='success' for k in required), 'incomplete Pages checks')
    attempt = str(meta['run_attempt'])
    cp = find(meta, arts, 'coverage-preflight-'+attempt)
    proof = parse(files(cp, {'coverage-preflight.json'})['coverage-preflight.json'])
    verify_preflight(proof, live)
    page = find(meta, arts, 'github-pages')
    result = dict(revision=meta['head_sha'], steps=milestones(steps), pagesArtifact=page['id'], pagesDigest=page['digest'],
                  baseline=proof['baseline'], checked=proof['checked'], losses=0,
                  verification='existing deployment checks')
    if PREPARE in steps or CONFIRM in steps:
        need(steps.get(PREPARE)==steps.get(CONFIRM)=='success','delivery steps incomplete')
        pack = find(meta, arts, 'rsi-delivery-'+attempt)
        docs = files(pack, {'prepare.json','confirm.json'})
        before, after = [parse(docs[k+'.json']) for k in ('prepare','confirm')]
        need(before['expected']==after['result']==live and before['directory']['checked']==256
             and before['attempt']==after['attempt']==attempt
             and before['revision']==after['revision']==meta['head_sha'],'deployed evidence mismatch')
        result.update(verification='pinned delivery', repaired=len(before['directory']['repaired']))
    return result


def classification(raw):
    """Recompute metrics only when both frozen inputs exist. Never patch original evidence."""
    from guanshi_efficiency import delta, activity
    info = parse(raw['publication-report.json'])
    need(info['status'] in ('published', 'checkpointed'), 'unconfirmed classification delivery')
    if info['status']=='checkpointed' or info.get('alreadyPublished'):
        return dict(status='checkpointed' if info['status']=='checkpointed' else 'already published')
    a, b = [parse(raw['efficiency-'+phase+'.json']) for phase in ('before','after')]
    need(a['run']==info['snapshotRun'] and b['sourceHash']==info['confirmedSourceHash']==info['expectedSourceHash']
         and re.fullmatch('[a-f0-9]{64}',b['sourceHash']), 'unbound classification measurement')
    if 'coverage-sample.json' in raw:
        sample=parse(raw['coverage-sample.json'])
        # During rule calibration no coverage sample is collected. A null run
        # cannot bind any IDs. Retain both full frozen release checks below.
        if sample==dict(run=None,attempted={},followup={}):
            worker=parse(raw['report.json'])
            need(worker.get('batchMode') in ('quality_calibration','rule_calibration')
                 and worker.get('selectionRun') is None and not worker.get('productFunnel')
                 and type(worker.get('attempted')) is int and 0<=worker['attempted']<=32,
                 'invalid empty calibration sample')
        else:
            need(sample['run']==a['run'],'wrong sample baseline')
    report = delta(a,b)
    need(report['degraded']==0,'grade regression')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ('coverage-sample.json','business-report.json','subsector-sample.json','report.json'):
            if name in raw:
                (root/name).write_bytes(raw[name])
        report['activity'] = activity(root,a,b,info)
    try:
        same = parse(raw.get('efficiency.json',b'null')) == report
    except ValueError:
        same = False
    # Recheck independently, using set arithmetic on the stable IDs.
    complete = lambda doc: {k for k,v in doc['rows'].items() if v==[3,3,3]}
    need(complete(a)<=complete(b) and len(complete(b))==report['complete']
         and set(report['completedIds'])==complete(b)-complete(a),'summary recheck failed')
    return dict(status='matched' if same else 'rebuilt from frozen pair', measurement=report)


def audit_class(run):
    meta, jobs, arts = details(run, CLASSIFY)
    result = []
    attempt = str(meta['run_attempt'])
    for stem in ('company-classification-', 'classification-deferred-release-'):
        name = stem+attempt
        if not any(a['name']==name for a in arts):
            continue
        item = find(meta, arts, name)
        raw = files(item, {'publication-report.json','efficiency.json','efficiency-before.json',
                           'efficiency-after.json','coverage-sample.json','business-report.json',
                           'subsector-sample.json','report.json'})
        if 'publication-report.json' in raw:
            result.append(dict(artifact=item['id'], **classification(raw)))
    published = any(s['name'] in ('Publish classifications through the current Pages snapshot',
                    'Publish released deferred classifications') and s['conclusion']=='success'
                    for j in jobs for s in j['steps'])
    need(not published or result,'missing publication report')
    return result


def observe(source='', run=''):
    if source==CLASSIFY:
        batches = audit_class(run)
        scope = 'classification' if any('measurement' in b for b in batches) else 'no new classification publication'
        return dict(scope=scope, sourceRun=run, batches=batches)
    need(source in ('',DAILY), 'unknown trigger')
    if source:
        meta, jobs, _ = details(run, source)
        if not deployment(jobs):
            attempted = any(s['name']=='Deploy published pages' and s['conclusion']!='skipped'
                            for j in jobs for s in j['steps'])
            need(not attempted,'unverified deployment')
            return dict(scope='no Pages update', sourceRun=run)
    snapshot = online()
    if run and snapshot['run']!=run:
        need(int(snapshot['run']) > int(run), 'expected publication not yet live')
        # Never award a historical deployment the current run's evidence.
        return dict(scope='superseded', sourceRun=run, liveRun=snapshot['run'])
    proof = audit_page(snapshot)
    need(parse(read_site(MARK))['run']==snapshot['run'],'changed during Actions readback')
    return dict(scope='live', live=snapshot, workflow=proof)


def follow_publication(report, current=None, sleep=time.sleep):
    """Bot dispatches may have no separate completion callback. Follow the exact run."""
    records = [b['measurement'] for b in report['batches'] if 'measurement' in b]
    if not records:
        return dict(scope='no new classification publication')
    run = max((r['run'] for r in records), key=int)
    need(re.fullmatch('[1-9][0-9]+',run),'bad linked run')
    if current and current.get('live',{}).get('run')==run:
        delivery = current
    else:
        for delay in (0,10,20,30,45,60,60):
            if delay:
                sleep(delay)
            state = api('runs/'+run)
            need(state['id']==int(run) and state['path']=='.github/workflows/'+DAILY and
                 state['head_repository']['full_name']==REPO and state['head_branch']=='main',
                 'linked run identity mismatch')
            if state['status']=='completed':
                break
        else:
            raise RuntimeError('linked Pages workflow not complete; do not redispatch')
        delivery = retry(lambda:observe(DAILY,run))['result']
    if delivery['scope']=='superseded':
        return delivery
    need(delivery['scope']=='live' and delivery['live']['run']==run,'missing linked deployment')
    for measurement in records:
        if measurement['run']==run:
            need(all(measurement[k]==delivery['live'][k] for k in ('complete','companies')),
                 'classification totals disagree with Pages')
    return dict(scope='live',run=run,verification=delivery['workflow']['verification'],
                pagesArtifact=delivery['workflow']['pagesArtifact'],fixedRecords=delivery['live']['fixedRecords'])


def latest_classification():
    # Also catch a missed callback. A failed run must not be hidden by an older success.
    rows = api('workflows/'+CLASSIFY+'/runs?branch=main&status=completed&per_page=5')['workflow_runs']
    last = next((r for r in rows if r['conclusion']!='skipped'),None)
    need(last is not None,'missing recent classification callback')
    return observe(CLASSIFY,str(last['id']))


def restore_files(stream, root, names):
    import tarfile
    remaining = set(names)
    # Never extract links or run a script from the upstream artifact.
    with tarfile.open(fileobj=stream,mode='r|*',bufsize=1024*1024) as archive:
        for member in archive:
            name = member.name.removeprefix('./')
            if name not in names:
                continue
            need(name in remaining and member.isfile() and 0 < member.size <= 32_000_000,
                 'duplicate, non-file or oversized replay input')
            remaining.remove(name)
            path = root/name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(archive.extractfile(member).read())
    need(not remaining,'incomplete replay bundle')


def drill(report):
    """Replay both production commands against the accepted Pages ZIP in an isolated runner."""
    import hashlib
    import sys
    import rsi_delivery as guard
    live = report['live']
    run = live['run']
    meta, jobs, artifacts = details(run, DAILY)
    item = find(meta, artifacts, 'github-pages')
    need(deployment(jobs) and item['id']==report['workflow']['pagesArtifact']
         and item['digest']==report['workflow']['pagesDigest'] and item['size_in_bytes']<=1_000_000_000,
         'snapshot changed or over replay budget')
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        root = folder/'public'
        archive = folder/'snapshot.zip'
        with archive.open('wb') as output:
            subprocess.run(['gh','api','--method','GET','repos/'+REPO+'/actions/artifacts/'+str(int(item['id']))+'/zip'],
                           stdout=output,check=True,timeout=140)
        with archive.open('rb') as f:
            need('sha256:'+hashlib.file_digest(f,'sha256').hexdigest()==item['digest'],'wrong Pages archive')
        names={MARK,*guard.SAMPLE,'records/company-lookup.json',
               *('delivery/directory-%d.json'%i for i in range(256))}
        with zipfile.ZipFile(archive) as z:
            need(z.namelist()==['artifact.tar'] and z.infolist()[0].file_size<=4_000_000_000,'bad Pages archive')
            with z.open('artifact.tar') as stream:
                restore_files(stream,root,names)
        # Use only the historical identity in the isolated subprocess. No token or publication permissions.
        def invoke(mode):
            env=dict(PATH=os.environ['PATH'],GITHUB_RUN_ID=run,GITHUB_SHA=meta['head_sha'],
                     GITHUB_RUN_ATTEMPT=str(meta['run_attempt']),RUNNER_TEMP=name)
            subprocess.run([sys.executable,'-B',str(Path(guard.__file__).resolve()),mode],
                           cwd=folder,env=env,check=True,timeout=300)
            return parse((folder/'rsi-delivery'/(mode+'.json')).read_bytes())
        first=invoke('prepare')
        need(first['expected']==live and first['directory']['repaired']==[],'unmodified archive disagrees')
        (root/'delivery/directory-2.json').write_text('{}')
        (root/'delivery/directory-3.json').unlink()
        second=invoke('prepare')
        need(second['directory']['repaired']==['directory-2.json','directory-3.json']
             and second['expected']==live and invoke('prepare')==first,'repair not idempotent')
        check=invoke('confirm')
        need(check['result']==live,'different live deployment')
        return dict(run=run,shards=256,injected=2,repaired=2,repeatWrites=0,compared=True,
                    mode='isolated archive replay',archiveVerified=True,artifact=item['id'],
                    archiveBytes=archive.stat().st_size,files=len(names),originalRepairs=0,
                    readRetries=len(check['retries']),routes=len(live['hashes']))


if __name__ == '__main__':
    source=os.environ.get('SOURCE_PATH','')
    run=os.environ.get('SOURCE_RUN','')
    if source:
        need(source.startswith('.github/workflows/'),'bad source')
        source=source.removeprefix('.github/workflows/')
    root=Path(os.environ['RUNNER_TEMP'])/'rsi-audit'
    root.mkdir(exist_ok=True)
    status=dict(source=source or 'inspection',sourceRun=run,revision=os.environ['GITHUB_SHA'],
                audit=os.environ['GITHUB_RUN_ID'],status='blocked')
    try:
        status.update(retry(lambda:observe(source,run)))
        if not source:
            status['lastClassification']=retry(latest_classification)
        if source==CLASSIFY or not source:
            report = status['result'] if source==CLASSIFY else status['lastClassification']['result']
            status['classificationPages']=follow_publication(report,status['result'])
        if os.environ.get('RUN_DRILL')=='true':
            status['drill']=retry(lambda:drill(status['result']))
        scope = status['result']['scope']
        status['status']='verified' if scope in ('live','classification') else 'observed only'
    except Exception as err:
        status['failure']=type(err).__name__
        if isinstance(err, SourceFailure):
            status['upstream']=str(err)
            status['incident']=err.incident
        raise
    finally:
        path=root/'result.json'
        path.write_text(json.dumps(status,ensure_ascii=False,sort_keys=True))
        need(parse(path.read_bytes())==status,'receipt reread failed')
        result=status.get('result',{})
        lines=['## Guanshi audit · '+status['status'], 'Trigger: '+status['source']+' '+run,
               'Scope: '+result.get('scope','unverified')]
        if 'upstream' in status:
            lines.append(status['upstream'])
            lines.append('Incident '+status['incident']['key'][:16]+' · no business actions replayed')
        if 'live' in result:
            live=result['live']
            steps=result['workflow']['steps']
            lines.append(steps['build']+' · sync step '+steps['syncStep']+' · history '+steps['historyReadback'])
            lines.append('Pages '+live['run']+' · '+str(live['companies'])+' companies · 5 fixed records · 0 preflight losses')
        related=status.get('lastClassification',{}).get('result',{})
        if related:
            lines.append('Latest classification '+related['sourceRun']+' · '+related['scope'])
        for batch in result.get('batches',[])+related.get('batches',[]):
            lines.append('Classification: '+batch['status'])
        if 'classificationPages' in status:
            link=status['classificationPages']
            lines.append('Linked publication · '+link['scope']+' '+link.get('run','')+' '+link.get('verification',''))
        if 'drill' in status:
            lines.append('Isolated drill: 256 checked, 2 repaired, 0 repeat writes')
        print('\n'.join(lines))
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
                print('\n\n'.join(lines),file=f)
