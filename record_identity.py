"""Evidence-backed identity decisions shared by intake and the public projection."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re
import unicodedata

RULES = Path(__file__).parent / "historical-financing" / "reviewed-identities.json"
PUBLIC_ID = re.compile(r"[a-f0-9]{24}")


@lru_cache(maxsize=1)
def reviewed_rules():
    return json.loads(RULES.read_text())


def stable_id(kind, key):
    return sha256((kind + key).encode()).hexdigest()[:24]


def normalized_name(name):
    return " ".join(unicodedata.normalize("NFKC", name or "").casefold().split())


def flatten(redirects, active):
    """Validate typed redirect targets and emit one hop even for historical chains."""
    resolved = {}
    for old, target in redirects.items():
        visited = {old}
        if old in active or not all(PUBLIC_ID.fullmatch(key) for key in (old, target)):
            raise ValueError(f"Invalid redirect: {old} -> {target}")
        while target in redirects:
            if target in visited:
                raise ValueError(f"Redirect cycle: {old}")
            visited.add(target)
            target = redirects[target]
        if target not in active:
            raise ValueError(f"Missing redirect target: {old} -> {target}")
        resolved[old] = target
    return dict(sorted(resolved.items()))


def source_urls(row):
    return json.loads(row.get("sources_json") or "[]")


def event_decision(row, rules=None):
    """Return a reviewed event only for explicit IDs or a reviewed disclosure signature."""
    rules = reviewed_rules() if rules is None else rules
    for decision in rules["events"]:
        if row["event_id"] in (decision["id"], *decision["members"]):
            return decision
        match = decision.get("disclosure")
        if not match or row["round"] != match["round"] or row["date_kind"] not in match["dateKinds"]:
            continue
        if not match['reportingFrom'] <= row['date_key'] <= match['reportingThrough']:
            continue
        if row["company_id"] and row["company_id"] not in match["companyIds"]:
            continue
        if normalized_name(row["company_name"]) not in map(normalized_name, match["companyNames"]):
            continue
        if set(source_urls(row)) & set(match["urls"]) and row["amount"] in match["amounts"]:
            return decision
    return None


def reviewed_company_id(row):
    decision = event_decision(row)
    if decision and decision.get('companyId'):
        return decision['companyId']
    key = row['company_id'] or row['event_id']
    for group in reviewed_rules()['companies']:
        if key == group['id'] or key in group['memberIds']:
            return group['id']
    return row['company_id']


def normalize_rows(rows, rules=None, *, sourced_company_keys=None):
    rules = reviewed_rules() if rules is None else rules
    company_groups = {row_id: rule for rule in rules["companies"]
                      for row_id in (rule["id"], *rule["memberIds"])}
    sourced_keys = {normalized_name(name): key for name, key in (sourced_company_keys or {}).items()}
    active, company_redirects, event_redirects = {}, {}, {}
    observations = defaultdict(list)
    for original in sorted(rows, key=lambda row: row["event_id"]):
        raw_company_id = original["company_id"] or original["event_id"]
        decision = event_decision(original, rules)
        event_id = decision["id"] if decision else original["event_id"]
        group_id = decision.get("companyId") if decision else None
        identity = company_groups.get(group_id or raw_company_id)
        current = original
        company_key = identity["id"] if identity else None
        if not company_key and not original["company_id"]:
            company_key = sourced_keys.get(normalized_name(original["company_name"]))
        if company_key:
            if raw_company_id != company_key:
                company_redirects[stable_id("company", raw_company_id)] = stable_id("company", company_key)
            current = {**original, "company_id": company_key}
        if decision:
            observations[event_id].append(original)
        if event_id == original["event_id"]:
            active[event_id] = current
        else:
            event_redirects[stable_id("event", original["event_id"])] = stable_id("event", event_id)
    for event_id, originals in observations.items():
        if event_id not in active:
            raise ValueError(f"Missing reviewed transaction: {event_id}")
        preferred = active[event_id]
        decision = event_decision(preferred, rules)
        originals.sort(key=lambda row: (row["event_id"] != event_id, row["event_id"]))
        if decision.get("disclosure") and any(row["round"] != decision["disclosure"]["round"] for row in originals):
            raise ValueError(f"Reviewed transaction no longer has the expected round: {event_id}")
        urls = list(dict.fromkeys(url for row in originals for url in source_urls(row)))
        active[event_id] = {**preferred, "sources_json": json.dumps(urls, ensure_ascii=False),
                            "observations": originals, "identityDecision": decision}
    return active, company_redirects, event_redirects
