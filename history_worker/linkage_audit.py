"""Read-only historical preflight. Only event IDs and aggregate checks leave the runner."""
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from record_identity import stable_id


def qcc_replay(rows, queue):
    import finance_batch
    import qcc_packet
    incoming=list(qcc_packet.inbox(queue))
    existing={r['event_id'] for r in rows}
    pending={x['eid'] for x in incoming}-existing
    db=finance_batch.database(rows)
    try:
        chosen=qcc_packet.choose(incoming,rows,len(incoming),db)
    finally:
        db.close()
    selected={r['event_id'] for r in chosen}
    if len(selected)!=len(chosen) or not selected<=pending:
        raise ValueError('Duplicate or unbound QCC replay')
    if chosen:
        with TemporaryDirectory() as t:
            finance_batch.replay(rows,chosen,Path(t)/'isolated.csv')
    print('QCC candidate rows',len(incoming),'distinct',len({x['eid'] for x in incoming}),
          'outside D1',len(pending),'isolated replay',len(selected),'held',len(pending-selected))
    for label,group in [('held',pending-selected),('replayed',selected)]:
        for key in sorted(group):
            print('QCC',label,stable_id('event',key))
    return selected


def check_indexes(root):
    import profile_subsectors
    import recent_company
    def read(filename):
        return json.loads((root/filename).read_bytes())
    decisions=json.loads(Path('company-classifications.json').read_bytes())['subsectorDecisions']
    receipt=profile_subsectors.verify_index(decisions,read)
    failed=receipt['notConfirmed']
    print('Subsector decisions confirmed',receipt['confirmed'],'missing',len(failed),failed[:12])
    key='62c9007ac980d77cf127ee9a'
    event='deal.html?id=c0854e0d1ad932e7051c767c'
    company=read('company-62.json')[key]
    if sum(row[0]==event for row in company['events'])!=1 or key not in decisions or key in failed:
        raise ValueError('Materials company event or index missing')
    print('Materials company event and reviewed index confirmed',key)
    eid='6a6a91fc901c3e340090f181'
    deal=read('deal-6a.json')[eid]
    cid=recent_company.identifier(deal['companyHref'],'company')
    overview=read('company-overview-'+cid[:2]+'.json')[cid]
    if (deal['day']!='2026-12-26' or deal['stage']!='Seed' or deal['amount']!='250万美元'
            or len(deal['parties'])!=7 or overview['events'].count(eid)!=1):
        raise ValueError('Seed event missing from company overview or terms changed')
    print('Seed event, seven participants and overview confirmed',eid,'through',read('today.json')['through'])
    summary=recent_company.project(root,date.today(),limit=0)
    print('Recent institution backlinks',summary['institutionBacklinks'])
    if failed:
        raise ValueError('Unconfirmed subsector decisions')


if __name__=='__main__':
    import snapshot_readonly
    snapshot_readonly.main(inspect_rows=lambda rows:qcc_replay(rows,Path('queue')))
    check_indexes(Path('public/records'))
