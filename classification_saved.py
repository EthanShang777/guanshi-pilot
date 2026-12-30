"""Resume publication of one successful, unchanged cloud checkpoint without collection."""
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from classification_publish import api, source_hash, CODE, DATA


def checked_result(root, state, run):
    if (root/'company-classification-state/classification-state.json').read_bytes()!=state.read_bytes():
        raise ValueError('Newer classification state exists')
    folder=root/'company-classification'
    def read(name):
        return json.loads((folder/name).read_bytes())
    value=read(DATA)
    report=read('publication-report.json')
    if (folder/'profile-report.json').exists():
        profile=read('profile-report.json')
    else:
        # Only a fresh fixed-review receipt can stand in for a profile run.
        profile=read('report.json')
        source=str(profile.get('sourceRun',''))
        if profile.get('kind')!='fixed-review' or not re.fullmatch('[0-9]{8,14}',source):
            raise ValueError('Missing fixed review receipt')
        plan=json.loads((Path('classification-reviews')/(source+'.json')).read_bytes())
        ids=profile.get('updatedIds',[])
        if (profile.get('planHash')!=source_hash(plan) or str(plan['sourceRun'])!=source
                or profile.get('outputHash')!=source_hash(value)
                or not ids or sorted(set(ids))!=ids or len(ids)!=profile.get('newlyVerified')
                or not set(ids)<={case['id'] for case in plan['cases']}
                or any(key not in value['companies'] or profile['reviewed'].get(key)
                       not in ('verified','reverified_checkpoint') for key in ids)):
            raise ValueError('Fixed review changed')
    if (profile.get('run')!=run or profile.get('verifyOnly') is not False
            or report.get('status')!='checkpointed' or report.get('expectedSourceHash')!=source_hash(value)):
        raise ValueError('Not a saved, unpublished candidate')
    return (folder/DATA).read_bytes()


def main():
    run=os.environ['SAVED_RUN']
    if (not re.fullmatch('[1-9][0-9]*',run) or os.environ['GITHUB_RUN_ATTEMPT']!='1'
            or os.environ['GITHUB_EVENT_NAME']!='workflow_dispatch' or os.environ['GITHUB_REF']!='refs/heads/main'):
        raise ValueError('Use a new, explicit saved-result delivery on main')
    source=api('repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+run)
    if (source['path']!='.github/workflows/company-classification.yml' or source['head_branch']!='main'
            or source['conclusion']!='success' or source['run_attempt']!=1
            or source['event'] not in ('workflow_run','schedule','workflow_dispatch')):
        raise ValueError('Expected an approved main classification run')
    sha=source['head_sha']
    subprocess.run(['git','merge-base','--is-ancestor',sha,'HEAD'],check=True)
    # Recheck today's publication controls separately, never use an old ruleset.
    files=[p for p in CODE if p!='.github/workflows/daily.yml']
    subprocess.run(['git','diff','--quiet',sha,'HEAD','--',DATA,*files],check=True)
    state=Path(os.environ['CLASSIFICATION_STATE_DIR'])/'classification-state.json'
    with TemporaryDirectory() as tmp:
        subprocess.run(['gh','run','download',run,'-n','company-classification-1','-D',tmp],check=True)
        data=checked_result(Path(tmp),state,run)
    out=Path(os.environ['RUNNER_TEMP'])/'company-classification'
    out.mkdir(exist_ok=True)
    (out/DATA).write_bytes(data)
    print('Verified exact durable classification checkpoint from',run)
    with open(os.environ['GITHUB_OUTPUT'],'a') as target:
        print('eligible=true',file=target)


if __name__=='__main__':
    main()
