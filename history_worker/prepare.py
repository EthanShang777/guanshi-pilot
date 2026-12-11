"""Collect disclosed investment rows from saved PEdaily institution tables."""
import argparse
import hashlib
import json
from pathlib import Path


def collect(root):
    records = {}
    reviewed = {}
    by_row = {}
    for path in sorted(root.rglob("*固定ID.json")):
        ledger = json.loads(path.read_bytes())
        if not isinstance(ledger, dict):
            continue
        for collection in ("matched", "reviewedRows", "originalResolvedRows"):
            entries = ledger.get(collection, [])
            if not isinstance(entries, list):
                continue
            for item in entries:
                if not isinstance(item, dict) or not item.get("sourceRow"):
                    continue
                if collection == "reviewedRows":
                    original = item.get("originalDictionary", {})
                else:
                    fields = ("rawCompany", "originalDate", "originalRound", "originalAmount", "originalInvestors") if collection == "matched" else ("companySourceName", "rawDate", "rawRound", "rawAmount", "rawInvestors")
                    original = dict(zip(("company", "date", "round", "amount", "investors"), (item.get(field) for field in fields)))
                if not original or not any(original.values()):
                    continue
                event = item.get("fixedEventId") or item.get("eventId")
                facts = {"companyId": item.get("fixedCompanyId") or item.get("companyId"),
                         "eventIds": [event] if event else [], "fundId": item.get("fixedFundId"),
                         "conclusion": item.get("conclusion") or "沿已审核同轮事件归位"}
                key = (path.parent, str(item["sourceRow"]))
                value = (original, facts)
                if key in by_row and by_row[key] != value:
                    raise ValueError(f"Conflicting decisions at {key}")
                by_row[key] = value
        for item in ledger.get("fixedSourceRows", []):
            if not isinstance(item, dict) or not isinstance(item.get("original"), dict):
                continue
            original = dict(item["original"])
            source = original.pop("pageSource", None)
            if source and item.get("companyId") and item.get("eventIds"):
                key = (source, json.dumps(original, sort_keys=True))
                binding = (item["companyId"], sorted(set(item["eventIds"])))
                if key in reviewed and reviewed[key] != binding:
                    raise ValueError(f"Conflicting reviewed IDs in {path.name}")
                reviewed[key] = binding
    for path in sorted(root.rglob("投资界*全分页原表.json")):
        table = json.loads(path.read_text())
        for page in table["pages"]:
            for index, row in enumerate(page["rows"], 1):
                location = [table["source"], page["position"], index]
                key = hashlib.sha256(json.dumps(location).encode()).hexdigest()
                record = dict(institution=path.parent.name, location=location,
                              pageSource=page.get("rangeSource") or page.get("source") or table["source"],
                              raw=row, investors=row.get("investors", row.get("actors", [])))
                binding = reviewed.get((record["pageSource"], json.dumps(row, sort_keys=True)))
                if binding:
                    record["companyId"], record["eventIds"] = binding
                decision = by_row.get((path.parent, str(row.get("sourceRow"))))
                if decision:
                    original, facts = decision
                    if any(row.get(field) != value for field, value in original.items()):
                        raise ValueError(f"Reviewed source differs at {location}")
                    record.update(facts)
                if key in records and records[key] != record:
                    raise ValueError(f"Conflicting source rows at {location}")
                records[key] = record
    if not records:
        raise ValueError("No supported investment tables found")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    rows = collect(args.source)
    data = json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=2).encode()
    changed = not args.destination.exists() or args.destination.read_bytes() != data
    if changed:
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=args.destination.parent, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(args.destination)
    print(json.dumps(dict(rows=len(rows), institutions=len({r["institution"] for r in rows.values()}), changed=changed)))
