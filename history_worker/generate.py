"""Generate an isolated candidate from a discovered source, then run the independent verifier."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from portfolio import reviewed_portfolio


def generate(release, repo, sources, profile, batch):
    sys.path[:0] = [str(release), str(repo)]
    from advance_checkpoint import save_object
    from production import stamp
    from verify_batch import canonical, load, store
    from institution_evidence import SEED, compile_evidence

    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])

    incoming = reviewed_portfolio(sources, profile)
    if not incoming:
        raise ValueError("No exact reviewed company binding for this profile")
    existing = load(repo / SEED)
    rows = {r[0]:r for r in compile_evidence(existing)}
    new = []
    for observation in incoming:
        row, = compile_evidence([observation])
        if row[0] in rows:
            if rows[row[0]] != row:
                raise ValueError("Existing fact has different fields")
        else:
            new.append(observation)
    if not new:
        return {"newFacts": 0}
    previous = batch - 1
    prior = release / f"第{previous}批生产"
    candidate = load(prior / "共同离线候选.json")
    proof = load(prior / "共同离线预演.json")
    old = load(prior / f"第{previous}批隔离基线.json")
    parent = git("rev-parse", "HEAD").decode().strip()
    if not (parent == candidate["candidate"] == proof["candidate"] and old["commit"] == candidate["base"] == proof["baseline"]):
        raise ValueError("Candidate checkout and verified baseline differ")
    if git("status","--porcelain","--untracked-files=no").strip():
        raise ValueError("Candidate checkout has pending edits")
    folder = release / f"第{batch}批生产"
    folder.mkdir(exist_ok=False)
    delta = save_object(f"第{previous}批离线增量",".json",canonical(candidate["expectedFacts"] | {"derivedChanges":proof["derivedChanges"]}))
    base = old | dict(batch=previous,commit=parent,offlineOnly=True,publicFinancing=proof["financingEvents"],
                      chain=[*old["chain"],dict(parent=old["commit"],commit=parent,productionRun=old["productionRun"],patch=candidate["patch"],delta=delta)])
    baseline = folder / f"第{batch}批隔离基线.json"
    store(baseline,base)
    facts = compile_evidence(new)
    compile_evidence([*existing,*new])
    store(repo/SEED,[*existing,*new])
    git("add",str(SEED))
    git("commit","--quiet","-m",f"Record disclosed portfolio for {profile}")
    head = git("rev-parse","HEAD").decode().strip()
    part = folder/"共同离线候选.json"
    store(part,dict(version=1,batch=batch,base=parent,candidate=head,preparedAt=stamp(),startAt=stamp(),
        scopeClassification=profile,patch=save_object(f"第{batch}批补丁",".patch",git("diff","--binary",parent,head)),
        commitObject=save_object(f"第{batch}批提交",".commit",git("cat-file","commit",head)),
        objects=[dict(object=save_object(profile.replace(":","-"),".json",canonical(new)))],
        expected=dict(eventInserts=0,eventCorrections=0,fundEvidenceWrites=0,institutionEvidenceWrites=len(facts)),
        expectedFacts=dict(eventChanges={},fundRows=[],institutionRows=facts),touchedEventKeys=[],touchedFundIds=[],
        touchedInstitutionIds=sorted({r[2] for r in facts}),requiredPublishedRelations=[],browserScenarios=[]))
    with TemporaryDirectory() as scratch:
        subprocess.run([sys.executable,release/"verify_batch.py",baseline,part,"--record",folder/"共同离线预演.json","--scratch",scratch,"--clock",stamp()],check=True)
    subprocess.run([sys.executable,release/"待日更发布"/"整理已就绪批次.py",repo,baseline,folder],check=True)
    return {"batch":batch,"newFacts":len(facts)}


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    for arg in ("release","repo","sources"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("profile")
    parser.add_argument("batch",type=int)
    args=parser.parse_args()
    print(json.dumps(generate(args.release.resolve(),args.repo.resolve(),args.sources.resolve(),args.profile,args.batch)))
