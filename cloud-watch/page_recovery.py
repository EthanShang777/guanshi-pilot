"""Correlate only non-writing interface refreshes with a proven replacement."""
import re
RESTORE='Restore current public snapshot'
CHECK='Check restored identity version and refresh compatible views'
DEPLOY='Deploy published pages'
RETRY='Retry Pages deployment'
WIDTH='Verify the deployed website at three widths'
RECENT_PRE='Verify and enrich recent financing company links'
RECENT_POST='Verify recent company financing receipt on Pages'
COVERAGE_GATE='Check company and sector coverage before upload'
ASSETS='Prepare browser assets before final coverage verification'
UPLOAD='Run actions/upload-pages-artifact@v3'
NO_WRITES=('Freeze the scheduled history queue','Reconcile Dots disclosures and verify D1 replay',
           'Fetch ChinaVenture and supplemental disclosures','Sync changed disclosures to financing master',
           'Sync reviewed historical financing batches','Publish full D1 financing snapshot',
           'Acknowledge verified history versions')
def deployed(steps):
    # Actions may mark continue-on-error as success. The retry has the final say.
    retry=steps.get(RETRY,'skipped')
    if retry!='skipped' or steps.get('Allow time for artifact indexing')=='success':
        return retry=='success'
    return steps.get(DEPLOY)=='success'

def interface(run,steps):
    return (run.get('event')=='workflow_dispatch' and run.get('head_branch')=='main'
            and run.get('display_title')!='Guanshi automatic daily'
            and steps.get(RESTORE)==steps.get(CHECK)=='success'
            and all(steps.get(k)=='skipped' for k in NO_WRITES))

def evidence(log,repo):
    def one(pattern):
        matches=re.findall(pattern,log,re.M)
        return matches[0] if len(matches)==1 else None
    source=one(r'Z +run-id: (\d+)\s*$')
    artifact=one(r"Z Downloading artifact '(\d+)' from '"+re.escape(repo)+r"'\s*$")
    mode=one(r'if \[ "(true|false)" = "true" \]; then')
    verified=one(r'Z Verified manifest ([0-9a-f]{64})\s*$')
    if not (source and artifact and mode):return None
    scopes=set(re.findall(r'Z +CLASSIFICATION_QUEUE: ([0-9a-f]{64})\s*$',log,re.M))
    if len(scopes)>1:return None
    uploaded=one(r'Z Artifact github-pages has been successfully uploaded! Final size is [0-9]+ bytes. Artifact ID is ([0-9]+)\s*$')
    identical=re.findall(r'Z Verified identical introductions and brands for ([1-9]\d*) companies\s*$',log,re.M)
    coverage=one(r'Z Coverage preflight (\d+) (\d+) (\d+) companies 0 losses \[\] \{\}\s*$')
    assets={}
    if coverage and coverage[0]==source and identical.count(coverage[2])==1:
        assets=dict(assetsVerified=int(coverage[2]),assetsRun=coverage[1])
    return dict(**assets,**({'uploaded':uploaded} if uploaded else {}),source=source,artifact=artifact,assetsOnly=mode=='true',manifest=verified,
                **({'classificationScope':next(iter(scopes))} if scopes else {}))

def replacement(failed,steps,completed,proof):
    if not interface(failed,steps) or not failed.get('head_sha'):return
    errors={name for name,value in steps.items() if value=='failure'}
    asset_failure=errors=={ASSETS}
    preupload=(errors in ({RECENT_PRE},{COVERAGE_GATE},{ASSETS}) and steps.get(UPLOAD)=='skipped'
               and steps.get(DEPLOY)=='skipped' and steps.get(RETRY)=='skipped')
    if not preupload and (not errors or not errors<={WIDTH,DEPLOY,RETRY}):return
    # A deployed page can be repaired on a new revision by restoring its
    # exact uploaded artifact. Require both readbacks, never infer from color.
    required=(RECENT_PRE,RECENT_POST,COVERAGE_GATE,UPLOAD,
              'Project company introductions and institution brands',
              'Verify company enrichment on Pages')
    direct=(errors=={WIDTH} and deployed(steps) and
            all(steps.get(k)=='success' for k in required))
    for release,ok in completed:
        if (release['conclusion']!='success' or release['id']==failed['id']
                or not interface(release,ok) or (not preupload and not direct and release['head_sha']!=failed['head_sha'])
                or release['created_at']<=failed['updated_at'] or ok.get(WIDTH)!='success'
                or not deployed(ok)):continue
        if any(v=='failure' for k,v in ok.items() if k!=DEPLOY):continue
        if preupload and (ok.get(RECENT_PRE)!='success' or ok.get(RECENT_POST)!='success' or ok.get(UPLOAD)!='success'):continue
        if COVERAGE_GATE in steps and ok.get(COVERAGE_GATE)!='success':continue
        if any(k in steps and ok.get(k)!='success' for k in (
                'Project company introductions and institution brands','Verify company enrichment on Pages')):continue
        a,b=proof(failed),proof(release)
        if not a or not b or not b.get('manifest'):continue
        if asset_failure and (not a.get('assetsOnly') or a.get('classificationScope')
                or not b.get('assetsVerified') or b.get('assetsRun')!=str(release['id'])
                or not release.get('head_sha') or ok.get(ASSETS)!='success'
                or not all(ok.get(k)=='success' for k in required)):continue
        if (direct and release.get('head_sha') and all(ok.get(k)=='success' for k in required)
                and not a.get('classificationScope') and not b.get('classificationScope')
                and a.get('assetsOnly') is False and b.get('assetsOnly') is False
                and b.get('source')==str(failed['id']) and a.get('uploaded')
                and str(a['uploaded'])==b.get('artifact')
                and re.fullmatch('[0-9a-f]{64}',b['manifest'])):
            return dict(attempt=failed['run_attempt'],release=release['id'],releaseAttempt=release['run_attempt'],
                        head=release['head_sha'],restoredDeployed=True,**b)
        if not preupload and release['head_sha']!=failed['head_sha']:continue
        if any(a[k]!=b[k] for k in ('source','artifact','assetsOnly')):continue
        if a.get('classificationScope')!=b.get('classificationScope'):continue
        if steps.get('Require classification-only snapshot boundary')=='success':
            if (not a.get('classificationScope') or ok.get('Require classification-only snapshot boundary')!='success'
                    or ok.get('Verify frozen historical records stayed unchanged')!='success'):continue
        if a.get('manifest') and a['manifest']!=b['manifest']:continue
        return dict(attempt=failed['run_attempt'],release=release['id'],releaseAttempt=release['run_attempt'],
                    head=release['head_sha'],**b)
