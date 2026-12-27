"""Candidate guards shared by local collection and serial preflight."""
import re
from collections import defaultdict
from datetime import date

def trial_insert(db, row):
    """Try one candidate in the local preflight database, never retain a link or partial write."""
    from sync_financing import sync_rows
    db.execute('SAVEPOINT candidate')
    inserted = False
    try:
        inserted = sync_rows(db, [row]) == (1, 0, 0)
        return inserted
    finally:
        if not inserted:
            db.execute('ROLLBACK TO candidate')
        db.execute('RELEASE candidate')

def blocked(x):
    day=x['day']
    name=x['company']
    brand=x['brand']
    if name=='苏州宜联生物医药有限公司' and '2021-01-01'<=day<='2021-04-30':
        return 'A1/A2累计披露待分拆'
    conflicts={'珠海金智维人工智能股份有限公司':'2021-07-16','上海梅斯医药科技有限公司':'2020-09-30','自然选择（深圳）智能有限公司':'2026-11-04'}
    if name in conflicts and abs((date.fromisoformat(day)-date.fromisoformat(conflicts[name])).days)<=14:
        return '已核原文存在轮次或金额差异'
    if (brand.casefold() in ('auron therapeutics','umoja biopharma') and
        ('启明创投' in x['actors'] or x['source'].endswith('/7070f9088e456682f0f84f815ebda761.html'))):
        return '美国基金归属待辨'
    if re.search(r'合计|累计|多轮|两轮|总融资|总计',x['amount']):return '非单轮披露'
    return ''

def close_rounds(day, stage, other_day, other_stage):
    days = abs((day - other_day).days)
    return days <= 14 or (stage == other_stage and days <= 730)

def overlaps(x,y):
    return close_rounds(date.fromisoformat(x['day']),x['stage'],
                        date.fromisoformat(y['day']),y['stage'])

def eligible(items,corroborated):
    """Keep one corroborated priced round; never collapse or rewrite the other rows."""
    groups=defaultdict(list)
    for i in items:groups[i['cid']].append(i)
    for x in items:
        if blocked(x):continue
        close=[y for y in groups[x['cid']] if y is not x and overlaps(x,y)]
        if not close:
            yield x
            continue
        if len(close)!=1 or x['eid'] not in corroborated:continue
        y=close[0]
        if not x['firm'] or any(x[k]!=y[k] for k in ('company','brand','firm','source')):continue
        if blocked(y) or not x['amount'] or y['amount'] or len(x['actors'])<2:continue
        if not re.fullmatch(r'(Pre-)?[A-H][0-9+]*轮|天使轮|种子轮',x['stage']):continue
        if y['stage'] not in (x['stage'],'股权融资'):continue
        if abs((date.fromisoformat(x['day'])-date.fromisoformat(y['day'])).days)<=14:yield x
