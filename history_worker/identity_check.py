"""Reject already represented investor identities, including pending fund relationships."""
import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from institution_identity import REVIEWED_ALIASES
from record_identity import stable_id
from history_queue import digest_bytes


def normalized(s):
    return "".join(unicodedata.normalize("NFKC",s).casefold().split())


def existing(brand, aliases, entries, queue, directory):
    names={normalized(s) for s in {brand,*aliases} if s}
    for canonical, rule in REVIEWED_ALIASES.items():
        spellings={normalized(s) for s in [canonical,*rule["aliases"]]}
        if names & spellings:
            names.update(spellings)
    if any(names.intersection(normalized(s) for s in [r[0],*r[4]]) for r in directory):
        return True
    ids={stable_id("institution",s) for s in {brand,*aliases}}
    latest={}
    for entry in entries:
        if any(c["template"]=="institution_facts" and c["key"] in ids and c["after"] for c in entry["checks"]):
            return True
        latest.update(entry["files"])
    for path in ("institution-fund-managers.json","institution-fund-lps.json","historical-financing/reviewed-institution-evidence.json"):
        if path in latest:
            h=latest[path][1]
            raw=(queue/"blobs"/h).read_bytes()
            if digest_bytes(raw)!=h:
                raise ValueError("Pending identity payload checksum differs")
        else:
            raw=Path(path).read_bytes()
        def represented(value):
            if isinstance(value,dict):
                for k,v in value.items():
                    if isinstance(v,str) and k in {"name","brand","institution","managerName","fundName","entityName","registeredName","currentRegisteredName","relatedName"} and normalized(v) in names:
                        return True
                    if isinstance(v,str) and v in ids:
                        return True
                    if k=="aliases" and isinstance(v,list) and any(isinstance(x,str) and normalized(x) in names for x in v):
                        return True
                    if represented(v):
                        return True
            if isinstance(value,list):
                return any(represented(v) for v in value)
            return False
        if represented(json.loads(raw)):
            return True
    return False
