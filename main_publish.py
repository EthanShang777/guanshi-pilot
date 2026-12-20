"""Join independent bot updates on main without force or replaying their jobs."""
import subprocess
import sys
import time

from history_queue import DATA_PATH

DOTS = {'research-index.json', 'research-daily.json', 'research-updates.json'}
LEDGER = {'ledger.json'}
EXTRA = {'innovation/catalog.json'}


def git(*args, check=True):
    return subprocess.run(['git', '-c', 'user.name=github-actions[bot]', '-c',
                           'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                           *args], text=True, stdout=subprocess.PIPE, check=check)


def rev(name):
    return git('rev-parse', '--verify', name).stdout.strip()


def paths(*refs):
    return set(git('diff', '--no-renames', '--name-only', '-z', *refs).stdout.split('\0')) - {''}


def ancestor(a, b):
    return git('merge-base', '--is-ancestor', a, b, check=False).returncode == 0


def publish(kind):
    local, base = rev('HEAD'), rev('HEAD^')
    own = paths(base, local)
    allowed = {'research': DOTS, 'ledger': LEDGER, 'history': set()}[kind]
    if (not own or paths('--cached') or
            any(not (DATA_PATH.fullmatch(p) if kind == 'history' else p in allowed) for p in own)):
        raise ValueError('Unexpected publication paths')
    for attempt in range(4):
        tip = rev('HEAD')
        if not git('push', 'origin', 'HEAD:refs/heads/main', check=False).returncode:
            return
        git('fetch', '--no-tags', 'origin', 'refs/heads/main')
        remote = rev('FETCH_HEAD')
        if ancestor(tip, remote):
            if paths(tip, remote) & own:
                raise RuntimeError('Published files changed during confirmation')
            return
        if not ancestor(base, remote):
            raise RuntimeError('Main lineage changed')
        if not ancestor(remote, tip):
            delta = paths(base, remote)
            safe = EXTRA | (LEDGER if kind == 'research' else DOTS)
            if any(p not in safe and not (kind == 'research' and DATA_PATH.fullmatch(p)) for p in delta):
                raise RuntimeError('Concurrent main changes require review')
            # Use an ordinary merge in the disposable runner. Never stage generated assets.
            git('merge', '--no-edit', '-m', 'Join independent publication data [skip ci]', remote)
            if paths(remote, 'HEAD') != own or paths(local, 'HEAD') != delta:
                raise RuntimeError('Unexpected merge scope')
            git('diff', '--exit-code', local, 'HEAD', '--', *sorted(own))
            if delta:
                git('diff', '--exit-code', remote, 'HEAD', '--', *sorted(delta))
        time.sleep(attempt + 1)
    raise RuntimeError('Bounded main push retries exhausted')


if __name__ == '__main__':
    publish(sys.argv[1])
