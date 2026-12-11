"""Read completed QCC investment tables and match exact historical event keys."""
import argparse
import csv
import json
from hashlib import sha256
from collections import defaultdict
from pathlib import Path


def historical_index(directory, ledgers=None, queue=None):
    index = defaultdict(set)
    paths = {p.name: p for p in directory.glob("*.csv")}
    if queue:
        for entry in sorted((queue / "ready").glob("*.json")):
            raw = entry.read_bytes()
            version = sha256(raw).hexdigest()
            if (queue / "receipts" / f"{entry.stem}-{version}.json").exists():
                continue
            for name, (_, digest) in json.loads(raw)["files"].items():
                if Path(name).parent != Path("historical-financing") or not name.endswith(".csv"):
                    continue
                blob = queue / "blobs" / digest
                if sha256(blob.read_bytes()).hexdigest() != digest:
                    raise ValueError(f"Invalid queued payload in {entry.name}")
                paths[Path(name).name] = blob
    for path in paths.values():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("company_id") and row.get("event_id"):
                    key = tuple(row.get(k) for k in ("company_name", "date", "round"))
                    index[key].add((row["company_id"], row["event_id"]))
    if ledgers:
        for path in ledgers.rglob("*固定ID.json"):
            data = json.loads(path.read_bytes())
            rows = data.get("rows", []) if isinstance(data, dict) else []
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                key = tuple(row.get(k) for k in ("rawCompany", "rawDate", "rawRound"))
                company, event = row.get("companyId"), row.get("eventId")
                if all(isinstance(v, str) and v for v in (*key, company, event)):
                    index[key].add((company, event))
    return index


def read_table(table, index):
    if not table.get("complete"):
        raise ValueError("Incomplete source capture")
    records = []
    seen_pages = set()
    for page in table["pages"]:
        if page["page"] in seen_pages:
            raise ValueError("Repeated page")
        seen_pages.add(page["page"])
        for raw in page["rows"]:
            fields = dict(zip(page["headers"], raw, strict=True))
            key = tuple(fields[k]["text"].strip() for k in ("工商全称", "投资日期", "投资轮次"))
            matches = sorted(index.get(key, set()))
            records.append(dict(page=page["page"], source=page["url"], fields=fields,
                                candidateIds=matches))
    expected = table.get("declaredRows", table.get("visibleTotal"))
    if expected != len(records) or seen_pages != set(range(1, len(seen_pages) + 1)):
        raise ValueError("Source coverage differs")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("historical_financing", type=Path)
    parser.add_argument("--ledgers", type=Path)
    parser.add_argument("--queue", type=Path)
    args = parser.parse_args()
    rows = read_table(json.loads(args.source.read_bytes()), historical_index(args.historical_financing, args.ledgers, args.queue))
    print(json.dumps(rows, ensure_ascii=False))
