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

# A budget is a separate forward-looking calculation. Cash reconciliation can stand alone.
BUDGET_ITEMS = {
    'unrestricted': ('不受限现金', '基金托管人 · 银行余额与受限资金明细'),
    'callable': ('可用于新项目的未调用承诺', '管理人 · LP 承诺余额、可调用条件与投资用途'),
    'receivable': ('期限内可回收的已调用未到账款', '管理人及 LP · 缴款通知、到账回单与回款边界'),
    'investmentPayable': ('已承诺未付款投资', '基金财务 · 已签投资合同与未付款台账'),
    'followOn': ('后续轮预留', '投委会 · 后续轮分配表及与已签投资的重叠'),
    'futureCosts': ('未来费用及其他必要预留', '基金财务 · 期限内管理费、运营支出和其他准备金'),
    'debtService': ('到期偿债预留', '基金财务 · 借款与本息偿付计划'),
}
ADDITIONS = {'unrestricted','callable','receivable'}
OBLIGATIONS = set(BUDGET_ITEMS)-ADDITIONS
PAST = {'principalPaid','feePaid','distributionReceived','callReceived','uncallable','fundraisingTarget'}


def project_budget(fund_id, snapshot):
    scope = {k:snapshot.get(k) for k in ('id','currency','asOf','budgetThrough')}
    result = dict(**scope,status='partial',low=None,high=None,parts=[],missing=[],conflicts=[])
    def problem(message):
        result['conflicts'].append(message)
        result['status']='conflict'
        return result
    if scope['id']!=fund_id or snapshot.get('kind')!='fund':
        return problem('预算主体与该期基金不一致')
    if not scope['currency'] or scope['currency'] not in CURRENCIES:
        result['missing'].append('管理人 · 确认预算原币')
    try:
        as_of=date.fromisoformat(scope['asOf'] or '')
        end=date.fromisoformat(scope['budgetThrough'] or '')
        if end < as_of:return problem('预算截止日早于资金截至日')
    except ValueError:
        result['missing'].append('管理人 · 确认资金截面与预算截止日')
    refs={r['id']:r for r in snapshot.get('sources',[]) if r.get('url','').startswith('https://')}
    allowances=snapshot.get('clearances',{})
    if not all(allowances.get(key) in refs for key in ('investmentPeriod','purpose','callRestrictions')):
        result['missing'].append('管理人 · 投资期、允许用途及调用限制的有效合伙协议')
    complete=set(snapshot.get('completeRoles',[]))
    rows={}; tranches={}; covered={}; seen_roles=set(); reserved={}
    history=set()
    for row in snapshot.get('entries',[]):
        role=row.get('role'); key=row.get('economicId')
        if role in PAST:
            if key in rows:return problem('已结算款项与预算重复')
            history.add(key)
        elif key in history:return problem('已结算款项与预算重复')
        if any(k in row and row[k]!=v for k,v in scope.items()) or row.get('kind','fund')!='fund':
            return problem('资金行与预算主体、币种、截至日或预算期限不一致')
        if not key or row.get('source') not in refs:
            return problem('预算记录缺少稳定款项编号或可核对来源')
        if role not in BUDGET_ITEMS and role not in PAST:
            return problem('未识别的预算收支类别')
        if role in {'callable','receivable','callReceived'}:
            tranche=row.get('trancheId')
            if not tranche:return problem('调用分期未识别，无法排除重复')
            if tranche in tranches and tranches[tranche]!=(key,role):
                return problem('同一承诺分期重复列入未调用、已调用或实际到账')
            tranches[tranche]=(key,role)
        seen_roles.add(role)
        if role in PAST:continue
        if role in {'callable','receivable'} and row.get('newInvestmentEligible') is False:
            continue
        if role in {'callable','receivable'} and row.get('availableBy'):
            try: date.fromisoformat(row['availableBy'])
            except (TypeError,ValueError):return problem('调用或回收日期格式无效')
        if role in {'callable','receivable'} and (row.get('newInvestmentEligible') is not True or
             not row.get('availableBy') or not scope['budgetThrough'] or row['availableBy']>scope['budgetThrough']):
            result['missing'].append(BUDGET_ITEMS[role][1]+' · 用途或期限待核实')
            continue
        if 'low' in row or 'high' in row:
            if row.get('low') is None or row.get('high') is None or not row.get('assumption'):
                result['missing'].append(BUDGET_ITEMS[role][1]+' · 缺上下界依据')
                continue
            lo,hi=cents(row['low']),cents(row['high'])
        elif row.get('amount') is not None:
            lo=hi=cents(row['amount'])
        else:
            result['missing'].append(BUDGET_ITEMS[role][1])
            continue
        if lo<0 or hi<lo:return problem('原始金额或上下界不成立')
        if role=='receivable' and (row.get('amount') is None or hi>cents(row['amount'])):
            return problem('可回收上界超过已调用未到账原额或未核实原额')
        overlap=cents(row['overlapAmount']) if row.get('overlapAmount') is not None else None
        if overlap is not None and (not row.get('coveredBy') or overlap<0 or overlap>lo):
            return problem('明确重复的预留金额超过本项或缺少对应付款')
        normalized=(role,lo,hi,row.get('coveredBy'),row.get('trancheId'),overlap)
        if key in rows:
            old=rows[key]
            if old!=normalized:
                if {role,old[0]}<=OBLIGATIONS and old[1:]==normalized[1:]:
                    continue
                return problem('同一款项出现冲突金额、边界或类别')
            continue
        rows[key]=normalized
        if row.get('coveredBy'):covered[key]=overlap
    for role in BUDGET_ITEMS:
        if role not in complete or role not in seen_roles:
            result['missing'].append(BUDGET_ITEMS[role][1])
    for key in covered:
        role,lo,hi,container,_,overlap=rows[key]
        parent=rows.get(container)
        if role not in OBLIGATIONS or not parent or container in covered or parent[0] not in OBLIGATIONS:
            return problem('准备金重叠缺可核对的上层付款义务')
        reserved[container]=reserved.get(container,0)+(hi if overlap is None else overlap)
        if reserved[container]>parent[1]:
            return problem('重叠准备金超过可核实的已覆盖金额')
    low=high=0
    for role,(label,_) in BUDGET_ITEMS.items():
        items=[(v[1]-(covered.get(k) or 0),v[2]-(covered.get(k) or 0))
               for k,v in rows.items() if v[0]==role and (k not in covered or covered[k] is not None)]
        if not items:continue
        minimum=sum(v[0] for v in items);maximum=sum(v[1] for v in items)
        result['parts'].append(dict(role=role,label=label,low=minimum,high=maximum,
            sourceIds=sorted({r['source'] for r in snapshot['entries'] if r['role']==role})))
        if role in ADDITIONS: low+=minimum;high+=maximum
        else:low-=maximum;high-=minimum
    result['missing']=list(dict.fromkeys(result['missing']))
    if not result['missing']:
        result.update(status='calculated' if low==high else 'range',low=low,high=high,
                      assumptions=list(dict.fromkeys(r['assumption'] for r in snapshot['entries'] if r.get('assumption'))))
    return result


def capital_status(record):
    facts={}
    def put(kind,label,when,source,**extra):
        key=extra.pop('key',f'{kind}:{when}:{label}')
        fact=dict(id=key,kind=kind,label=label,date=when,asOf=extra.pop('asOf',when),source=source,**extra)
        if key not in facts or facts[key]['asOf']<=fact['asOf']:facts[key]=fact
    for version in record['versions']:
        for stat in version.get('publishedStatistics',[]):
            if stat.get('firstSaleYetToOccur'):
                put('offering','Form D 申报时尚未首次销售',stat['asOf'],stat['source'])
            if stat.get('firstSaleOn'):
                put('first-sale','已披露首次销售',stat['firstSaleOn'],stat['source'],asOf=stat['asOf'])
            if stat.get('scope')=='首次募集实缴完成':
                put('paid-close','首次募集实缴完成',stat['asOf'],stat['source'])
        for p in version['partners']:
            if p.get('signedOn') and p.get('disclosedCommitmentUsd') is not None:
                display=next((n for n in p.get('aliases',[]) if n),'') or p['name']
                amount=p['disclosedCommitmentUsd']
                status=p.get('commitmentReview',{})
                label=display+'认缴 '+format(amount/10000,',g')+' 万美元'
                put('lp-commitment',label,p['signedOn'],status.get('url') or p['source'],
                    key='commitment:'+p.get('id',p['name'])+':'+p['signedOn'],asOf=status.get('date') or version['source']['date'],
                    lpName=p['name'],currency='USD',amount=amount,originalSource=p['source'],
                    paidStatus='实缴 '+str(p['paidUsd'])+' 美元' if p.get('paidUsd') is not None else '实际缴付未披露',
                    paymentTerms=status.get('paymentTerms',''))
    for clause in record.get('terms',[]):
        if clause.get('stage'):put('terms',clause['stage'],clause['asOf'],clause['source'])
    ordered=sorted(facts.values(),key=lambda f:(f['date'],f['asOf'],f['kind']),reverse=True)
    return ordered


def fund_budget(fid, record, snapshot=None):
    version=record['versions'][-1]
    reviewed=(snapshot or {}).get('budget',{})
    currency='USD' if version.get('sizeUsd') is not None else 'CNY' if version.get('sizeCny') is not None else None
    result=project_budget(fid,reviewed or dict(id=fid,kind='fund',currency=currency,asOf=version['source']['date']))
    facts=[]
    def fact(label,value,code,when,url):
        if value is None or not url:return
        try: minor=cents(value)
        except ValueError:return
        facts.append(dict(label=label,value=minor,currency=code,date=when,source=url))
    for v in record['versions']:
        for stat in v.get('publishedStatistics',[]):
            for k,label in [('paidInCny','基金实缴'),('fundedCny',stat.get('fundedBasis') or '披露到位资金'),('investedCny',stat.get('investmentScope') or '披露投资金额'),('subscribedCny','基金认缴'),('registeredCapitalCny','注册资本'),('reportedContributionCny','披露出资额'),('committedCny','承诺规模'),('targetCny','目标规模'),('offeredUsd','申报发行规模'),('soldUsd','申报已售金额')]:
                fact(label,stat.get(k),'USD' if k.endswith('Usd') else 'CNY',stat['asOf'],stat['source'])
        for k in ('sizeCny','sizeUsd'):
            fact(v['capitalBasis'],v.get(k),'CNY' if k.endswith('Cny') else 'USD',v['source']['date'],v['source']['url'])
    for f in record['statusFacts']:
        if f['kind']=='lp-commitment': fact(f['lpName']+' 认缴',f['amount'],f['currency'],f['date'],f['originalSource'])
    grouped={}
    for row in facts:
        key=(row['label'],row['currency'],row['date'])
        prior=grouped.setdefault(key,row)
        if prior['value']!=row['value']:
            result['conflicts'].append(row['date']+' '+row['label']+'同一口径披露金额不一致，请复核两份原件')
            result.update(status='conflict',low=None,high=None)
    result['facts']=sorted(facts,key=lambda f:f['date'],reverse=True)
    if result['status']=='partial' and any(f['kind']=='lp-commitment' for f in record['statusFacts']):
        result['missing'].insert(0,'管理人及具名 LP · 签署承诺后的逐次缴款通知、实际到账与剩余可调用款')
    result['sources']=reviewed.get('sources',[])
    if snapshot and snapshot.get('sources'):result['cash']=calculate(snapshot)
    return result
