"""Bind a historical preflight to one main commit and one queue snapshot."""
from pathlib import Path
import os
import re
import subprocess
import sys

MAIN = 'refs/heads/main'
QUEUE = 'refs/heads/codex/history-daily-queue'
WORKFLOW = '.github/workflows/history-finance-preflight.yml'


def git(folder, *args):
    return subprocess.check_output(['git', *args], cwd=folder, text=True).strip()


def heads(root):
    lines = git(root/'queue', 'ls-remote', '--refs', 'origin', MAIN, QUEUE)
    refs = {name:sha for sha,name in (line.split() for line in lines.splitlines())}
    if refs.keys() != {MAIN, QUEUE} or not all(re.fullmatch('[a-f0-9]{40}', s) for s in refs.values()):
        raise ValueError('Cannot verify both remote preflight refs')
    return refs[MAIN], refs[QUEUE]


def select(root, original):
    if git(root, 'rev-parse', 'HEAD') != original:
        raise ValueError('Unexpected main checkout')
    main, queue = heads(root)
    if git(root/'queue', 'rev-parse', 'HEAD') != queue:
        raise ValueError('Queue changed during preflight, discard the staged packet')
    from main_scope import compatible
    if compatible(root, original, main):
        # Retain the actual tested SHA in the packet, even if a view advanced.
        return original, queue, False
    return main, queue, True


def verify(root, main, queue, *, committed=False):
    ref = 'HEAD^' if committed else 'HEAD'
    if (git(root, 'rev-parse', 'HEAD'), git(root/'queue', 'rev-parse', ref)) != (main, queue):
        raise ValueError('Local preflight checkout changed')
    from main_scope import compatible
    current, remote_queue = heads(root)
    if remote_queue != queue or not compatible(root,main,current):
        raise ValueError('Preflight base changed again, no queue append')


def isolate(root, original, main, queue, target=None):
    target = target or root/'replay'
    if main == original or git(target, 'rev-parse', 'HEAD') != main:
        raise ValueError('Wrong retry checkout')
    subprocess.run(['git','merge-base','--is-ancestor',original,main],cwd=target,check=True)
    if (target/WORKFLOW).read_bytes() != (root/WORKFLOW).read_bytes():
        raise ValueError('Preflight workflow changed during replay')
    # The original runner has uncommitted ready/blobs. Never copy them into the retry.
    git(root/'queue', 'worktree', 'add', '--detach', str(target/'queue'), queue)
    verify(target, main, queue)


if __name__ == '__main__':
    root = Path.cwd()
    original = os.environ['GITHUB_SHA']
    if sys.argv[1:] == ['select']:
        main, queue, retry = select(root, original)
        print('Preflight base', original, 'current', main, 'queue', queue, 'retry', retry)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('main='+main, 'queue='+queue, 'retry='+str(retry).lower(), sep='\n', file=out)
    elif sys.argv[1:] == ['isolate']:
        isolate(root, original, os.environ['CHECKED_MAIN'], os.environ['CHECKED_QUEUE'])
    elif sys.argv[1:] == ['select-replacement']:
        checked = os.environ['CHECKED_MAIN']
        folder = root/'replay' if os.environ['RETRY'] == 'true' else root
        main, queue, retry = select(folder, checked)
        if queue != os.environ['CHECKED_QUEUE']:
            raise ValueError('Queue changed during preflight')
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('main='+main, 'retry='+str(retry).lower(), sep='\n', file=out)
    elif sys.argv[1:] == ['isolate-replacement']:
        isolate(root, os.environ['CHECKED_MAIN'], os.environ['REPLACEMENT_MAIN'],
                os.environ['CHECKED_QUEUE'], root/'replacement')
    elif sys.argv[1:] in (['verify'], ['committed']):
        verify(root, os.environ['CHECKED_MAIN'], os.environ['CHECKED_QUEUE'],
               committed=sys.argv[1]=='committed')
    else:
        raise SystemExit('Expected select, isolate or verify')
