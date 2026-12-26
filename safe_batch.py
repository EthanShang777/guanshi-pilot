"""Stage a baseline-first introduction batch in a new local Pages directory."""
import argparse
from contextlib import redirect_stdout
import sys
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

import publication_guard as guard
from company_enrichment import evidence, existing_business
from issuer_quarantine import components, digest, timeline


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(folder):
    """Bind all file names and contents, including the static site outside records."""
    files = []
    require(folder.is_dir() and not folder.is_symlink(), 'Invalid snapshot')
    for path in sorted(folder.rglob('*')):
        require(not path.is_symlink(), 'Snapshot contains a link')
        if path.is_dir():
            continue
        require(path.is_file(), 'Unexpected snapshot entry')
        files.append((path.relative_to(folder).as_posix(),sha256(path.read_bytes()).hexdigest()))
    return dict(files)


def fingerprint(folder):
    return digest(inventory(folder))


def shards(root, kind):
    result = {}
    for path in root.glob(kind+'-??.json'):
        for k,row in guard.read(path).items():
            require(k[:2]==path.stem[-2:] and k not in result,'Misplaced or duplicate record')
            if not row.get('redirect'):
                result[k] = row
    return result


def load(root, name):
    return guard.read(root/(name+'.json'))


def write(root, name, obj):
    (root/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')))


def inspect(root):
    marker = load(root,'company-coverage')
    result = guard.snapshot(root,marker['run'],candidate=True)
    finance = result.pop('financing')
    require('quarantine' in finance['issuerAudit'],'Missing issuer audit')
    return result,finance


def scope(finance, old, new, base, candidate):
    cases = finance['issuerAudit']['quarantine']
    errors = {tuple(e) for e in finance['errors']}
    require(errors and all(e[0] in ('issuer_legal_split','issuer_credit_split') for e in errors)
            and errors == {tuple(e) for case in cases for e in case['conflicts']},
            'Only fully classified issuer splits can be isolated')
    # Include counted owners, shared timelines and historical links from BOTH trees.
    edges = {k:set(timeline(row)) for k,row in old.items()}
    for k,row in new.items():
        edges.setdefault(k,set()).update(timeline(row))
    for root in (base,candidate):
        redirects = load(root,'identity')['deal']
        for year in load(root,'manifest')['years']:
            for row in load(root,'search-'+str(year)):
                key = row[11].removeprefix('company.html?id=')
                require(key in edges, 'Unknown financing owner')
                edges[key].add(row[0])
        for k,ids in edges.items():
            ids.update(redirects[e] for e in list(ids) if e in redirects)
    for case in cases:
        for k in case['companies']:
            require(k in old and k in new, 'Missing safe company version')
            edges[k].update(case['events'])
    held = {k for group in components(errors,edges) for k in group}
    require(held and held <= old.keys() and held <= new.keys()
            and all(set(case['companies']) <= held for case in cases),'Incomplete isolation')
    return held


def proposals(base, candidate, before, after, finance, state):
    old,new = (shards(root,'company') for root in (base,candidate))
    require(old.keys()==before['rows'].keys() and new.keys()==after['rows'].keys(),
            'Incomplete company records')
    held = scope(finance,old,new,base,candidate)
    left,right = (shards(root,'company-overview') for root in (base,candidate))
    briefs = load(base,'answer-briefs')
    next_briefs = load(candidate,'answer-briefs')
    excluded = held.union(before['window'],after['window'])
    shared = set()
    def collect_urls(value):
        if isinstance(value,dict):
            for part in value.values():
                collect_urls(part)
        elif isinstance(value,(tuple,list)):
            for part in value:
                collect_urls(part)
        elif isinstance(value,str) and value.startswith(('https://','http://')):
            shared.add(value)
    for root,rows,views in ((base,old,left),(candidate,new,right)):
        profiles = load(root,'financing-profiles')
        facts = load(root,'recent-company-evidence')['facts']
        excluded.update(profiles)
        excluded.update(facts)
        for k in held:
            collect_urls([rows[k],views[k],profiles.get(k),facts.get(k)])
            excluded.update(peer['id'] for peer in views[k].get('peers',()))
    for field in ('profileChecks','subsectorChecks'):
        shared.update(url for url,check in state[field].items() if check.get('id') in held)
    for k in held:
        collect_urls([state['issuerChecks'].get(k),state.get('businessQueue',{}).get('facts',{}).get(k)])
    # Reproduce the evidence binding against each version independently.
    def verified(rows):
        return {k:obj for k,reason,obj in evidence(state,rows) if reason in ('headline','terms')}
    prior,current = verified(old),verified(new)
    updates = {}
    for k in sorted((prior.keys() & current.keys()) - excluded):
        item = current[k]
        intro = {field:v for field,v in item.items() if field!='hash' and v}
        if (item['url'] in shared or old[k].get('identityCandidates')
                or (old[k].get('classification') or {}).get('status')=='identity_conflict'
                or prior[k]!=item or old[k]!=new[k] or briefs.get(k)!=next_briefs.get(k)
                or existing_business(old[k],briefs.get(k) or {})
                or left[k].get('intro')==intro or dict(left[k],intro=intro)!=right[k]
                or left[k].get('recentBusiness') or left[k].get('financingProfile')
                or any(peer['id'] in held for peer in left[k].get('peers',()))
                or after['rows'][k][2]<before['rows'][k][2]):
            continue
        updates[k] = intro
    require(updates,'No independent introductions')
    return held,updates


def apply_batch(root, run, updates):
    from business_queue import cohort
    members = cohort()
    status,progress = Counter(),Counter()
    briefs = load(root,'answer-briefs')
    seen = set()
    for path in sorted(root.glob('company-overview-??.json')):
        data = guard.read(path)
        rows = load(root,'company-'+path.stem[-2:])
        changed = False
        for k,info in data.items():
            if k in updates:
                info['intro'] = updates[k]
                changed = True
            intro = info.get('intro') or {}
            # Count rendered coverage. Old per-company rejection reasons are unavailable.
            if existing_business(rows[k],briefs.get(k) or {}):
                reason = 'existing'
            elif intro.get('title') and intro.get('url'):
                reason = 'headline'
            elif intro.get('terms') and intro.get('url'):
                reason = 'terms'
            else:
                reason = 'uncovered'
            status[reason] += 1
            if k in members:
                progress[reason] += 1
            seen.add(k)
        if changed:
            write(root,path.stem,data)
    marker = load(root,'company-coverage')
    require(len(seen)==marker['companies'] and updates.keys()<=seen,'Incomplete overview')
    progress['inactive'] = len(members-seen)
    introduced = status['headline']+status['terms']
    marker.update(run=run,status=dict(status),introduced=introduced,matched=introduced,
                  batch=dict(baseline=marker['run'],updated=len(updates)))
    marker['businessQueue'].update(total=len(members),status=dict(progress),
        covered=sum(progress[k] for k in ('headline','terms','existing')))
    review = marker.get('headlineReview',{})
    if 'retained' in review:
        review['retained'] = sorted(set(review['retained'])-updates.keys())
    write(root,'company-coverage',marker)
    for name in ('classification-levels','recent-financing-company-audit'):
        write(root,name,dict(load(root,name),run=run))


def verify_delta(base, root, updates, original, output):
    allowed = {'records/'+name+'.json' for name in
               ('company-coverage','publication-coverage','classification-levels',
                'recent-financing-company-audit')}
    allowed.update('records/company-overview-'+k[:2]+'.json' for k in updates)
    require(original.keys()==output.keys() and
            all(original[k]==output[k] for k in original.keys()-allowed),
            'Unexpected file change')
    for name in ('classification-levels','recent-financing-company-audit'):
        require(dict(load(base,name),run=load(root,'company-coverage')['run'])==load(root,name),
                'Unexpected change to receipt content')
    # A score comparison alone cannot detect replacing a held headline with another.
    for path in base.glob('company-overview-??.json'):
        expected = guard.read(path)
        for k in expected.keys() & updates.keys():
            expected[k]['intro'] = updates[k]
        require(guard.read(root/path.name)==expected, 'Unexpected overview mutation')


def stage(published, candidate, output, state, pin, run, *, expected_report=None):
    """Inputs are local, immutable snapshots. No network, dispatch or deployment."""
    roots = [p.resolve() for p in (published,candidate,output)]
    require(not output.exists() and not output.is_symlink() and all(
        not a.is_relative_to(b) for i,a in enumerate(roots) for j,b in enumerate(roots) if i!=j),
        'Use separate trees and a fresh output path')
    files = inventory(published)
    require(digest(files)==pin,'Untrusted baseline')
    source = fingerprint(candidate)
    base, proposed = published/'records',candidate/'records'
    require(load(base,'company-coverage').get('publicationGuard')==1,'Unguarded baseline')
    before,original = inspect(base)
    require(not original['errors'] and before==guard.read(base/guard.INDEX),'Unsafe baseline')
    after,finance = inspect(proposed)
    require(all(re.fullmatch('[1-9][0-9]*',v) for v in (before['run'],after['run'],run))
            and len({before['run'],after['run'],run})==3,'Invalid release identifiers')
    identity = load(base,'identity')
    require(identity==load(proposed,'identity'),'Identity revision changed')
    held,updates = proposals(base,proposed,before,after,finance,state)
    if expected_report is not None:
        # Reconstruct the entire failed gate, including the exact issuer revisions.
        actual = guard.compare(before,after,identity['company'])
        actual['financing'] = finance
        actual['batchInputs'] = dict(candidate=source,evidence=digest(state),
                                     marker=digest(load(base,'company-coverage')))
        require(digest(actual)==digest(expected_report),'Failed gate no longer matches inputs')
        require(all(loss['fields']==['business'] and loss['id']==loss.get('target')
                    and loss['id'] in held for loss in actual['losses']),
                'Unrelated coverage loss')
    with TemporaryDirectory(dir=output.parent) as tmp:
        site = Path(tmp)/'site'
        shutil.copytree(published,site,symlinks=True)
        require(fingerprint(site)==pin,'Snapshot changed while copying')
        root = site/'records'
        apply_batch(root,run,updates)
        result,final = inspect(root)
        comparison = guard.compare(before,result,identity['company'])
        require(not final['errors'] and not comparison['losses'] and not comparison['reducedTotals'],
                'Batch failed publication gates')
        require(all(row==result['rows'][k] for k,row in before['rows'].items() if k not in updates),
                'Unrelated coverage changed')
        write(root,Path(guard.INDEX).stem,result)
        output_files = inventory(site)
        verify_delta(base,root,updates,files,output_files)
        report = dict(run=run,baseline=pin,candidate=source,evidence=digest(state),output=digest(output_files),
                      updated=sorted(updates),held=sorted(held),quarantine=finance['issuerAudit']['quarantine'])
        require(fingerprint(published)==pin and fingerprint(candidate)==source and not output.exists(),
                'Inputs or destination changed')
        site.rename(output)
        return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('published','candidate','output','state'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--pin',required=True)
    parser.add_argument('--run',required=True)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report = stage(args.published,args.candidate,args.output,guard.read(args.state),args.pin,args.run)
    print(json.dumps(report))
