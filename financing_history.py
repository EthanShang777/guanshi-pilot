"""Reconcile public flash disclosures with registered entities and dated evidence."""
import json
from collections import defaultdict
from datetime import date
from record_identity import normalized_name, source_urls, stable_id
from financing_scope import can_project_amount, single_investors


def reconcile_history(rows, events):
    rows = list(rows)
    owners = defaultdict(set)
    history = defaultdict(list)
    for r in rows:
        key = r['company_id']
        if key:
            history[key].append(r)
            if key.startswith('co:cn_uscc:'):
                owners[normalized_name(r['company_name'])].add(key)
    reports = {'cv:flash:'+str(e['id']):e for e in events if str(e['id']).isdigit()}
    redirects = {}
    for i, row in enumerate(rows):
        event = reports.get(row['event_id'])
        if not event or (event['round'] or '') != (row['round'] or ''):
            continue
        urls = source_urls(row)
        if (event['company'] != row['company_name'] or event['day'] != row['date_key']
                or not set(urls).intersection(event['sources'])):
            continue
        item = rows[i] = dict(row)
        if row['amount'] in ('', None, '未披露') and can_project_amount(event,row['round']):
            item['amount'] = event['amount_display']
        actors = event.get('investors') if event['round'] else single_investors(event)
        if actors and not json.loads(row['investors_json'] or '[]'):
            item['investors_json'] = json.dumps([dict(name=n,role=None,amount=None)
                for n in dict.fromkeys(actors)],ensure_ascii=False)
        if not event['round']:
            continue
        legal = normalized_name(event.get('registered_name') or event['company'])
        keys = owners.get(legal, set())
        if not legal.endswith(('有限公司','股份公司')) or len(keys)!=1:
            continue
        key, = keys
        if row['company_id'] and row['company_id']!=key:
            continue
        if not row['company_id']:
            item['company_id'] = key
            redirects[stable_id('company',row['event_id'])] = stable_id('company',key)
        # A timeline date must be explicitly linked to this report and legal entity.
        proof = event.get('timeline')
        if not proof or proof['round']!=row['round'] or proof['report'] not in urls:
            continue
        evidence = proof['source']
        if not evidence.startswith('https://www.qcc.com/firm/') or not any(
                evidence in source_urls(r) for r in history[key]):
            continue
        day = date.fromisoformat(proof['date']).isoformat()
        if day >= event['day'] or any(r['round']==row['round'] and r['date_key']==day
                                      for r in history[key] if r['event_id']!=row['event_id']):
            continue
        item.update(date=day,date_key=day,date_kind=f"企查查融资历程（报道日 {event['day']}）",
                    sources_json=json.dumps(list(dict.fromkeys(urls+[evidence]))))
    return rows, redirects
