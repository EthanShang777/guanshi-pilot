"""Run bounded slices back to back, committing only replayed queue states."""
from datetime import date
from pathlib import Path
from time import monotonic
import json
import os
import sys
from cloud_prepare import SOURCES,prepare,live
from frontier import advance
from intake import Intake


def due(state):
    return {k for k,v in state.items() if v.get('next','')<=date.today().isoformat()}


def drain(queue,limit=4,seconds=150,advance_fn=advance,prepare_fn=prepare):
    path=queue/'preparation/investor-profiles.json'
    before=json.loads(path.read_bytes()) if path.exists() else {}
    state=before
    cohort=due(state)
    if state and not cohort:
        return dict(processed=0,discovered=0,observations=0,batches=[],due=0,more=False)
    intake=Intake(queue)
    batches=[]
    end=monotonic()+seconds
    for _ in range(limit):
        if state and not cohort:break
        previous=state
        result=advance_fn(queue,SOURCES,prepare_fn,live,cohort=cohort,intake=intake)
        if result:
            replay=prepare_fn(queue,result['profile'],result['fact'],allow_new=True)
            if replay['queueWrites'] or replay['fixedId']!=result['fixedId']:
                raise RuntimeError('Replay changed queue or identity')
            batches.append(result['batch'])
        state=json.loads(path.read_bytes())
        changed={k for k in state if state[k]!=previous.get(k)}
        cohort-=changed
        if not changed or monotonic()>=end:break
    touched={k for k in before if before[k]!=state.get(k)}
    more=bool(due(state) and touched and any(state[k].get('status')!='deferred' for k in touched))
    return dict(processed=len(touched),discovered=len(state.keys()-before.keys()),
                observations=intake.count,batches=batches,due=len(due(state)),more=more)


def refill(queue, report, targets=None):
    """Resume only a finite list of public portfolios after a productive slice.

    Reconstruct links from the latest observations. A target list cannot create
    evidence, alter an existing retry, or reintroduce a conflicting profile.
    """
    if report['due'] or report['more'] or not report['processed']:
        return
    from coinvestors import CoInvestors
    if targets is None:
        targets=json.loads(Path(__file__).with_name('portfolio-targets.json').read_bytes())
    folder=queue/'preparation'
    path=folder/'investor-profiles.json'
    state=json.loads(path.read_bytes())
    if due(state) or not targets.keys()-state.keys():
        return
    graph=CoInvestors()
    for f in (folder/'observations').glob('*.json'):
        graph.observe(f,json.loads(f.read_bytes()))
    available, added=graph.seed(state,targets=targets)
    if not added:
        return
    path.write_text(json.dumps(state,ensure_ascii=False,sort_keys=True,indent=2))
    report.update(more=True,due=len(added),coInvestorRefill=len(added),remainingEligible=available-len(added))


if __name__=='__main__':
    report=drain(Path(sys.argv[1]))
    refill(Path(sys.argv[1]),report)
    print(json.dumps(report),flush=True)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            print('- '+json.dumps(report),file=f)
    Path(sys.argv[2]).write_text('yes' if report['more'] else 'no')
