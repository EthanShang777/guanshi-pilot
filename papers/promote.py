"""Check the review receipt and stage a data-only edition without modifying prior articles."""
import json
from datetime import datetime,timezone,timedelta
from pathlib import Path
import sys
from .edition import ROOT,require
from .publish import catalog

from .depth import CHECKS, VERSION, digest, canonical


def stage(folder, run_id):
    require(run_id.isdigit(),'invalid run')
    packet=json.loads((folder/'edition.json').read_bytes())
    receipt=json.loads((folder/'review.json').read_bytes())
    today=datetime.now(timezone(timedelta(hours=8))).date()
    require(packet['published']==receipt['date']==today.isoformat() and
            packet['inbox']==receipt['inbox'] and packet['model']==receipt['model'],'wrong receipt')
    passed={r['source']:r for r in receipt['decisions'] if r['status']=='passed'}
    require(len(passed)==len(packet['items'])==receipt['passed']>0,'partial receipt')
    for row in packet['items']:
        r=passed[row['article']['source']]
        audit=r['reviews'][-1]
        require(all(audit.get(k) is True for k in CHECKS) and audit['issues']==[]
                and r.get('version')==VERSION and r.get('sha256')==digest(row)
                and len(r['evidence'])==len(row['article']['sections'])
                and len(set(map(canonical,r['evidence'])))>=8 and len(r['source_sha256'])==64,'review incomplete')
    out=ROOT/'editions'
    out.mkdir(exist_ok=True)
    path=out/(today.isoformat()+'-'+run_id+'.json')
    with path.open('x') as handle:
        handle.write(json.dumps(packet,ensure_ascii=False,indent=2)+'\n')
    catalog()
    print('Validated',len(packet['items']),'works,',sum(len(i['people']) for i in packet['items']),'bylines')


if __name__=='__main__':
    stage(Path(sys.argv[1]),sys.argv[2])
