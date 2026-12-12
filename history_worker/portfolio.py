"""Build portfolio facts only for source actors with an exact reviewed company binding."""
from discover import discover
import json
from pathlib import Path


def reviewed_portfolio(root, profile):
    links = discover(root).get(profile, [])
    observations = {}
    for name, url, filename, page_no, position in links:
        path = root / filename
        table = json.loads(path.read_bytes())
        page = next(p for p in table["pages"] if p.get("position", p.get("page")) == page_no)
        row = page["rows"][position - 1]
        if not isinstance(row, dict) or not row.get("sourceRow"):
            continue
        identities = set()
        for ledger in path.parent.glob("*固定ID.json"):
            data = json.loads(ledger.read_bytes())
            for item in data.get("reviewedRows", []) if isinstance(data, dict) else []:
                if not isinstance(item, dict) or item.get("sourceRow") != row["sourceRow"]:
                    continue
                fields = item.get("originalDictionary", {})
                if not fields or any(row.get(k) != v for k, v in fields.items()):
                    continue
                if item.get("fixedCompanyId") and item.get("fixedEventId"):
                    page_sources = [url for url in item.get("sources", []) if url.split("-p")[0] == table["source"]]
                    if len(page_sources) == 1:
                        identities.add((item["fixedCompanyId"], item["fixedEventId"], page_sources[0]))
        if len(identities) != 1:
            continue
        company, event, source = identities.pop()
        fact = dict(kind="portfolio", institution=name, companyId=company, asOf=row["date"],
                    observedOn=table["capturedAt"][:10], source=source)
        observations[(company, event, name, source)] = fact
    return list(observations.values())
