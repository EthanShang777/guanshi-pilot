"""Reviewed dependencies for automated commits and read-only finance checks."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess

from history_queue import DATA_PATH

MAIN = 'refs/heads/main'
EDITION = re.compile(r'papers/editions/[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]+\.json')
WRITES = {
    'ledger': {'ledger.json'},
    'research': {'research-index.json', 'research-daily.json', 'research-updates.json'},
    'innovation': {'innovation/catalog.json'},
    'classification': {'company-classifications.json'},
    'paper-people': {'papers/signals.json'},
    'paper-archive': {'papers/archive.json'},
    'paper-practice': {'papers/practice-updates.json'},
    'paper-weekly': set(),
    'history': set(),
    'recovery': {'history-recovery.json'},
}
# These assets affect the paper views only. Never infer independence
# from a directory, extension, commit message or the committer.
PAPER_ONLY = {'papers/'+f for f in (
    'edition.py', 'promote.py', 'prompts.py', 'reader.js', 'reader.css', 'smoke.cjs',
    'sources.py', 'weekly.py', 'practice_scan.py', 'lookup.py', 'check.cjs',
    'archive.py', 'report_sources.py', 'practice.py', 'practice.json', 'scenes.js', 'reports.css', 'reports.js', 'collect.py', 'release.py'
)} | {'.github/workflows/'+f+'.yml' for f in (
    'papers', 'paper-archive', 'paper-weekly', 'paper-people', 'paper-practice', 'paper-publish'
)} | {'test_papers.py'}


def owner(path):
    for name, files in WRITES.items():
        if path in files:
            return name
    if EDITION.fullmatch(path):
        return 'paper-weekly'
    if DATA_PATH.fullmatch(path):
        return 'history'
    if path in PAPER_ONLY:
        return 'paper-assets'
    return None


def independent(kind, path):
    group = owner(path)
    if not group or group == kind:
        return False
    if kind.startswith('paper-'):
        return group != 'paper-assets'
    if group.startswith('paper-'):
        return True
    if kind in ('innovation', 'research') or group in ('innovation', 'research'):
        return True
    # Ledger, issuer rules, classification, historical rows and recovery
    # receipts may affect the same projected records.
    return False


def finance_key(root):
    """A different editorial tip must not schedule a second D1 replay."""
    entries = subprocess.check_output(['git','ls-tree','-r','-z','HEAD'], cwd=root)
    digest = sha256()
    for row in entries.split(b'\0'):
        if row and not independent('preflight', row.split(b'\t',1)[1].decode()):
            digest.update(row+b'\0')
    return digest.hexdigest()


def compatible(root, base, remote, kind='preflight'):
    if base == remote:
        return True
    def run(*args):
        return subprocess.check_output(['git',*args], cwd=root)
    run('fetch', '--quiet', '--no-tags', 'origin', remote)
    run('merge-base', '--is-ancestor', base, remote)
    delta = run('diff','--no-renames','--name-only','-z',base,remote).decode().split('\0')
    affected = [p for p in delta if p and not independent(kind,p)]
    print(kind, base[:12], '→', remote[:12], 'changed inputs:', len(affected), affected[:5])
    return not affected


if __name__ == '__main__':
    import os
    root = Path.cwd()
    checked = os.environ['GITHUB_SHA']
    if subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip() != checked:
        raise ValueError('Unexpected source checkout')
    head, ref = subprocess.check_output(['git','ls-remote','origin',MAIN],text=True).split()
    if ref != MAIN or not re.fullmatch('[a-f0-9]{40}',head):
        raise ValueError('Cannot verify source base')
    # Distinguish a confirmed dependency change from a network error.
    if not compatible(root,checked,head):
        raise SystemExit(3)
