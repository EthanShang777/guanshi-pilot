"""Reconcile discovered portfolio facts against the independently reviewed queue inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


from discover import discover
from enqueue import enqueue
from portfolio import reviewed_portfolio
from institution_evidence import FIELDS, compile_evidence
from history_queue import canonical, pending

ROOT = Path(__file__).resolve().parent


def reconcile(queue):
    profiles = discover(ROOT / "sources")
    facts = {}
    for profile in profiles:
        for observation in reviewed_portfolio(ROOT / "sources", profile):
            for row in compile_evidence([observation]):
                facts[row[0]] = sha256(canonical(dict(zip(FIELDS, row, strict=True)))).hexdigest()
    writes = 0
    for path in sorted((ROOT / "reviewed").glob("*.json")):
        entry = json.loads(path.read_bytes())
        verified = {k: value for check in entry["checks"] if check["template"] == "institution_facts"
                    for k, value in check["after"].items() if check["before"].get(k) != value}
        if not verified or any(facts.get(k) != value for k, value in verified.items()):
            raise ValueError(f"Source facts differ from reviewed input {path.name}")
        target = queue / "ready" / path.name
        version = sha256(path.read_bytes()).hexdigest()
        receipt = queue / "receipts" / f"{path.stem}-{version}.json"
        if not target.exists() and not receipt.exists():
            visible = {}
            for ready in pending(queue):
                for name, (_, digest) in ready["files"].items():
                    visible[name] = digest
            for name, (before, _) in entry["files"].items():
                if name in visible and before != visible[name]:
                    raise ValueError(f"Pending baseline changed for {name}")
        writes += enqueue(path, ROOT / "blobs", queue)
    return dict(profiles=len(profiles), sourceFacts=len(facts), queueWrites=writes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("queue", type=Path)
    args = parser.parse_args()
    print(json.dumps(reconcile(args.queue)))
    if reconcile(args.queue)["queueWrites"]:
        raise RuntimeError("Repeated input modified the queue")
