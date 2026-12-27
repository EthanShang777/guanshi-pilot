"""Read completed QCC investment tables and match exact historical event keys."""
import argparse
import csv
import io
import json
from hashlib import sha256
from collections import defaultdict
from pathlib import Path


def queued_csv(queue, entries):
    """Resolve only the pending CSV versions from the same checked queue snapshot."""
    from history_queue import valid_hash
    paths = {}
    for entry in entries:
        for name, (_, digest) in entry["files"].items():
            if Path(name).parent != Path("historical-financing") or not name.endswith(".csv"):
                continue
            if not valid_hash(digest):
                raise ValueError('Invalid queued CSV hash')
            blob = queue / "blobs" / digest
            payload = blob.read_bytes()
            if sha256(payload).hexdigest() != digest:
                raise ValueError(f"Invalid queued payload in {entry['entry']}")
            paths[Path(name).name] = payload
    return paths


def csv_index(sources):
    index = defaultdict(set)
    for source in sources:
        # Parse the exact bytes already verified for each pending replacement.
        with (io.StringIO(source.decode("utf-8-sig"), newline="") if isinstance(source, bytes)
              else source.open(encoding="utf-8-sig", newline="")) as stream:
            for row in csv.DictReader(stream):
                if row.get("company_id") and row.get("event_id"):
                    key = tuple(row.get(k) for k in ("company_name", "date", "round"))
                    index[key].add((row["company_id"], row["event_id"]))
    return index


def historical_index(directory, ledgers=None, queue=None):
    paths = {p.name: p for p in directory.glob("*.csv")}
    if queue:
        from history_queue import pending
        paths.update(queued_csv(queue, pending(queue)))
    index = csv_index(paths.values())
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
    if table.get("complete") is not True:
        raise ValueError("Incomplete source capture")
    if table.get('declaredPages',len(table['pages'])) != len(table['pages']):
        raise ValueError('Missing source pages')
    records = []
    seen_pages = set()
    for page in table["pages"]:
        if type(page["page"]) is not int or page["page"] in seen_pages:
            raise ValueError("Invalid or repeated page")
        if len(set(page["headers"])) != len(page["headers"]):
            raise ValueError("Duplicate source column")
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
    # The standalone CLI can be invoked from outside the repository.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("historical_financing", type=Path)
    parser.add_argument("--ledgers", type=Path)
    parser.add_argument("--queue", type=Path)
    args = parser.parse_args()
    rows = read_table(json.loads(args.source.read_bytes()), historical_index(args.historical_financing, args.ledgers, args.queue))
    print(json.dumps(rows, ensure_ascii=False))
