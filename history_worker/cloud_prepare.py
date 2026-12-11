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


def prepare(queue, profile, fact=None):
    if profile not in discover(SOURCES):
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
    if row in prior:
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
        record=live(shard)[ident]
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
    if os.environ.get("GITHUB_REF","").endswith("/codex/history-source-worker") and n!=1362:
        raise ValueError("Branch canary is limited to batch 1362")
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
    if args.profile == "discover":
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
