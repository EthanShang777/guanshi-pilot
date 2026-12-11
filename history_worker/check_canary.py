"""The pre-merge run may enqueue only the independently tested canary version."""
from pathlib import Path
from hashlib import sha256
import json
import subprocess

name = "ready/001361.json"
expected = Path(__file__).with_name("reviewed") / "001361.json"
if Path(name).read_bytes() != expected.read_bytes():
    raise ValueError("Wrong canary version")
entry = json.loads(expected.read_bytes())
paths = {name}
for _, digest in entry["files"].values():
    path = "blobs/" + digest
    if sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise ValueError("Canary payload differs")
    paths.add(path)
staged = set(subprocess.check_output(["git","diff","--cached","--name-only"],text=True).splitlines())
if name not in staged or not staged <= paths:
    raise ValueError("Unexpected changes in the canary")
