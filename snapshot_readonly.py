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


def prior_name_projection(key, old, new):
    """Retain the published display sources when full builds add a duplicate holding URL."""
    from company_names import reviewed_names
    from institution_evidence import SEED
    from record_identity import stable_id
    label=reviewed_names().get(key)
    if (not label or not old.get('registeredName') or not old.get('nameSources')
            or old!=dict(new,nameSources=old['nameSources'])
            or any(old.get(field)!=label.get(field) for field in ('registeredName','name','archiveEvidence'))):
        raise ValueError('Changed subject or disclosure')
    # Reproduce company_names.refresh_snapshot from the same reviewed
    # display label, preserving each published portfolio source in order.
    portfolio={r['source'] for r in old.get('portfolioDisclosures',[])}
    expected=list(dict.fromkeys([*label['sources'],*(u for u in new['nameSources'] if u in portfolio)]))
    previous=set(old['nameSources'])
    complete=set(new['nameSources'])
    if (expected!=old['nameSources'] or not previous<complete
            or len(new['nameSources'])!=len(complete)):
        raise ValueError('Changed prior name source')
    # A new name URL must already be published on this very card, bound
    # to the legal company and investor in the verified holdings ledger.
    direct={(r['source'],r['name']) for r in old.get('shareholdingDisclosures',[])}
    proven={row['source'] for row in json.loads(SEED.read_bytes())
            if row.get('kind')=='holding' and row.get('companyId')==key and row.get('companyKey')
            and row.get('companyName')==old['registeredName']
            and stable_id('company',row['companyKey'])==key and (row['source'],row['institution']) in direct}
    if not complete-previous<=proven:
        raise ValueError('Unverified name source addition')
    return dict(new,nameSources=expected)


def keep_separate(kind, key, old, new, prior, added):
    """A frozen entity may only use its last signed copy if its edges are independent."""
    if not old or not new or old.get('redirect') or new.get('redirect'):
        raise ValueError('Missing or redirected frozen entity')
    href=kind+'.html?id='+key
    if any(d[0]==href or any(href==uri for _,uri in d[4]) for d in added.values()):
        raise ValueError('Reviewed event touches pending entity')
    if not old.get('name') or old['name']!=new.get('name'):
        raise ValueError('Name changed')
    def edges(row):
        links={}
        for event in row['events']:
            eid=event[0].removeprefix('deal.html?id=')
            fact=prior.get(eid)
            if event[0]!='deal.html?id='+eid or eid in links or not fact or fact[0]=='redirect':
                raise ValueError('Changed event identity')
            if kind=='company':
                if len(event)!=8 or fact!=(href,*event[1:4],tuple(sorted(map(tuple,event[4]))),
                                            tuple(sorted(event[5]))):
                    raise ValueError('Company no longer matches its published event')
            elif (len(event)!=9 or (event[7],*event[2:5])!=fact[:4]
                  or (row['name'],href) not in fact[4]):
                raise ValueError('Investor no longer matches its published event')
            links[eid]=fact
        return links
    if not old.get('events') or edges(old)!=edges(new):
        raise ValueError('Different historical relationships')
    # Do not allow a change of subject, approved classification, fund disclosures
    # or any additional ownership edges. Event labels can be rendered differently
    # after a full rebuild, but each term and both endpoints were checked above.
    variable={'events'}
    if kind=='company':
        if sorted(old.get('nameSources',[]))!=sorted(new.get('nameSources',[])):
            new=prior_name_projection(key,old,new)
        variable.update(('nameSources','aliases','formerNames'))
        for field in ('aliases','formerNames','nameSources'):
            if sorted(old.get(field,[]))!=sorted(new.get(field,[])):
                raise ValueError('Different historical '+field)
    def rest(r):
        return {k:v for k,v in r.items() if k not in variable}
    if rest(old)!=rest(new):
        raise ValueError('Different protected facts')
    return old


def retain_independent_entities(root, temp, scope, prior, additions):
    """Choose the original frozen rows before downstream projections and the exact final gate."""
    from collections import Counter,defaultdict
    from classification_scope import snapshots
    from history_queue import digest
    stamp=json.loads((temp/'classification-scope.json').read_bytes())
    source=temp/'prior-public-snapshot'
    frozen=stamp['scope']
    if frozen['fingerprint']!=scope or snapshots(frozen,source)!=stamp['records']:
        raise ValueError('Changed source for independent entities')
    current=snapshots(frozen,root)
    from reviewed_link_append import EVENT,checked_history
    if EVENT in additions:
        current=checked_history(current,stamp,root,temp)
    grouped=defaultdict(list)
    for ref,pin in stamp['records'].items():
        if current[ref]!=pin:
            path,key=ref.rsplit(':',1)
            grouped[path].append(key)
    changes=Counter()
    refused=Counter()
    errors=[]
    planned=defaultdict(dict)
    for path,keys in grouped.items():
        match=re.fullmatch(r'records/(company|institution)-[0-9a-f]{2}\.json',path)
        if not match:
            refused['protected event/index']+=len(keys)
            continue
        kind=match[1]
        def load(base):
            file=base/path
            return json.loads(file.read_bytes()) if file.is_file() else {}
        before=load(source)
        after=load(root)
        for key in keys:
            old=before.get(key) or {}
            new=after.get(key) or {}
            fields=','.join(sorted(k for k in old.keys()|new.keys() if old.get(k)!=new.get(k)))
            changes[(kind,fields)]+=1
            try:
                copy=keep_separate(kind,key,old,new,prior,additions)
                if digest(copy)!=stamp['records'][path+':'+key]:
                    raise ValueError('Wrong baseline')
                planned[path][key]=copy
            except ValueError as exc:
                refused[(kind,fields,str(exc))]+=1
                if len(errors)<8:
                    errors.append([kind,key,fields,str(exc)])
    print('Frozen row differences:',changes,'blocked:',refused,errors,flush=True)
    if refused:
        raise ValueError('Cannot prove independent frozen records')
    for path,kept in planned.items():
        target=root/path
        data=json.loads(target.read_bytes())
        data.update(kept)
        target.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))
    final=snapshots(frozen,root)
    if EVENT in additions:
        final=checked_history(final,stamp,root,temp)
    if final!=stamp['records']:
        raise ValueError('Frozen row selection did not preserve the exact receipt')
    print('Original independent records selected:',sum(map(len,planned.values())))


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


def verify_disclosures(base, root):
    from collections import Counter
    fields=('registrationDisclosures','portfolioDisclosures','shareholdingDisclosures')
    for kind in ('company','institution'):
        def inventory(folder):
            result={}
            for file in (folder/'records').glob(kind+'-??.json'):
                for k,row in json.loads(file.read_bytes()).items():
                    for field in fields:
                        if field in row:
                            result[k,field]=row[field]
            return result
        prior=inventory(base)
        current=inventory(root)
        if prior!=current:
            diff=[pair for pair in prior.keys()|current.keys() if prior.get(pair)!=current.get(pair)]
            print('Changed disclosures',len(diff),sorted(diff)[:6])
            raise ValueError('Approved investment disclosures changed')
        print('Preserved',kind,'disclosure rows:',Counter(f for _,f in prior))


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
        # D1 also contains queued portfolio observations outside this release.
        # Use the exact previous reviewed disclosures on both sides, after the
        # full D1 comparison above. Refuse if any published evidence differs.
        base=Path(os.environ['RUNNER_TEMP'])/'prior-public-snapshot'
        published=institutions.compile_evidence(json.loads(institutions.SEED.read_text()))
        verify_facts(evidence,published)
        projected=build(view,facts,institution_facts=published)
        verify_disclosures(base,Path('public'))
        check_fund_view(coverage,projected,deferred)
        current=event_inventory(Path('public/records'))
        check_events(prior,current,approved)
        retain_independent_entities(Path('public'),Path(os.environ['RUNNER_TEMP']),scope,prior,
                                    {k:current[k] for k in approved})


if __name__=='__main__':
    main()
