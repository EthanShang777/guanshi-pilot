"""Durably checkpoint only the company-classification state, never financing data."""
import json
import os
from pathlib import Path
import subprocess
import sys

BRANCH = 'codex/company-classification-state'
FILENAME = 'classification-state.json'


def git(directory, *args, check=True):
    return subprocess.run(['git', '-C', str(directory), *args], check=check,
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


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


def checkpoint(directory):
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
    actual = git(directory, 'ls-remote', 'origin', 'refs/heads/' + BRANCH).stdout.split()
    if actual and actual[0] == expected:
        print('Classification checkpoint confirmed', expected[:12])
        return
    # A previous attempt may have committed successfully before its push failed.
    # A clean index is not evidence that the durable remote has the current checkpoint.
    result = git(directory, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH, check=False)
    if result.returncode:
        # An interrupted response may follow a successful push. Read the exact
        # remote ref once; never force or overwrite another checkpoint.
        readback = git(directory, 'ls-remote', 'origin', 'refs/heads/' + BRANCH, check=False)
        actual = readback.stdout.split()
        if readback.returncode or not actual or actual[0] != expected:
            push_status = push_failure_kind(result.stderr)
            ref_status = 'unavailable' if readback.returncode else 'different' if actual else 'missing'
            raise RuntimeError(f'Classification checkpoint could not be confirmed '
                               f'(push={push_status}, ref={ref_status})')
    print('Classification checkpoint saved', expected[:12])


if __name__ == '__main__':
    checkpoint(sys.argv[1] if len(sys.argv) > 1 else os.environ['CLASSIFICATION_STATE_DIR'])
