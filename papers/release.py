"""A paper edition may change three files in the accepted site, never its data receipts."""
from hashlib import sha256
from pathlib import Path
import json
import sys
import os
import subprocess
import time
from papers.publish import build
from publication_guard import live, snapshot, compare

OUT=Path('public')
VIEWS={'papers.html','talent.html','briefings.html'}
TAG=os.environ.get('GITHUB_RUN_ID','local')


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def fingerprints(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).digest() for p in root.rglob('*')
            if p.is_file() and str(p.relative_to(root)) not in VIEWS}


def accepted():
    r=live('company-coverage.json',TAG+'-papers')
    check(r.get('publicationGuard')==1 and str(r['run']).isdigit(),'unverified financing snapshot')
    return r


def guard():
    records=OUT/'records'
    def read(name):
        return json.loads((records/name).read_bytes())
    marker=accepted()
    check(marker==read('company-coverage.json'),'live release advanced')
    for name in ('publication-coverage.json','manifest.json','recent-financing-company-audit.json'):
        check(read(name)==live(name,TAG+'-paper-guard'),'different live '+name)
    old=read('publication-coverage.json')
    computed=snapshot(records,marker['run'],candidate=True)
    finance=computed.pop('financing')
    report=compare(old,computed,read('identity.json')['company'])
    check(not finance['errors'] and not report['losses'] and not report['reducedTotals'] and old==computed,
          'coverage or ledger mismatch')
    before=fingerprints(OUT)
    build(OUT)
    check(before==fingerprints(OUT),'unrelated asset changed')
    check(marker==accepted(),'concurrent site change')
    print('Unchanged files',len(before),'companies',report['checked'],'financing events',finance['indexed'])


def matches(attempt):
    for name in sorted(VIEWS):
        url='https://ethanshang777.github.io/guanshi-pilot/'+name+'?edition='+TAG+'-'+str(attempt)
        response=subprocess.check_output(['curl','-sSL','--compressed','--max-time','30','--retry','2',
                                          '--write-out',r'\n%{http_code}',url])
        data,_,status=response.rpartition(b'\n')
        if status==b'404':
            return False
        check(status==b'200','cannot confirm live reading view')
        if data!=(OUT/name).read_bytes():
            return False
    return True


def readback():
    for attempt in range(6):
        if matches(attempt):
            check(accepted()==json.loads((OUT/'records/company-coverage.json').read_bytes()),'concurrent change')
            print('All three reading views match',TAG)
            return
        time.sleep(12)
    raise RuntimeError('published edition not visible')


if __name__=='__main__':
    if sys.argv[1]=='base':
        print(accepted()['run'])
    elif sys.argv[1]=='compare':
        changed = not matches('before')
        check(accepted()==json.loads((OUT/'records/company-coverage.json').read_bytes()),'concurrent change')
        with open(os.environ['GITHUB_OUTPUT'],'a') as output:
            print('changed='+str(changed).lower(), file=output)
    elif sys.argv[1]=='build':
        guard()
    else:
        readback()
