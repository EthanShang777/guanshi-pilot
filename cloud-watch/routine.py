"""Script-only routine checks. No publishing or workflow dispatch."""
import base64, datetime as dt, json, os, re, sys, subprocess as sp, time, fcntl, hashlib
from pathlib import Path
from zoneinfo import ZoneInfo
import thread_alert as alert
import page_recovery as pages
import recovery_receipts as recovery
import source_followup as followup
import repair_watch as repairs
import daily_status
R=alert.ROOT
A=R/'alerts'
TZ=ZoneInfo('Asia/Shanghai')
REPO='EthanShang777/guanshi-pilot'
def read(p):
    return json.loads(p.read_bytes())
def save(p,d):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2))
    tmp.replace(p)
def cmd(args,cwd=R,stdin='',timeout=90,env=None):
    return sp.run(args,input=stdin,cwd=cwd,env=env,text=True,capture_output=True,check=True,timeout=timeout).stdout
def now():return dt.datetime.now(TZ)
def read_cause(exc):
    # Never retain the token, command, URL, response body or raw stderr.
    msg=str(getattr(exc,'stderr',None) or '').lower()
    status=re.search(r'\bhttp\s+(\d{3})\b',msg)
    if status:return 'http'+status[1]
    if 'tls handshake timeout' in msg:return 'tls_timeout'
    if isinstance(exc,sp.TimeoutExpired) or 'timed out' in msg or 'timeout' in msg:return 'timeout'
    if any(x in msg for x in ('reset by peer','broken pipe','http2','http/2','eof',
                               'stream error','connection closed','connection lost')):return 'transport'
    if any(x in msg for x in ('error connecting','network is','no such host','connection refused',
                               'temporary failure in name resolution','no route to host')):return 'network'
    return ''

def github_read(path, *, archive=False):
    # Retry GETs only. Fall back to HTTP/1.1 on an independent connection.
    args=['gh','api','repos/'+REPO+'/'+path]
    listing=path.partition('?')[0]=='actions/runs'
    attempts=3 if listing and not archive else 2
    for attempt in range(attempts):
        options={'env':dict(os.environ,GODEBUG='http2client=0')} if attempt and listing else {}
        try:
            if archive:
                return sp.check_output(args,timeout=120,stderr=sp.PIPE,**options)
            return cmd(args,timeout=35 if listing else 45,**options)
        except (sp.TimeoutExpired,sp.CalledProcessError) as exc:
            cause=read_cause(exc)
            if attempt+1==attempts or cause not in ('http408','http500','http502','http503',
                                                    'http504','tls_timeout','timeout','transport','network'):
                raise
            time.sleep(2*(attempt+1))
def gh(path):
    return json.loads(github_read(path))
def check_failure(exc):
    # Only fixed labels are safe to record. Never log the command or stderr.
    label=type(exc).__name__
    args=getattr(exc,'cmd',None)
    if not isinstance(args,(list,tuple)) or not args:return label
    program=Path(args[0]).name
    if program=='gh' and len(args)>2 and args[1]=='api':
        path=args[2].split('?',1)[0]
        stage=('工件下载' if path.endswith('/zip') else '工件清单' if path.endswith('/artifacts')
               else '任务步骤' if path.endswith('/jobs') else '工作流列表' if path.endswith('/runs')
               else '历史队列' if '/git/trees/' in path else '主线版本' if '/commits/' in path else 'GitHub')
        cause=read_cause(exc) if isinstance(exc,sp.CalledProcessError) else ''
        return stage+' '+(cause or label)
    if program in ('launchctl','curl'):
        return ('本机守卫' if program=='launchctl' else '线上回读')+' '+label
    return label
def dots_failure(run,steps,problems,state):
    # The Dots import shares daily.yml. A skipped downstream job is not a second failure.
    intake='Reconcile Dots disclosures and verify D1 replay'
    if steps.get(intake) not in ('success','failure'):return False
    rid=run['id']
    if problems.get('运行失败或超时 daily.yml')==rid:
        del problems['运行失败或超时 daily.yml']
    receipt=state.get('verifiedDots',{}).get(str(rid),{})
    if receipt.get('attempt')==run['run_attempt'] and receipt.get('pagesVerified') and receipt.get('release'):
        return True
    title='Dots 导入或页面发布失败'
    if steps.get(intake)=='failure':title='Dots 入库核对失败'
    elif steps.get('Publish full D1 financing snapshot')=='failure':title='Dots 入库后网站生成失败'
    elif steps.get('Read back Dots records from Pages')=='failure':title='Dots 线上回读失败'
    elif steps.get('Verify the deployed website at three widths')=='failure':title='Dots 三宽度验收失败'
    problems.setdefault(title,rid)
    return True

def verdict(steps):
    ok=lambda name:steps.get(name)=='success'
    errors=[]
    if not pages.deployed(steps):errors.append('部署未完成')
    if not ok('Verify the deployed website at three widths'):errors.append('三宽度验收未通过')
    if ok('Freeze the scheduled history queue') and not ok('Precheck frozen history and stage reviewed data'):errors.append('历史预检未通过')
    hist=[steps.get(n) for n in ('Read back frozen history from D1 and Pages','Read back frozen history in Chrome','Acknowledge verified history versions')]
    if any(x in ('success','failure') for x in hist) and hist!=['success']*3:errors.append('历史验收未完成')
    return errors

def preview_stalled(s,stamp,age,uptime):
    # macOS monotonic time excludes system sleep. Confirm staleness across awake ticks.
    if age<=25:
        s.pop('previewStale',None)
        return False
    prior=s.get('previewStale',{})
    if prior.get('stamp')!=stamp or uptime<prior.get('start',0):
        s['previewStale']={'stamp':stamp,'start':uptime}
        return False
    return uptime-prior['start']>=600

def transient_guard_read(state):
    return bool(re.fullmatch(r'error:(runs|jobs)/(http50[234]|tls_timeout|timeout|network|reset|transport)',state))

def class_guard_recovered(state,run,age,jobs):
    # Only a completed, recent classify job clears a transient runs/jobs lookup.
    return bool(transient_guard_read(state) and run and run['conclusion']=='success'
                and 0<=age(run['updated_at'])<110 and followup.ordinary(*jobs(run).get('classify',[None,{}])))

def coverage_check(s, report, rid):
    numbers=('companies','matched','introduced','funds','brandCompanies','events','ambiguous')
    status=report['status']
    if (report.get('run')!=str(rid) or
        any(type(n)!=int or n<0 for n in [*(report[k] for k in numbers),*status.values()]) or
        sum(status.values())!=report['companies'] or
        report['introduced']!=status.get('terms',0)+status.get('headline',0) or
        not 0<report['introduced']<=report['matched']<=report['companies'] or
        not 0<report['brandCompanies']<=report['companies'] or not report['funds']):
        raise ValueError('coverage receipt')
    old=s.get('companyCoverage',{})
    issues={}
    if old and old.get('run')!=str(rid):
        if report['introduced']+status.get('existing',0)<old['introduced']+old['status'].get('existing',0):
            issues['公司业务资料覆盖下降']=rid
        if report['brandCompanies']<old['brandCompanies'] or report['funds']<old['funds']:
            issues['投资机构惯用名覆盖下降']=rid
        if report['ambiguous']>old['ambiguous']:
            issues['新增多重机构关系待核']=rid
    cohort=report.get('businessQueue')
    previous=old.get('businessQueue')
    if cohort:
        values=cohort['status']
        if (cohort['total']!=18474 or sum(values.values())!=18474 or
            cohort['covered']!=sum(values.get(k,0) for k in ('headline','terms','existing'))):
            raise ValueError('business coverage')
        if previous and previous['covered']>cohort['covered']:
            issues['主营原缺口已上线数量回退']=rid
    elif previous:
        issues['主营上线回执缺失']=rid
    s.update(companyCoverage=report,companyCoverageIssues=issues)
    return issues


def comparison(s,rid):
    # Same incident only for identical, complete company-level losses on the same baseline.
    try:
        attempt=s.get('alertAttempts',{}).get(str(rid),1)
        if attempt!=1:return
        doc=read(A/f'coverage-preflight-{rid}-{attempt}.json')
        if (doc['run']!=str(rid) or not doc['baseline'] or not doc['checked']
                or doc.get('financing',{}).get('errors') or not doc['losses']):return
        rows=sorted((x['id'],x['target'],sorted(x['fields']),x['before'],x['after']) for x in doc['losses'])
        return (doc['baseline'],doc['checked'],rows,doc['reducedTotals'])
    except (OSError,KeyError,TypeError,ValueError):
        return


def replaced_gate(s,failed,steps,synced):
    # The full synced release owns this precise gate only, never a classification or Dots receipt.
    if (not synced or failed['run_attempt']!=1 or not pages.interface(failed,steps)
            or steps.get(recovery.BOUNDARY)!='skipped'
            or {k for k,v in steps.items() if v=='failure'}!={pages.COVERAGE_GATE}
            or any(steps.get(k)!='skipped' for k in (pages.UPLOAD,pages.DEPLOY,pages.RETRY))):return
    old=comparison(s,failed['id'])
    if not old:return
    for source,release in synced.items():
        if (failed['updated_at']>=release['created_at'] or old!=comparison(s,source)):continue
        gate=s.get('coverageGate',{})
        if (gate.get('key')==str(release['id'])+'-1' and gate.get('baseline')==old[0]
                and gate.get('checked')==old[1] and gate.get('status')=='success' and gate.get('losses')==0):
            return release['id']


def restored_business_gate(s,failed,steps,synced):
    # The only loss was an introduction, now retained and accepted on the same
    # baseline. Close that symptom only, never certify the skipped classification.
    if (failed.get('run_attempt')!=1 or steps.get(recovery.BOUNDARY)!='success'
            or not pages.interface(failed,steps) or {k for k,v in steps.items() if v=='failure'}!={pages.COVERAGE_GATE}
            or any(steps.get(k)!='skipped' for k in (pages.UPLOAD,pages.DEPLOY,pages.RETRY))):return
    old=comparison(s,failed['id'])
    if not old or old[3]:return
    live=s.get('companyCoverage',{})
    retained=live.get('headlineReview',{}).get('retained',[])
    if not all(k==target and fields==['business'] and k in retained for k,target,fields,_,_ in old[2]):return
    for source,release in synced.items():
        rid=release['id']
        if (failed['updated_at']>=release['created_at'] or release['run_attempt']!=1 or
                int(live.get('run') or 0)<rid or old!=comparison(s,source)):continue
        try:
            doc=read(A/f'coverage-preflight-{rid}-1.json')
            if (doc['run']==str(rid) and doc['baseline']==old[0] and doc['checked']==old[1]
                    and doc['losses']==[] and not doc['reducedTotals'] and not doc['financing']['errors']):
                return rid
        except (OSError,KeyError,ValueError,TypeError):continue

def coverage_gate_receipt(s,run,steps,problems,gates=None):
    rid=run['id']
    status=steps.get(pages.COVERAGE_GATE)
    if status not in ('failure','success'):return
    if status=='failure':
        problems.setdefault('发布前赛道或公司资料检查未通过',rid)
    key=str(rid)+'-'+str(run['run_attempt'])
    receipt_path=A/('coverage-preflight-'+key+'.json')
    if s.get('coverageGate',{}).get('key')==key:return
    try:
        receipt=read(receipt_path) if receipt_path.exists() else artifact(run,'coverage-preflight-')['coverage-preflight']
        if (receipt['run']!=str(rid) or not receipt['checked'] or not receipt['baseline']
                or (status=='success' and (receipt['losses'] or receipt['reducedTotals']))):
            raise ValueError('Invalid publication comparison')
        if status=='failure' and gates is not None:
            gates[key]=daily_status.gate_reasons(receipt)
        if not receipt_path.exists():save(receipt_path,receipt)
        if status=='success':
            s['coverageGate']=dict(key=key,status=status,baseline=receipt['baseline'],
                                   checked=receipt['checked'],losses=len(receipt['losses']))
    except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,StopIteration):
        if status=='success':problems['发布前覆盖对比回执异常']=rid


def track_coverage(s,runs,jobs,problems):
    # Only the most recent real deployment matters. Do not revive an older receipt.
    for r in runs:
        if not r['path'].endswith('/daily.yml'):continue
        if not r['conclusion']:return
        _,steps=jobs(r).get('update',['skipped',{}])
        rid=r['id']
        if steps.get('Project company introductions and institution brands')=='failure':
            problems['公司介绍与机构名称生成失败']=rid
            return
        if not pages.deployed(steps):continue
        coverage_gate_receipt(s,r,steps,problems)
        if steps.get('Verify company enrichment on Pages')!='success':
            if 'companyCoverage' in s or 'Verify company enrichment on Pages' in steps:
                problems['公司介绍与机构名称未验收']=rid
            return
        if s.get('companyCoverage',{}).get('run')==str(rid):
            problems.update(s.get('companyCoverageIssues',{}))
            return
        try:
            url='https://ethanshang777.github.io/guanshi-pilot/records/company-coverage.json?v='+str(int(rid))
            report=json.loads(cmd(['/usr/bin/curl','-fsS','--max-time','16','--max-filesize','8192','--retry','1',url],timeout=40))
            updated=dict(s)
            issues=coverage_check(updated,report,rid)
            save(A/('coverage-'+str(rid)+'.json'),report)
            s.update(updated)
            problems.update(issues)
        except (OSError,sp.SubprocessError,ValueError,TypeError,KeyError,AttributeError):
            problems['公司介绍与机构名称回执异常']=rid
        return

def level_changes(previous,current,outstanding):
    def expand(report):
        paths=report['paths']
        for pair in paths:
            if len(pair)!=2 or any(len(path)!=4 or path[3] not in range(4) for path in pair):
                raise ValueError('Invalid sector path')
        if any(type(i)!=int or i<0 or i>=len(paths) for i in report['lookup'].values()):
            raise ValueError('Invalid sector index')
        return {k:paths[i] for k,i in report['lookup'].items()}
    before=expand(previous)
    after=expand(current)
    lost={}
    changed={}
    for cid in sorted(before.keys() & after.keys()):
        for index,view in enumerate(('industry','company')):
            key=view+'/'+cid
            old=before[cid][index]
            new=after[cid][index]
            required=outstanding.get(key,{}).get('before',old)
            if new[3]<required[3]:
                lost[key]=dict(before=required,after=new)
            elif old[3] and new[3] and old[0]!=new[0]:
                changed[key]=dict(before=old,after=new)
    return lost,changed


def track_levels(s,problems):
    coverage=s.get('companyCoverage',{})
    run=coverage.get('run')
    if not run:return
    baseline=A/'levels-baseline.json'
    if s.get('levelsRun')!=run:
        try:
            url='https://ethanshang777.github.io/guanshi-pilot/records/classification-levels.json?v='+str(int(run))
            data=json.loads(cmd(['curl','-fsSL','--max-time','25','--max-filesize','6000000',url],timeout=30))
            if data['run']!=run or len(data['lookup'])!=coverage['companies']:
                raise ValueError('Incomplete sector receipt')
            prior=read(baseline) if baseline.exists() else data
            lost,changed=level_changes(prior,data,prior.get('outstanding',{}))
            save(A/('level-changes-'+run+'.json'),dict(previous=prior['run'],run=run,losses=lost,rootChanges=changed))
            save(baseline,dict(data,outstanding=lost))
            s.update(levelsRun=run,levelLosses=lost)
            # Replace a legacy candidate-count alarm only after a verified readback.
            s.get('classIssues',{}).pop('赛道覆盖回退',None)
            problems.pop('赛道覆盖回退',None)
        except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,IndexError):
            problems['赛道分层回执异常']=run
    losses=s.get('levelLosses',{})
    if losses:
        ids=sorted({key.split('/')[1] for key in losses})
        signature=hashlib.sha256(json.dumps(sorted((k,v['before'][3],v['after'][3]) for k,v in losses.items())).encode()).hexdigest()[:10]
        problems['赛道覆盖回退']=f'{len(ids)}家，{signature}'


def track_recent_financing(s,runs,jobs,problems):
    """Track the verified publication receipt, independently of source attempts."""
    for run in runs:
        if not run['path'].endswith('/daily.yml'):continue
        if not run['conclusion']:return
        _,steps=jobs(run).get('update',['skipped',{}])
        rid=run['id']
        prepare='Verify and enrich recent financing company links'
        check='Verify recent company financing receipt on Pages'
        if steps.get(prepare)=='failure':
            problems['近期融资公司联动验证失败']=rid
            return
        if not pages.deployed(steps):continue
        if steps.get(check)!='success':
            if s.get('recentFinancingCoverage') or prepare in steps:
                problems['近期融资公司联动回读异常']=rid
            return
        if s.get('recentFinancingCoverage',{}).get('run')==str(rid):
            problems.update(s.get('recentFinancingIssues',{}))
            return
        try:
            url='https://ethanshang777.github.io/guanshi-pilot/records/recent-financing-company-audit.json?v='+str(int(rid))
            data=json.loads(cmd(['/usr/bin/curl','-fsS','--max-time','20','--max-filesize','1000000',url],timeout=30))
            counts=data['status']; items=data['items']
            if (data.get('run')!=str(rid) or data.get('linkageErrors')!=0
                or data['companies']!=len(items) or sum(counts.values())!=len(items)
                or data['financingEvents']!=sum(x['events'] for x in items.values())):
                raise ValueError('Recent financing receipt')
            before=s.get('recentFinancingCoverage',{}).get('items',{})
            known={'existing','verified','event-only'}
            losses={k:dict(name=v.get('name',k),before=v['status'],after=items[k]['status'])
                    for k,v in before.items() if k in items and v['status'] in known and items[k]['status'] not in known}
            outstanding=s.get('recentFinancingLosses')
            if outstanding is None and s.get('recentFinancingIssues',{}).get('近期融资公司介绍覆盖回退'):
                # Migrate the prior count-only alert using the saved publication receipts.
                outstanding={}
                baseline_run=int(s['recentFinancingCoverage']['run'])
                previous_paths=[path for path in A.glob('recent-financing-*.json')
                                if int(path.stem.rsplit('-',1)[1])<baseline_run]
                if previous_paths:
                    previous=json.loads(max(previous_paths,key=lambda path:int(path.stem.rsplit('-',1)[1])).read_text())
                    for k,v in previous['items'].items():
                        if k in before and before[k]['status'] not in known and v['status'] in known:
                            outstanding[k]=dict(name=v.get('name',k),before=v['status'])
            for k,loss in (outstanding or {}).items():
                if k in items and items[k]['status'] not in known:
                    losses.setdefault(k,dict(loss,after=items[k]['status']))
            s['recentFinancingLosses']=losses
            issues={'近期融资公司介绍覆盖回退':str(len(losses))+'家'} if losses else {}
            pairs=sorted(tuple(sorted(item['events'])) for item in data.get('duplicateCandidates',[]))
            if pairs:
                signature=hashlib.sha256(json.dumps(pairs).encode()).hexdigest()[:10]
                issues['近期跨公司融资疑似重复']=f'{len(pairs)}对，{signature}'
            s['recentFinancingCoverage']=data
            s['recentFinancingIssues']=issues
            save(A/('recent-financing-'+str(rid)+'.json'),data)
            problems.update(issues)
        except (OSError,sp.SubprocessError,ValueError,TypeError,KeyError,AttributeError):
            problems['近期融资公司联动回执异常']=rid
        return

def identity_readback(plan,rows,load):
    """Do not resolve a reviewed split just because a row or alias disappeared."""
    key=plan['company']
    for eid,expected in plan['recent'].items():
        matches=[row for row in rows if row[0]==eid]
        if len(matches)!=1:return False
        row=matches[0]
        if (row[11]!='company.html?id='+key or row[3]!=expected['date']
                or row[6]!=expected['amount'] or not set(expected['parties'])<=set(row[7])):return False
    old=plan['old']
    if load('company-'+old[:2]).get(old,{}).get('redirect')!=key:return False
    company=load('company-'+key[:2]).get(key,{})
    if company.get('registeredName')!=plan['registeredName']:return False
    events=[x[0] for x in company.get('events',[])]
    if any(events.count('deal.html?id='+eid)!=1 for eid in plan['events']):return False
    return load('primary-'+key[0]).get(key,[])[1:4]==plan['path']

def verify_pending_identity(s,report,rows,rid,load):
    plan=s.get('identityFollowup')
    if not plan or plan.get('verifiedRun'):return
    kind='工商主体分裂'
    flags=report['issues']
    if plan['event'] in flags.get(kind,[]):return
    if not identity_readback(plan,rows,load):
        flags.setdefault('归一后融资或档案不完整',[]).append(plan['event'])
        return
    plan['verifiedRun']=str(rid)


def track_financing(s,problems):
    from financing_check import audit
    rid=s.get('companyCoverage',{}).get('run')
    if not rid:return
    tables=[]
    recent=s.get('recentFinancingCoverage',{})
    links=recent.get('reviewedLinks',[]) if recent.get('run')==str(rid) else []
    version=hashlib.sha256((R/'financing_check.py').read_bytes()+json.dumps(links,sort_keys=True).encode()
                           +str([(x.parent.name,x.stat().st_mtime_ns) for x in tables]).encode()).hexdigest()[:12]
    previous=s.get('financingAudit',{})
    if previous.get('run')!=str(rid) or previous.get('tables')!=version or not isinstance(previous.get('issues'),dict):
        try:
            rows=[]
            def fetch_record(name):
                if not re.fullmatch(r'(?:search-\d{4}|company-[a-f0-9]{2}|primary-[a-f0-9])',name):
                    raise ValueError('invalid audit shard')
                url=f'https://ethanshang777.github.io/guanshi-pilot/records/{name}.json?v='+str(int(rid))
                return json.loads(cmd(['/usr/bin/curl','-fsS','--max-time','20','--max-filesize','16777216',url],timeout=24))
            for year in sorted({now().year,(now().date()-dt.timedelta(days=30)).year,2026}):
                rows.extend(fetch_record('search-'+str(year)))
            import base64
            events=json.loads(base64.b64decode(gh('contents/ledger.json?ref=main')['content']))['events']
            report=audit(rows,tables,events,reviewed_links=links)
            verify_pending_identity(s,report,rows,rid,fetch_record)
            save(A/'financing-audit.json',dict(report,run=str(rid)))
            # Only an actual, successful readback can end a financing incident.
            for name in previous.get('issues') or {}:
                if not report['issues'].get(name):
                    s.setdefault('financeResolved',{})[name]=str(rid)+'-'+version
            s['financingAudit']=dict(run=str(rid),tables=version,issues=report['issues'],
                amountReview=len(report['amountReview']),candidates=len(report['candidates']),missingPartyCount=report['missingPartyCount'])
        except (OSError,sp.SubprocessError,ValueError,TypeError,AttributeError,IndexError,KeyError):
            problems['融资历史索引读取失败']=rid
            return
    for name,keys in s['financingAudit']['issues'].items():
        problems['融资核对'+name]=str(len(keys))+'条'

def ledger_source(run,steps,state,receipts,*,recheck=None):
    """Close only the failed save whose ledger and frozen versions were accepted."""
    if (run.get('event')!='workflow_dispatch' or run.get('conclusion')!=('failure' if recheck else 'success')
            or run.get('run_attempt')!=1 or run.get('head_branch')!='main'
            or steps.get('Verify saved ledger and original pending history')!='success'
            or any(steps.get(k)!='skipped' for k in ('Fetch ChinaVenture and supplemental disclosures',
                'Sync changed disclosures to financing master','Save ledger and pages'))
            or any(steps.get(k)!='success' for k in ('Freeze the scheduled history queue',
                'Precheck frozen history and stage reviewed data','Publish full D1 financing snapshot',
                'Acknowledge verified history versions','Verify company enrichment on Pages',
                'Read back frozen history from D1 and Pages','Read back frozen history in Chrome'))
            or (steps.get('Sync reviewed historical financing batches'),
                steps.get('Verify previously synchronized history without writes','skipped'))
                not in (('success','skipped'),('skipped','success'))
            or verdict(steps)):return
    key=str(run['id'])
    verified=state.setdefault('ledgerContinuations',{})
    if key not in verified:
        head=run.get('head_sha','')
        if not re.fullmatch('[0-9a-f]{40}',head):return
        files=artifact(run,'history-daily-receipt-')
        plan=files['snapshot']
        if recheck:
            proof=artifact(recheck,'readonly-history-')
            ack=artifact(recheck,'historical-recovery-ack-')['acknowledgment']
            if (recovered(proof,set(receipts))!=run['id'] or proof['snapshot']!=plan
                    or not files.get('continuation') or proof['continuation']!=files['continuation']
                    or proof['pages-origin']!=dict(pagesRun=str(run['id']),pagesHead=head)
                    or proof['browser-scope']!=files['browser-scope']
                    or any(ack[k]!=v for k,v in proof['verification'].items())
                    or ack['browserChecks']!=proof['browser']['passed']
                    or ack['publicChecks']!=len(plan['web']) or len(ack['d1Post'])!=len(plan['checks'])):return
        else:ack=files['acknowledgment']
        extra={}
        if 'continuation' in files:
            c=files['continuation']
            source,snapshot=c['source'],c['snapshot']
            if (c['mode']!='synced_pages_only' or c['release']!=run['id'] or c['sourceAttempt']!=1
                    or type(source)!=int or not 0<source<run['id'] or not re.fullmatch('[0-9a-f]{40}',snapshot)
                    or steps.get('Verify previously synchronized history without writes')!='success'
                    or any(steps.get(k)!='success' for k in (pages.COVERAGE_GATE,pages.RECENT_POST,pages.UPLOAD))
                    or any(x.get('writes')!=0 for x in ack['d1Post'])):return
            original=gh(f'actions/runs/{source}')
            if (original['id']!=source or original['run_attempt']!=1 or original['head_branch']!='main'
                    or original['path']!=recovery.DAILY or original['conclusion']!='failure'
                    or original['display_title']!='Guanshi automatic daily'
                    or original['updated_at']>=run['created_at']):return
            result,bad=run_jobs(state,original)['update']
            if result!='failure' or not recovery.synced_block(bad):return
            ledger=base64.b64decode(gh('contents/ledger.json?ref='+head)['content'])
            if not ledger or hashlib.sha256(ledger).hexdigest()!=c['ledger']:return
            prior=artifact(original,'history-daily-receipt-')['snapshot']
            if any(prior[k]!=plan[k] for k in ('snapshot','entries','files','checks','web')):return
            extra=dict(mode=c['mode'],snapshot=snapshot)
        else:
            metadata=gh('commits?sha='+head+'&path=ledger.json&per_page=1')
            if not metadata:return
            proof=re.findall(r'^Recovered-ledger: ([0-9]+) ([0-9a-f]{40}) [0-9a-f]{64}$',
                             metadata[0]['commit']['message'],re.M)
            if len(proof)!=1:return
            source,snapshot=proof[0]
        versions={e['entry']:e['version'] for e in plan['entries']}
        if (not versions or plan['snapshot']!=snapshot or ack['snapshot']!=snapshot or ack['run']!=(recheck or run)['id']
                or ack['attempt']!=1 or not ack['d1Post'] or not all(row['final'] for row in ack['d1Post'])
                or not ack['browserChecks'] or not ack['publicChecks']):return
        if recheck:extra['recheck']=recheck['id']
        verified[key]=dict(source=int(source),versions=versions,**extra)
        while len(verified)>12:del verified[next(iter(verified))]
    item=verified[key]
    if item.get('recheck')!=(recheck or {}).get('id'):return
    if all(f'receipts/{k}-{h}.json' in receipts for k,h in item['versions'].items()):
        return item['source']


def release_issues(run,steps,latest):
    errors=verdict(steps)
    if latest:
        newer,proof=latest
        if (newer['id']!=run['id'] and newer['created_at']>run['updated_at']
                and newer['conclusion']=='success' and pages.deployed(proof)
                and proof.get(pages.WIDTH)=='success' and steps.get(pages.WIDTH)=='skipped'):
            errors=[x for x in errors if x!='三宽度验收未通过']
    return errors

def pending_receipts(s,receipts,problems):
    paths=set(receipts)
    for rid,versions in list(s.get('historyPending',{}).items()):
        missing=[key for key,h in versions.items() if f'receipts/{key}-{h}.json' not in paths]
        if not versions or missing:
            problems.setdefault('历史验收未完成',int(rid))
            continue
        s.setdefault('historyConfirmed',{})[rid]=s['historyPending'].pop(rid)
        if problems.get('历史验收未完成')==int(rid):
            problems.pop('历史验收未完成')

HISTORY_OPEN='跟进历史版本尚未完成发布验收'

def history_in_flight(t,runs):
    return any(row['path'].endswith(('/daily.yml','/history-recheck.yml'))
               and row['status']!='completed'
               and (t-dt.datetime.fromisoformat(row['created_at'])).total_seconds()<3900
               for row in runs)

def track_history_targets(t, state, tree, problems, runs=()):
    targets=state.get('historyTargets',{})
    if not targets:
        return
    paths={row['path']:row.get('sha') for row in tree}
    progress={}
    for name,target in targets.items():
        if 'receipts/'+name+'-'+target['version']+'.json' in paths:
            status='accepted'
        elif paths.get('ready/'+name+'.json')==target['blob']:
            status='pending'
        else:
            status='version-changed'
        progress[name]=status
    state['historyTargetProgress']=progress
    changed=[name for name,status in progress.items() if status=='version-changed']
    if changed:
        problems['跟进历史版本未见精确回执或原件']='、'.join(changed)
    late=[name for name,status in progress.items() if status=='pending'
          and t>=dt.datetime.fromisoformat(targets[name]['reviewAfter'])]
    history_alerts={'历史验收未完成','历史积压跨日','历史版本仍未确认','日更未启动','仅守卫通过未执行日更'}
    if late and not history_alerts.intersection(problems) and not history_in_flight(t,runs):
        problems[HISTORY_OPEN]='、'.join(late)


def historical_age(t, state, tree, load_blob=None):
    # A queue growing after the daily freeze should not inherit the age of its
    # first pending version. Cache each immutable blob's own ready timestamp.
    cache = state.get('historyReadyTimes', {})
    ready = {}
    for row in tree:
        if not row['path'].startswith('ready/') or row.get('type') != 'blob':
            continue
        sha = row['sha']
        timestamp = cache.get(sha)
        if timestamp is None:
            payload = load_blob(sha) if load_blob else json.loads(
                base64.b64decode(gh('git/blobs/'+sha)['content']))
            timestamp = payload['readyAt']
        ready[sha] = timestamp
    state['historyReadyTimes'] = ready
    ages = [(t-dt.datetime.fromisoformat(value)).total_seconds()/60 for value in ready.values()]
    return sum(age>1550 for age in ages), sum(age>1440 for age in ages)


def monitor_runs(t):
    """Preserve recent cross-day context, plus the entire Beijing monitoring day."""
    head=gh('actions/runs?branch=main&per_page=60')
    rows=head['workflow_runs']
    if len(rows)!=min(60,head['total_count']) or len({x['id'] for x in rows})!=len(rows):
        raise ValueError('incomplete recent runs')
    midnight=t.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
    # Source gates and the four-hour heartbeat can both cross Beijing midnight.
    boundary=min(midnight,t-followup.STALE-followup.CLOUD_COOLDOWN)
    if len(rows)==head['total_count'] or dt.datetime.fromisoformat(rows[-1]['created_at'])<boundary:
        return rows

    # Bound the backfill at an inclusive, fixed second so new runs cannot
    # shift page offsets. Check that the boundary and every older run arrived.
    start=boundary.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    end=rows[-1]['created_at']
    path=f'actions/runs?branch=main&created={start}..{end}&per_page=100'
    older={}
    total=None
    page=1
    while total is None or len(older)<total:
        data=gh(path+f'&page={page}')
        if total is None:total=data['total_count']
        items=data['workflow_runs']
        if data['total_count']!=total or not items or len(items)!=min(100,total-len(older)):
            raise ValueError('incomplete daily run window')
        for run in items:
            if run['id'] in older:raise ValueError('unstable daily pagination')
            older[run['id']]=run
        page+=1
    if rows[-1]['id'] not in older:raise ValueError('missing daily boundary')
    older.update({run['id']:run for run in rows})
    return sorted(older.values(),key=lambda x:(x['created_at'],x['id']),reverse=True)


def automatic_attempts(t,today,jobs,problems):
    automatic=[r for r in today if r['path'].endswith('/daily.yml')
               and r['display_title']=='Guanshi automatic daily'
               and dt.datetime.fromisoformat(r['created_at']).astimezone(TZ).hour>=8]
    if t.hour*60+t.minute>=515:
        if not automatic:
            problems['日更未启动']='请核查守卫'
        elif all(r['conclusion']=='success' for r in automatic):
            # A late cron guard can legitimately decline after a real update.
            # Missing job evidence is a read failure, never proof of a skip.
            results=[jobs(r) for r in automatic]
            if any(not j.get('update',[None])[0] or
                   (j['update'][0]=='skipped' and j.get('automatic',[None])[0]!='success')
                   for j in results):
                raise ValueError('missing automatic update job')
            if all(j['update'][0]=='skipped' for j in results):
                problems['仅守卫通过未执行日更']=automatic[0]['id']
    return automatic


def source_classification(t,s,runs,jobs):
    # Only fetch eligibility logs for unexplained gaps. Bound the cache, and
    # never store raw logs. Each rerun has a separate attempt number.
    proofs=s.setdefault('sourceEligibility',{})
    def gate(run):
        rid,attempt=int(run['id']),int(run['run_attempt'])
        key=f'{rid}-{attempt}'
        if key not in proofs:
            path=f'actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100'
            items=gh(path)['jobs']
            job,=(j for j in items if j['name']=='eligibility' and j['conclusion']=='success')
            raw=github_read('actions/jobs/'+str(int(job['id']))+'/logs',archive=True)
            proofs[key]=followup.parse_gate(raw.decode('utf-8','replace'))
            while len(proofs)>48:del proofs[next(iter(proofs))]
        return proofs[key]
    def checkpoint(run):
        from urllib.parse import urlencode
        path='commits?'+urlencode(dict(sha='codex/company-classification-state',until=run['updated_at'],per_page=1))
        item,=gh(path)
        return dt.datetime.fromisoformat(item['commit']['committer']['date'])
    repaired=s.get('acceptedScans',{})
    s['classificationActivity']=followup.activity(t,runs,jobs,repaired)
    rows=followup.evaluate(t,runs,jobs,gate,checkpoint,repaired)
    s['sourceFollowup']=rows
    return followup.issues(rows)


def run_jobs(s,r):
    cache=s.setdefault('jobs',{})
    k=str(r['id'])+'-'+str(r['run_attempt'])
    def complete(items):
        if r['path'].endswith('/daily.yml') and r['display_title']=='Guanshi automatic daily':
            if not {'automatic','update'}<=items.keys():return False
        return bool(items) and all(job[0] for job in items.values())
    if k in cache and complete(cache[k]):return cache[k]
    result={j['name']:[j['conclusion'],{x['name']:x['conclusion'] for x in j.get('steps') or []}] for j in gh('actions/runs/'+str(r['id'])+'/attempts/'+str(r['run_attempt'])+'/jobs?per_page=100')['jobs']}
    if r.get('conclusion') and complete(result):
        cache[k]=result
    return result

def page_proof(s,run):
    # Only fetch job logs for a failed refresh with a plausible successful successor.
    proofs=s.setdefault('pageProofs',{})
    key=str(run['id'])+'-'+str(run['run_attempt'])
    if key not in proofs or 'classificationScope' not in proofs[key] or (
            proofs[key].get('assetsOnly') and 'assetsVerified' not in proofs[key]) or (
            run.get('conclusion')=='failure' and 'uploaded' not in proofs[key]):
        path='actions/runs/'+str(int(run['id']))+'/attempts/'+str(int(run['run_attempt']))
        items=gh(path+'/jobs?per_page=100')['jobs']
        updates=[j for j in items if j['name']=='update' and j['conclusion']==run['conclusion']]
        if len(updates)!=1:return None
        data=github_read('actions/jobs/'+str(int(updates[0]['id']))+'/logs',archive=True)
        receipt=pages.evidence(data.decode('utf8','replace'),REPO)
        if not receipt:return None
        proofs[key]=dict(receipt,classificationScope=receipt.get('classificationScope'),uploaded=receipt.get('uploaded'),
                         assetsVerified=receipt.get('assetsVerified'))
        while len(proofs)>24:del proofs[next(iter(proofs))]
    return proofs[key]

PRIOR='Verify any prior delivery before ordinary processing'
CONFIRM='Confirm live classifications and reconcile the deferred checkpoint'

def checkpoint_log(run,job):
    path=f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
    item,=(j for j in gh(path)['jobs'] if j['name']==job)
    raw=github_read('actions/jobs/'+str(int(item['id']))+'/logs',archive=True)
    log=raw.decode('utf-8','replace')
    # Ignore fixture output before the actual classification worktree checkout.
    head,=re.finditer(r'Z HEAD is now at ([0-9a-f]{7,40}) Checkpoint automatic company classification\s*$',log,re.M)
    return head[1],log[head.end():]

def checkpoint_repair(s,failed,runs,jobs):
    """Resolve a pre-scan delivery check only. Never credit a collection."""
    if (failed.get('path')!=recovery.CLASS or failed.get('head_branch')!='main'
            or failed.get('conclusion')!='failure' or failed.get('status')!='completed'):return
    candidates=[r for r in runs if r.get('path')==recovery.CLASS and r.get('head_branch')=='main'
                and r.get('event')=='workflow_run' and r.get('conclusion')=='success'
                and r['created_at']>failed['updated_at']]
    if not candidates and f"{failed['id']}-{failed['run_attempt']}" not in s.get('checkpointRepairs',{}):return
    result,steps=jobs(failed).get('classify',[None,{}])
    if (result!='failure' or {k for k,v in steps.items() if v=='failure'}!={PRIOR}
            or steps.get('Restore durable classification state')!='success'
            or any(steps.get(k)!='skipped' for k in (followup.BATCH,followup.PUBLISH,followup.BOOTSTRAP))):return
    key=f"{failed['id']}-{failed['run_attempt']}"
    cache=s.setdefault('checkpointRepairs',{})
    if key in cache:
        proof=cache[key]
        callback=next((r for r in runs if r['id']==proof['callback']),None)
        page=next((r for r in runs if r['id']==proof['release']),None)
        if ((not callback or (callback['run_attempt']==proof['attempt'] and callback['conclusion']=='success'))
                and (not page or (page['run_attempt']==proof['releaseAttempt'] and page['conclusion']=='success'))):
            return proof['callback']
        del cache[key]
    head=None
    for run in sorted(candidates,key=lambda r:r['created_at']):
        data=jobs(run)
        status,checks=data.get('reconcile_delivery',[None,{}])
        if (status!='success' or checks.get(CONFIRM)!='success' or
                any(data.get(k,[None])[0]!='skipped' for k in ('classify','release_deferred'))):continue
        try:
            if not head:head,_=checkpoint_log(failed,'classify')
            current,tail=checkpoint_log(run,'reconcile_delivery')
            if current==head:
                raw,=re.findall(r'Z Verified deferred delivery (\{.*\})\s*$',tail,re.M)
                receipt=json.loads(raw)
            else:
                # A no-op is only meaningful with independent parent -> child verification.
                if not re.search(r'Z No deferred delivery awaiting confirmation\s*$',tail,re.M):continue
                path=A/f'checkpoint-{key}.json'
                if not path.exists():continue
                verified=read(path)
                if (not verified['parent'].startswith(head) or not verified['state'].startswith(current)
                        or verified['removed']!=len(verified['receipt']['removed'])):continue
                receipt=verified['receipt']
            if (not receipt['removed'] or receipt['candidate']!=receipt['sourceHash']
                    or not re.fullmatch('[0-9a-f]{64}',receipt['candidate'])):continue
            page=next((x for x in runs if x['id']==receipt['release']),None)
            if (not page or page['path']!=recovery.DAILY or page.get('head_branch')!='main'
                    or page['conclusion']!='success' or page['run_attempt']!=receipt['attempt']):continue
            ok,updated=jobs(page).get('update',[None,{}])
            if (ok!='success' or not pages.deployed(updated) or not pages.interface(page,updated)
                    or any(updated.get(k)!='success' for k in recovery.REQUIRED)):continue
            cache[key]=dict(callback=run['id'],attempt=run['run_attempt'],prior=head,state=current,
                            release=page['id'],releaseAttempt=page['run_attempt'],removed=len(receipt['removed']))
            while len(cache)>32:del cache[next(iter(cache))]
            return run['id']
        except (OSError,sp.SubprocessError,KeyError,TypeError,ValueError,AttributeError):continue


def cooldown_evidence(event,task,runs,s):
    # Legacy events had no run ID. Only attribute an unambiguous recent failure.
    t=dt.datetime.fromisoformat(event['time'])
    choices=[r for r in runs if r['path'].endswith('/'+task) and r.get('head_branch')=='main'
             and r['conclusion'] in ('failure','cancelled','timed_out')
             and dt.timedelta(0)<=t-dt.datetime.fromisoformat(r['updated_at'])<=dt.timedelta(minutes=110)
             and (not event.get('run') or (event['run'],event.get('attempt'))==(r['id'],r['run_attempt']))]
    result={k:event[k] for k in ('time','run','attempt','state') if k in event}
    if len(choices)==1:
        run=choices[0]
        result.update(run=run['id'],attempt=run['run_attempt'])
        callback=checkpoint_repair(s,run,runs,lambda x:run_jobs(s,x))
        if callback:result.update(state='checkpoint_recovered',callback=callback)
        elif accepted_classification_repair(s,run,runs,lambda x:run_jobs(s,x)):
            result.update(state='delivery_recovered',verifiedRelease=s['classificationRepairs'][str(run['id'])])
    return result


def contract_restored(task,event,main,runs,queue):
    """Recheck only the rejected contract. Never acknowledge a workflow failure here."""
    import support, watch, preflight_recovery as pre
    if not event or event.get('state')!='review_contract':return False
    if task=='daily.yml':
        targets=watch.daily_contract()
    elif task in support.PINS:
        targets=[('.github/workflows/'+task,support.PINS[task])]
    else:return False
    if task==pre.PRE and event.get('reason')=='main_changed':
        candidates=[r for r in runs if r['path']=='.github/workflows/'+task]
        when=dt.datetime.fromisoformat(event['time'])
        # Legacy guard records omitted the run id. Bind to the latest attempt at that time.
        prior=next((r for r in candidates if dt.datetime.fromisoformat(r['created_at'])<=when),None)
        # A green dry run does not supersede a failed enqueue.
        newest=next((r for r in candidates if r['conclusion']=='success'
                     and dt.datetime.fromisoformat(r['updated_at'])>when),None)
        appended=False
        if newest:
            successors=gh('actions/runs/'+str(newest['id'])+'/jobs?per_page=100')['jobs']
            appended=any(s['name']==pre.APPEND and s['conclusion']=='success'
                         for j in successors if j['name']=='verify' for s in j['steps'])
        if not appended:
            if (not prior or prior['id']!=event.get('run',prior['id']) or prior['run_attempt']!=1
                or prior['conclusion']!='failure' or prior['head_sha']!=event.get('originalHead',prior['head_sha'])
                or not dt.timedelta(minutes=10)<=when-dt.datetime.fromisoformat(prior['updated_at'])<=dt.timedelta(hours=12)):
                return False
            jobs=gh('actions/runs/'+str(prior['id'])+'/jobs?per_page=100')['jobs']
            if len(jobs)!=1 or jobs[0]['name']!='verify':return False
            base={'sha':event.get('originalQueue',queue)}
            return pre.contract_issue(watch.gh,REPO,main,prior,jobs[0],base) is None
    for path,digest in targets:
        data=watch.gh('api','repos/'+REPO+'/contents/'+path+'?ref='+main,
                      '-H','Accept: application/vnd.github.raw+json')
        if hashlib.sha256(data).hexdigest()!=digest:return False
    return True

def monitor(t,s):
    problems={}
    runs=monitor_runs(t)
    tree=gh('git/trees/codex/history-daily-queue?recursive=1')
    if tree['truncated']:raise ValueError('incomplete')
    ready=sorted(r['path'] for r in tree['tree'] if r['path'].startswith('ready/'))
    receipts=sorted(r['path'] for r in tree['tree'] if r['path'].startswith('receipts/'))
    if not receipts:raise ValueError('no receipts')
    confirmed={f.split('/')[1].split('-')[0] for f in receipts}
    if any(Path(x).stem in confirmed for x in ready):
        problems['已确认批号再次待发']='核对版本差异'
    s['queue']=[tree['sha'],len(ready),ready[:1],ready[-1:],receipts[-1][:15]]
    s['main']=gh('commits/main')['sha']
    log=[json.loads(l) for l in (R/'events.jsonl').read_text().splitlines()[-36:]]
    age=lambda x:(t-dt.datetime.fromisoformat(x)).total_seconds()/60
    live_events=guard_events(log,s.get('guardMode'))
    if not live_events or age(live_events[-1]['time'])>(25 if 510<=t.hour*60+t.minute<=840 else 85):problems['守卫回执中断']='需检查云端调度'

    latest={}
    for e in live_events:latest[e.get('task','daily.yml')]=e
    s['guardCooldowns']={}
    s['contractAlerts']={}
    class_event=latest.get("company-classification.yml",{})
    for task,e in latest.items():
        state=e['state']
        # Cooldown is a guard decision. The actual workflow attempt owns its alarm.
        if state in ('failed_recently','delivery_recovered'):
            if age(e['time'])<=180:
                s['guardCooldowns'][task]=cooldown_evidence(e,task,runs,s)
            continue
        if state.startswith('error:'):
            if task!='company-classification.yml' and any(r['path'].endswith('/'+task) and r['conclusion']=='success' and age(r['updated_at'])<age(e['time']) for r in runs):continue
            if task=='history-finance-preflight.yml':continue
            if age(e['time'])>180:continue
        if state=='review_contract':
            if contract_restored(task,e,s['main'],runs,tree['sha']):continue
            s['contractAlerts'][task]=e
        if state.startswith('error:') or state in ['dispatch_uncertain','review_contract','incomplete','disabled']:
            problems['守卫异常 '+task]=state
        if state=='requested' and 15<age(e['time'])<180 and not any(r['path'].endswith('/'+task) and age(r['created_at'])<=age(e['time'])+1 for r in runs):
            problems['补唤醒无回执 '+task]='核对Actions'
    cache=s.setdefault('jobs',{})
    def jobs(r):return run_jobs(s,r)
    useful=[r for r in runs if r['conclusion'] not in ['skipped','cancelled']]
    latest={}
    s['guardOnlyDaily']=[]
    for r in useful:
        name=r['path'].split('/')[-1]
        if name=='daily.yml' and r['conclusion']=='success' and jobs(r).get('update',[None])[0]=='skipped':
            s['guardOnlyDaily'].append(r['id'])
            continue
        if name == 'history-recheck.yml' and r['conclusion']=='success':
            steps=jobs(r).get('verify',[None,{}])[1]
            if steps.get('Select eligible original failure and current Pages artifact')=='success' and steps.get('Check original Chrome scope')=='skipped':
                continue
        if name in ('daily.yml','history-source-worker.yml','company-classification.yml','history-finance-preflight.yml','history-recheck.yml'):
            latest.setdefault(name,r)
    def bootstrap_only(x):
        return (x.get('event')=='workflow_dispatch' and x['conclusion']=='success' and
                jobs(x).get('classify',[None,{}])[1].get('Bootstrap company business evidence')=='success')
    # Keep raw GitHub outcomes; count work only after independent proof of the exact delivery.
    repaired=s['acceptedScans']=[]
    for failed in useful:
        if failed['path']!=recovery.CLASS or failed['conclusion']!='failure':continue
        item=recovery.load(A,failed)
        if item and item.get('mode')=='saved_batch' and accepted_classification_repair(s,failed,runs,jobs):
            repaired.append(failed['id'])
    def actual_class(x):
        if x['id'] in repaired:return True
        return (x['path'].endswith('/company-classification.yml') and
                (x['conclusion'] is None or (x['conclusion']=='success' and
                 followup.ordinary(*jobs(x).get('classify',[None,{}])))))
    latest.pop('company-classification.yml',None)
    for x in useful:
        if (x['path']==recovery.CLASS and x['conclusion']=='failure'
                and recovery.delivery_only(jobs(x))):
            # track_deferred_delivery owns this alarm, never replace the last real batch.
            continue
        if checkpoint_repair(s,x,runs,jobs):continue
        if x['path'].endswith('/company-classification.yml') and (x['conclusion'] in ('failure','timed_out') or actual_class(x)):
            latest['company-classification.yml']=x
            break
    name='company-classification.yml'
    key='守卫异常 '+name
    state=problems.get(key,'')
    classified=latest.get(name)
    newer_success=state.startswith('error:') and classified and (
        classified['conclusion']=='success' and age(classified['updated_at'])<age(class_event['time']))
    if newer_success or class_guard_recovered(state,classified,age,jobs):
        problems.pop(key)
    s['latest']={k:[v['id'],v['status'],v['conclusion']] for k,v in latest.items()}
    for name,r in latest.items():
        if name=='company-classification.yml' and r['id'] in repaired:continue
        if r['conclusion'] in ('failure','timed_out') or (not r['conclusion'] and age(r['created_at'])>65):
            problems['运行失败或超时 '+name]=r['id']
    for name in ['history-source-worker.yml','company-classification.yml']:
        last=latest.get(name)
        if not last or ((last['conclusion']=='success' or last['id'] in repaired) and age(last['updated_at'])>240):
            problems['长时间未运行 '+name]='超过四小时'
    same=lambda r:dt.datetime.fromisoformat(r['created_at']).astimezone(TZ).date()==t.date()
    today=[r for r in useful if same(r)]
    if t.hour>=7 and t.hour*60+t.minute>=440 and not any(r['path'].endswith('/history-finance-preflight.yml') for r in today):problems['早间预检缺失']='未见有效运行'
    automatic=automatic_attempts(t,today,jobs,problems)
    gates={}
    deployed=False
    seen_site=False
    releases=[]
    newest_deployment=None
    accepted_post={}
    for release in today:
        if (release['path']!=recovery.DAILY or release['conclusion']!='failure'
                or release['run_attempt']!=1):continue
        bad=jobs(release).get('update',[None,{}])[1]
        if bad.get('Verify previously synchronized history without writes')!='success':continue
        for verify in today:
            if (verify['path']!='.github/workflows/history-recheck.yml' or verify['run_attempt']!=1
                    or verify['conclusion']!='success' or verify['head_branch']!='main'
                    or verify['created_at']<=release['updated_at']):continue
            evidence=recovery.rechecked(bad,jobs(verify))
            if not evidence:continue
            try:source=ledger_source(release,evidence,s,receipts,recheck=verify)
            except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,StopIteration):source=None
            if source:
                accepted_post[release['id']]=(source,evidence)
                break
    def accepted_jobs(run):
        raw=jobs(run)
        pair=accepted_post.get(run['id'])
        return raw if not pair else raw | {'update':[raw['update'][0],pair[1]]}
    resumed=set()
    synced={}
    for r in today:
        if not r['path'].endswith('/daily.yml') or not r['conclusion']:continue
        result,steps=jobs(r).get('update',['skipped',{}])
        if result=='skipped':continue
        if r['id'] in accepted_post:
            original,checks=accepted_post[r['id']]
            resumed.add(original)
            synced[original]=r
            coverage_gate_receipt(s,r,checks,problems)
            seen_site=True
            if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
            continue
        if steps.get('Verify saved ledger and original pending history')=='success' and result=='success':
            try:original=ledger_source(r,steps,s,receipts)
            except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,StopIteration):original=None
            if original:
                resumed.add(original)
                if s['ledgerContinuations'][str(r['id'])].get('mode')=='synced_pages_only':
                    synced[original]=r
                    coverage_gate_receipt(s,r,steps,problems)
            else:problems['账本续办回执待核']=r['id']
        if r['id'] in synced and r in automatic and recovery.synced_block(steps):
            deployed=True
            if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
            continue
        if (r['id'] in resumed and r in automatic and steps.get('Save ledger and pages')=='failure'
                and steps.get('Sync changed disclosures to financing master')=='success'
                and steps.get('Sync reviewed historical financing batches')=='skipped'):
            deployed=True
            if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
            continue
        if (resumed and steps.get('Verify saved ledger and original pending history')=='success'
                and steps.get('Sync reviewed historical financing batches')=='success'
                and steps.get(pages.COVERAGE_GATE)=='failure' and not pages.deployed(steps)):
            # Only supersede a blocked build with the identical released queue and ledger.
            try:
                older=s.setdefault('blockedLedgerSnapshots',{})
                if str(r['id']) not in older:
                    failed_plan=artifact(r,'history-daily-receipt-')['snapshot']
                    older[str(r['id'])]={e['entry']:e['version'] for e in failed_plan['entries']}
                if any(v['source'] in resumed and v['versions']==older[str(r['id'])]
                       for v in s['ledgerContinuations'].values()):
                    if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
                    continue
            except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,StopIteration):pass
        if newest_deployment is None and pages.deployed(steps):
            newest_deployment=(r,steps)
        blocked=steps.get(pages.COVERAGE_GATE)=='failure'
        if result=='failure' and not blocked and dots_failure(r,steps,problems,s):continue
        if result=='success' and pages.interface(r,steps):
            releases.append((r,steps))
        if result=='failure' and pages.interface(r,steps):
            replacement=replaced_gate(s,r,steps,synced)
            if not replacement and blocked:replacement=restored_business_gate(s,r,steps,synced)
            if replacement:
                closed=s.setdefault('coveredByRelease',{})
                closed[str(r['id'])]=replacement
                while len(closed)>32:del closed[next(iter(closed))]
                continue
            try:receipt=pages.replacement(r,steps,releases,lambda x:page_proof(s,x))
            except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError):receipt=None
            if receipt:
                proofs=s.setdefault('verifiedPages',{})
                proofs[str(r['id'])]=receipt
                while len(proofs)>24:del proofs[next(iter(proofs))]
                continue
            if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
            if blocked:coverage_gate_receipt(s,r,steps,problems)
            else:problems.setdefault('页面刷新失败',r['id'])
            continue
        if blocked:
            if problems.get('运行失败或超时 daily.yml')==r['id']:problems.pop('运行失败或超时 daily.yml')
            coverage_gate_receipt(s,r,steps,problems,gates)
            continue
        # A skipped downstream UI check is not a second incident.
        history_only={k for k,v in steps.items() if v=='failure'}=={'Read back frozen history from D1 and Pages'}
        if history_only and problems.get('运行失败或超时 daily.yml')==r['id']:
            problems.pop('运行失败或超时 daily.yml')
        if result=='failure' and not history_only and r['id']!=s.get('recovered'):
            problems.setdefault('日更或页面任务失败',r['id'])
        if r in automatic:deployed=True
        for issue in release_issues(r,steps,newest_deployment):
            problems.setdefault(issue,r['id'])
            if issue=='历史验收未完成' and str(r['id']) not in s.get('historyPending',{}):
                try:
                    frozen=artifact(r,'history-daily-receipt-')['snapshot']
                    versions={e['entry']:e['version'] for e in frozen['entries']}
                    if versions:s.setdefault('historyPending',{})[str(r['id'])]=versions
                except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError,StopIteration):
                    problems['历史版本清单读取失败']=r['id']
        if result=='success' and not verdict(steps):seen_site=True
    # Observational only. Do not use this summary to suppress alerts or dispatch work.
    s['dailyStatus']=daily_status.summarize(t.date(),automatic,cache,gates,synced)
    if len(ready)>s.get('lastReady',len(ready)) and t.hour>=9 and deployed and not any(r['conclusion'] is None for r in automatic):
        s['queueGrowth']=len(ready)
    s['lastReady']=len(ready)
    if ready and s.get('oldest')!=ready[0]:s.update(oldest=ready[0],since=t.isoformat())
    overdue, unconfirmed = historical_age(t,s,tree['tree'])
    if overdue:problems['历史积压跨日']=overdue
    if not ready:s.pop('oldest',None)
    if t.hour>=9 and deployed and not any(r['conclusion'] is None for r in automatic):
        if not seen_site:problems['缺少当日网站验收']='请复核部署后测试'
    if len(cache)>80:s['jobs']=dict(list(cache.items())[-60:])
    stats_check(s,latest,receipts,jobs,problems,t)
    track_deferred_delivery(s,useful,jobs,problems)
    track_company_unlocks(s,receipts,problems,t)
    pending_receipts(s,receipts,problems)
    # The first business-only sweep has no classification or publisher heartbeat.
    for run in useful:
        if not run['path'].endswith('/company-classification.yml'):continue
        if classified and run['created_at']<=classified['created_at']:break
        if bootstrap_only(run):
            if s.get('businessQueue',{}).get('run')!=str(run['id']):
                business_receipt(s,artifact(run,'company-classification-').get('business-report',{}),run['id'])
                problems.update(s.get('businessIssues',{}))
            break
    track_coverage(s,useful,accepted_jobs,problems)
    track_levels(s,problems)
    track_recent_financing(s,useful,accepted_jobs,problems)
    track_financing(s,problems)
    # Track real eligibility rather than the parent workflow's green status.
    for parent in automatic:
        if parent['conclusion']!='success' or jobs(parent).get('update',[''])[0]!='success':continue
        if age(parent['updated_at'])<30:continue
        children=[x for x in runs if x['path'].endswith('company-classification.yml')
                  and x['created_at']>=parent['updated_at']]
        if not any(actual_class(x) for x in children):
            problems['日更后分类未执行']=parent['id']
    if deployed and unconfirmed:problems['历史版本仍未确认']=unconfirmed
    track_history_targets(t,s,tree['tree'],problems,runs)
    problems.update(source_classification(t,s,runs,jobs))
    s['alertBasis']=run_basis(runs)
    s['alertAttempts']={str(r['id']):r['run_attempt'] for r in runs}
    fixes=alert_fixes(s)
    repairs.observe(s,runs,jobs,gh,fixes)
    repairs.linked_gates(s,runs,gh)
    return repairs.select(s,problems,fixes,incident)

def artifact(run,prefix):
    import io,zipfile
    rid=run['id']
    name=prefix+str(run['run_attempt'])
    items=gh(f'actions/runs/{rid}/artifacts')['artifacts']
    a=next(x for x in items if x['name']==name and not x['expired'])
    if a['size_in_bytes']>80000000:raise ValueError('large artifact')
    raw=github_read(f"actions/artifacts/{a['id']}/zip",archive=True)
    keys={'snapshot','business-report','subsector-backlog','subsector-sources','subsector-sample','origin','verification','browser','browser-scope','profile-report','profile-decisions','profile-site','subsector-site','subsector-report','report','publication-report','quality-review','company-classifications','publication-value','history','site'}
    keys.update(('coverage-preflight','acknowledgment','continuation','pages-origin'))
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {Path(f.filename).stem:json.loads(z.read(f)) for f in z.infolist() if f.file_size<50000000 and f.filename.endswith('.json') and Path(f.filename).stem in keys}
def recovered(files,receipts):
    o,v,b,scope=[files[k] for k in ('origin','verification','browser','browser-scope')]
    if not (o['versions'] and v['d1Post'] and all(x['final'] for x in v['d1Post']) and
          o['targets']==v['publicChecks'] and o['browser']==len(scope)==b['passed'] and not b['failed']
          and {x['path'] for x in scope}=={x['path'] for x in b['checks'] if x['passed']}):return None
    if all(f'receipts/{k}-{h}.json' in receipts for k,h in o['versions'].items()):return int(o['sourceRun'])
def discovery(files):
    levels=files.get('subsector-report',{})
    info=levels.get('discovery')
    if not info:return {}
    leads=files.get('subsector-sources',{})
    sample=files.get('subsector-sample',{})
    covered={k for k,tags in leads.items() if tags}
    result={'remaining':len(leads),'withSource':len(covered),'withoutSource':len(leads)-len(covered),
            'availableBySource':{kind:sum(kind in tags for tags in leads.values())
                for kind in ('existing','directory','listed','press')}}
    result['consistent']=(len(covered)==info.get('remainingWithSource') and
        result['withoutSource']==info.get('remainingWithoutSource'))
    for kind,counts in [('projects',levels.get('direct',{})),('listed',info.get('listed',{})),('press',info.get('press',{}))]:
        n=counts.get('attempted')
        fresh=counts.get('appliedNew')
        ids=len(set(sample[kind])) if kind in sample else None
        result[kind]=dict(attempts=n,unique=ids,fresh=fresh,reused=counts.get('appliedReused'),
            matched=counts.get('matched'),errors=counts.get('fetchErrors'),
            freshRate=fresh/n if n and fresh is not None and ids==n else None)
    return result

def classify(files,rid):
    report=files.get('report',{})
    pub=files.get('publication-report',{})
    data=files.get('publication-value',files.get('company-classifications',{})) if pub.get('status')=='published' else files.get('company-classifications',{})
    products={(cid,p['id']) for cid,c in data.get('companies',{}).items() for p in c.get('products',[]) if p.get('factsVerified') or c.get('status')=='verified'}
    stats={'discovery':discovery(files),'run':rid,'status':pub.get('status','unconfirmed'),'hash':pub.get('expectedSourceHash'),'heldCompanies':pub.get('heldCompanies',[]),'heldDependencies':pub.get('heldDependencies',{}),
        'companies':len({k for k,_ in products}),'productRecords':len(products),
        'product':{k:report.get(k) for k in ('firstChecks','attempted','durationSeconds','fetchErrors','heldFacts','inventoryCoverage')},
        'profiles':files.get('profile-report',{}),'levels':files.get('subsector-report',{}),
        'reviewedHolds':sum(len(x) for x in files.get('quality-review',{}).get('held',{}).values())}
    issues={}
    if stats['discovery'] and not stats['discovery']['consistent']:issues['来源分母与逐项记录不符']=rid
    if stats['status']=='published':
        stats['publishedProfiles']={k:files.get('profile-site',{}).get(k) for k in ('liveNames','livePrimary')}
        stats['publishedSubsectors']=files.get('subsector-site',{}).get('live',{})
        for key in ['profile','subsector']:
            check=files.get(key+'-site',{})
            decisions=data.get(key+'Decisions',{})
            valid=(check.get('confirmed')==len(decisions) if key=='subsector' else
                   check.get('liveNames')==sum(bool(d.get('name')) for d in decisions.values()) and
                   check.get('livePrimary')==sum(bool(d.get('root')) for d in decisions.values()))
            if decisions and (check.get('notConfirmed')!=[] or not valid):
                issues['分类索引未通过 '+key]=rid
        live=json.loads(cmd(['curl','-fsSL','--max-time','30','https://ethanshang777.github.io/guanshi-pilot/records/company-classifications.json']))
        if not stats['hash'] or live.get('sourceHash')!=stats['hash']:issues['分类线上版本不符']=rid
    if stats['status']=='saved_not_confirmed':issues['分类保存后未验收']=rid
    # Candidate deltas precede the historical hold filter. Only deployed
    # per-company paths can establish a live loss.
    stats['candidateLosses']=stats['levels'].get('candidateLosses',{})
    return stats,issues

BUSINESS_LOSS='主营采集可用证据减少'
ID_FIELDS=('evidenceIds','heldEvidenceIds')

def business_ids(report):
    if not any(k in report for k in ID_FIELDS):return
    active,held=(report.get(k) for k in ID_FIELDS)
    reviewing=report.get('reviewEvidenceIds',[])
    for items in (active,held,reviewing):
        if (not isinstance(items,list) or not all(isinstance(x,str) and re.fullmatch('[a-f0-9]{24}',x) for x in items)
                or len(set(items))!=len(items)):raise ValueError('invalid evidence ids')
    if (len(active)!=report['status'].get('evidence',0) or len(held)>report['status'].get('identityHold',0)
            or ('reviewEvidenceIds' in report and len(reviewing)!=report['status'].get('review',0))
            or set(reviewing).intersection(active+held)
            or set(active).intersection(held)):raise ValueError('invalid evidence counts')
    return set(active),set(held)|set(reviewing)

def business_delta(previous,current):
    if previous.get('cohort')!=current.get('cohort'):return
    before,after=business_ids(previous),business_ids(current)
    if before is None or after is None:return
    active,held=after
    lost=(before[0]|before[1])-active-held
    return dict(previous=previous['run'],run=current['run'],added=len(active-before[0]),
                movedToHold=len(before[0]&held),missing=sorted(lost))

BUSINESS_READS='主营补采连续两次失败过半'

def read_failure(stats):
    if not isinstance(stats,dict):raise ValueError('missing counters')
    total,errors=stats.get('attempted',0),stats.get('fetchErrors',0)
    if type(total)!=int or type(errors)!=int or not 0<=errors<=total:
        raise ValueError('invalid business fetch counters')
    return total>=8 and errors*2>total

def validate_sources(report):
    if 'sourceReads' not in report:return  # legacy checkpoints
    rows=report['sourceReads']
    if not isinstance(rows,dict):raise ValueError('invalid source receipt')
    for host,row in rows.items():
        if not isinstance(row,dict) or not all(type(n)==int and n>=0 for n in row.values()):
            raise ValueError('invalid source counters')
        for total,errors,reason,kind in [('attempted','fetchErrors','error.','new'),
                                         ('pageReused','sharedErrors','shared.','shared')]:
            failures=sum(n for k,n in row.items() if k.startswith(reason))
            if (row.get(errors,0)!=failures or row.get(total,0)!=failures+
                    row.get(kind+'Evidence',0)+row.get(kind+'NoEvidence',0)):
                raise ValueError('unbalanced business source')
    for key in ('attempted','fetchErrors','pageReused','sharedErrors'):
        if sum(r.get(key,0) for r in rows.values())!=report['stats'].get(key,0):
            raise ValueError('source total differs')


def source_summary(report):
    counts=report['stats']
    failed=sorted(((-v['fetchErrors'],k) for k,v in report.get('sourceReads',{}).items()
                   if v.get('fetchErrors') and re.fullmatch('[a-z0-9.-]{1,90}',k)))[:3]
    top='、'.join(k+' '+str(-n) for n,k in failed)
    return f"最近一轮新增读取失败 {counts['fetchErrors']}/{counts['attempted']}"+('，'+top if top else '')


def migrate_reads(s):
    # Correct earlier >= 50% streaks even when the current run has already been processed.
    if s.get('businessReadVersion')==2:return
    current=s.get('businessQueue',{})
    delta=s.get('businessDelta',{})
    n=0
    if current and read_failure(current.get('stats',{})):
        n=1
        prior=delta.get('previous','')
        if delta.get('run')==current.get('run') and str(prior).isdigit() and int(prior)<int(current['run']):
            try:
                other=read(A/('business-'+str(prior)+'.json'))
                if (other.get('run')==str(prior) and other.get('cohort')==current.get('cohort')
                        and read_failure(other['stats'])):n=2
            except (OSError,ValueError,KeyError,TypeError):pass
    if n<2:s.get('businessIssues',{}).pop(BUSINESS_READS,None)
    s.update(businessReadVersion=2,businessReads=n)

def business_receipt(s,report,rid):
    migrate_reads(s)
    if int(s.get('businessQueue',{}).get('run',0))>=int(rid):
        return
    issues={}
    flags=report.get('status',{})
    if (report.get('run')!=str(rid) or report.get('total')!=18474 or
        report.get('cohort')!='4df88d3d59f08711f513316e89ba45ebd83c8f7b9db5cc787533b38476d07ddf' or
        not isinstance(flags,dict) or not all(type(n)==int and n>=0 for n in flags.values()) or
        sum(flags.values())!=18474):
        s['businessIssues']={'主营采集队列回执不完整':rid}
        return
    counters=report.get('stats',{})
    old=s.get('businessQueue',{})
    try:
        failed=read_failure(counters)
        validate_sources(report)
        business_ids(report)
        previous=old
        if old and 'evidenceIds' in report:
            path=A/('business-'+old['run']+'.json')
            enriched=A/('business-evidence-'+old['run']+'.json')
            if enriched.exists():path=enriched
            if path.exists():
                previous=read(path)
                if {k:v for k,v in previous.items() if k not in ID_FIELDS and k not in ('reviewEvidenceIds','readDecisions')}!=old:
                    raise ValueError('wrong prior business report')
        delta=business_delta(previous,report)
    except (ValueError,KeyError,TypeError,OSError,AttributeError):
        s['businessIssues']={'主营采集队列回执不完整':rid}
        return
    if delta:
        s['businessDelta']=delta
        missing=(set(s.get('businessMissing',[]))|set(delta['missing'])).difference(*business_ids(report))
        if not missing and s.get('businessMissing'):s['businessResolved']=str(rid)
        s['businessMissing']=sorted(missing)
    if s.get('businessMissing') or (not delta and flags.get('evidence',0)<old.get('status',{}).get('evidence',0)):
        issues['主营采集可用证据减少']=rid
    for key,bad,label in [
        ('businessReads',failed,BUSINESS_READS),
        ('businessDirectory',counters.get('directoryErrors',0)>0 and not counters.get('directoryPages'),'企业目录连续读取失败')]:
        if key!='businessDirectory' or counters.get('directoryErrors') or counters.get('directoryPages'):
            s[key]=s.get(key,0)+1 if bad else 0
        if s.get(key,0)>=2:issues[label]='需核对来源'
    if s['businessReads']==2:
        s['businessReadIncident']=str(rid)
        s['businessReadNotice']=source_summary(report)
    elif s['businessReads']<2:
        s.pop('businessReadIncident',None)
        s.pop('businessReadNotice',None)
    if s.get('businessReadNotice') and BUSINESS_READS in issues:
        issues[BUSINESS_READS]=s['businessReadNotice']
    save(A/('business-'+str(rid)+'.json'),report)
    s.update(businessQueue={k:v for k,v in report.items() if k not in ID_FIELDS and k not in ('reviewEvidenceIds','readDecisions')},businessIssues=issues)

def stats_check(s,latest,receipts,jobs,problems,t):
    recheck=latest.get('history-recheck.yml')
    if recheck and recheck['conclusion']=='success' and s.get('recheck')!=recheck['id']:
        rid=recheck['id']
        files=artifact(recheck,'readonly-history-')
        source=recovered(files,set(receipts))
        if source:s.update(recheck=rid,recovered=source)
    for k,v in list(problems.items()):
        if v==s.get('recovered') and k in ['历史验收未完成','运行失败或超时 daily.yml','日更或页面任务失败']:del problems[k]
    migrate_reads(s)
    c=latest.get('company-classification.yml')
    if c and c['conclusion']=='success' and s.get('sample')!=c['id']:
        j=jobs(c)
        if j.get('classify',[None])[0]=='success' and j['classify'][1].get('Publish classifications through the current Pages snapshot')=='success':
            files=artifact(c,'company-classification-')
            stats,issues=classify(files,c['id'])
            if 'business-report' in files:
                business_receipt(s,files['business-report'],c['id'])
            elif s.get('businessQueue') and files.get('profile-report') and not files.get('report',{}).get('verifyOnly'):
                s['businessIssues']={'主营采集未生成回执':c['id']}
            del files
            prior=s.get('classification',{})
            for key,description in [('product','产品取源'),('levels','细分赛道取源')]:
                run=stats.get(key,{})
                if key=='levels':run=run.get('direct',{})
                n=run.get('attempted') or 0
                count=run.get('fetchErrors') or 0
                failures='bad_'+key
                if n>=8:
                    s[failures]=s.get(failures,0)+1 if count*2>=n else 0
                if s.get(failures,0)>=2:issues[description+'连续失败过半']='需检查来源'
            if prior.get('profiles') and stats.get('profiles'):
                for k in ('name','root'):
                    old=prior['profiles'].get(k,{}).get('approved')
                    val=stats['profiles'].get(k,{}).get('approved')
                    if old and val is not None and val<old and stats['hash']==prior.get('hash'):
                        issues['分类断点回退 '+k]=c['id']
            s['classification']=stats
            if stats['status']=='published' and not any(k.startswith('分类索引未通过') or k=='分类线上版本不符' for k in issues):
                s['lastPublishedClassification']={'run':c['id'],'hash':stats['hash'],'heldCompanies':stats['heldCompanies'],'heldDependencies':stats['heldDependencies']}
            s['classIssues']=issues
            save(A/('class-'+str(c['id'])+'.json'),stats)
        s['sample']=c['id']
    problems.update(s.get('classIssues',{}))
    problems.update(s.get('businessIssues',{}))
    if (s.get('classification',{}).get('status')=='checkpointed' or s.get('classification',{}).get('heldCompanies')) and not s['lastReady']:
        s.setdefault('unblocked',t.isoformat())
        if (t-dt.datetime.fromisoformat(s['unblocked'])).total_seconds()>10800:problems['分类断点解除后仍未发布']='核查联动'
    else:s.pop('unblocked',None)

def corrected_delivery(value,data):
    # Only replay the delta in a verified receipt, never change a history hold.
    def digest(v):
        return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if digest(value)!=data.get('savedHash'):return
    result=dict(value)
    protected=set(value.get('publicationScope',{}).get('heldCompanies',[]))
    for field,patch in data.get('changes',{}).items():
        if field not in ('companies','subsectorDecisions') or protected.intersection(patch):return
        result[field]=dict(value[field])
        for key,before in patch.items():
            if not re.fullmatch('[0-9a-f]{24}',key):return
            if before is None:result[field].pop(key,None)
            else:result[field][key]=before
    for name in ('coverage','inventoryCoverage'):
        if name in data:result[name]=data[name]
    if digest(result)==data['sourceHash']:return result


def accepted_classification_repair(s,run,runs,jobs):
    """Only close delivery after all collection and checkpoint steps succeeded."""
    if run.get('conclusion')!='failure' or not run['path'].endswith('/company-classification.yml'):
        return False
    rid=run['id']
    data=recovery.load(A,run)
    if not data:return False
    newer=next((r for r in runs if r['id']==data['release']),None)
    if not recovery.verified(s,run,newer,data,jobs):return False
    if not recovery.accepted(s,run,data):
        if s.get('lastPublishedClassification',{}).get('run',0)>=newer['id']:return False
        batch=data.get('mode')=='saved_batch'
        files=artifact(run,'company-classification-' if batch else 'classification-deferred-release-')
        pub=files['publication-report']
        if (pub.get('status')!='saved_not_confirmed' or pub.get('expectedSourceHash')!=(data['savedHash'] if batch else data['sourceHash'])
                or str(pub.get('snapshotRun'))!=data['replacement']['source']
                or not any(p.get('release')==data['release'] and p.get('classificationScope')==pub.get('historyScope')
                           for p in s.get('verifiedPages',{}).values())):return False
        if batch:
            report=files.get('report',{})
            if (report.get('verifyOnly') is not False or not report.get('attempted')
                    or pub.get('historyScope')!=data['replacement']['classificationScope']):return False
            value=corrected_delivery(files['publication-value'],data)
            if not value:return False
            files['publication-value']=value
            pub=dict(pub,expectedSourceHash=data['sourceHash'])
        files.update({'profile-site':data['profile'],'subsector-site':data['subsector'],
                      'publication-report':dict(pub,status='published')})
        stats,issues=classify(files,newer['id'])
        if issues:return False
        s['lastPublishedClassification']={k:stats[k] for k in ('run','hash','heldCompanies','heldDependencies')}
        if batch:
            stats.update(run=rid,verifiedRelease=newer['id'],originalStatus='saved_not_confirmed')
            if 'business-report' in files:business_receipt(s,files['business-report'],rid)
            s.update(sample=rid,classification=stats,classIssues=issues)
            save(A/('class-'+str(rid)+'.json'),stats)
        s.setdefault('classification',{}).update({k:stats[k] for k in ('status','hash','heldCompanies',
               'heldDependencies','publishedProfiles','publishedSubsectors','companies','productRecords')})
    verified=s.setdefault('confirmedDeliveries',{})
    verified[f"{rid}-{run['run_attempt']}"]=recovery.binding(data)
    while len(verified)>48:del verified[next(iter(verified))]
    s.setdefault('classificationRepairs',{})[str(rid)]=newer['id']
    return True


def track_deferred_delivery(s,runs,jobs,problems):
    for run in runs:
        if not run['path'].endswith('/company-classification.yml') or not run['conclusion']:
            continue
        job=jobs(run).get('release_deferred',[None,{}])
        rid=run['id']
        if job[0] in ('failure','timed_out'):
            if not accepted_classification_repair(s,run,runs,jobs):
                problems.setdefault('分类暂缓结果解除失败',rid)
            return
        if job[0]!='success' or job[1].get('Publish released deferred classifications')!='success':
            continue
        if s.get('deferredRelease',{}).get('run')==rid:
            return
        files=artifact(run,'classification-deferred-release-')
        pub=files['publication-report']
        delivery={'run':rid,'status':pub['status'],'held':len(pub.get('heldCompanies',[]))}
        # A regular classification in the same or newer run may already have
        # superseded this intermediate release. Keep the newer live receipt.
        latest=s.get('lastPublishedClassification',{})
        if pub['status']=='published' and (latest.get('run',0)<rid or
                (latest.get('run')==rid and 'classification' not in s)):
            stats,issues=classify(files,rid)
            if not issues:
                fields=('status','hash','heldCompanies','heldDependencies','publishedProfiles','publishedSubsectors','companies','productRecords')
                publication={k:stats[k] for k in fields}
                s.setdefault('classification',{}).update(publication)
                s['lastPublishedClassification']={'run':rid,**{k:publication[k] for k in ('hash','heldCompanies','heldDependencies')}}
            else:
                problems.update(issues)
        s['deferredRelease']=delivery
        save(A/('deferred-release-'+str(rid)+'.json'),delivery)
        return


def track_company_unlocks(s,receipts,problems,t):
    tracked=s.get('heldTracking',{})
    live=s.get('lastPublishedClassification',{})
    paths=set(receipts)
    held=set(live.get('heldCompanies',[]))
    for cid, deps in live.get('heldDependencies',{}).items():
        existing={d['entry']+'-'+d['version']:d for d in tracked.get(cid,[])}
        existing.update({d['entry']+'-'+d['version']:d for d in deps})
        tracked[cid]=list(existing.values())
    if not tracked:
        return
    s['heldTracking']=tracked
    progress={}
    first=s.get('heldReadySince',{})
    current={}
    for cid,deps in tracked.items():
        pending=any('receipts/'+d['entry']+'-'+d['version']+'.json' not in paths for d in deps)
        if pending:
            progress[cid]='waiting_history'
        elif cid in held or not live:
            progress[cid]='ready_to_release'
            current[cid]=first.get(cid,t.isoformat())
        else:
            progress[cid]='released'
    s['heldReadySince']=current
    s['heldCompanyProgress']=progress
    late=[cid for cid,stamp in current.items() if (t-dt.datetime.fromisoformat(stamp)).total_seconds()>5400]
    if late and '分类暂缓结果解除失败' not in problems:
        problems['历史已验收但关联分类尚未上线']=len(late)


# Count-valued alerts (including pending history) are never workflow IDs.
RUN_ISSUES={'发布前赛道或公司资料检查未通过','发布前覆盖对比回执异常','页面刷新失败','日更或页面任务失败',
            '部署未完成','三宽度验收未通过','历史预检未通过','历史验收未完成','历史版本清单读取失败',
            '公司介绍与机构名称生成失败','公司介绍与机构名称未验收','公司介绍与机构名称回执异常',
            '近期融资公司联动验证失败','近期融资公司联动回读异常','近期融资公司联动回执异常',
            '仅守卫通过未执行日更','分类暂缓结果解除失败','分类保存后未验收','账本续办回执待核'}
PAGE_FAILURES={'发布前赛道或公司资料检查未通过','页面刷新失败','运行失败或超时 daily.yml','日更或页面任务失败',
               '部署未完成','三宽度验收未通过'}
FIX_WARNING='巡检修复记录异常'
def alert_fixes(s):
    try:
        fixes=repairs.manifest(A)
        if s.get('repairValidation') and not s['repairValidation'].keys()<=fixes.keys():
            raise ValueError('lost repair evidence')
        s.pop('repairRecordError',None)
        return fixes
    except repairs.READ_ERRORS:
        # A corrupt record must not abort other notifications or hide a new failure.
        s['repairRecordError']=True
        return {}

LOCAL_ISSUES={FIX_WARNING,'巡检连续失败','预览维护超时','本机守卫已暂停','守卫回执中断','守卫错误日志非空','守卫缺失'}
FLOWS={'daily.yml','company-classification.yml','history-recheck.yml','history-source-worker.yml',
       'history-finance-preflight.yml'}

def run_basis(runs):
    result={}
    for flow in FLOWS:
        rows=sorted((r['id'],r['run_attempt'],r['status'],r['conclusion'],r['updated_at'])
                    for r in runs if r['path'].endswith('/'+flow))
        result[flow]=hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    return result

def incident(s,key,value):
    if key==BUSINESS_READS and s.get('businessReadIncident'):
        return 'read-streak:'+s['businessReadIncident']
    if key.startswith('融资核对'):
        name=key[4:]
        rows=s.get('financingAudit',{}).get('issues',{}).get(name)
        if rows and value==str(len(rows))+'条':
            digest=hashlib.sha256(json.dumps(sorted(rows,key=str),sort_keys=True).encode()).hexdigest()
            return 'audit:'+name+':'+digest+':'+s.get('financeResolved',{}).get(name,'')
    if key==BUSINESS_LOSS and type(value)==int:
        missing=s.get('businessMissing',[])
        if missing:return 'business:'+hashlib.sha256(json.dumps(sorted(missing)).encode()).hexdigest()+':'+s.get('businessResolved','')
        return 'business:'+str(value)+'-'+str(s.get('alertAttempts',{}).get(str(value),1))
    if key=='主营采集队列回执不完整' and type(value)==int:
        return 'report:'+str(value)+'-'+str(s.get('alertAttempts',{}).get(str(value),1))
    if type(value)!=int or not (key in RUN_ISSUES or key.startswith(('运行失败或超时 ','Dots '))):
        return None
    attempt=s.get('alertAttempts',{}).get(str(value),1)
    return f'{value}-{attempt}'

def verify_page_repair(s,failed,runs):
    """Only close a failed refresh against its own input and successful acceptance."""
    if not failed['path'].endswith('/daily.yml') or failed.get('conclusion')!='failure':return
    result,steps=run_jobs(s,failed).get('update',[None,{}])
    if result!='failure' or not pages.interface(failed,steps):return
    releases=[]
    for r in runs:
        if (r.get('conclusion')!='success' or not r['path'].endswith('/daily.yml')
                or r['created_at']<=failed['updated_at']):continue
        outcome,ok=run_jobs(s,r).get('update',[None,{}])
        if outcome=='success' and pages.interface(r,ok):releases.append((r,ok))
    def proof(r):
        value=page_proof(s,r)
        if not value:raise ValueError('missing snapshot receipt')
        return value
    receipt=pages.replacement(failed,steps,releases,proof)
    if receipt:
        verified=s.setdefault('verifiedPages',{})
        verified[str(failed['id'])]=receipt
        while len(verified)>48:del verified[next(iter(verified))]
    return receipt

def actionable(issues):
    return {k:v for k,v in issues.items() if not (k.startswith('守卫异常 ')
            and v in ('failed_recently','delivery_recovered'))}


READBACKS={
    '公司介绍与机构名称回执异常':('companyCoverage',track_coverage),
    '近期融资公司联动回执异常':('recentFinancingCoverage',track_recent_financing),
}

def retry_readback(s,run,key):
    # Only the exact successful deployment may clear a local read failure.
    # Leave coverage deltas for the regular monitor instead of consuming them.
    if run.get('path')!=recovery.DAILY or run.get('conclusion')!='success':return False
    result,steps=run_jobs(s,run).get('update',[None,{}])
    if result!='success' or not pages.deployed(steps):return False
    if not all(steps.get(k)=='success' for k in (pages.WIDTH,pages.COVERAGE_GATE,
            pages.RECENT_PRE,pages.RECENT_POST,'Project company introductions and institution brands',
            'Verify company enrichment on Pages')):return False
    field,check=READBACKS[key]
    trial=dict(s)
    if int(trial.get(field,{}).get('run',0))>run['id']:return False
    issues={}
    check(trial,[run],lambda _: {'update':[result,steps]},issues)
    return not issues and trial.get(field,{}).get('run')==str(run['id'])


def before_delivery(s,issues):
    """Read receipts only. Never call monitor, tick, the guard, or a collector here."""
    issues=repairs.select(s,actionable(issues),alert_fixes(s),incident)
    cloud={k:v for k,v in issues.items() if k not in LOCAL_ISSUES and s.get('health',{}).get(k)==v}
    if not cloud:return dict(issues)
    t=now()
    runs=monitor_runs(t)
    by_id={r['id']:r for r in runs}
    deliver=dict(issues)
    basis=run_basis(runs)
    changed={flow for flow in FLOWS if basis[flow]!=s.get('alertBasis',{}).get(flow)}
    refresh=False
    busy=history_in_flight(t,runs)
    cleared={}
    for key,value in cloud.items():
        if key.startswith('守卫异常 ') and value=='review_contract':
            task=key.split(' ',1)[1]
            event=s.get('contractAlerts',{}).get(task)
            if event:
                head=gh('commits/main')['sha']
                if contract_restored(task,event,head,runs,s['queue'][0]):
                    cleared[key]=head
                    continue
        failed=by_id.get(value) if type(value)==int and incident(s,key,value) else None
        if key==BUSINESS_READS:
            migrate_reads(s)
            if key not in s.get('businessIssues',{}):
                cleared[key]=s.get('businessQueue',{}).get('run')
                continue
        if key==BUSINESS_LOSS and not s.get('businessMissing'):
            delta=s.get('businessDelta',{})
            if delta.get('run')==str(value) and delta.get('missing')==[]:
                cleared[key]=value
                continue
        if key.startswith('融资核对') and s.get('financingAudit',{}).get('run')==s.get('companyCoverage',{}).get('run'):
            report=s.get('financingAudit',{})
            if report.get('run') and isinstance(report.get('issues'),dict) and not report['issues'].get(key[4:]):
                cleared[key]=report['run']
                continue
        if failed and failed['run_attempt']!=s.get('alertAttempts',{}).get(str(value),1):
            refresh=True
            deliver.pop(key,None)
            continue
        if failed and key in READBACKS:
            if busy or 'daily.yml' in changed:
                deliver.pop(key,None)
                refresh=True
                continue
            if retry_readback(s,failed,key):
                cleared[key]=value
                refresh=True
                continue
        if failed and key=='发布前赛道或公司资料检查未通过':
            release=s.get('coveredByRelease',{}).get(str(value))
            if release and failed['run_attempt']==1 and release in by_id:
                successor=by_id[release]
                proof=s.get('ledgerContinuations',{}).get(str(release),{})
                source=proof.get('source')
                if (source and proof.get('mode')=='synced_pages_only' and successor['run_attempt']==1
                        and not (changed & {'daily.yml','history-recheck.yml'})
                        and restored_business_gate(s,failed,run_jobs(s,failed).get('update',[None,{}])[1],{source:successor})):
                    cleared[key]=release
                    continue
        if failed and key in PAGE_FAILURES:
            receipt=verify_page_repair(s,failed,runs)
            if receipt:
                cleared[key]=receipt['release']
                continue
        if failed and failed['path'].endswith('/company-classification.yml'):
            callback=checkpoint_repair(s,failed,runs,lambda r:run_jobs(s,r))
            if callback:
                cleared[key]=callback
                continue
            # If the matching page proof just arrived, use it on this same delivery pass.
            data=recovery.load(A,failed)
            if data and not any(p.get('release')==data['release'] for p in s.get('verifiedPages',{}).values()):
                for page in runs:
                    if page['path']==recovery.DAILY and page['conclusion']=='failure' and (
                            failed['created_at']<=page['created_at']<=failed['updated_at']):
                        receipt=verify_page_repair(s,page,runs)
                        if receipt and receipt['release']==data['release']:break
            if accepted_classification_repair(s,failed,runs,lambda r:run_jobs(s,r)):
                cleared[key]=s['classificationRepairs'][str(value)]
                continue
        classification_failure=failed and failed['path']==recovery.CLASS
        relevant={'daily.yml','history-recheck.yml'} if key in PAGE_FAILURES else FLOWS
        if changed & relevant:
            refresh=True
            deliver.pop(key,None)
        elif s.get('errors') or (busy and (key in PAGE_FAILURES or classification_failure or key in (HISTORY_OPEN,"日更未启动","历史积压跨日","历史版本仍未确认","仅守卫通过未执行日更"))):
            deliver.pop(key,None)
    if any('历史' in k and k in deliver for k in cloud):
        if gh('commits/codex/history-daily-queue')['sha']!=s['queue'][0]:
            refresh=True
            for k in cloud:
                if '历史' in k:deliver.pop(k,None)
    for key,release in cleared.items():
        deliver.pop(key,None)
        s['health'].pop(key,None)
        record('alert-recovered',dict(issue=key,failed=cloud[key],release=release))
    if refresh and not s.get('errors'):
        # Refresh the normal read-only inspection on its next tick, never replay the job.
        s['next']=0
    return repairs.select(s,deliver,alert_fixes(s),incident)

def defer(s,reason):
    if s.get('deliveryWait')!=reason:
        record('alert-deferred',reason)
        s['deliveryWait']=reason

def fresh(current, sent):
    return {k:v for k,v in current.items() if sent.get(k)!=v}
def notify(s,current):
    # Also quarantine stale string-only alerts already queued by an older process.
    fixes=alert_fixes(s)
    current=repairs.select(s,actionable(current),fixes,incident)
    if s.get('repairRecordError'):
        current[FIX_WARNING]='请检查本机修复凭据'
    if 'health' in s:
        s['health']=repairs.select(s,s['health'],fixes,incident)
    if 'health' in s and actionable(s['health'])!=s['health']:
        s['health']=actionable(s['health'])
        s['next']=0
    sent=s.setdefault('sent',{})
    missing=s.setdefault('clearSince',{})
    for k in list(sent):
        if k in current:missing.pop(k,None)
        elif time.time()-missing.setdefault(k,time.time())>=3600:
            del sent[k]
            missing.pop(k,None)
    delivered=s.setdefault('notifiedRuns',{})
    # Preserve the old sent cache on upgrade. A newer attempt is a separate incident.
    if not s.get('sentRunsMigrated'):
        for key,value in sent.items():
            identity=incident(s,key,value)
            if identity:delivered.setdefault(identity,key)
        s['sentRunsMigrated']=True
    new=fresh(current,sent)
    gate='发布前赛道或公司资料检查未通过'
    if gate in new and type(sent.get(gate))==int and type(new[gate])==int:
        prior=comparison(s,sent[gate])
        # Even identical losses must alert again after an explicitly recorded fix.
        old_fixed=any(k.partition('-')[0]==str(sent[gate]) for k in fixes)
        if not old_fixed and prior and prior==comparison(s,new[gate]):
            sent[gate]=new.pop(gate)
            delivered[incident(s,gate,sent[gate])]=gate
    for key,value in current.items():
        identity=incident(s,key,value)
        if not identity:continue
        if identity in delivered:
            new.pop(key,None)
        elif sent.get(key)==value:
            new[key]=value
    for key in list(new):
        if (key.startswith('守卫异常 ') and transient_guard_read(str(new[key]))
                and transient_guard_read(str(sent.get(key,'')))):
            sent[key]=new.pop(key)
    # One unresolved post-daily classification gap can surface under several labels.
    labels=('日更后分类未执行','分类断点解除后仍未发布','来源整理后分类未续跑','来源分类联动回执待核','长时间未运行 company-classification.yml')
    active=[k for k in labels if k in current]
    if active:
        # Group different symptoms, but a new parent must be allowed to alert.
        existing=any(k in sent for k in labels) and not any(
            k in sent and type(current[k])==int and current[k]!=sent[k] for k in active)
        for k in active:
            if existing or k!=active[0]:
                new.pop(k,None)
                if existing:sent[k]=current[k]
        for k in labels:missing.pop(k,None)
    for key in list(new):
        if key.startswith('Dots ') and any(sent.get(k)==new[key] for k in ('运行失败或超时 daily.yml','日更或页面任务失败')):
            sent[key]=new.pop(key)
            continue
    links=s.get('classificationGateLinks',{})
    # If the page already alerted, do not wake Codex for the later parent timeout.
    notified=set(delivered)
    for key,value in list(new.items()):
        token=incident(s,key,value)
        if (links.get(token) in notified or any(page==token and parent in notified
                for parent,page in links.items())):
            delivered[token]=key
            sent[key]=new.pop(key)
    if not new:
        s.pop('deliveryWait',None)
        return
    try:
        path=alert.probe(delivery=True)
        try:
            ready=before_delivery(s,new)
        except (OSError,sp.SubprocessError,ValueError,TypeError,KeyError,StopIteration) as error:
            defer(s,'receipt-'+type(error).__name__)
            # Local issues do not depend on GitHub availability.
            ready={k:v for k,v in new.items() if k in LOCAL_ISSUES or k not in s.get('health',{})}
            if not ready:return
        if not ready:
            if any(k in s.get('health',{}) for k in new):defer(s,'awaiting-receipt')
            else:s.pop('deliveryWait',None)
            return
        if isinstance(path,Path):alert.require_idle(path)
    except alert.Busy:
        defer(s,'thread-active')
        return
    except Exception as error:
        # A failed read is not a delivery attempt. Keep the issue local and retry the read.
        defer(s,'preflight-'+type(error).__name__)
        return
    s.pop('deliveryWait',None)
    # One payload for all symptoms of a run. Do not mark a deferred issue as sent.
    ready=repairs.select(s,ready,alert_fixes(s),incident)
    new={}
    ready_ids={incident(s,k,v) for k,v in ready.items()}
    for k in sorted(ready,key=lambda k:k.startswith('运行失败或超时 ')):
        v=ready[k]
        identity=incident(s,k,v)
        if identity:
            if identity in delivered:continue
            delivered[identity]=k
            if identity in links and links[identity] in ready_ids:continue
        new[k]=v
    while len(delivered)>512:del delivered[next(iter(delivered))]
    if not new:return
    sent.update(ready)
    save(A/'state.json',s)
    alert.send(new)
def record(kind,obj):
    with (A/'events.jsonl').open('a') as f:
        print(json.dumps([now().isoformat(),kind,obj],ensure_ascii=False),file=f)


def guard_events(log,mode):
    # A rehearsal must never count as an armed guard heartbeat.
    return [e for e in log if e.get('live') is (mode!='shadow')]
