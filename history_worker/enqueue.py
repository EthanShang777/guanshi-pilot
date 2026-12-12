"""Stage a verified queue version. Run inside an isolated queue checkout."""
from pathlib import Path
from hashlib import sha256
import json
import os
from tempfile import NamedTemporaryFile


def install(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Conflicting version at {path.name}")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(data)
        temp.flush()
        try:
            os.link(temp.name, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError(f"Concurrent change at {path.name}")
            return 0
    return 1


def enqueue(entry_path, blobs, queue):
    from history_queue import QUEUE_FILE, valid_hash, verify_batch_scope
    if not QUEUE_FILE.fullmatch(entry_path.name):
        raise ValueError("Invalid entry filename")
    raw = entry_path.read_bytes()
    entry = json.loads(raw)
    if entry["schema"] != 1 or entry["replay"]["sameInputWrites"] != 0:
        raise ValueError("Missing replay proof")
    verify_batch_scope(entry | {"entry": entry_path.stem})
    version = sha256(raw).hexdigest()
    receipt = queue / "receipts" / f"{entry_path.stem}-{version}.json"
    if receipt.exists():
        ack = json.loads(receipt.read_bytes())
        if (ack["version"], ack["status"], ack["batches"], ack["entry"]) != (version, "accepted", entry["batches"], entry_path.stem):
            raise ValueError("Receipt mismatch")
        return 0
    payloads = {}
    for _, digest in entry["files"].values():
        if not valid_hash(digest):
            raise ValueError("Invalid payload digest")
        content = (blobs / digest).read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError("Payload mismatch")
        payloads[digest] = content
    writes = sum(install(queue / "blobs" / name, data) for name, data in payloads.items())
    return writes + install(queue / "ready" / entry_path.name, raw)
