"""The pre-merge run may enqueue only the independently tested canary version."""
from pathlib import Path
from hashlib import sha256
import json
import subprocess

name = "ready/001364.json"
entry = json.loads(Path(name).read_bytes())
if entry["batches"] != [1364] or entry["replay"]["institutionEvidenceWrites"] != 1 or entry["replay"]["sameInputWrites"] != 0:
    raise ValueError("Unexpected branch canary scope")
paths = {name,"preparation/investor-profiles.json","preparation/first-autonomous.json"}
for _, digest in entry["files"].values():
    path = "blobs/" + digest
    if sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise ValueError("Canary payload differs")
    paths.add(path)
staged = set(subprocess.check_output(["git","diff","--cached","--name-only"],text=True).splitlines())
if name not in staged or not staged <= paths:
    raise ValueError("Unexpected changes in the canary")
