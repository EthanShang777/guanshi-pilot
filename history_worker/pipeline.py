"""Select a finite review inbox and schedule a full replay only for actionable changes."""
from pathlib import Path
from collections import defaultdict
import json,os,sys
import history_queue as q
from finance_batch import DAILY_LIMIT,candidates,outstanding,pilot_accepted,record

def rank(queue, directory=()):
    folder=queue/'preparation'
    scan=folder/'capital-scan.json'
    state=q.load(scan) if scan.exists() else {}
    gaps={u for k,r in state.get('matches',{}).items() if r['status']=='check-gap'
          for u in state['news'].get(k,{}).get('companies',[])}
    urgent={k for u in gaps for k in state.get('companies',{}).get(u,[])}
    reviews=defaultdict(list)
    actors=defaultdict(set)
    from coinvestors import CoInvestors
    network=CoInvestors()
    def observe(f,page):
        network.observe(f,page)
        for row in page['rows']:
            eid=row['raw']['sourceRow']
            if row['action'] in ('review','cross_reference'):
                reviews[eid].append([f.name,row['result']])
            for a in row['sourceActors']:
                url=a.get('url') or ''
                if url.startswith('https://m.pedaily.cn/vc/vc/') and url.endswith('.html'):
                    actors['pedaily:'+url.split('/')[-1][:-5]].add(eid)
    items=candidates(queue,visit=observe,scan_state=state)
    profile_file=folder/'investor-profiles.json'
    if profile_file.exists():
        profiles=q.load(profile_file)
        remaining,added=network.seed(profiles,directory=directory)
        if added:
            profile_file.write_text(json.dumps(profiles,ensure_ascii=False,sort_keys=True,indent=2))
            urgent.update(added)
        print('Unvisited co-investor profiles',remaining,'scheduled',len(added),flush=True)
    q.save(folder/'review-inbox.json',dict(events=dict(reviews),
           funds=[k for k,d in state.get('docs',{}).items() if d.get('status') in ('review','manual-pdf')],
           gaps=sorted(gaps),titles=[k for k,d in state.get('matches',{}).items() if d['status']=='check-title']))
    q.save(folder/'priority.json',dict(urgent=sorted(urgent),mentions={k:len(v) for k,v in actors.items()}))
    print('Review IDs',len(reviews),'urgent profiles',len(urgent),'ranked',len(actors))

    return items,state.get("docs",{})


def prepare(queue, ranked=None):
    entries=q.pending(queue)
    q.compile_plan(entries,Path('.'),queue)
    prior=outstanding(queue,entries)
    if prior is None:return False
    if ranked is None:
        scan=queue/"preparation/capital-scan.json"
        state=q.load(scan) if scan.exists() else {}
        ranked=candidates(queue,scan_state=state),state.get("docs",{})
    items,docs=ranked
    busy={r['event_id'] for r in prior}
    pedaily=[r for item in items if (r:=record(item))]
    from qcc_packet import inbox
    incoming=list(inbox(queue))
    ids=sorted(({r['event_id'] for r in pedaily}|{x['eid'] for x in incoming})-busy)
    folder=queue/'preparation'
    funds=sorted(k for k,d in docs.items() if d.get('status')=='balanced-table')
    fund_pending=any('institution-fund-lps.json' in e['files'] for e in entries)
    accepted=pilot_accepted(queue)
    from main_scope import finance_key
    # A second investor or a corrected amount keeps the same event ID. Bind
    # the proof to the evidence and its selection order, without storing raw rows.
    evidence=q.digest([pedaily,incoming,prior])
    signature=q.digest([finance_key(Path('.')),DAILY_LIMIT,accepted,ids,sorted(busy),funds,fund_pending,evidence])
    last=folder/'preflight-proof.json'
    checked=q.load(last) if last.exists() else {}
    same=checked.get('signature')==signature
    changed=len(set(ids)-set(checked.get('candidates',[])))
    due=not same and (((accepted or changed>=200) and len(prior)<DAILY_LIMIT and bool(ids)) or (funds and not fund_pending and funds!=checked.get("balanced")))
    q.save(folder/'preflight-plan.json',dict(signature=signature,pendingEvents=len(prior),
           candidates=ids,balanced=funds,waitingPilot=not accepted))
    print('Local replay candidates',len(ids),'pending events',len(prior),'pilot accepted',accepted,'cloud replay due',bool(due))
    return bool(due)

if __name__=='__main__':
    queue=Path(sys.argv[1])
    from cloud_prepare import live
    directory=live('records/institution-directory.json')['rows']
    if prepare(queue,rank(queue,directory)):
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:print('preflight=yes',file=out)
