"""One optimistic, fast-forward-only transaction for all automated main writers."""
from pathlib import Path
import os
import re
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

from main_scope import MAIN, WRITES, independent, owner


def git(*args, check=True, **kwargs):
    return subprocess.run(['git', '-c', 'user.name=github-actions[bot]', '-c',
                           'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                           *args], text=True, stdout=subprocess.PIPE, check=check, **kwargs)


def rev(name):
    return git('rev-parse', '--verify', name).stdout.strip()


def paths(*refs):
    return set(git('diff','--no-renames','--name-only','-z',*refs).stdout.split('\0')) - {''}


def ancestor(a, b):
    return git('merge-base','--is-ancestor',a,b,check=False).returncode == 0


def parent(commit):
    chain = git('rev-list','--parents','-1',commit).stdout.split()
    if len(chain) != 2:
        raise ValueError('Expected exactly one local commit')
    return chain[1]


def check_paper_overlay(env, folder):
    # Test the combined inputs, including interdependent author and edition
    # data, without running an editor, fetching sources or staging its output.
    names = git('ls-files','-z','--','papers','test_papers.py',env=env).stdout
    git('checkout-index','--prefix='+folder+'/', '-z','--stdin',env=env,input=names)
    subprocess.run([sys.executable,'-B','-m','unittest','test_papers'],cwd=folder,
                   check=True,env={'PATH':os.environ['PATH'],'ACCOUNT':'offline'})


def join(local, remote, own, *, check_papers=False):
    """Overlay exact reviewed blobs on the new tip, never merge text or stage the workspace."""
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp)/'index'), GIT_LITERAL_PATHSPECS='1')
        git('read-tree',remote,env=env)
        git('restore','--staged','--source='+local,'--',*sorted(own),env=env)
        tree = git('write-tree',env=env).stdout.strip()
        if check_papers:
            check_paper_overlay(env,tmp)
    msg = git('show','-s','--format=%B',local).stdout
    candidate = git('commit-tree',tree,'-p',remote,input=msg).stdout.strip()
    if paths(remote,candidate) != own or paths(local,candidate) & own:
        raise RuntimeError('Unverified change to candidate')
    return candidate


def attach(local, result):
    if result != local:
        # Preserve unrelated dirty files. Git refuses to overwrite local edits.
        git('read-tree','-m','-u',local,result)
        git('update-ref','HEAD',result,local)


def publish(kind, state_head=None):
    """True only for a new delivery. Never collect, dispatch or access the database."""
    local = rev('HEAD')
    base = parent(local)
    own = paths(base,local)
    allowed = {kind} | ({'history'} if kind == 'recovery' else set())
    if (kind not in WRITES or not own or paths('--cached') or paths() & own
            or any(owner(p) not in allowed for p in own)
            or git('diff','--diff-filter=D','--name-only',base,local).stdout):
        raise ValueError('Unexpected publication paths')
    if kind == 'paper-weekly' and len(own) != 1:
        raise ValueError('Expected one reviewed edition')
    state_ref = None
    if state_head:
        from classification_checkpoint import BRANCH, FILENAME
        if kind != 'classification' or not re.fullmatch('[0-9a-f]{40}',state_head):
            raise ValueError('Unexpected paired branch')
        state_ref = 'refs/heads/'+BRANCH
        state_base = parent(state_head)
        if paths(state_base,state_head) != {FILENAME}:
            raise ValueError('Unexpected checkpoint scope')

    deadline = time.monotonic()+120
    previous = base
    attempted = None
    transport = False
    rejected = False
    while True:
        if time.monotonic() >= deadline:
            raise RuntimeError('Main busy; no publication authorized')
        # Fetch before each attempt, including after an ambiguous transport failure.
        git('fetch','--quiet','--no-tags','origin',MAIN)
        remote = rev('FETCH_HEAD')
        if not ancestor(previous,remote):
            raise RuntimeError('Main lineage changed')
        state = None
        if state_ref:
            heads = {ref:oid for oid,ref in (line.split() for line in
                     git('ls-remote','--refs','origin',MAIN,state_ref).stdout.splitlines())}
            if heads.keys() != {MAIN,state_ref}:
                raise RuntimeError('Classification state unavailable')
            if heads[MAIN] != remote:
                # Never compare a newer state branch with an earlier main observation.
                continue
            state = heads[state_ref]
        delta = paths(base,remote)
        same = not (paths(local,remote) & own)
        if same and state_ref and state != state_head:
            git('fetch','--quiet','--no-tags','origin',state_ref)
            if rev('FETCH_HEAD') != state:
                continue
            if parent(state) != state_base or paths(state_head,state):
                raise RuntimeError('Divergent paired state; no Pages request')
            # Two workers created byte-identical checkpoints with distinct commit IDs.
            return False
        if same:
            if any(not independent(kind,p) for p in delta-own):
                raise RuntimeError('Concurrent main changes require review')
            attach(local,remote)
            # Lost reply after our own successful write. An identical earlier
            # result from another job does not own another publication.
            return bool(attempted and not rejected and ancestor(attempted,remote))
        if state_ref and state != state_base:
            raise RuntimeError('Atomic classification delivery not confirmed; no Pages request')
        if any(not independent(kind,p) for p in delta):
            raise RuntimeError('Concurrent main changes require review')
        if attempted and previous == remote:
            if transport or state_ref:
                raise RuntimeError('Main push not confirmed')
            transport = True
        if time.monotonic() >= deadline:
            raise RuntimeError('Main busy; no publication authorized')
        if not attempted or previous != remote:
            paired_papers = kind.startswith('paper-') and any(p.startswith('papers/') for p in delta)
            attempted = local if base == remote else join(local,remote,own,check_papers=paired_papers)
        previous = remote
        refs = [attempted+':'+MAIN]
        if state_ref:
            refs.append(state_head+':'+state_ref)
        options = ['-c','http.version=HTTP/1.1'] if transport else []
        result = git(*options,'push','--porcelain','--atomic','origin',*refs,check=False)
        if not result.returncode:
            updated = [line for line in result.stdout.splitlines() if '\t' in line and line[1:2]=='\t']
            if len(updated) != len(refs) or len({line[0] for line in updated}) != 1:
                raise RuntimeError('Incomplete atomic receipt; no Pages request')
            attach(local,attempted)
            return updated[0][0] != '='
        rejected = any(line.startswith('!\t') for line in result.stdout.splitlines())
        time.sleep(0.15)


if __name__ == '__main__':
    changed = publish(sys.argv[1])
    print('Main transaction',sys.argv[1],rev('HEAD'),'saved' if changed else 'already present')
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('changed='+str(changed).lower(),file=out)
