"""Compare public events against completed QCC tables. Never promote a fuzzy match."""
import csv, json, re
from collections import defaultdict
from hashlib import sha256
from financing_scope import can_project_amount, single_amount


def audit(rows, tables=(), events=(), *, reviewed_links=()):
    if not isinstance(rows,list) or not rows or not all(isinstance(r,list) and len(r)>=12 and isinstance(r[7],list) for r in rows):
        raise ValueError('unexpected search index')
    names=defaultdict(set)
    indexed=defaultdict(list)
    same_day=defaultdict(set)
    by_id={}
    missing=[]
    for r in rows:
        by_id[r[0]]=r
        same_day[r[11],r[3]].add(r[5])
        for name in [r[1],*r[2]]:
            if name:names[name].add(r[11])
        indexed[r[11],r[3],r[5]].append(r)
        if not r[7] and (r[5] or '').endswith('轮'):missing.append(r[0])
    flags=defaultdict(list)
    checks=0
    amount_review=[]
    reviewed={x['report']:x for x in reviewed_links}
    if len(reviewed)!=len(reviewed_links):raise ValueError('repeated disclosure link')
    for event in events:
        if not str(event['id']).isdigit():continue
        key=sha256(('eventcv:flash:'+str(event['id'])).encode()).hexdigest()[:24]
        link=reviewed.get(key)
        row=by_id.get(link['deal'] if link else key)
        if link and (key in by_id or not row or row[11]!='company.html?id='+link['company']):
            flags['归并链接不一致'].append(key)
            continue
        if not row:continue  # reviewed redirects can suppress the old id
        checks+=1
        named=[x for x in event.get('investors',[]) if not re.search(
            r'头部机构|知名机构|未披露|未透露|多家机构|^产业资本$|持续追加|等机构|^老股东$',x)]
        if named and (not row[7] or (link and not set(named)<=set(row[7]))):
            flags['投资方丢失'].append(key)
        if event.get('amount_display') and row[6] in ('',None,'未披露'):
            if can_project_amount(event,row[5]):
                flags['索引缺单轮金额'].append(key)
            else:
                reason='多轮或累计口径' if not single_amount(event) else '轮次冲突待核'
                amount_review.append(dict(id=key,company=row[1],reason=reason,reported=event['amount_display']))
        legal=event.get('registered_name')
        if legal and names.get(legal) and row[11] not in names[legal]:
            flags['工商主体分裂'].append(key)
        if event.get('timeline') and event['timeline']['date']!=row[3]:
            flags['历程日期差异'].append(key)
    candidates={}
    total=0
    years={r[3][:4] for r in rows if r[3]}
    for path in tables:
        with path.open(encoding='utf-8-sig',newline='') as stream:
            for item in csv.DictReader(stream):
                day,stage,legal=item['day'],item['stage'],item['company'].strip()
                if day[:4] not in years or not stage.endswith('轮') or not legal.endswith(('有限公司','股份公司')):continue
                total+=1
                owners=names.get(legal,set())
                if not owners and item['brand'] not in names:continue
                matches=indexed.get((next(iter(owners)),day,stage),[]) if len(owners)==1 else []
                if len(owners)!=1:reason='主体待核'
                elif len(same_day[next(iter(owners)),day])>1 and (not matches or not matches[0][7] or matches[0][6]=='未单独披露'):reason='同日多轮待核'
                elif not matches:reason='轮次或日期待核'
                elif len(matches)>1:reason='疑似重复'
                elif not matches[0][7] and item['actors'] not in ('','-','未披露'):reason='缺投资方'
                elif matches[0][6] in ('',None,'未披露') and item['amount'] not in ('','-','未披露'):reason='缺金额'
                else:continue
                k=(legal,day,stage)
                rec=candidates.setdefault(k,dict(company=legal,day=day,stage=stage,reason=reason,evidence=[]))
                rec['evidence'].append({field:item[field] for field in ('actors','partners','amount','source')})
    return dict(issues=dict(flags),amountReview=amount_review,checkedReports=checks,checkedQccRows=total,
                candidates=list(candidates.values()),missingPartyCount=len(missing),missingPartyIds=missing)
