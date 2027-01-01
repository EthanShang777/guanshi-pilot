"""Nominate a finished, append-only portfolio snapshot for the sole daily publisher.

No database or receipt writes here. The normal publisher still freezes the
exact ref, checks D1, reconstructs the site and verifies it before acceptance.
"""
import json
import os
from pathlib import Path
import re
import subprocess
from history_queue import pending, compile_plan, digest_bytes
from institution_evidence import SEED, compile_evidence
from profile_evidence import LISTING


REPLAY = dict(eventCorrections=0, eventInserts=0, fundEvidenceWrites=0,
              institutionEvidenceWrites=1, sameInputWrites=0)


def eligible(root, queue, entries):
    if not entries or len(entries)>64:
        return False
    seen = set()
    for item in entries:
        if (set(item['files'])!={str(SEED)} or len(item['batches'])!=1
                or item['replay'] != REPLAY or len(item['web'])!=2 or len(item['browser'])!=2
                or item['perBatchProof'][str(item['batches'][0])]['replay'] != REPLAY
                or sorted(c['template'] for c in item['checks'])!=['institution_facts','institution_schema']
                or seen.intersection(item['web'])):
            return False
        seen.update(item['web'])
    files,_,_,_ = compile_plan(entries,root,queue)
    versions = files[str(SEED)]
    original = (root/SEED).read_bytes()
    if digest_bytes(original) != versions[0]:
        return False
    previous = json.loads(original)
    for version, entry in zip(versions[1:],entries,strict=True):
        body = (queue/'blobs'/version).read_bytes()
        if digest_bytes(body)!=version:
            return False
        current = json.loads(body)
        if len(current)!=len(previous)+1 or current[:-1]!=previous:
            return False
        new = current[-1]
        if new['kind']!='portfolio' or not LISTING.fullmatch(new['source']):
            return False
        fact, = compile_evidence([new])
        iid, cid = fact[2:4]
        scope = entry['perBatch'][str(entry['batches'][0])]
        checks = [c for c in entry['checks'] if c['template']=='institution_facts']
        expected = {f'records/institution-{iid[:2]}.json:{iid}',f'records/company-{cid[:2]}.json:{cid}'}
        if (set(entry['web'])!=expected or set(scope['records'])!=expected
                or scope['institutionKeys']!=[iid] or checks[0]['key']!=iid
                or set(checks[0]['after'])-set(checks[0]['before'])!={fact[0]}
                or not checks[0]['before'].items()<=checks[0]['after'].items()):
            return False
        previous=current
    compile_evidence(previous)
    return True


def nominate(queue, initial):
    def git(*args):
        return subprocess.check_output(['git',*args],cwd=queue,text=True).strip()
    tip = git('rev-parse','HEAD')
    if not re.fullmatch('[0-9a-f]{40}',initial) or initial==tip:
        return
    # Only nominate a batch with actual new ready files in this generation.
    if not git('diff','--diff-filter=A','--name-only',initial,tip,'--','ready/'):
        return
    if not eligible(Path('.'),queue,pending(queue)):
        return
    git('fetch','-q','--no-tags','--depth=1','origin','refs/heads/codex/guanshi-publish-lock')
    if not git('log','-1','--format=%s','FETCH_HEAD').startswith('Guanshi classification released '):
        return
    if git('ls-remote','origin','refs/heads/codex/history-daily-queue').split()[0]!=tip:
        return
    with open(os.environ['GITHUB_OUTPUT'],'a') as dest:
        print('portfolio='+tip,file=dest)


if __name__=='__main__':
    nominate(Path('queue'),os.environ['INITIAL_QUEUE'])
