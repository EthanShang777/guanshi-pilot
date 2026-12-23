"""A single read-only Actions job, fixed name-only inputs, one receipt per group."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

from site_cloud import Indexes, discover
from site_probe import decode
from website_index import Reader


def measure(data, number, folder):
    if not 1 <= number <= 6 or len(data) != 152 or any(x[2] for x in data.values()):
        raise ValueError('Require 152 public identities without host hints')
    digest = sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()
    state = folder / 'progress.json'
    if number == 1:
        previous = dict(number=0, digest=digest, channels={}, paused=[])
    else:
        previous = json.loads(state.read_bytes())
    if previous['digest'] != digest or previous['number']+1 != number:
        raise ValueError('Input or batch order changed')
    if number > 1:
        due = previous['completed'] + 3600
        while (left := due-time.monotonic()) > 0:
            print('Cooling down, seconds remaining:', round(left), flush=True)
            time.sleep(min(left, 300))
    reader = Reader()
    reader.paused.update(previous['paused'])
    reader.indexes = Indexes()
    for c in reader.indexes.channels:
        for field, value in previous['channels'].get(c.engine, {}).items():
            setattr(c, field, value)
        c.resume_after_cooldown()
    ids = list(data)[30*(number-1):30*number]
    names = {k:dict(name=data[k][0], legal=data[k][1]) for k in ids}
    start = time.monotonic()
    started = datetime.now(timezone.utc).isoformat()
    gap = start-previous['completed'] if number > 1 else None
    result = discover(names, reader, start+420)
    if any(set(result[key]) != set(ids) for key in ('facts','proofs','ranking')):
        raise ValueError('Missing companies')
    for k, row in result['ranking'].items():
        if {x['host'] for x in row} != set(result['proofs'][k]):
            raise ValueError('Unfinished checks')
    completed = time.monotonic()
    result.update(number=number, digest=digest, gap=gap, started=started,
                  finished=datetime.now(timezone.utc).isoformat(), seconds=completed-start)
    channels = {c.engine:{f:getattr(c,f) for f in ('failed','limits','paused','retry_at')}
                for c in reader.indexes.channels}
    state.write_text(json.dumps(dict(number=number, digest=digest, completed=completed,
                                     channels=channels, paused=sorted(reader.paused))))
    (folder / f'group-{number}.json').write_text(json.dumps(result,ensure_ascii=False))
    print('Completed group',number,len(ids),'elapsed',round(completed,2)-round(start,2),'gap',gap)


if __name__ == '__main__':
    measure(decode(os.environ['BATCH']),int(sys.argv[1]),Path(os.environ['RUNNER_TEMP']))
