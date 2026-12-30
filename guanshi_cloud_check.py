"""Read-only preflight for the existing Guanshi executor. Never acquires a publish lock."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.request import Request, urlopen
from zipfile import ZipFile

from release_order import blocked

REPO = 'EthanShang777/guanshi-pilot'
BASE = 'repos/' + REPO
STATE = 'codex/company-classification-state'
QUEUE = 'codex/history-daily-queue'
FILE = 'classification-state.json'
LIMIT = 125_000_000


def request(path, raw=False):
    accept = 'application/vnd.github.raw+json' if raw else 'application/vnd.github+json'
    if not path.startswith(BASE+'/') and path != BASE:
        raise ValueError('Unexpected API path')
    token = os.getenv('GH_TOKEN') or os.getenv('GITHUB_TOKEN')
    if shutil.which('gh') and not token:
        body = subprocess.check_output(['gh','api','--hostname','github.com','-H','Accept: '+accept,path],
                                       timeout=100)
    else:
        headers = {'Accept':accept,'User-Agent':'guanshi-read-only-check'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        with urlopen(Request('https://api.github.com/'+path,headers=headers),timeout=60) as response:
            body = response.read(LIMIT+1)
    if len(body)>LIMIT:
        raise ValueError('Oversize API response')
    return body if raw else json.loads(body)


def heads(get):
    result = {}
    for branch in ('main', STATE, QUEUE):
        ref = get(BASE+'/git/ref/heads/'+branch)
        obj = ref['object']
        if (ref['ref'] != 'refs/heads/'+branch or obj['type'] != 'commit'
                or not re.fullmatch('[0-9a-f]{40}',obj['sha'])):
            raise ValueError('Unexpected Git ref')
        result[branch] = obj['sha']
    return result


def runs(get):
    page = get(BASE+'/actions/runs?per_page=100')
    rows = page['workflow_runs']
    if not rows or page['total_count'] < len(rows):
        raise ValueError('Missing Actions history, cannot infer idle')
    if any(r['repository']['id'] != 1469661406 or not r['status'] for r in rows):
        raise ValueError('Invalid run identity or status')
    active = [r['id'] for r in rows if r['status']!='completed']
    if active:
        raise ValueError('Active runs: '+str(active))
    return rows[0]['id']


def state_summary(raw, blob):
    if (blob['type']!='blob' or blob['path']!=FILE or not 0 < len(raw)==blob['size']<=LIMIT
            or subprocess.check_output(['git','hash-object','--stdin'],input=raw,
                                       timeout=30).decode().strip()!=blob['sha']):
        raise ValueError('State does not match remote object')
    state = json.loads(raw)
    if not isinstance(state['companies'],dict) or not state['companies']:
        raise ValueError('Missing inventory')
    if state.get('pendingClassificationDelivery'):
        raise ValueError('Pending classification delivery')
    return dict(blob=blob['sha'],bytes=len(raw),inventory=len(state['companies']),
                primaryPending=len(state['primaryReviewPending']),
                # An inventory change invalidates the previous scan sample.
                # Never substitute an older publication ID as selection input.
                selectionInput=state['batchObservation']['run'] if 'batchObservation' in state else None,
                pendingDelivery=False)


def state_bytes(commit, archive):
    if archive:
        name = 'company-classification-state/'+FILE
        with ZipFile(archive) as z:
            if z.namelist().count(name)!=1 or z.getinfo(name).file_size>LIMIT:
                raise ValueError('Invalid state archive')
            return z.read(name)
    local = subprocess.run(['git','show',commit+':'+FILE],capture_output=True,timeout=60)
    if local.returncode==0:
        return local.stdout
    return request(BASE+'/contents/'+FILE+'?ref='+commit,raw=True)


def probe(archive=None,get=request,read=state_bytes):
    repo = get(BASE)
    if (repo['id']!=1469661406 or repo['full_name']!=REPO or repo['default_branch']!='main'
            or repo['archived']):
        raise ValueError('Wrong or archived repository')
    refs = heads(get)
    latest = runs(get)
    tree = get(BASE+'/git/trees/'+refs[STATE])
    if tree['truncated']:
        raise ValueError('Incomplete state tree')
    blob, = [f for f in tree['tree'] if f['path']==FILE]
    state = state_summary(read(refs[STATE],archive),blob)
    reason = blocked(REPO,get,scoped=True)
    if reason:
        raise ValueError(reason)
    if heads(get)!=refs or runs(get)!=latest:
        raise ValueError('Remote snapshot advanced during preflight')
    return dict(repository=REPO,repoId=repo['id'],refs=refs,latestRun=latest,
                state=state,observedPushPermission=repo.get('permissions',{}).get('push'),
                readOnly=True,lockAcquired=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,help='Existing Actions state zip, checked against live Git object')
    try:
        print(json.dumps(probe(parser.parse_args().archive)))
    except Exception as error:
        print('Cloud preflight unavailable:',type(error).__name__,str(error)[:180],file=sys.stderr)
        sys.exit(1)
