"""Compare discovered source names with the public directory and queued corrections."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from discover import discover


def screen(root, directory, queue):
    profiles = discover(root)
    published = set()
    for row in directory["rows"]:
        published.add(row[0])
        published.update(a for a in row[4] if isinstance(a, str))
    ready = {}
    for entry in sorted((queue / "ready").glob("*.json")):
        ready.update(json.loads(entry.read_bytes())["files"])
    filename = "historical-financing/reviewed-round-corrections.json"
    investors = defaultdict(set)
    mentions = defaultdict(set)
    names = {link[0] for links in profiles.values() for link in links} - published
    if filename in ready:
        payload = (queue / "blobs" / ready[filename][1]).read_bytes()
        from hashlib import sha256
        if sha256(payload).hexdigest() != ready[filename][1]:
            raise ValueError("Queued correction digest differs")
        for item in json.loads(payload):
            fields = item.get("corrected", {})
            for a in json.loads(fields.get("investors_json") or "[]"):
                if a["name"] in names:
                    investors[a["name"]].add(item["event_id"])
            for n in names:
                if n in (fields.get("date_kind") or ""):
                    mentions[n].add(item["event_id"])
    return [dict(profile=k, names=sorted({v[0] for v in links}),
                 queuedInvestorIds=sorted(set().union(*(investors[v[0]] for v in links))),
                 evidenceEventIds=sorted(set().union(*(mentions[v[0]] for v in links))), sources=links)
            for k, links in profiles.items() if all(v[0] not in published for v in links)]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "directory", "queue"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    print(json.dumps(screen(a.root, json.loads(a.directory.read_bytes()), a.queue), ensure_ascii=False))
