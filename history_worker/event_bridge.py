"""Link a source observation to an existing ID without changing canonical terms."""
import re
from datetime import date
from decimal import Decimal
from record_identity import normalized_name

def price(s):
    if not s:return None
    s=s.strip().replace('人民币','').replace('元整','元') if '美元' not in s else s.strip()
    m=re.fullmatch(r'(近|约|超|过|数)?(\d{1,3}(?:,\d{3})+|\d+|\d+\.\d+|千|百)?(万|亿)(美元|元)?',s)
    if not m or (not m[1] and not m[2]):return None
    n={'千':'1000','百':'100'}.get(m[2],m[2] or '1')
    return ('USD' if m[4]=='美元' else 'CNY',Decimal(n.replace(',',''))*(10000 if m[3]=='万' else 100000000),
            {'约':'approx','近':'approx','过':'above','超':'above'}.get(m[1],m[1] or 'exact'))

def bridge(k,row,cid):
    if not cid or not row.get('sourceActors') or k.history.names.get(normalized_name(row['company']))!={cid}:return
    day=date.fromisoformat(row['date'])
    stage=row['round']
    excluded={'股权转让','并购','股改折股','出资设立','定向增发','IPO','上市'}
    if stage in excluded or not stage or row.get('mixedTransfer'):return
    if not re.fullmatch(r'(?:Pre-)?[A-H][0-9+]*轮|天使[+]?轮|种子轮|Pre-IPO|战略融资|股权融资',stage):return
    near=[]
    for d,s,e in k.history.timeline.get(cid,()):
        gap=abs((day-d).days)
        if gap<=180:near.append((gap,s,e))
    labels={k.canonical(a['text']) for a in row['sourceActors']+row.get('sourceCoInvestors',[]) if a.get('text') not in ('','-','未披露')}
    hits=[]
    for gap,s,e in near:
        if not s or s in excluded or any(x in s for x in ('转让','并购','增发','老股','设立','收购','股改')):continue
        old=k.history.rows[e]
        if old['company_id']!=cid:continue
        a,b=price(row['amount']),price(old['amount'])
        if a and b and a!=b:continue
        if all(v not in ('','未披露','-',None) for v in (row['amount'],old['amount'])) and not (a and b):continue
        same=a is not None and a==b
        exact=same and a[2]=='exact'
        shared=len(labels & {k.canonical(n) for n in k.labels[e]})
        manager=any(c.get('managerOverlap') for c in row['candidates'] if c['eventId']==e)
        memo=old.get('date_kind') or ''
        reason=None
        if gap==0 and shared and ('企查查' in memo and (row['date']+' '+stage in memo or '原表称'+stage in memo)):
            reason='历史档案明确引用来源原轮次'
        elif sum(d<=max(30,gap) for d,_,_ in near)>1:continue
        elif (gap<=120 and shared>=2 and s!=stage and s.rstrip('+轮')==stage.rstrip('+轮')
              and '+' in s and '+' in stage and len(labels)==shared and len(k.labels[e])==shared
              and '完成' in memo and '日期待核' in memo):
            reason='完整投资方集合相同且旧档只披露月份'
        elif s==stage and exact and (shared or manager):
            reason='同轮精确金额及出资方对应'
        elif s==stage and gap<=14 and same and (shared or manager):
            reason='同轮短期金额表述和投资方对应'
        elif gap==0 and shared>=2 and (same or s in ('股权融资','战略融资') or stage in ('股权融资','战略融资')):
            reason='同日多名共同投资方且金额或泛轮次对应'
        elif gap==0 and shared and (stage in ('股权融资','战略融资') or s in ('股权融资','战略融资')):
            reason='同日同出资方且一侧未细分轮次'
        if reason:hits.append((e,reason))
    if len(hits)==1:
        row['corroboration']=hits[0][1]
        return 'match',cid,hits[0][0]
