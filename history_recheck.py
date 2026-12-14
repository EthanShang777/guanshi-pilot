"""Reconstruct a prior daily run in a disposable checkout. No publishing."""
from pathlib import Path
import os, json
from history_queue import (pending, compile_plan, load, digest_bytes, apply_files,
                           fixed_query, save, digest)

def restore(state, queue, origin):
    plan = load(state/'snapshot.json')
    entries = pending(queue)
    if entries != plan['entries']:
        raise ValueError('Frozen queue differs from the original run')
    files, checks, web, browser = compile_plan(entries, Path('.'), queue)
    if (files,checks,web,browser) != (plan['files'],plan['checks'],plan['web'],load(state/'browser-scope.json')):
        raise ValueError('Readback scope mismatch')
    if not checks or len(checks) != len(plan['d1Pre']):
        raise ValueError('Missing pre-write evidence')
    for check in checks:
        sql = fixed_query(check['template'],check['key'])[0]
        if not sql.startswith('SELECT ') or ';' in sql:
            raise ValueError('Only fixed SELECT statements are permitted')
    apply_files(files,queue)
    save(state/'origin.json',dict(sourceRun=origin, snapshot=plan['snapshot'],
         versions={e['entry']:e['version'] for e in entries}, targets=len(web), browser=len(browser)))
    print(len(entries),len(checks),len(web),len(browser))

if __name__=='__main__':
    state=Path('receipt')
    plan=load(state/'snapshot.json')
    import re
    if not re.fullmatch('[0-9a-f]{40}',plan['snapshot']):
        raise ValueError('Invalid snapshot')
    import subprocess
    subprocess.run(['git','fetch','--depth=1','origin',plan['snapshot']],check=True)
    subprocess.run(['git','worktree','add','--detach','queue',plan['snapshot']],check=True)
    restore(state,Path('queue'),os.environ['SOURCE_RUN'])
