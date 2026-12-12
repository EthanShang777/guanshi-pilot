"""Reuse unambiguous company links and dated transactions across source tables."""
from collections import defaultdict, Counter
import csv
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from record_identity import normalized_name


def fingerprint(value, width):
    return sha256(value.encode()).hexdigest()[:width]


def cny(value):
    match = re.fullmatch(r'(?:人民币)?([0-9]+(?:\.[0-9]+)?)(亿|万)?(?:人民币|元人民币|元)', value or '')
    if match:
        return Decimal(match[1]) * {'亿':100000000,'万':10000,None:1}[match[2]]
    return None


def source_round(provider, stage):
    if provider=='投资界':
        return {'股权转让轮':'股权转让','股权融资轮':'股权融资','出资设立轮':'出资设立','战略融资轮':'战略融资','Pre-IPO轮':'Pre-IPO'}.get(stage,stage)
    return stage


def company_url(url):
    m=re.fullmatch(r'https://(?:m|vc|www)\.pedaily\.cn/(?:vc/)?(company|stock)/([0-9]+)(?:\.html)?/?',url or '')
    return f'https://m.pedaily.cn/vc/{m[1]}/{m[2]}.html' if m else url


class Decisions:
    def __init__(self, directory, before=None, master=None):
        self.names = defaultdict(set)
        self.links = defaultdict(set)
        self.events = defaultdict(set)
        self.timeline = defaultdict(list)
        self.rows = {}
        self.files = 0
        self.master_through = ""
        self.prior_links = defaultdict(list)
        self.daily = defaultdict(set)
        ledger=directory.parent/'ledger.json'
        if ledger.exists():
            for event in json.loads(ledger.read_bytes())['events']:
                if before and event['day'] >= ('2026-12-05' if before<=754 else '2026-12-07'):
                    continue
                if not event.get('round') or not str(event['id']).isdigit():
                    continue
                if not any(url.endswith(f"-{event['id']}.html") for url in event['sources']):
                    continue
                self.daily[event['company'],event['day'],event['round']].add('cv:flash:'+event['id'])
        for path in ([master] if master else []) + sorted(directory.glob('*.csv')):
            suffix = re.search(r'-(\d{3,4})\.csv$', path.name)
            # Older imports use two-digit suffixes or descriptive file names.
            legacy = path.name[:10] <= '2026-12-04' and before and before >= 754
            if path != master and before and not legacy and (not suffix or int(suffix[1]) >= before):
                continue
            self.files += 1
            with path.open(encoding='utf-8-sig', newline='') as stream:
                for row in csv.DictReader(stream):
                    cid, eid = row['company_id'], row['event_id']
                    if path == master and re.fullmatch(r'\d{4}-\d{2}-\d{2}',row['date_key']):
                        self.master_through=max(self.master_through,row['date_key'])
                    if path == master and eid:
                        self.rows[eid] = row
                    if not cid or not eid:
                        continue
                    self.rows[eid] = row
                    for spelling in (row['company_name'],row.get('raw_company_key','')):
                        for alias in re.split('[;；]',spelling):
                            if alias.strip():
                                self.names[normalized_name(alias)].add(cid)
                    self.events[cid, row['date_key'], row['round']].add(eid)
                    urls = [u for u in json.loads(row['sources_json']) if re.fullmatch(
                        r'https://www.qcc.com/firm/[0-9a-f]{32}.html',u)]
                    if len(urls)==1 and '企查查' in row['date_kind'] and '第' in row['date_kind']:
                        self.links[urls[0]].add(cid)
                    pe={company_url(u) for u in json.loads(row['sources_json']) if isinstance(u,str)
                        and re.fullmatch(r'https://m\.pedaily\.cn/vc/(?:company|stock)/[0-9]+\.html',company_url(u))}
                    if len(pe)==1 and '投资界' in row['date_kind']:
                        self.links[pe.pop()].add(cid)
        if before is None:
            # Date and round corrections invalidate older event keys.
            for kind in ('company','date','round'):
                changes=json.loads((directory/f'reviewed-{kind}-corrections.json').read_bytes())
                for change in changes:
                    eid=change['event_id']
                    old=self.rows.get(eid)
                    if not old:
                        continue
                    self.events[old['company_id'],old['date_key'],old['round']].discard(eid)
                    old.update(change['corrected'])
                    self.events[old['company_id'],old['date_key'],old['round']].add(eid)
                    self.names[normalized_name(old['company_name'])].add(old['company_id'])
            for item in json.loads((directory/'reviewed-identities.json').read_bytes())['companies']:
                for name in [item.get('registeredName'), item.get('name'), *item.get('aliases',[])]:
                    if name:
                        self.names[normalized_name(name)].add(item['id'])

        for old in self.rows.values():
            if old.get('company_id') and re.fullmatch(r'\d{4}-\d{2}-\d{2}',old['date_key']):
                self.timeline[old['company_id']].append((date.fromisoformat(old['date_key']),old['round'],old['event_id']))

    def add_review(self, row):
        if not all(row.get(k) for k in ('rawCompany','rawDate','rawRound','companyId','eventId','source')):
            return
        key=(normalized_name(row['rawCompany']),row['rawDate'],row['rawRound'])
        parties=set(re.split('[，、,]',row.get('rawCoInvestors') or ''))-{'','-','未披露'}
        self.prior_links[key].append((row['companyId'],row['eventId'],parties,row['source'].split('#')[0]))

    def decide(self, row):
        company = row.get('company') or row['rawCompany']
        day, stage = row['date'], row['round']
        pe=row.get('provider')=='投资界'
        stage=source_round(row.get('provider'),stage)
        if stage=='出资设立':
            return 'review','','出资设立单列'
        date.fromisoformat(day)
        links = {company_url(a['url']) for a in row['companyLinks'] if a['text']==company and
                 re.fullmatch(r'https://(?:www\.qcc\.com/firm/[0-9a-f]{32}\.html|(?:m|vc|www)\.pedaily\.cn/(?:vc/)?(?:company|stock)/[0-9]+(?:\.html)?/?)', a.get('url') or '')}
        if not company or stage in ('','-','未披露') or len(links)!=1:
            return 'review', '', '主体或交易类型不完整'
        names = set(row.get('companyIds',row.get('candidateCompanyIds',[])))
        names.update(self.names.get(normalized_name(company),()))
        bound = self.links.get(next(iter(links)),set())
        if bound and names and not bound & names:
            return 'review','','主体链接冲突'
        ids = (names & bound) if names and bound else names or bound
        evidence = [c for c in row.get('candidates',[]) if abs(c['daysApart'])<=7 and
                    (c['round']==stage or c.get('sourceOverlap') or c['daysApart']==0) and
                    (c['round']=='股权转让')==(stage=='股权转让')]
        if len(ids)>1 and len(evidence)==1 and evidence[0]['companyId'] in ids and not bound:
            ids={evidence[0]['companyId']}
        if len(ids)>1:
            return 'review','','主体重名'
        cid = next(iter(ids), 'co:full_legal_name:'+fingerprint(normalized_name(company),32))
        brand=row.get('sourceBrand','')
        daily=self.daily.get((brand,day,stage),set())
        if len(daily)==1 and len(brand)>=4 and brand in company and not row.get('candidates'):
            return 'match',next(iter(ids),''),next(iter(daily))
        if not ids and not re.search('公司|合伙企业|研究院|中心',company):
            return 'review',cid,'缺法律全称'
        partners=set(re.split('[，、,]',row.get('rawCoInvestors') or ''))-{'','-','未披露'}
        previous={eid for old_cid,eid,parties,source in self.prior_links.get((normalized_name(company),day,stage),[])
                  if old_cid==cid and len(partners & parties)>=2 and source!=row.get('source','').split('#')[0]
                  and eid in self.rows and self.rows[eid]['company_id']==cid}
        exact = set(self.events.get((cid,day,stage),()))
        exact.update(previous)
        if row.get('exactExistingId'):
            exact.add(row['exactExistingId'])
        candidates = [c for c in row.get('candidates',[]) if c['companyId']==cid]
        exact.update(c['eventId'] for c in candidates if c['date']==day and c['round']==stage)
        for event in row.get('candidateEventIds',[]):
            old=self.rows.get(event)
            if old and old['company_id']==cid and re.fullmatch(r'\d{4}-\d{2}-\d{2}',old['date_key']):
                days=abs((date.fromisoformat(old['date_key'])-date.fromisoformat(day)).days)
                same_series = old['round']==stage and re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使轮|种子轮',stage)
                if (same_series and days<=30) or (days<=7 and stage!='战略融资' and
                                                  (old['round']=='股权转让')==(stage=='股权转让')):
                    exact.add(event)
        if pe and not exact and any(c['daysApart']==0 and c['round'] in {'股改折股','出资设立','现金增资','股权转让'} and c['round']!=stage for c in candidates):
            return 'review',cid,'同日交易性质不同'
        if len(exact)==1:
            return 'match',cid,exact.pop()
        if exact:
            return 'review',cid,'多个同日同轮事件'
        close = [c for c in candidates if abs(c['daysApart'])<=14]
        compatible = {c['eventId'] for c in close if c['round']==stage and
                      abs(c['daysApart'])<=7 and c.get('sourceOverlap')}
        if len(compatible)==1 and len(close)==1:
            return 'match',cid,compatible.pop()
        nearest = [c for c in evidence if c['companyId']==cid]
        if len(nearest)==1:
            old=nearest[0]
            same_base = old['round'].replace('+','').replace('＋','') == stage.replace('+','').replace('＋','')
            if old['daysApart']==0 and len(candidates)==1 and old.get('managerOverlap') and row['amount'] in ('-','未披露','') and (
                    re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使[+]?轮|种子轮', stage) and
                    re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使[+]?轮|种子轮', old['round'])):
                return 'match',cid,old['eventId']
            if old['daysApart']==0 and len(close)==1 and (same_base or (len(old['sourceOverlap'])>=2 and old['amount'] not in ('','未披露','-') and row['amount'] not in ('','未披露','-'))) and not any(
                    other['daysApart']<=30 and other['eventId']!=old['eventId'] and other['sourceOverlap']
                    for other in candidates):
                return 'match',cid,old['eventId']
            if old['daysApart']==0 and len(candidates)==1 and (same_base or not old['round'] or
                    stage in {'股权融资','战略融资'} or old['round']=='股权融资' or
                    (old['sourceOverlap'] and len(old['sourceOverlap'])>=2 and stage=='战略融资')):
                return 'match',cid,old['eventId']
            if old['round']!=stage and (
                    stage=='战略融资' or len([c for c in candidates if c['daysApart']<=30])>1 or
                    ('+' in stage or '+' in old['round']) and old['daysApart']==0):
                return 'cross_reference',cid,old['eventId']
            return 'match',cid,old['eventId']
        amount=cny(row['amount'])
        if amount and stage not in {'股权转让','并购'}:
            priced=[]
            for c in candidates:
                old_amount=cny(c['amount'])
                if not old_amount or c['round'] in {'股权转让','并购'} or abs(c['daysApart'])>30:
                    continue
                corroborated=c['round']==stage or c.get('managerOverlap') or len(c['sourceOverlap'])>=2
                rounded=len(c['sourceOverlap'])>=2 and abs(amount-old_amount)<=min(5000,amount/1000)
                if corroborated and (amount==old_amount or rounded):
                    priced.append(c)
            if len(priced)==1 and len(candidates)==1:
                return 'match',cid,priced[0]['eventId']
        if (stage=='定向增发' and len(candidates)==1 and candidates[0]['round']==stage and
                candidates[0].get('managerOverlap') and candidates[0]['daysApart']<=30):
            return 'match',cid,candidates[0]['eventId']
        if len(candidates)==1 and candidates[0].get('managerOverlap') and (
                stage=='股权融资' and candidates[0]['round']!='股权转让' and candidates[0]['daysApart']<=14):
            return 'match',cid,candidates[0]['eventId']
        extended = [c for c in candidates if abs(c['daysApart'])<=30 and c['round']==stage and
                    (c.get('sourceOverlap') or (row['amount'] not in ('-', '未披露', '') and
                     row['amount'].replace('人民币','')==c['amount'].replace('人民币','')))]
        if len(extended)==1:
            return 'match',cid,extended[0]['eventId']
        if len(close)==1 and close[0]['round']==stage and stage not in {'股权转让','股权融资','战略融资'}:
            return 'match',cid,close[0]['eventId']
        series = [c for c in candidates if c['round']==stage and abs(c['daysApart'])<=30]
        if not close and len(series)==1 and re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使轮|种子轮',stage):
            if not series[0]['amount'] or (series[0]['amount'] not in ('-','未披露') and row['amount'] not in ('','-','未披露')):
                return 'cross_reference',cid,series[0]['eventId']
            return 'match',cid,series[0]['eventId']
        # Propose one source cross-reference only. Never overwrite a conflicting round.
        if len(close)==1 and close[0]['daysApart']<=7 and close[0]['daysApart']>=-7 and (
                re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使轮|种子轮|股权融资', stage) and
                re.fullmatch(r'(?:Pre-)?[A-H][+0-9]*轮|天使轮|种子轮|股权融资', close[0]['round'])):
            return 'cross_reference',cid,close[0]['eventId']
        # Long date gaps can represent registration dates, never infer a new round from them.
        related = [c for c in candidates if c['sourceOverlap'] and c['round']==stage and
                   30 < abs(c['daysApart']) <= 90 and stage not in {'股权转让','股权融资','战略融资','定向增发'}]
        if not close and len(related)==1 and len(related[0]['sourceOverlap'])>=2:
            return 'cross_reference',cid,related[0]['eventId']
        if any(abs(c['daysApart'])<=30 and (c['sourceOverlap'] or c['round']==stage)
               for c in candidates):
            return 'review',cid,'同月已有同轮或共同出资方'
        if close or row.get('candidateEventIds'):
            return 'review',cid,'邻近轮次需核对'
        if row.get('mixedTransfer'):
            return 'review',cid,'同主体同日同时披露融资和老股，核实各自日期'
        if self.master_through and day > self.master_through:
            return 'review',cid,'日更主表尚未覆盖该日，先核日报'
        if any(abs(c['daysApart'])<=30 and c.get('managerOverlap') for c in candidates):
            return 'review',cid,'30日内同管理机构已披露交易'
        if pe:
            if not ids and not row.get('registryChecked'):
                return 'review','','新主体待整表排重'
            if any(c['round']==stage or c['round'] in {'现金增资','股改折股'} for c in candidates):
                return 'review',cid,'相邻披露日期或交易性质待核'
            dated=[eid for old_day,old_stage,eid in self.timeline.get(cid,())
                   if old_stage==stage and abs((old_day-date.fromisoformat(day)).days)<=365]
            if len(dated)==1 and not candidates and amount and stage not in {'股权融资','股权转让','并购','战略融资'}:
                old=self.rows[dated[0]]
                labels={a.get('name','') for a in json.loads(old['investors_json'] or '[]') if isinstance(a,dict)}
                brands={a['text'].removesuffix('基金') for a in row.get('sourceActors',[]) if a.get('text')}
                if amount==cny(old['amount']) and any(len(b)>=4 and b not in {'天使投资','创业投资','产业投资','投资管理'}
                        and any(b in label for label in labels) for b in brands):
                    return 'match',cid,dated[0]
            if any((old_stage==stage and abs((old_day-date.fromisoformat(day)).days)<=730)
                   or (old_stage=='股权融资' and abs((old_day-date.fromisoformat(day)).days)<=90)
                   for old_day,old_stage,_ in self.timeline.get(cid,())):
                return 'review',cid,'历史同轮或近期未细分融资，披露日期可能不同'
            if not bound and candidates and row['amount'] in ('未披露','-','') and len(row.get('sourceActors',[]))>1:
                return 'review',cid,'多方未披露金额，需排除设立或已有交易'
        if not row.get('sourceActors') or any('设立前' in s for s in row.get('reviewReasons',[])):
            return 'review',cid,'出资主体或时间存疑'
        return 'candidate',cid,'public:historical-disclosure:'+fingerprint(f'{cid}|{day}|{stage}',22)


def named_parties(cell):
    """Keep unlinked display names without fabricating a profile or ID."""
    links=list(cell['links'])
    linked={a['text'] for a in links}
    # Preserve English corporate commas while separating adjacent Chinese names.
    for item in re.split(r'，|(?<=[一-鿿）]),(?=[一-鿿])',cell['text']):
        item=item.strip()
        if item and item not in linked and item not in {'-','未披露','暂无','未知'}:
            if not any(a and a in item for a in linked):
                links.append(dict(text=item,url='',unlinked=True))
    return links


def raw_table(table, history):
    """Generate candidate sets directly from pages, without first-pass or final decisions."""
    from qcc import read_table
    if isinstance(table,list):
        count=int(re.search(r'\d+',table[0]['visibleTotal'])[0])
        table=dict(pages=table,declaredRows=count,complete=True)
    if table.get('declaredPages',len(table['pages']))!=len(table['pages']):
        raise ValueError('Missing source pages')
    by_company=defaultdict(list)
    for eid, old in history.rows.items():
        if old['company_id'] and re.fullmatch(r'\d{4}-\d{2}-\d{2}',old['date_key']):
            by_company[old['company_id']].append(old)
    rows=[]
    for saved in read_table(table,{}):
        f=saved['fields']
        company=f['工商全称']['text'].strip()
        day=f['投资日期']['text'].strip()
        stage=f['投资轮次']['text'].strip()
        ids=set(history.names.get(normalized_name(company),()))
        for a in f['工商全称']['links']:
            ids.update(history.links.get(a['url'],()))
        actors=named_parties(f['机构出资主体'])
        partners=named_parties(f['合投方'])
        names={a['text'] for a in actors+partners}
        candidates=[]
        manager=table['pages'][0].get('title','').split('_')[0].strip()
        brand=f['品牌产品']['text'].splitlines()[0].strip()
        if not ids and len(brand)>=4 and brand in company:
            possible=history.names.get(normalized_name(brand),set())
            if len(possible)==1 and any(old['date_key']==day and old['round']==stage for old in by_company[next(iter(possible))]):
                ids.update(possible)
        for cid in sorted(ids):
            for old in by_company[cid]:
                delta=abs((date.fromisoformat(day)-date.fromisoformat(old['date_key'])).days)
                if delta>90:
                    continue
                old_names={a['name'] for a in json.loads(old['investors_json'] or '[]') if isinstance(a,dict) and a.get('name')}
                candidates.append(dict(companyId=cid,eventId=old['event_id'],date=old['date_key'],
                                       daysApart=delta,round=old['round'],amount=old['amount'],managerOverlap=len(manager)>=3 and any(n in (manager,manager+'集团') for n in old_names),sourceOverlap=sorted(names&old_names)))
        rows.append(dict(row=int(f['序号']['text']),page=saved['page'],source=saved['source'],company=company,
                         sourceBrand=brand,companyLinks=f['工商全称']['links'],date=day,round=stage,amount=f['投资金额']['text'].strip(),
                         sourceActors=actors,sourceCoInvestors=partners,rawActor=f['机构出资主体']['text'],
                         rawCoInvestors=f['合投方']['text'],companyIds=sorted(ids),candidates=candidates))
    if sorted(x['row'] for x in rows)!=list(range(1,len(rows)+1)):
        raise ValueError('Duplicate or missing row numbers')
    flag_mixed(rows)
    return dict(rows=rows,source=table['pages'][0]['url'])


def flag_mixed(rows):
    kinds=defaultdict(set)
    for row in rows:
        kinds[row['company'],row['date']].add(row['round'])
    for row in rows:
        group=kinds[row['company'],row['date']]
        row['mixedTransfer']='股权转让' in group and len(group)>1
