"""One pending full research snapshot. Persist metadata only, outside main."""
import base64
from datetime import date
from hashlib import sha256
import json
import re
from uuid import uuid4

from classification_publish import api, command
from dots_research import REPO
from research_cycle import require

REF = 'heads/codex/research-delivery'
ROOT = 'repos/' + REPO
FILE = 'delivery.json'
LIMIT = 2
STATES = {'saved', 'waiting_snapshot', 'waiting_daily', 'reserved', 'requested',
          'uncertain', 'readback_pending', 'verified', 'expired', 'review', 'unavailable'}


def fingerprint(reports, issue, archive):
    raw = json.dumps([reports, issue, archive], ensure_ascii=False, sort_keys=True,
                     separators=(',', ':'), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def validate(record):
    require(set(record) == {'version','edition','status','bases','origin','reason'}
            and record['status'] in STATES and re.fullmatch('[0-9a-f]{64}', record['version'])
            and date.fromisoformat(record['edition']).isoformat() == record['edition']
            and isinstance(record['bases'],list) and len(record['bases']) <= LIMIT
            and all(re.fullmatch('[1-9][0-9]*', b) for b in record['bases'])
            and len(set(record['bases'])) == len(record['bases'])
            and re.fullmatch('[1-9][0-9]*', record['origin'])
            and re.fullmatch('[a-z_]{0,32}',record['reason']), 'Invalid delivery checkpoint')
    require(record['bases'] or record['status'] not in
            {'reserved','requested','uncertain','readback_pending'}, 'Missing publication base')


class Store:
    """Compare-and-swap by fast-forward only. Branch contains no research or source files."""
    def __init__(self):
        refs = api(ROOT+'/git/matching-refs/'+REF)
        match = [r for r in refs if r['ref'] == 'refs/'+REF]
        self.head = None
        self.record = None
        if match:
            item, = match
            self.head = item['object']['sha']
            require(re.fullmatch('[a-f0-9]{40}',self.head), 'Invalid queue head')
            data = api(f'{ROOT}/contents/{FILE}?ref={self.head}')
            self.record = json.loads(base64.b64decode(data['content']))
            validate(self.record)

    def save(self, record):
        validate(record)
        if self.record == record:
            return
        tree = api(ROOT+'/git/trees', {'tree':[dict(path=FILE,mode='100644',type='blob',
                            content=json.dumps(record,sort_keys=True)+'\n')]})
        commit = api(ROOT+'/git/commits', dict(message=f'Research delivery checkpoint {uuid4().hex} [skip ci]',
                     tree=tree['sha'], parents=[self.head] if self.head else []))
        sha = commit['sha']
        if self.head:
            result = command('gh','api',ROOT+'/git/refs/'+REF,'--method','PATCH','--input','-',
                             input=json.dumps(dict(sha=sha,force=False)))
            ref = json.loads(result.stdout)
        else:
            ref = api(ROOT+'/git/refs',dict(ref='refs/'+REF,sha=sha))
        require(ref['ref']=='refs/'+REF and ref['object']['sha']==sha, 'Checkpoint not confirmed')
        self.head, self.record = sha, record


class Delivery:
    def __init__(self, store, version, edition, run):
        self.store = store
        previous = store.record
        if previous:
            validate(previous)
            require(edition >= previous['edition'], 'Older edition cannot replace the queue')
        if not previous or previous['version'] != version:
            # The publisher verifies the complete index, daily and cumulative updates.
            # Never send an old edition after a newer accepted snapshot supersedes it.
            store.save(dict(version=version,edition=edition,origin=str(run),
                            status='saved',bases=[],reason=''))
        require(store.record['edition'] == edition, 'Inconsistent edition')

    @property
    def status(self):
        return self.store.record['status']

    def mark(self, status, reason=''):
        self.store.save(dict(self.store.record,status=status,reason=reason))
        return status

    def reserve(self, base):
        record = self.store.record
        if self.status in ('reserved','uncertain','review','expired'):
            return False
        if base in record['bases']:
            return False
        if len(record['bases']) >= LIMIT:
            self.mark('review','attempt_limit')
            return False
        self.store.save(dict(record,status='reserved',reason='',bases=record['bases']+[base]))
        return True
