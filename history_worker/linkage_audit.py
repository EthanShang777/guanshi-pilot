"""Read-only historical preflight. Only event IDs and aggregate checks leave the runner."""
import json
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


def qcc_replay(rows, queue):
    from finance_batch import shadow_qcc
    from qcc_packet import inbox
    return {row['event_id'] for row in shadow_qcc(rows, inbox(queue))}


def diagnostic_flags(company, profile, task, audit, matches, isolated):
    """Expose evidence conditions for a failed comparison without exporting the source records."""
    return dict(profileFields=sorted(profile), companyStatus=(company.get('classification') or {}).get('status'),
                taskStatus=task.get('status'), businessStatus=audit.get('status'), isolated=isolated,
                duplicateNames=matches, namesakes=bool(company.get('namesakes')),
                disputed=bool(company.get('legalCandidates') or company.get('identityCandidates')),
                taskName=task.get('company',{}).get('name')==company.get('name'),
                alias=bool(company.get('registeredName')), profileEvidence=bool(company.get('profileEvidence')))


def coverage_check(root, state, audit):
    """Run the real comparison on the runner's disposable build, never on a writable database."""
    from collections import Counter
    import company_enrichment as enrichment
    import publication_guard as guard
    run=os.environ['GITHUB_RUN_ID']
    marker=guard.live('company-coverage.json',run)
    with TemporaryDirectory() as tmp:
        before=guard.baseline(marker,Path(tmp))
    rows={k:r for shard in root.glob('company-??.json')
          for k,r in guard.read(shard).items() if not r.get('redirect')}
    profiles=guard.read(root/'financing-profiles.json')
    isolated=enrichment.isolated_issuers(rows,profiles)
    names={k:enrichment.normalized_name(r.get('registeredName') or r['name']) for k,r in rows.items()}
    counts=Counter(names.values())
    for k in ('62c9007ac980d77cf127ee9a','34f508d7834ce050afe6da6d'):
        if k in rows:
            print('Coverage dependencies',k,diagnostic_flags(rows[k],profiles.get(k,{}),
                  state['companies'].get(k,{}),audit[k],counts[names[k]],k in isolated),
                  'current path',guard.read(root/('primary-'+k[0]+'.json'))[k][:5],flush=True)
    after=guard.snapshot(root,run,candidate=True)
    report=guard.compare(before,after,guard.read(root/'identity.json')['company'])
    if guard.live('company-coverage.json',run)!=marker:
        raise ValueError('Published baseline changed during preflight')
    print('Read-only coverage',report['baseline'],report['checked'],'companies',
          len(report['losses']),'losses',report['losses'][:8],report['reducedTotals'],flush=True)
    if report['losses'] or report['reducedTotals'] or after.get('financing',{}).get('errors'):
        raise ValueError('Read-only publication comparison failed')


def subsector_mismatch(key, decision, row, inventory, tax):
    """Describe a blocked projection without exporting any new business fields."""
    from industry_disclosures import company_direction
    from profile_subsectors import public_path, verified
    if not inventory or not row or row.get('redirect'):
        return dict(missing=not row,redirect=bool(row.get('redirect')),inDirectory=bool(inventory))
    expected=(decision['root'],decision['group'],decision['direction'])
    current=public_path(tax,key,*inventory[:2])
    legal=(row['name'] if decision.get('method')=='press' else
           row.get('registeredName') or row['name'])
    return dict(rootMatches=row.get('primaryId')==decision['root'],
                rawMatches=company_direction(key,row.get('sub') or '')==decision['raw'],
                legalMatches='url' not in decision or legal==decision['legal'],
                hasName=bool(row.get('registeredName')),
                disputed=any(row.get(f) for f in ('namesakes','identityWarning','identityCandidates','legalCandidates')),
                verifiedProducts=bool(verified(row.get('classification') or {})),
                projected=bool(row.get('subsector')),indexMatches=inventory[:2]==[decision['root'],decision['raw']],
                pathMatches=[a==b for a,b in zip(current,expected)])


def verify_links(root):
    import profile_subsectors
    import recent_company
    def read(filename):
        return json.loads((root/filename).read_bytes())
    decisions=json.loads(Path('company-classifications.json').read_bytes())['subsectorDecisions']
    receipt=profile_subsectors.verify_index(decisions,read)
    failed=receipt['notConfirmed']
    print('Subsector decisions confirmed',receipt['confirmed'],'missing',len(failed),failed[:12])
    key='62c9007ac980d77cf127ee9a'
    event='deal.html?id=c0854e0d1ad932e7051c767c'
    company=read('company-62.json')[key]
    if sum(row[0]==event for row in company['events'])!=1 or key not in decisions or key in failed:
        raise ValueError('Materials company event or index missing')
    print('Materials company event and reviewed index confirmed',key)
    eid='6a6a91fc901c3e340090f181'
    deal=read('deal-6a.json')[eid]
    cid=recent_company.identifier(deal['companyHref'],'company')
    overview=read('company-overview-'+cid[:2]+'.json')[cid]
    if (deal['day']!='2026-12-26' or deal['stage']!='Seed' or deal['amount']!='250万美元'
            or len(deal['parties'])!=7 or overview['events'].count(eid)!=1):
        raise ValueError('Seed event missing from company overview or terms changed')
    print('Seed event, seven participants and overview confirmed',eid,'through',read('today.json')['through'])
    if failed:
        tax=read('industry-taxonomy.json')
        for k in failed[:12]:
            row=read('company-'+k[:2]+'.json').get(k,{})
            inventory=read('industry-company-'+k[0]+'.json').get(k)
            print('Blocked sector binding',k,subsector_mismatch(k,decisions[k],row,inventory,tax),flush=True)
        raise ValueError('Unconfirmed subsector decisions')


def check_indexes(root):
    import recent_company
    import company_enrichment as enrichment
    import publication_guard as guard
    verify_links(root)
    read_state=Path('classification-input/classification-state.json')
    state=guard.read(read_state)
    def prior(keys):
        return enrichment.accepted_intros(keys,lambda name:guard.live(name,os.environ['GITHUB_RUN_ID']+'-intro'))
    with TemporaryDirectory() as temp:
        report=Path(temp)/'enrichment.json'
        enrichment.project(root,state,report,prior=prior)
        audit=guard.read(report)['items']
    summary=recent_company.project(root,date.today(),prior=recent_company.reviewed_previous(),limit=0)
    print('Recent institution backlinks',summary['institutionBacklinks'])
    coverage_check(root,state,audit)


if __name__=='__main__':
    import snapshot_readonly
    from history_worker.event_readback import reconcile, pins
    def inspect(rows):
        report = reconcile(rows, pins())
        print('Public event check', json.dumps(report['counts']), flush=True)
        for event, check in report['events'].items():
            print('Public event digest', event, json.dumps(check), flush=True)
        qcc_replay(rows, Path('queue'))
        from history_worker.coinvestors import audit_existing
        from qcc_packet import inbox
        targets=json.loads(Path(__file__).with_name('co-investor-pins.json').read_bytes())
        check=audit_existing(rows,targets,inbox(Path('queue')))
        print('Co-investor check',json.dumps(check['counts']),flush=True)
        for event,count in check['publicDifferences'].items():
            print('Co-investor review',event,count,flush=True)
    snapshot_readonly.main(inspect_rows=inspect)
    check_indexes(Path('public/records'))
