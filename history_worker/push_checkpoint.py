"""Retry a single queue commit only across disjoint concurrent changes."""
import subprocess
from pathlib import Path
import sys

REF = 'refs/heads/codex/history-daily-queue'
PREFIX = 'preparation/qcc-candidates/'

def publish(repo, candidate=None, attempts=4):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=repo, text=True).strip()
    def changed(a,b):
        return set(git('diff','--no-renames','--name-only','-z',a,b).strip('\0').split('\0'))-{''}
    for turn in range(attempts):
        head=git('rev-parse','HEAD')
        base=git('rev-parse','HEAD^')
        local=changed(base,head)
        if candidate and local!={candidate}:
            raise ValueError('Unexpected candidate files')
        if not candidate and any(not f.startswith(('preparation/','ready/','blobs/')) or f.startswith(PREFIX) for f in local):
            raise ValueError('Unexpected checkpoint changes')
        result=subprocess.run(['git','push','origin','HEAD:'+REF],cwd=repo)
        if not result.returncode:return
        git('fetch','--no-tags','origin',REF)
        tip=git('rev-parse','FETCH_HEAD')
        def ancestor(k):
            return subprocess.run(['git','merge-base','--is-ancestor',k,tip],cwd=repo).returncode==0
        if ancestor(head):return
        if base==tip or not ancestor(base):raise ValueError('Queue did not advance normally')
        other=changed(base,tip)
        # A concurrent acknowledgment changes ready/ and receipts/. Recompute
        # from a fresh checkout, never rebase a stale plan over those changes.
        # A different candidate file can invalidate the whole preflight even
        # when its Git path does not overlap the derived plan or packet.
        depends_on_candidates=any(p in ('preparation/preflight-plan.json','preparation/preflight-proof.json')
                                  or p.startswith(('ready/','blobs/')) for p in local)
        if other & local or (not candidate and (depends_on_candidates or any(not x.startswith(PREFIX) for x in other))):
            import os
            if not candidate and os.environ.get('GITHUB_OUTPUT'):
                with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                    print('recompute=yes', file=output)
            raise ValueError('Queue inputs changed; recompute from latest snapshot')
        if git('status','--porcelain','--untracked-files=no'):
            raise ValueError('Modified checkpoint files')
        if turn+1==attempts:break
        git('rebase','--onto',tip,base)
        if changed(tip,'HEAD')!=local or git('diff','--name-only',head,'HEAD','--',*sorted(local)):
            raise ValueError('Checkpoint changed during retry')
    raise RuntimeError('Queue advanced repeatedly; retry later')

if __name__=='__main__':publish(Path(sys.argv[1]))
