"""Offline, non-writing disclosure replay. The live writer must recheck subject and event IDs."""
import hashlib
import json
from pathlib import Path
from disclosure_scope import CVA, observe, canonical, STAGE, compact
from disclosure_terms import financing_amount, investors
from update import classify

# Reviewed full-body fingerprints. Never apply these readings to a changed story.
PINS = {
    '90405': ('MirroS','d694d8e995bdf1c98321d856947a9a4cce707537d67024b90acd6f10b3c0d2e9'),
    '90406': ('卫蓝新能源','466ac08da3ad95968f1346dd2ea61dc1bb6fe2cd87ee67781f5e6eea9de3f7e1'),
    '90407': ('格物智研','13cab02b148e4f35dc0606ef05c48cfe40746c8a9bf02e043c51bfb155d25b03'),
    '90408': ('淇嘉科技','cf20424e89f206c6aeb37c316ac5d8a4c15d8379b4600246bea0d404c4d3c4da'),
    '90409': ('恩瑞恺诺','5aa34928173b57792693e82d1eaa46f6c5d8dd0cf97596969f561709b1ef2f9e'),
}
DAY='2026-12-28'


def reviewed(event,body):
    key=event['id']
    name,pin=PINS[key]
    url=CVA+'/flash/20261228-'+key+'.html'
    if (event['company']!=name or event['day']!=DAY or url not in event['sources']
            or hashlib.sha256(compact(body).encode()).hexdigest()!=pin):
        raise ValueError('Changed subject, day, URL or article: '+key)
    fact=observe(name,event['title'],body,url)
    sector=classify(name,body)
    if key=='90405':
        fact['alias']='无限镜元'
        observation=fact['latest']
        rounds=[dict(stage=observation['stage'],investors=observation['newShareholders'],
                     role='新增股东',amount=None,amountStatus='仅披露三轮累计金额')]
    elif key=='90407':
        rounds=[dict(r,investors=r['lead']+r['participants']) for r in fact.pop('rounds')]
    else:
        # Extraction must agree with the body even if a title changed.
        stages={canonical(m[0]) for m in STAGE.finditer(body)}
        if len(stages)!=1:
            raise ValueError('Ambiguous stage')
        amount=financing_amount(event['title'],body)
        if not amount or amount not in compact(body):
            raise ValueError('Amount not bound')
        rounds=[dict(stage=stages.pop(),amount=amount,investors=investors(body))]
        if key=='90406':
            fact['completedOn']='2026-12-25'
            fact['sectorLead']={'url':'https://m.pedaily.cn/first/202833.shtml',
                                'label':'固态电池','sector':'能源与环境','reviewOnly':True}
        if key=='90409':
            fact.update(area='深圳市',areaBasis='报道主体名称，非注册地证明')
    if sector!='待归类':
        fact['sector']=sector
    expected=dict(stage=event['round'],amount=event.get('amount_display',''),investors=event['investors'])
    for i,r in enumerate(rounds):
        if not r['investors'] or any(n not in body for n in r['investors']):
            raise ValueError('Missing participant evidence')
        if i:
            r['action']='separate_round_needs_duplicate_check'
            continue
        if ((expected['stage'] and canonical(expected['stage'])!=r['stage'])
                or (expected['amount'] and expected['amount']!=r['amount'])
                or (expected['investors'] and expected['investors']!=r['investors'])
                or (event['sector'] not in ('','待归类',sector))
                or (event.get('registered_name') and event['registered_name']!=fact.get('registeredName'))):
            raise ValueError('Existing event differs: '+key)
        r['action']='compare_existing'
    return dict(eventId='cv:flash:'+key,company=name,day=DAY,expected=expected,proof=fact,rounds=rounds)


def replay(events,articles):
    by_id={e['id']:e for e in events}
    if len(by_id)!=len(events):
        raise ValueError('Duplicate event ID')
    return [reviewed(by_id[k],articles[k]) for k in PINS]


def existing_patch(event,body,row,company_id):
    """Plan only. Require an independently resolved issuer and a fresh DB snapshot.
    Never write or split on name alone. Retain original JSON and exact guard values.
    """
    report=reviewed(event,body)
    if (not company_id or row.get('company_id')!=company_id or row.get('event_id')!=report['eventId']
            or row.get('company_name')!=report['company'] or row.get('date_key')!=report['day']
            or report['proof']['url'] not in json.loads(row['sources_json'])):
        raise ValueError('Unbound financing row')
    key=report['eventId'].removeprefix('cv:flash:')
    if PINS.get(key)!=(report['company'],report['proof']['sha256']):
        raise ValueError('Unapproved revision')
    target=report['rounds'][0]
    changes={}
    for field,desired in [('round',target['stage']),('amount',target['amount']),
                          ('primary_sector',report['proof'].get('sector')),('sector',report['proof'].get('sector'))]:
        if desired and row[field]!=desired:
            if row[field] not in (None,'','待归类'):
                raise ValueError('Conflicting '+field)
            changes[field]=desired
    parties=json.loads(row['investors_json'])
    if not parties and target.get('role')!='新增股东':
        changes['investors_json']=json.dumps([dict(name=x,role=None,amount=None)
            for x in target['investors']],ensure_ascii=False,separators=(',',':'))
    elif parties and [p['name'] for p in parties]!=target['investors']:
        raise ValueError('Conflicting participants')
    fields=('company_id','event_id','company_name','date_key','sources_json','round','amount',
            'primary_sector','sector','investors_json')
    return dict(expected={k:row[k] for k in fields},fillOnly=changes,
                separateRounds=report['rounds'][1:],requiresDuplicateCheck=True)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('articles',type=Path,help='JSON mapping CV flash IDs to extracted article_body text')
    p.add_argument('--ledger',type=Path,default=Path('ledger.json'))
    args=p.parse_args()
    print(json.dumps(replay(json.loads(args.ledger.read_text())['events'],json.loads(args.articles.read_text())),
                     ensure_ascii=False,indent=2))
