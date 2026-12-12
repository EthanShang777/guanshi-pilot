"""The pre-merge run may enqueue only the independently tested canary version."""
from pathlib import Path
from hashlib import sha256
import json
import subprocess

staged = set(subprocess.check_output(["git","diff","--cached","--name-only"],text=True).splitlines())
progress = "preparation/investor-profiles.json"
if staged == {progress}:
    raise SystemExit(0)
packets = [p for p in staged if p.startswith("ready/")]
if len(packets) != 1:
    raise ValueError("Expected one new batch")
name = packets[0]
if subprocess.run(["git","cat-file","-e","HEAD:"+name],capture_output=True).returncode == 0:
    raise ValueError("Existing packet cannot be replaced")
entry = json.loads(Path(name).read_bytes())
if entry["batches"] != [int(Path(name).stem)] or entry["replay"]["institutionEvidenceWrites"] != 1 or entry["replay"]["sameInputWrites"] != 0:
    raise ValueError("Unexpected branch batch scope")
paths = {name,"preparation/investor-profiles.json",progress}
for _, digest in entry["files"].values():
    path = "blobs/" + digest
    if sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise ValueError("Canary payload differs")
    paths.add(path)
staged = set(subprocess.check_output(["git","diff","--cached","--name-only"],text=True).splitlines())
if name not in staged or not staged <= paths:
    raise ValueError("Unexpected changes in the canary")
