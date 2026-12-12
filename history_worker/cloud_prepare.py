"""Prepare one source-backed portfolio disclosure using the live site and frozen queue."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.request import urlopen
from tempfile import TemporaryDirectory

from discover import discover
from enqueue import enqueue
from portfolio import reviewed_portfolio
from history_queue import SITE, canonical, digest, digest_bytes, pending, verify_batch_scope
from institution_evidence import SEED, FIELDS, compile_evidence, prepare_cloud, project

SOURCES = Path(__file__).with_name("sources")


def live(name):
    with urlopen(SITE + name, timeout=35) as response:
        return json.load(response)


def replay(seed, after, expected):
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        def query(conn, sql, params=()):
            return [dict(row) for row in conn.execute(sql, params)]
        before = prepare_cloud(db, query, seed)
        first = prepare_cloud(db, query, after)
        count = db.total_changes
        second = prepare_cloud(db, query, after)
        if set(first)-set(before) != {expected} or len(first)!=len(before)+1 or first!=second or db.total_changes!=count:
            raise ValueError("Independent database replay differs")


def prepare(queue, profile, fact=None, allow_new=False):
    if fact is None and profile not in discover(SOURCES):
        raise ValueError("Profile absent from disclosures")
    if fact is None:
        fact, = reviewed_portfolio(SOURCES, profile)
    row, = compile_evidence([fact])
    _, _, institution, company, _, source, _ = row
    entries = pending(queue)
    path = str(SEED)
    seed_bytes = SEED.read_bytes()
    touched = {}
    for e in entries:
        if path in e["files"]:
            expected = e["files"][path][1]
            seed_bytes = (queue/"blobs"/expected).read_bytes()
            if digest_bytes(seed_bytes)!=expected:
                raise ValueError("Queue seed checksum differs")
        touched.update(e["web"])
    seed = json.loads(seed_bytes)
    prior = compile_evidence(seed)
    if row in prior or (allow_new and any(r[:6]==row[:6] for r in prior)):
        return {"queueWrites":0,"reason":"exact source fact already present","fixedId":row[0]}
    after = seed+[fact]
    compile_evidence(after)
    replay(seed,after,row)
    refs = {}
    records = {}
    manifest=live("records/manifest.json")
    for kind, ident in (("institution",institution),("company",company)):
        shard=f"records/{kind}-{ident[:2]}.json"
        ref=f"{shard}:{ident}"
        data=live(shard)
        record=data.get(ident)
        if record is None and allow_new and kind=="institution":
            from institution_views import category, TYPES
            from institution_identity import REVIEWED_ALIASES
            name=fact["institution"]
            directory=live("records/institution-directory.json")["rows"]
            aliases=set(REVIEWED_ALIASES.get(name,{}).get("aliases",[]))|{name}
            if any(aliases.intersection([r[0],*r[4]]) for r in directory) or any(r[2]==ident for r in prior) or ref in touched:
                raise ValueError("Existing institution or queued identity")
            managers=json.loads(Path("institution-fund-managers.json").read_bytes())
            record=dict(name=name,events=[],aliases=[],aliasSource="",directoryType=TYPES[category(name,{v["brand"] for v in managers.values()},{"id":ident})])
        elif record is None:
            raise KeyError(ident)
        if record.get("redirect") or (ref in touched and digest(record)!=touched[ref]):
            raise ValueError(f"Published baseline differs for {ref}")
        refs[kind]=ref
        records[kind]=record
    if records["institution"]["name"]!=fact["institution"]:
        raise ValueError("Institution identity differs")
    companies={company:dict(name=records["company"]["name"],href="company.html?id="+company)}
    institutions={institution:dict(name=fact["institution"],href="institution.html?id="+institution)}
    _, holdings, shareholders=project([row],companies,institutions)
    web={}
    for kind, addition in (("institution",holdings[institution][0]),("company",shareholders[company][0])):
        record=records[kind]
        observations=record.get("portfolioDisclosures",[])
        if addition in observations:
            raise ValueError("Site already contains relation missing from seed")
        combined=sorted([*observations,addition],key=lambda v:(v["asOf"] or v.get("publishedOn",v.get("observedOn","")),v["name"],v["source"]),reverse=True)
        web[refs[kind]]=digest(record|{"portfolioDisclosures":combined})
    if live("records/manifest.json")!=manifest:
        raise ValueError("Site changed during projection")
    nums=[int(n) for area in ("ready","receipts") for p in (queue/area).glob("*.json") for n in json.loads(p.read_bytes())["batches"]]
    n=max(nums)+1
    stamp=datetime.now(timezone.utc).isoformat()
    head=os.environ["GITHUB_SHA"]
    stats=dict(eventInserts=0,eventCorrections=0,fundEvidenceWrites=0,institutionEvidenceWrites=1,sameInputWrites=0)
    fingerprint=lambda rows:{r[0]:digest(dict(zip(FIELDS,r,strict=True))) for r in rows if r[2]==institution}
    schema={"institution_evidence_facts":digest({"name":"institution_evidence_facts"})}
    blob=canonical(after)+b"\n"
    h=digest_bytes(blob)
    entry=dict(schema=1,batches=[n],candidate=head,readyAt=stamp,files={path:[digest_bytes(seed_bytes),h]},checks=[
      dict(template="institution_facts",key=institution,before=fingerprint(prior),after=fingerprint([*prior,row])),
      dict(template="institution_schema",key="institution_evidence_facts",before=schema,after=schema)],web=web,
      browser=[dict(path=companies[company]["href"]+"&view=full",links=[source,institutions[institution]["href"]],labels=[]),
               dict(path=institutions[institution]["href"]+"&detail=archive",links=[source,companies[company]["href"]],labels=[])],
      replay=stats,perBatch={str(n):dict(eventKeys=[],fundKeys=[],institutionKeys=[institution],journalDigests=[],records=sorted(web))},
      perBatchProof={str(n):dict(candidate=head,readyAt=stamp,replay=stats)})
    verify_batch_scope(entry|{"entry":str(n)})
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/h).write_bytes(blob)
        packet=root/f"{n:06}.json"
        packet.write_bytes(canonical(entry)+b"\n")
        writes=enqueue(packet,root,queue)
        if enqueue(packet,root,queue):
            raise ValueError("Repeated enqueue wrote files")
    return dict(batch=n,queueWrites=writes,fixedId=row[0],company=companies[company]["name"],source=source)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("queue",type=Path)
    p.add_argument("profile")
    args=p.parse_args()
    if args.profile=="auto-proof":
        from frontier import advance
        state=args.queue/"preparation"/"investor-profiles.json"
        receipt=args.queue/"preparation"/"first-autonomous.json"
        if receipt.exists():
            result=advance(args.queue,SOURCES,prepare,live,repeat=json.loads(receipt.read_bytes()))
            print("Clean replay",json.dumps(result),flush=True)
        else:
            # Rebuild the earlier disposable discovery checkpoint from the same two cycles.
            for _ in range(2):
                result=advance(args.queue,SOURCES,prepare,live)
                if result:
                    break
            cohort=set(json.loads(state.read_bytes()))
            print("Autonomous cohort",len(cohort),flush=True)
            while not result:
                result=advance(args.queue,SOURCES,prepare,live,cohort=cohort)
                if not result and not any(k in cohort and v.get("next","")<=datetime.now(timezone.utc).date().isoformat() for k,v in json.loads(state.read_bytes()).items()):
                    raise RuntimeError("Cohort exhausted")
            receipt.write_bytes(canonical(result))
            print("Autonomous selection",json.dumps(result,ensure_ascii=False),flush=True)
    elif args.profile=="live-new":
        from frontier import advance
        state=args.queue/"preparation"/"investor-profiles.json"
        today=datetime.now(timezone.utc).date().isoformat()
        cohort=set(json.loads(state.read_bytes())) if state.exists() else None
        for _ in range(8):
            result=advance(args.queue,SOURCES,prepare,live,cohort=cohort)
            if result:
                replayed=advance(args.queue,SOURCES,prepare,live,repeat=result)
                if replayed["queueWrites"] or replayed["fixedId"] != result["fixedId"]:
                    raise ValueError("Source replay changed identity or queue")
                break
            if not any((cohort is None or k in cohort) and v.get("next","")<=today for k,v in json.loads(state.read_bytes()).items()):
                break
    elif args.profile=="live-test":
        from remote_source import acquire, legal_names
        directory=live("records/institution-directory.json")["rows"]
        active={n for r in directory for n in [r[0],*r[4]]}
        for profile,links in sorted(discover(SOURCES).items()):
            if args.profile=="live-test" and profile!="pedaily:37640":
                continue
            if any(link[0] in active for link in links):
                continue
            if any(link[0] in active for link in links):
                continue
            identities=set().union(*(legal_names(profile,name) for name in sorted({link[0] for link in links})))
            if not identities or identities & active:
                print("Deferred or existing legal identity",profile,sorted(identities),flush=True)
                continue
            for candidate in reviewed_portfolio(SOURCES,profile):
                fresh=acquire(SOURCES,profile,candidate)
                if fresh is None:
                    continue
                try:
                    result=prepare(args.queue,profile,fresh,allow_new=True)
                except (KeyError,ValueError) as error:
                    if args.profile=="live-test":
                        raise
                    if isinstance(error,KeyError) or str(error).startswith(("Published baseline differs","Existing institution")):
                        print("Deferred",profile,str(error),flush=True)
                        continue
                    raise
                print(json.dumps(result,ensure_ascii=False),flush=True)
                if result["queueWrites"] or args.profile=="live-test":
                    sys.exit(0)
        if args.profile=="live-test":
            raise ValueError("Could not obtain the live test disclosure")
    elif args.profile == "discover":
        for profile in sorted(discover(SOURCES)):
            for fact in reviewed_portfolio(SOURCES, profile):
                try:
                    result = prepare(args.queue, profile, fact)
                except KeyError as error:
                    # A missing public endpoint needs independent identity resolution.
                    if str(error.args[0]) not in {fact["companyId"], compile_evidence([fact])[0][2]}:
                        raise
                    print(json.dumps({"deferred": profile, "missingPublicId": error.args[0]}))
                    continue
                except ValueError as error:
                    if not str(error).startswith("Published baseline differs for "):
                        raise
                    print(json.dumps({"deferred": profile, "reason": str(error)}))
                    continue
                print(json.dumps(result, ensure_ascii=False))
                if result["queueWrites"]:
                    sys.exit(0)
    else:
        print(json.dumps(prepare(args.queue,args.profile),ensure_ascii=False))
