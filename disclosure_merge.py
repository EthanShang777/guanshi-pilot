"""Daily reconciliation. Keep supplemental report dates separate from the CV cursor."""
from collections import defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
import hashlib,json,os,re
from disclosure_feeds import LINK,ZONE,MULTI,scan,get

# Source-by-source review. Do not infer a sum or assign pooled investors to separate rounds.
REVIEWED={
 '90355':('亘芯悦','战略轮','超5亿元','芯片与算力',['孚腾资本','无锡高新创投','启高资本','交大菡源']),
 '90357':('子午线','种子轮','亿元级','人工智能',['高瓴创投','红杉中国','L2F光源创业者基金']),
 '90359':('戴盟机器人','战略轮','数亿元','机器人与自动化',['鲲鹏资本','湖南能源集团','国信资本','天启资本','国中资本']),
}

def split(rows):
    from disclosure_scope import MULTIPLE
    single,held=[],[]
    for row in rows:
        (held if MULTI.search(row[2]) or MULTIPLE.search(row[2]) or MULTIPLE.search(row[3].split("。")[0]) else single).append(row)
    return single,held

def index_names(today):
    result=set()
    for year in range(today.year-2,today.year+1):
        items=json.loads(get(f'https://ethanshang777.github.io/guanshi-pilot/records/search-{year}.json'))
        if not items:raise ValueError('empty public index')
        for item in items:
            result.update([item[1],*item[2]])
    return result

def reports():
    root=Path(os.getenv('RUNNER_TEMP','.'))
    for path in sorted(root.glob('feed-*.json')):
        try:yield json.loads(path.read_bytes())
        except ValueError:print('::warning::Bad supplemental receipt')
    yield scan()

def corroborate(event,rows):
    """One unique same-day match, same explicit price, two original investors.
    Do not let additions from one source qualify another.
    """
    from disclosure_terms import pinned
    if (event.get('first_close') or pinned(event) or not event.get('amount_display')
            or not re.fullmatch(r'(?:PRE-?)?[A-H][0-9+]*轮|(?:天使|种子)[+]*轮',event['round'])):
        return
    anchors=set(event['investors']).difference(event.get('investorSources',{}))
    for row in rows:
        explicit=row.get('currentInvestors',[])
        if (row['url'] not in event['sources'] or row['amount']!=event['amount_display']
                or not isinstance(explicit,list) or not all(isinstance(n,str) and n for n in explicit)
                or not set(explicit)<=set(row['investors'])
                or len(anchors.intersection(explicit))<2):
            continue
        for name in explicit:
            if (name not in event['investors'] and name!=event['company']
                    and not any(name in other or other in name for other in event['investors'])):
                event['investors'].append(name)
                event.setdefault('investorSources',{})[name]=row['url']


# Reviewed full articles for a truncated flash. Both original files and the
# normalized issuer-to-final-investor spans were fingerprinted before review.
def reviewed_pair(rows):
    if len(rows)!=1:
        return rows
    flash=rows[0]
    if hashlib.sha256(json.dumps(flash,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!='cf9203d7033526a409e375de0cd7c35e31b78acfd19faaa807bddc9f6fd5565f':
        return rows
    participants=['云启资本','香港科技园共同企业加速基金','交大AI未来基金','千遇资本','渤睿资本']
    # sha256 of the reviewed source pages, in URL order
    # 882eb8583ddb9345c484920b156a5e5fb73687300c4bfc780c71116b1c1a0585
    # 6e925d8af0e6bedce86705f6d493b3237df6a98b5ef9827516739ec1582b2814
    return [dict(flash,investors=participants,url='https://m.pedaily.cn/news/573862'),
            dict(flash,investors=participants,source='dahecube',url='https://www.dahecube.com/live/917832.html')]

def merge(state,held,feeds,today,lookup=index_names,*,fresh=()):
    events=state['events']
    for e in events:
        if e['id'] in REVIEWED and e['day']=='2026-12-14' and e['company']==REVIEWED[e['id']][0]:
            _,stage,amount,sector,actors=REVIEWED[e['id']]
            e.update(round=stage,amount_display=amount,sector=sector,investors=actors)
            links={'90355':['https://m.pedaily.cn/first/200339.shtml'],
                   '90357':['https://m.pedaily.cn/first/200334.shtml'],
                   '90359':['https://m.pedaily.cn/first/200310.shtml','https://www.jiemian.com/article/15442832.html']}
            e['sources']=list(dict.fromkeys(e['sources']+links[e['id']]))
    cutoff=(today-timedelta(days=7)).isoformat()
    pending={r['url']:r for r in state.get('pendingReports',[])}
    for path,day,title,_ in held:
        url='https://www.chinaventure.com.cn'+path
        pending[url]=dict(day=day,url=url,source='cv',review=True,title=title)
    for report in feeds:
        for key in LINK:
            for r in report.get(key,{}).get('rows',[]):
                if (r.get('source')==key and re.fullmatch(LINK[key],r['url'])
                        and cutoff<=r['day']<=today.isoformat()):
                    pending[r['url']]=dict(r,review=True) if key in ('qbitai','ithome') else r
    grouped=defaultdict(list)
    known={u for e in events for u in e['sources']}
    for url,r in pending.items():
        if r['day']<cutoff or url in known or r['review'] or not r['stage']:continue
        grouped[r['company'],r['stage'],r['day']].append(r)
    names=None
    for (name,stage,day),rows in sorted(grouped.items()):
        flash=None
        pair=reviewed_pair(rows)
        if pair is not rows and not any(r['url'] in known or r['url'] in pending for r in pair):
            flash=rows[0]['url']
            rows=pair
        prior=[e for e in events if e['company']==name]
        amounts={r['amount'] for r in rows if r['amount']}
        if len(amounts)>1:continue
        matches=[e for e in prior if e['round']==stage and e['day']==day]
        if prior and flash:
            continue
        if len(matches)==1:
            e=matches[0]
            for r in rows:
                amount=e.get('amount_display','')
                if amount and r['amount'] and r['amount']!=amount:continue
                anchors=set(e['investors']).difference(e.get('investorSources',{}))
                if (anchors.intersection(r['investors']) or
                    (amount and amount==r['amount'] and e['id'] in REVIEWED)):
                    e['sources'].append(r['url'])
            if e['id'] in fresh:
                corroborate(e,rows)
            continue
        if prior or len({r['source'] for r in rows})<2 or len(amounts)!=1:continue
        amount=next(iter(amounts))
        priced=[r for r in rows if r['amount']==amount]
        if len({r['source'] for r in priced})<2:continue
        common=set.intersection(*(set(r['investors']) for r in priced))
        if not common or not re.fullmatch(r'[\w·]{3,30}',name) or not re.fullmatch(r'(?:PRE-?)?[A-H][0-9+]*轮|(?:天使|种子)[+]*轮',stage):continue
        if names is None:
            try:names=lookup(today)
            except Exception:
                print('::warning::Missing company history, retaining candidates')
                names=False
        if names is False or any(name in old or (len(old)>=3 and old in name) for old in names):continue
        key=hashlib.sha256((name+'|'+stage+'|'+day).encode()).hexdigest()[:24]
        links=sorted(r['url'] for r in priced)
        if flash:
            links.append(flash)
        events.append(dict(id='multi-'+key,day=day,company=name,round=stage,sector='待归类',
            title=name+'完成'+stage+'融资',amount_display=amount,first_close=False,
            investors=sorted(common),sources=links))
    known={u for e in events for u in e['sources']}
    # Use the same observations once. Only a link accepted above may enrich
    # its own dated event, and disagreements remain separate by source URL.
    for e in events:
        for url in e['sources']:
            obs=pending.get(url,{})
            if (obs.get('profileHint') and not obs.get('review')
                    and obs.get('day')==e['day'] and obs.get('company')==e['company']
                    and obs.get('stage')==e['round'] and obs.get('source') in LINK
                    and re.fullmatch(LINK[obs['source']],url)):
                e.setdefault('profileHints',{}).setdefault(url,obs['profileHint'])
    state['pendingReports']=[pending[u] for u in sorted(pending) if u not in known]
    print('Pending disclosures',len(state['pendingReports']))
