"""Recheck exact new financing links against a fresh build and the public copy."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import hashlib,json

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def backlinks(record,links):
    if not isinstance(record,dict) or record.get('redirect') or not record.get('name'):return None
    subset=[row for row in record['events'] if row[0] in links]
    if not subset or len(subset)!=len({row[0] for row in subset}):return None
    return digest([record['name'],sorted(subset,key=lambda row:row[0])])

def registry_fields(record,kind,country):
    if kind=='deal' and record.get('country')==record.get('location')==country:
        return dict(record,country='',location='')
    if kind=='company' and record.get('location')==country:
        return dict(record,location='')
    if kind=='search' and record[10]==country:
        return record[:10]+['']+record[11:]

def reviewable(web,entries,root=Path('public')):
    """Return full new fingerprints only for reviewed representation changes."""
    from record_identity import stable_id
    import csv
    @lru_cache(maxsize=12)
    def records(name):
        data=json.loads((root/name).read_bytes())
        return {x[0]:x for x in data} if isinstance(data,list) else data
    result=dict(web)
    owners={ref:entry for entry in entries for ref in entry['web']}
    for entry in entries:
        if len(entry['files'])!=1 or not entry['replay'].get('eventInserts'):continue
        path=next(iter(entry['files']))
        if not path.startswith('historical-financing/') or not path.endswith('.csv'):continue
        if '-verified-' not in path:continue
        payload=Path(path).read_bytes()
        if hashlib.sha256(payload).hexdigest()!=entry['files'][path][1]:raise ValueError('Changed queue CSV')
        countries=defaultdict(set)
        links=set()
        for row in csv.DictReader(payload.decode('utf-8-sig').splitlines()):
            eid=stable_id('event',row['event_id'])
            links.add('deal.html?id='+eid)
            if row['company_id'].startswith('co:cn_uscc:'):
                cid=stable_id('company',row['company_id'])
                countries['company'].add(cid)
                countries['deal'].add(eid)
                countries['search'].add(eid)
        for ref,old in entry['web'].items():
            if owners[ref] is not entry or not old:continue
            name,ident=ref.split(':')
            kind=name.split('/')[1].split('-')[0]
            pin=entry.get('pinnedBacklinks',{}).get(ref)
            if not (kind=='institution' and pin or ident in countries[kind]):continue
            item=records(name).get(ident)
            if not item or digest(item)==old:continue
            if kind=='institution':
                if backlinks(item,links)!=pin:continue
            else:
                original=registry_fields(item,kind,'中国')
                if not original or digest(original)!=old:continue
            result[ref]=digest(item)
    source = None
    for ref, old in web.items():
        if not old or not ref.startswith('records/company-') or result[ref] != old:
            continue
        name, ident = ref.split(':')
        item = records(name).get(ident)
        if not item or digest(item) == old or 'classification' not in item:
            continue
        if source is None:
            source = json.loads(Path('company-classifications.json').read_bytes())['companies']
        if classification_delta(item, ident, old, source):
            result[ref] = digest(item)
    return result


def classification_delta(item, ident, frozen, source):
    """Accept a new non-product status only, with two independent exact fingerprints."""
    if not isinstance(item, dict) or item.get('redirect') or not item.get('name'):
        return False
    status = item.get('classification')
    if not isinstance(status, dict) or status.get('status') not in {'queued', 'identity_conflict'}:
        return False
    if (status.get('companyId') != ident or status.get('name') != item['name']
            or status.get('products') != [] or status.get('evidence') != []
            or status.get('usingLastVerified') or status.get('verifiedAt')
            or digest(source.get(ident)) != digest(status)):
        return False
    return digest({k:v for k,v in item.items() if k != 'classification'}) == frozen
