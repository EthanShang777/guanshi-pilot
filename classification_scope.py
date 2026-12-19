"""Build and enforce the exact historical protection scope of a classification release."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import base64
import json
from pathlib import Path
import re
import os
from urllib.request import urlopen
from urllib.error import HTTPError
from http.client import HTTPException
import time

from history_queue import BRANCH, PUBLIC_PATH, QUEUE_FILE, digest, public_rows, SITE

MAPS = ('companies', 'profileDecisions', 'subsectorDecisions')
ID = re.compile('[0-9a-f]{24}')


def queue_scope(repository, get):
    base = f'repos/{repository}/git'
    tree = get(f'{base}/trees/{BRANCH}?recursive=1')
    if tree.get('truncated') or not any(row['path']=='receipts' for row in tree['tree']):
        raise ValueError('Incomplete historical queue')
    ready = sorted((row['path'], row['sha']) for row in tree['tree']
                   if row['path'].startswith('ready/') and row['type']=='blob')
    def read(item):
        path, sha = item
        if not QUEUE_FILE.fullmatch(path.removeprefix('ready/')):
            raise ValueError('Unexpected historical queue entry')
        blob = get(f'{base}/blobs/{sha}')
        entry = json.loads(base64.b64decode(blob['content']))
        if entry.get('schema') != 1 or not entry.get('web') or not entry.get('batches'):
            raise ValueError('Incomplete historical version')
        return entry
    with ThreadPoolExecutor(max_workers=6) as pool:
        entries = list(pool.map(read,ready))
    return scope_from_entries(entries,ready)


def scope_from_entries(entries, versions):
    refs = set()
    for entry in entries:
        for ref in entry['web']:
            path, ident = ref.rsplit(':',1)
            if not PUBLIC_PATH.fullmatch(path) or not ID.fullmatch(ident):
                raise ValueError('Unexpected historical public record')
            refs.add(ref)
    return {'fingerprint':digest(versions), 'versions':len(versions), 'refs':sorted(refs)}


def company_href(value):
    if not isinstance(value,str) or not value.startswith('company.html?id='):
        return None
    ident = value.removeprefix('company.html?id=')
    return ident if ID.fullmatch(ident) else None


def scope_companies(scope, read, old, new):
    """Company rows are pinned; protected institution/deal/search name links are pinned
    only when a different new name could change those complete frozen records."""
    direct = set()
    related = set()
    files = sorted({ref.rsplit(':',1)[0] for ref in scope['refs']
                    if ref.startswith(('records/institution-','records/deal-','records/search-'))})
    with ThreadPoolExecutor(max_workers=6) as pool:
        data = dict(zip(files,pool.map(read,files)))
    for ref in scope['refs']:
        path, ident = ref.rsplit(':',1)
        row = data.get(path,{}).get(ident)
        if path.startswith('records/company-'):
            direct.add(ident)
        elif path.startswith('records/institution-') and row:
            related.update(company_href(event[7]) for event in row.get('events',[]) if len(event)>7)
        elif path.startswith('records/deal-') and row:
            related.add(company_href(row.get('companyHref')))
        elif path.startswith('records/search-') and row and len(row)>11:
            related.add(company_href(row[11]))
    def name(value,key):
        return value.get('profileDecisions',{}).get(key,{}).get('name')
    return direct | {key for key in related if key and name(old,key)!=name(new,key)}


def partial_result(old, new, held):
    result = deepcopy(new)
    changed = set()
    for field in MAPS:
        before = old.get(field,{})
        after = result.setdefault(field,{})
        for key in held:
            if before.get(key)==after.get(key):
                continue
            changed.add(key)
            if key in before:
                after[key]=deepcopy(before[key])
            else:
                after.pop(key,None)
    if changed:
        from classification_worker import GOOD
        counts=Counter(row['status'] for row in result['companies'].values())
        total=len(result['companies'])
        verified=sum(counts[status] for status in GOOD)
        result['coverage']={'total':total,'verified':verified,'multiBusiness':counts['multi_business'],
                            'awaitingVerification':total-verified,'statusCounts':dict(sorted(counts.items()))}
        # The queue inventory describes actual collection progress, including held
        # work. Explicitly identify how many of its entries are delivered.
        if 'inventoryCoverage' in result:
            result['inventoryCoverage']['publishedEntries']=total
        result['publicationScope']={'heldCompanies':sorted(changed)}
    else:
        result.pop('publicationScope',None)
    return result, changed


def snapshots(scope, root):
    groups={}
    for ref in scope['refs']:
        path, ident=ref.rsplit(':',1)
        groups.setdefault(path,[]).append(ident)
    result={}
    for path, ids in groups.items():
        target=root/path
        rows=public_rows(target.read_bytes()) if target.exists() else {}
        for ident in ids:
            result[path+':'+ident]=digest(rows[ident]) if ident in rows else None
    return result


def live_records(path):
    url=SITE+path+'?classification-scope='+os.environ.get('GITHUB_RUN_ID','local')
    for attempt in range(3):
        try:
            with urlopen(url,timeout=30) as response:
                return public_rows(response.read())
        except HTTPError as error:
            if error.code==404:
                return {}
            if error.code not in (429,500,502,503,504) or attempt==2:
                raise
        except (OSError,HTTPException,ValueError):
            if attempt==2:
                raise
        time.sleep(2**(attempt+1))


def page_guard(mode, fingerprint, root, receipt, repository, get):
    scope=queue_scope(repository,get)
    if scope['fingerprint']!=fingerprint:
        raise ValueError('Historical ready versions changed; wait for a fresh classification scope')
    fixed=snapshots(scope,root)
    if mode=='before':
        receipt.write_text(json.dumps({'scope':scope,'records':fixed},sort_keys=True))
        return
    before=json.loads(receipt.read_text())
    if before['scope']!=scope or before['records']!=fixed:
        different=[ref for ref,value in fixed.items() if value!=before['records'].get(ref)]
        raise ValueError('Classification would modify frozen historical records: '+','.join(different[:10]))
    print('Classification scope preserved:',scope['versions'],'versions;',len(fixed),'exact public records')


if __name__=='__main__':
    import sys
    from classification_publish import api
    if sys.argv[1] not in ('before','after'):
        raise ValueError('Invalid classification scope operation')
    page_guard(sys.argv[1],sys.argv[2],Path('public'),Path(sys.argv[3]),os.environ['GITHUB_REPOSITORY'],api)
