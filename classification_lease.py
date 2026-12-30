"""Use a fast-forward-only Git ref to serialize desktop and Actions writers."""
import os
from pathlib import Path
import re
import subprocess
import sys

REF='refs/heads/codex/guanshi-publish-lock'
FREE='Guanshi classification released'
BUSY='Guanshi classification acquired'


def git(*args):
    return subprocess.check_output(['git','-c','user.name=github-actions[bot]',
        '-c','user.email=41898282+github-actions[bot]@users.noreply.github.com',*args],
        text=True,timeout=60).strip()


def tip():
    sha, ref=git('ls-remote','--exit-code','origin',REF).split()
    if ref!=REF or not re.fullmatch('[0-9a-f]{40}',sha):
        raise ValueError('Unexpected lease ref')
    return sha


def move(parent, message):
    commit=git('commit-tree',parent+'^{tree}','-p',parent,'-m',message+' [skip ci]')
    # Two writers starting at the same parent create siblings. Only one can win.
    from classification_checkpoint import push_lease
    push_lease(commit)
    if tip()!=commit:
        raise RuntimeError('Lease readback failed')
    print(message,commit,flush=True)
    return commit


def acquire(owner, path):
    git('fetch','--no-tags','origin',REF)
    base=git('rev-parse','FETCH_HEAD')
    if not git('show','-s','--format=%s',base).startswith(FREE+' '):
        raise RuntimeError('No explicit release. Do not take over a stale lock.')
    if tip()!=base:
        raise RuntimeError('Lease moved during checkout')
    head=git('rev-parse','HEAD')
    if git('ls-remote','--exit-code','origin','refs/heads/main').split()[0]!=head:
        raise RuntimeError('Stale checkout')
    token=move(base,BUSY+' '+owner)
    path.write_text(token)


def release(owner,path):
    if not path.exists():
        return
    token=path.read_text().strip()
    if tip()!=token or git('show','-s','--format=%s',token)!=BUSY+' '+owner+' [skip ci]':
        raise RuntimeError('Cannot release another writer')
    move(token,FREE+' '+owner)


if __name__=='__main__':
    if (os.environ['GITHUB_REPOSITORY']!='EthanShang777/guanshi-pilot'
            or os.environ['GITHUB_REF']!='refs/heads/main'):
        raise SystemExit('Incorrect project or ref')
    owner='/'.join(os.environ['GITHUB_'+x] for x in ('RUN_ID','RUN_ATTEMPT','JOB'))
    {'acquire':acquire,'release':release}[sys.argv[1]](owner,Path(os.environ['RUNNER_TEMP'])/'classification-lease')
