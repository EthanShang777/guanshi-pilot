"""Publish sourced, single-entity cash reconciliations. Amounts use integer minor units."""
import json
import shutil
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCOPE = ('kind', 'id', 'currency', 'asOf')
CURRENCIES = {'CNY', 'USD', 'HKD', 'EUR'}
RESERVES = {'uncalledCommitment', 'payable', 'reserve'}
FLOWS = {'operating', 'investing', 'financing', 'fx'}
CATEGORIES = {
    'cash': FLOWS, 'difference': {'capitalReceived', 'capitalPaid'}, 'available': RESERVES,
}


def cents(value):
    if value is None or isinstance(value, bool):
        raise ValueError('金额未披露')
    try:
        result = Decimal(str(value)) * 100
    except InvalidOperation as exc:
        raise ValueError('金额格式无效') from exc
    if not result.is_finite() or result != result.to_integral_value():
        raise ValueError('币种最小单位不一致')
    return int(result)


def calculate(snapshot):
    for field in SCOPE:
        if not snapshot.get(field):
            raise ValueError('计算主体、币种或截至日期不完整')
    if snapshot['currency'] not in CURRENCIES:
        raise ValueError('未支持该币种的最小单位')
    date.fromisoformat(snapshot['asOf'])
    base = {k:snapshot[k] for k in SCOPE}
    base.update(name=snapshot['name'], sources=snapshot['sources'])
    if not base['sources'] or any(not s.get('url','').startswith('https://') for s in base['sources']):
        raise ValueError('缺少可核查原件')
    rows = {}
    for row in snapshot.get('entries', []):
        if any(row.get(k,snapshot[k]) != snapshot[k] for k in SCOPE):
            raise ValueError('主体、币种或截至日期不一致')
        if row['source'] not in {s['id'] for s in base['sources']}:
            raise ValueError('来源未登记')
        key = row['economicId']
        value = cents(row['amount']) if row.get('amount') is not None else None
        if row['role'] in RESERVES | {'capitalReceived','capitalPaid','unrestricted'} and value is not None and value < 0:
            raise ValueError('储备和累计金额须分别按正向记录')
        if key in rows:
            old = rows[key]
            if (old['value'],old.get('coveredBy')) != (value,row.get('coveredBy')) or (
                old['role']!=row['role'] and not {old['role'],row['role']} <= RESERVES
            ):
                raise ValueError('重复义务或现金流的金额、方向或分类存在冲突')
            continue
        rows[key] = dict(row, value=value)
    contained = {}
    for row in rows.values():
        parent = row.get('coveredBy')
        if parent:
            if parent not in rows or rows[parent].get('coveredBy') or row['value'] is None or rows[parent]['value'] is None:
                raise ValueError('重复计入关系待核实')
            if row['value'] * rows[parent]['value'] < 0:
                raise ValueError('包含关系的收支方向不一致')
            if not any({row['role'], rows[parent]['role']} <= family for family in (FLOWS, RESERVES, {row['role']})):
                raise ValueError('包含关系跨越不同计算口径')
            contained[parent] = contained.get(parent,0) + abs(row['value'])
            if contained[parent] > abs(rows[parent]['value']):
                raise ValueError('明细超过包含它的金额')
    items = [r for r in rows.values() if not r.get('coveredBy')]
    roles = {r['role'] for r in rows.values() if r['value'] is not None}
    missing = list(snapshot.get('missing',[]))
    result = dict(base,level='unknown',label='资金余额',status='未披露',value=None,
                  basis=[],formula='',missing=missing,scope=snapshot.get('displayScope',''))
    def group(wanted):
        selected=[r for r in items if r['role'] in wanted]
        return selected if selected and all(r['value'] is not None for r in selected) else []
    def use(level,label,status,selected,value,formula):
        result.update(level=level,label=label,status=status,value=value,formula=formula,
                      basis=[{'role':r['role'],'label':r['label'],'value':r['value'],'source':r['source']} for r in selected])
    difference = group(CATEGORIES['difference'])
    if difference and CATEGORIES['difference'] <= roles:
        complete = snapshot.get('cumulativeComplete') is True
        incoming=sum(r['value'] for r in difference if r['role']=='capitalReceived')
        paid=sum(r['value'] for r in difference if r['role']=='capitalPaid')
        use('difference','实到账减实付差额' if complete else '公开记录差额','计算值',difference,
            incoming-paid,'累计实际到账注资 − 累计实际支付出资')
    cash = group(FLOWS | {'opening'})
    if cash and CATEGORIES['cash'] <= roles and sum(r['role']=='opening' for r in cash)==1 and snapshot.get('flowsComplete') is True and snapshot.get('periodStart'):
        opened = date.fromisoformat(snapshot['periodStart'])
        if opened > date.fromisoformat(snapshot['asOf']):
            raise ValueError('现金流区间不成立')
        balance = sum(r['value'] for r in cash)
        if snapshot.get('reportedClosing') is not None and cents(snapshot['reportedClosing']) != balance:
            raise ValueError('与披露期末余额无法勾稽')
        use('cash',snapshot.get('cashLabel','现金余额'),'计算值',cash,balance,'期初现金 + 经营、投资与筹资净现金流 + 汇率影响')
    disclosed=group({'reportedCash'})
    if result['level']=='cash' and len(disclosed)==1 and result['value']!=disclosed[0]['value']:
        raise ValueError('现金流重算与披露现金范围或余额冲突')
    if result['level']!='cash' and len(disclosed)==1:
        use('cash',snapshot.get('cashLabel','现金余额'),'披露值',disclosed,disclosed[0]['value'],'期末现金口径取自同一主体的披露')
    free = group({'unrestricted'}); provisions = group(RESERVES)
    if (len(free)==1 and provisions and RESERVES <= roles and snapshot.get('obligationsComplete') is True
        and all(snapshot.get('clearances',{}).get(key) for key in ('purpose','budget','authority'))):
        if result['level']=='cash' and free[0]['value']>result['value']:
            raise ValueError('不受限现金超过同主体同期现金余额')
        value = free[0]['value'] - sum(r['value'] for r in provisions)
        use('available','保守可动用测算','估算',free+provisions,value,'不受限现金 − 去重后的既有未缴承诺、待支付负债及准备金')
        result['clearances']=snapshot['clearances']
    if result['value'] is not None and result['value'] < 0:
        result['negative']='已核实支出或预留超过对应资金基础。'
    return result


def publish_cash(base, out):
    snapshots = json.loads((Path(base)/'capital-cash-sources.json').read_text())
    rows = [calculate(s) for s in snapshots]
    keys = [tuple(row[k] for k in SCOPE) for row in rows]
    if len(set(keys))!=len(rows):
        raise ValueError('重复资金核算截面')
    (out/'records').mkdir(parents=True,exist_ok=True)
    (out/'records/capital-cash.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    shutil.copyfile(Path(base)/'capital-cash.js',out/'capital-cash.js')
    return rows
