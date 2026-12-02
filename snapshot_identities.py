"""Replay reviewed company identities on a previously published public financing snapshot."""
from collections import defaultdict
import json
from record_identity import flatten, reviewed_rules, stable_id


def refresh_snapshot_identities(records):
    def load(path):
        return json.loads(path.read_bytes())
    def write(path,data):
        path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))
    rules=reviewed_rules()
    identity=load(records/'identity.json')
    shards={p.stem[-2:]:load(p) for p in records.glob('company-??.json')}
    companies={k:v for shard in shards.values() for k,v in shard.items() if 'redirect' not in v}
    reviewed={stable_id('company',member):stable_id('company',r['id'])
              for r in rules['companies'] for member in r['memberIds']}
    moves={k:v for k,v in reviewed.items() if k in companies and v in companies and k!=v}
    if not moves:
        refresh_related(records,identity,companies,shards,load,write)
        return
    labels={stable_id('company',r['id']):r for r in rules['companies']}
    changed=set(moves.values())
    members=defaultdict(list)
    for old,current in moves.items():members[current].append(old)
    for current,olds in members.items():
        target=companies[current]
        events={e[0]:e for key in [current,*olds] for e in companies[key]['events']}
        target['events']=sorted(events.values(),key=lambda e:(e[1],e[0]),reverse=True)
        label=labels[current]
        target.update(name=label['name'],registeredName=label['registeredName'],
                      aliases=list(dict.fromkeys([*target.get('aliases',[]),*label['aliases'],label['registeredName']])),
                      nameSources=label['sources'],formerNames=label.get('formerNames',[]))
        for old in olds:
            original=companies.pop(old)
            for key,val in original.items():
                if key in {'research','registration','profile'} and val:
                    if target.get(key) and target[key]!=val:
                        raise ValueError(f'Conflicting retained company {key}: {old} -> {current}')
                    target[key]=val
                elif key in {'shareholdingDisclosures','portfolioDisclosures'} and val:
                    target[key]=[r for i,r in enumerate(target.get(key,[])+val) if r not in (target.get(key,[])+val)[:i]]
            shards[old[:2]][old]={'redirect':current}
    canonical=flatten(identity['company']|moves,companies)
    for old,current in canonical.items():
        if old in identity['company'] and current!=identity['company'][old]:
            shards[old[:2]][old]={'redirect':current}
    identity['company']=canonical
    identity['version']=rules['version']
    identity['names']['company']={k:companies[k]['name'] for k in sorted(set(canonical.values()))}
    write(records/'identity.json',identity)
    for prefix in {k[:2] for k in [*moves,*changed,*canonical]}:
        write(records/f'company-{prefix}.json',shards[prefix])
    manifest=load(records/'manifest.json')
    years=set(manifest['years'])
    latest={}
    def resolve(href):
        raw=href.removeprefix('company.html?id=')
        return moves.get(raw,raw)
    for pattern in ['deal-??.json','institution-??.json','search-*.json']:
        for path in records.glob(pattern):
            if pattern.startswith('search') and path.stem[7:] not in years:continue
            data=load(path);dirty=False
            if pattern.startswith('deal'):
                for row in data.values():
                    current=resolve(row.get('companyHref',''))
                    if current not in changed:continue
                    label=labels[current]
                    row.update(companyHref='company.html?id='+current,identityAdjusted=True,
                               aliases=list(dict.fromkeys([row['company'],*row.get('aliases',[]),label['registeredName'],*label['aliases']])) )
                    row['company']=label['name'];dirty=True
                    if companies[current]['events'][0][0]==row['href']:latest[current]=row
            else:
                entries=data if isinstance(data,list) else (e for r in data.values() for e in r.get('events',[]))
                pos=11 if isinstance(data,list) else 7
                for e in entries:
                    current=resolve(e[pos])
                    if current in changed:
                        if pos==11:e[2]=list(dict.fromkeys([e[1],*e[2],labels[current]['registeredName'],*labels[current]['aliases']]))
                        e[1]=labels[current]['name'];e[pos]='company.html?id='+current;dirty=True
                if not isinstance(data,list):
                    for institution in data.values():
                        for holding in [*institution.get('portfolioDisclosures',[]),*institution.get('shareholdingDisclosures',[])]:
                            key=resolve(holding.get('href',''))
                            if key in changed:
                                holding.update(href='company.html?id='+key,name=labels[key]['name']);dirty=True
                        for sale in [*institution.get('saleEvents',[]),*institution.get('advisoryEvents',[])]:
                            key=resolve(sale.get('companyHref',''))
                            if key in changed:
                                sale.update(companyHref='company.html?id='+key,company=labels[key]['name']);dirty=True
            if dirty:write(path,data)
    for k,d in latest.items():
        profile=companies[k]
        profile['location']=d['location']
        if profile.get('primaryId') in ('','unknown') and d['sectorId']!='unknown':
            profile.update(primary=d['sector'],sub=d['sub'],sector=d['sub'] or d['sector'],primaryId=d['sectorId'],subId=d['subId'])
        write(records/f'company-{k[:2]}.json',shards[k[:2]])
    # The directory uses shared indices in consecutive blocks of 30 rows.
    lookup=load(records/'company-lookup.json')
    indices={}
    for offset in range(0,len(lookup),30):
        rows=load(records/f'company-summary-{offset//30}.json')
        for i,row in enumerate(rows):indices[row[0]]=(row,lookup[offset+i])
    for current,olds in members.items():
        summary,index=indices[current];d=latest[current];label=labels[current]
        summary[:10]=[current,label['name'],d['location'],d['sub'] or d['sector'],d['day'],d['stage'],d['amount'],d['parties'],len(companies[current]['events']),d['href']]
        for old in olds:
            _,other=indices.pop(old)
            for field in (1,2,3):
                for v in other[field]:
                    if v not in index[field]:index[field].append(v)
        index[1]=list(dict.fromkeys([index[0],*index[1],label['registeredName'],*label['aliases']]))
        index[0]=label['name']
    ordered=sorted(indices.values(),key=lambda pair:pair[0][4],reverse=True)
    write(records/'company-lookup.json',[i for _,i in ordered])
    for offset in range(0,len(ordered),30):
        write(records/f'company-summary-{offset//30}.json',[s for s,_ in ordered[offset:offset+30]])
    for offset in range((len(ordered)+29)//30,(len(lookup)+29)//30):
        (records/f'company-summary-{offset}.json').unlink(missing_ok=True)
    page=records.parent/'companies.html'
    if page.exists():
        text=page.read_text().replace(f'data-total="{len(lookup)}"',f'data-total="{len(ordered)}"').replace(f'{len(lookup):,} 份档案',f'{len(ordered):,} 份档案')
        page.write_text(text)
    manifest['companies']=len(companies)
    write(records/'manifest.json',manifest)
    refresh_related(records,identity,companies,shards,load,write)


def refresh_related(records,identity,companies,shards,load,write):
    from collections import Counter
    from research_projection import project_profiles
    from pathlib import Path
    moves=identity['company']
    mapping_path=records/'research-company-mapping.json'
    mapping=load(mapping_path)
    profiles={v['name']:v for v in load(Path('research-library.json'))['profiles']}
    reviews=load(Path('research-projection-review.json'))
    research_moves={}
    changed=False
    for row in mapping['items']:
        if row.get('companyId') in moves:
            row['companyId']=moves[row['companyId']];changed=True
        candidates=row.get('candidates') or []
        remaining=sorted({moves.get(k,k) for k in candidates})
        confirmed=reviews.get('confirmed',{}).get(row['name'])
        if not candidates or (remaining==candidates and confirmed not in remaining):continue
        row['candidates']=remaining;changed=True
        if len(remaining)!=1 or confirmed!=remaining[0]:continue
        key=remaining[0];name=row['name'];company=companies[key]
        if key not in candidates and not set(candidates)<=moves.keys():continue
        coverage,audit=project_profiles({key:{'name':company['name'],'events':[]}},[profiles[name]],
            {key:company},lambda n:row['archive'],stable_id,review=reviews|{'confirmed':{name:key}})
        if not coverage.get(key):continue
        if company.get('research') and company['research']!=coverage[key]:
            continue
        company['research']=coverage[key];row.clear();row.update(audit['items'][0])
        research_moves.update(audit['redirects'])
        write(records/f'company-{key[:2]}.json',shards[key[:2]])
    if changed:
        mapped={k:v['research'] for k,v in companies.items() if v.get('research')}
        mapping['counts']=dict(Counter(r['mapping'] for r in mapping['items']),archives=len(mapping['items']),
            mappedCompanies=len(mapped),structuredCompanies=sum(bool(v['fields']) for v in mapped.values()))
        write(mapping_path,mapping)
    for old,current in research_moves.items():
        if old not in companies:
            identity['company'][old]=current
            identity['names']['company'][current]=companies[current]['name']
            shards[old[:2]][old]={'redirect':current}
            write(records/f'company-{old[:2]}.json',shards[old[:2]])
    if research_moves:write(records/'identity.json',identity)
    # Preserve observation dates, IDs and published wording while changing the tracked subject.
    for filename,field in [('investor-evidence','items'),('investor-evidence-basis','signals')]:
        path=records/(filename+'.json')
        if not path.exists():continue
        data=load(path);dirty=False
        for item in data.get(field,[]):
            key=item.get('companyId')
            if key in moves:
                item['companyId']=moves[key];item['companyName']=companies[moves[key]]['name'];dirty=True
        if dirty:
            write(path,data)
            if field=='signals':
                from investor_evidence import write_personal_index
                write_personal_index(records,load(records/'investor-evidence.json')['coverage'],data[field])
