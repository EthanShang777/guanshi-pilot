"""Apply checked current profile data, never substitute for dated event sectors."""
from collections import defaultdict
from pathlib import Path
import json
import re
from company_names import reviewed_names, refresh_snapshot, name_strings
from profile_evidence import SECTORS, PROJECT_SECTORS, PE, KR, QCC, LISTING, distinctive
from sector_taxonomy import ROOTS, classify_sector, has_fine_direction


def load(path):
    return json.loads(path.read_bytes())


def store(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')))


def validate(key,d):
    if not re.fullmatch('[0-9a-f]{24}',key) or not d.get('proof'):
        raise ValueError('Invalid profile decision')
    if 'name' in d and not distinctive(d['name'],d['legal']):
        raise ValueError('Invalid public name '+key)
    if 'root' in d:
        from directory_paths import PROJECT_TITLES, confirmed_project
        expected = SECTORS.get(d['label'])
        if key in PROJECT_TITLES:
            expected = expected or PROJECT_SECTORS.get(d['label'])
            if not confirmed_project(key, d.get('name'), d['legal'], d['root'], d['label'], d['proof']):
                raise ValueError('Unbound investor project '+key)
        if d['root'] not in ROOTS or expected != d['root']:
            raise ValueError('Invalid sector '+key)
    for item in d['proof']:
        src,url=item['source'],item['url']
        if item['provider']=='pedaily' and LISTING.fullmatch(src) and PE.fullmatch(url) and re.fullmatch(r'\d+',item['row']):
            continue
        if (item['provider']=='qcc' and QCC.fullmatch(src) and re.fullmatch(r'https://www\.qcc\.com/firm/[0-9a-f]{32}\.html',url)
                and re.fullmatch(r'\d+\.\d+',item['row'])):
            continue
        if item['provider']=='direct' and src==url and (PE.fullmatch(url) or KR.fullmatch(url)) and re.fullmatch('[0-9a-f]{64}',item['row']):
            continue
        raise ValueError('Invalid profile source '+key)


def business_sector(key, row, review, detail, profile):
    """Restore an independently reviewed issuer path, never an event label."""
    from profile_subsectors import validate as validate_detail
    if not review or review['decision'] != detail or not detail:
        return
    if any(row.get(f) for f in ('redirect','identityWarning','legalCandidates','identityCandidates','namesakes')):
        return
    legal = detail['legal']
    if ((row.get('registeredName') or row.get('name')) != legal
            or row.get('name') not in (legal,review['name'])
            or row.get('companyId',key) != key or row.get('id',key) != key
            or profile.get('legal',legal) != legal or profile.get('name',review['name']) != review['name']
            or profile.get('root',detail['root']) != detail['root']
            or profile.get('label',detail['raw']) != detail['raw']):
        return
    events = [e[:4] for e in row.get('events',[])]
    if not review['events'] or any(events.count(e)!=1 for e in review['events']):
        return
    validate_detail(detail,key)
    return classify_sector(detail['root'],detail['raw'])


def apply(records, source=Path('company-classifications.json')):
    if not source.exists():
        return
    document=load(source)
    decisions=document.get('profileDecisions',{})
    details=document.get('subsectorDecisions',{})
    reviews=load(Path(__file__).with_name('reviewed-company-sectors.json'))
    if not decisions and not reviews.keys() & details.keys():
        return
    manual=reviewed_names()
    by_prefix=defaultdict(list)
    for key,d in decisions.items():
        validate(key,d)
        by_prefix[key[:2]].append(key)
    for key in sorted((reviews.keys() & details.keys()) - decisions.keys()):
        by_prefix[key[:2]].append(key)
    labels={}
    sectors={}
    for prefix,keys in by_prefix.items():
        path=records/f'company-{prefix}.json'
        rows=load(path)
        changes=False
        for k in keys:
            row=rows.get(k)
            if not row or row.get('redirect'):
                continue
            d=decisions.get(k,{})
            restored=business_sector(k,row,reviews.get(k),details.get(k),d)
            if not d and not restored:
                continue
            if d and (row.get('registeredName') or row['name'])!=d['legal']:
                continue
            applied={}
            if d.get('name') and k not in manual and row['name'] in (d['legal'],d['name']):
                urls=[u for item in d['proof'] for u in (item['url'],item['source'])]
                labels[k]=dict(name=d['name'],registeredName=d['legal'],aliases=row.get('aliases',[]),
                               formerNames=row.get('formerNames',[]),sources=name_strings(row.get('nameSources',[]),urls))
                applied['name']=d['name']
            if restored or (d.get('root') and (row.get('primaryId','unknown')=='unknown' or
                    (row.get('profileEvidence',{}).get('root')==row.get('primaryId')==d['root']))):
                sector=restored or classify_sector(d['root'],d['label'])
                sectors[k]=sector
                row.update(primary=sector.name,primaryId=sector.id,sub=sector.direction,subId=sector.direction_id,
                           sector=sector.direction or sector.name,hasFineDirection=has_fine_direction(sector.name,sector.direction))
                changes=True
                if d.get('root'):
                    applied.update(root=d['root'],label=d['label'])
            if applied:
                row['profileEvidence']=dict(applied,proof=d['proof'])
                changes=True
        if changes:
            store(path,rows)
    if labels:
        refresh_snapshot(records,labels)
    if sectors:
        lookup=load(records/'company-lookup.json')
        directions=load(records/'company-directions.json')
        for path in records.glob('company-summary-*.json'):
            offset=int(path.stem.split('-')[-1])*30
            rows=load(path)
            changed=False
            for i,row in enumerate(rows):
                sector=sectors.get(row[0])
                if not sector:
                    continue
                row[3]=sector.direction or sector.name
                entry=lookup[offset+i]
                if entry[0]!=row[1]:
                    raise ValueError('Misaligned company indexes')
                entry[2]=list(dict.fromkeys([sector.name,*[v for v in entry[2] if v!='待归类']]))
                entry[3]=[[sector.name,sector.direction,list(sector.branches)]]+[
                    v for v in entry[3] if v[0] not in ('待归类',sector.name)]
                if sector.direction:
                    directions[sector.name]=sorted(set(directions.get(sector.name,[]))|{sector.direction})
                changed=True
            if changed:
                store(path,rows)
        store(records/'company-lookup.json',lookup)
        store(records/'company-directions.json',directions)
    return len(labels),len(sectors)


def verify_index(decisions, read):
    """Compare every affected ID in the same indexes used by company and industry search."""
    directory={r[0]:r for r in read('answer-companies.json')}
    parts={k:v for prefix in sorted({k[0] for k in decisions})
           for k,v in read('industry-company-'+prefix+'.json').items()}
    counts={'liveNames':0,'livePrimary':0,'notConfirmed':[]}
    for k,d in decisions.items():
        row=directory.get(k)
        part=parts.get(k)
        if not row or not part:
            counts['notConfirmed'].append(k)
            continue
        if d.get('name'):
            if row[1]==part[2]==d['name'] and d['legal'] in row[2]:
                counts['liveNames']+=1
            else:
                counts['notConfirmed'].append(k)
        if d.get('root'):
            if part[0]==d['root']:
                counts['livePrimary']+=1
            else:
                counts['notConfirmed'].append(k)
    return counts
