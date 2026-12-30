"""Durably checkpoint only the company-classification state, never financing data."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

BRANCH = 'codex/company-classification-state'
FILENAME = 'classification-state.json'


def git(directory, *args, check=True):
    return subprocess.run(['git', '-C', str(directory), *args], check=check,
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)


def push_failure_kind(diagnostics):
    """Classify Git errors without putting raw remote responses in Actions logs."""
    messages = diagnostics.casefold()
    markers = {
        'non_fast_forward': ('non-fast-forward', '(fetch first)'),
        'remote_policy': ('protected branch', 'repository rule violations', 'pre-receive hook declined'),
        'rate_limited': ('rate limit', 'too many requests', 'returned error: 429'),
        'authorization': ('authentication failed', 'permission denied', 'returned error: 401', 'returned error: 403'),
        'transport': ('remote end hung up', 'connection reset', 'timed out', 'could not resolve host',
                      'returned error: 500', 'returned error: 502', 'returned error: 503', 'returned error: 504'),
    }
    return next((kind for kind, patterns in markers.items() if any(p in messages for p in patterns)), 'unknown')


def remote_command(directory, *args):
    try:
        return git(directory, *args, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess([], 124, '', 'timed out')


def remote_ref(directory, branch):
    for attempt in range(4):
        result = remote_command(directory, 'ls-remote', 'origin', branch)
        if result.returncode == 0:
            refs = result.stdout.split()
            return refs[0] if refs else None
        kind = push_failure_kind(result.stderr)
        if kind in ('authorization', 'remote_policy') or attempt == 3:
            raise RuntimeError(f'Classification checkpoint ref unavailable (read={kind})')
        time.sleep(2 ** (attempt + 1))


def prepare_checkpoint(directory):
    directory = Path(directory).resolve()
    top = Path(git(directory, 'rev-parse', '--show-toplevel').stdout.strip()).resolve()
    if top != directory:
        raise ValueError('Classification state must use its own Git worktree')
    state = directory / FILENAME
    if not state.is_file():
        return
    json.loads(state.read_text())
    git(directory, 'add', '--', FILENAME)
    paths = git(directory, 'diff', '--cached', '--name-only').stdout.splitlines()
    if paths and paths != [FILENAME]:
        raise ValueError('Unexpected staged paths in classification checkpoint')
    if paths:
        git(directory, 'commit', '-m', 'Checkpoint automatic company classification')
    expected = git(directory, 'rev-parse', 'HEAD').stdout.strip()
    return expected


def checkpoint(directory):
    expected = prepare_checkpoint(directory)
    if not expected:
        return
    branch = 'refs/heads/' + BRANCH
    previous = remote_ref(directory, branch)
    if previous == expected:
        print('Classification checkpoint confirmed', expected[:12])
        return
    for attempt in range(4):
        result = remote_command(directory, 'push', 'origin', 'HEAD:' + branch)
        if result.returncode == 0:
            break
        kind = push_failure_kind(result.stderr)
        actual = remote_ref(directory, branch)
        if actual == expected:
            break
        if actual != previous or kind in ('non_fast_forward', 'remote_policy', 'authorization') or attempt == 3:
            status = 'different' if actual else 'missing'
            raise RuntimeError(f'Classification checkpoint could not be confirmed (push={kind}, ref={status})')
        time.sleep(2 ** (attempt + 1))
    print('Classification checkpoint saved', expected[:12])


def push_lease(commit):
    """Only advance the dedicated controller ref. Never update main or queue."""
    import re
    if not re.fullmatch('[a-f0-9]{40}',commit):
        raise ValueError('Expected lease commit')
    ref='refs/heads/codex/guanshi-publish-lock'
    result=remote_command('.', 'push','origin',commit+':'+ref)
    if result.returncode and remote_ref('.',ref)!=commit:
        raise RuntimeError('Lease push rejected: '+push_failure_kind(result.stderr))


if __name__ == '__main__':
    checkpoint(sys.argv[1] if len(sys.argv) > 1 else os.environ['CLASSIFICATION_STATE_DIR'])
