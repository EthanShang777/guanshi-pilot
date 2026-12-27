"""Build from a completed D1 synchronization. Reject any SQL mutation and verify derived facts."""
import json
import os
import subprocess
from pathlib import Path
import re


def check_request(inputs, env, revision):
    """The independent link refresh can never be combined with ledger intake or recovery."""
    if (env.get('GITHUB_EVENT_NAME')!='workflow_dispatch' or env.get('GITHUB_REF')!='refs/heads/main'
            or env.get('GITHUB_RUN_ATTEMPT')!='1' or not re.fullmatch('[0-9a-f]{40}',revision)
            or env.get('GITHUB_SHA')!=revision or not re.fullmatch('[1-9][0-9]*',inputs.get('published_run',''))
            or not re.fullmatch('[0-9a-f]{64}',inputs.get('synced_links_scope',''))
            or any(value not in ('',False,None) for key,value in inputs.items()
                   if key not in ('published_run','synced_links_scope'))):
        raise ValueError('Expected a fresh, scoped, read-only company links request on main')


def require_refresh():
    from classification_publish import accepted_snapshot
    inputs=json.loads(os.environ['INPUTS'])
    check_request(inputs,os.environ,subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip())
    if accepted_snapshot(os.environ['GITHUB_REPOSITORY']) != inputs['published_run']:
        raise ValueError('Published artifact changed, refresh the original links baseline')


def check_baseline():
    from publication_guard import live
    previous=json.loads(Path('public/records/company-coverage.json').read_bytes())
    if (previous.get('run')!=os.environ['PUBLISHED_RUN'] or previous.get('publicationGuard')!=1
            or previous!=live('company-coverage.json',os.environ['GITHUB_RUN_ID'])):
        raise ValueError('Inconsistent read-only company links baseline')


def only_select(sql):
    if not re.match(r'^SELECT\s',sql.strip(),re.I) or ';' in sql:
        raise ValueError('Only single SELECTs allowed during snapshot recovery')


def verify_facts(current, required):
    rows = {row[0]:row for row in current}
    if any(rows.get(row[0])!=row for row in required):
        raise ValueError('Cloud facts differ from the prepared snapshot')


def event_inventory(root):
    """Read all event keys, including redirects, from a restored Pages release."""
    from investor_scope import OUT_OF_FINANCING
    result={}
    listed=0
    for file in sorted(root.glob('deal-??.json')):
        for key, event in json.loads(file.read_bytes()).items():
            if (not re.fullmatch('[0-9a-f]{24}',key) or key in result
                    or file.name!='deal-'+key[:2]+'.json'):
                raise ValueError('Unexpected event shard or duplicate key')
            if event.get('redirect'):
                result[key]=('redirect',event['redirect'])
            else:
                if event.get('key')!=key or not event.get('companyHref'):
                    raise ValueError('Missing event key or company')
                # publish_master lists only financing stages in manifest.events.
                # Retain every other disclosure in the independent comparison too.
                listed+=event['stage'] not in OUT_OF_FINANCING
                result[key]=(event['companyHref'],event.get('day'),event.get('stage'),
                             event.get('amount'),tuple(sorted(map(tuple,event['parties']))),
                             tuple(sorted(event['sources'])))
    count=json.loads((root/'manifest.json').read_bytes())['events']
    if not result or listed!=count:
        raise ValueError('Incomplete published deal inventory')
    return result


def independent_rows(rows, prior, receipt, scope, approved):
    """Keep unpublished historical inputs in their queue, outside this in-memory view."""
    from record_identity import stable_id
    if (not scope or receipt['scope']['fingerprint']!=scope or
            set(receipt['records'])!=set(receipt['scope']['refs'])):
        raise ValueError('Unverified history scope')
    deferred={ref.split(':')[-1] for ref,pin in receipt['records'].items()
              if ref.startswith('records/deal-') and pin is None}
    if not approved or approved & (prior.keys() | deferred) or deferred & prior.keys():
        raise ValueError('Recovery is not independent of existing deals and pending history')
    result=[]
    ids=set()
    for row in rows:
        key=stable_id('event',row['event_id'])
        if key in ids:
            raise ValueError('Duplicate cloud event')
        ids.add(key)
        if key not in deferred:
            result.append(row)
    if not approved<=ids:
        raise ValueError('Missing approved Dots row')
    print('History queue remains unchanged. Unpublished events held from this view:',
          len(ids & deferred), 'reviewed additions:',len(approved))
    return result


def check_events(prior, current, approved):
    if current.keys()!=prior.keys()|approved:
        raise ValueError('Unexpected change to independent event inventory: '
                         +str((len(current.keys()-prior.keys()),len(prior.keys()-current.keys()))))
    changed=[key for key,old in prior.items() if current[key]!=old]
    if changed or any(current[key][0]=='redirect' for key in approved):
        raise ValueError('Previously published event facts differ: '+str((len(changed),changed[:5])))
    print('All prior deal owners, terms, participants, sources and redirects preserved:',len(prior))


def reviewed_view(rows,scope):
    from datetime import datetime,timezone
    from investor_evidence import recovered_dots
    from record_identity import stable_id
    temp=Path(os.environ['RUNNER_TEMP'])
    prior=event_inventory(temp/'prior-public-snapshot'/'records')
    receipt=json.loads((temp/'classification-scope.json').read_bytes())
    batches=recovered_dots(rows,None,now=datetime.now(timezone.utc).isoformat())
    if len(batches)!=1:
        raise ValueError('Missing original reviewed Dots batch')
    approved={stable_id('event',c['event_id']) for c in batches[0]['candidates']}
    return independent_rows(rows,prior,receipt,scope,approved),prior,approved


def check_fund_view(full, published, deferred):
    """Only undisclosed references to queued events may be absent on Pages."""
    if not full or full.keys()!=published.keys():
        raise ValueError('Fund inventory changed in the independent view')
    held=0
    for fund, state in full.items():
        missing=state['missingEventIds']
        if any(deal['key'] in deferred for deal in state['cases']):
            raise ValueError('Deferred event has a disclosed fund allocation')
        keep=[key for key in missing if key not in deferred]
        count=len(missing)-len(keep)
        if len(set(missing))!=len(missing) or state['totalEvents']!=len(missing)+state['disclosedEvents']:
            raise ValueError('Invalid fund event inventory')
        expected=dict(state,missingEventIds=keep,totalEvents=state['totalEvents']-count)
        if expected!=published[fund]:
            raise ValueError('Unrelated fund relationship changed: '+fund)
        held+=count
    print('All fund allocations preserved. Undisclosed links held in history queue:',held)


def main(*, inspect_rows=None):
    import d1
    import fund_master as funds
    import institution_evidence as institutions
    from publish_master import build, cloud_rows
    db=d1.database()
    api=d1.api
    def readonly(path,body):
        if path!=db+'/query' or set(body)!={'sql','params'}:
            raise ValueError('Unexpected D1 request')
        only_select(body['sql'])
        result=api(path,body)
        meta=result[0]['meta']
        if meta['rows_written']!=0 or meta['changed_db'] is not False:
            raise ValueError('Missing zero-write evidence')
        return result
    d1.api=readonly
    facts=funds.read_facts(db,d1.query)
    verify_facts(facts,funds.seed_facts(json.loads(funds.SEED.read_text())))
    evidence=institutions.read_facts(db,d1.query)
    verify_facts(evidence,institutions.compile_evidence(json.loads(institutions.SEED.read_text())))
    rows=cloud_rows(db)
    if inspect_rows is not None:
        inspect_rows(rows)
    scope=os.environ.get('SYNCED_LINKS')
    if scope:
        from copy import deepcopy
        from record_identity import stable_id
        view,prior,approved=reviewed_view(rows,scope)
        included={r['event_id'] for r in view}
        deferred={stable_id('event',r['event_id']) for r in rows if r['event_id'] not in included}
        if Path('public').exists():
            raise ValueError('Prior Pages artifact has not been isolated')
        # Audit all synchronized rows first, including queued events. Do not
        # reuse any of their output files or mutated records for the release.
        rows=deepcopy(rows)
    coverage=build(rows,facts,institution_facts=evidence)
    existing={row[0]:row for row in facts if row[1] in ('coverage','deal_link')}
    expected={row[0]:row for row in funds.coverage_facts(coverage)}
    if existing!=expected:
        raise ValueError('Fund relationships differ from the prior synchronized build')
    print('Read-only full snapshot, verified fund relationships:',len(existing))
    if scope:
        Path('public').rename(Path(os.environ['RUNNER_TEMP'])/'audited-full-snapshot')
        projected=build(view,facts,institution_facts=evidence)
        check_fund_view(coverage,projected,deferred)
        check_events(prior,event_inventory(Path('public/records')),approved)


if __name__=='__main__':
    main()
