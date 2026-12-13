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
    # A clean index is not evidence that the durable remote has this response ID.
    result = git(directory, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH, check=False)
    if result.returncode:
        # An interrupted response may follow a successful push. Read the exact
        # remote ref once; never force, recreate an ID, or replay a paid request.
        actual = git(directory, 'ls-remote', 'origin', 'refs/heads/' + BRANCH).stdout.split()
        if not actual or actual[0] != expected:
            raise RuntimeError('Classification checkpoint could not be confirmed')
    print('Classification checkpoint saved', expected[:12])


if __name__ == '__main__':
    checkpoint(sys.argv[1] if len(sys.argv) > 1 else os.environ['CLASSIFICATION_STATE_DIR'])
