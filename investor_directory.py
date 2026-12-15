"""Read-only projections. Never infer a manager's funds from the currency of a company's round."""
from collections import defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import re
import unicodedata

from institution_views import EXCLUDED_STAGES
from investment_currency import deal_index, fund_evidence, signals, UNNAMED


def phase(label):
    """0 means there is no reliable pricing stage. Pre-X is grouped with X."""
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC',label or '').lower().replace('–','-'))
    if re.fullmatch(r'(?:(?:pre-?)?(?:种子|seed)|种子前|天使|angel)[\d+]*轮?(?:融资)?',text):
        return 1
    if re.fullmatch(r'pre-?ipo轮?(?:融资)?',text):
        return 3
    match = re.fullmatch(r'(?:pre-?)?(?:series)?([a-h])[\d+]*轮?(?:融资)?',text)
    if not match:
        return 0
    return 1 if match[1]=='a' else 2 if match[1] in 'bc' else 3


def cases(events):
    by_id = {}
    for e in events:
        if e[3] in EXCLUDED_STAGES or not e[0] or not e[7]:
            continue
        by_id.setdefault(e[0],e)
    return sorted(by_id.values(),key=lambda e:e[2] or '',reverse=True)


def labels(name,category,entry,disclosures):
    # Capital-index only contains currencies expressly stated in fund size fields.
    # Do not propagate to LPs, related companies or the brand of a similarly named fund.
    tags=set()
    evidence=[]
    for code, caption, url in entry:
        if code not in {'rmb','usd','dual','state','industrial','vc'} or not url.startswith('https://'):
            raise ValueError('Check institution source for '+name)
        tags.update(('rmb','usd') if code=='dual' else (code,))
        if code=='vc' and any(link==url for _,link in evidence):
            continue
        evidence.append([caption,url])
    for tag,(role,title,url) in disclosures.items():
        tags.add(tag)
        evidence.append([role+' · '+('人民币' if tag=='rmb' else '美元')+' · '+title,url])
    if UNNAMED.search(name) or '某' in name:
        return sorted(tags),evidence
    if re.search(r'^.{2,}美元(?:[一二三四五六七八九十0-9]+期)?基金', name) and 'usd' not in tags:
        tags.add('usd')
        evidence.append(['基金全称明确标注美元',''])
    if 'state' not in tags and name not in {'地方国资','央企国资'} and re.search(r'国有资产|国有资本|国有投资|国资委|国资运营|国资集团|国资控股|(?<!中)国资$',name):
        tags.add('state')
        evidence.append(['名称含国资或国有资产管理标识，未穿透股权',''])
    if 'industrial' not in tags and (category==1 or re.search(r'产业投资(?:集团|部|有限公司|管理公司)|(?:产投|战投)(?:集团)?$|战略投资部$',name)):
        tags.add('industrial')
        evidence.append(['原目录的企业投资方，未核验控制权' if category==1 else '名称含产业投资标识，未核验控制权',''])
    return sorted(tags),evidence


def currencies(index):
    result=defaultdict(dict)
    for fund in index:
        if fund['kind']!='fund' or fund.get('currency') not in ('CNY','USD'):
            continue
        code='rmb' if fund['currency']=='CNY' else 'usd'
        for key,role in [(fund['id'],'本基金'),(fund.get('managerId'),'管理基金')]:
            if key:
                result[key].setdefault(code,[role,fund['name'],fund['href']])
    return result


def pulse(rows,end):
    since=(end-timedelta(days=29)).isoformat()
    prior=(end-timedelta(days=59)).isoformat()
    dated={e[0]:e for e in rows if e[2] and len(e[2])==10 and prior<=e[2]<=end.isoformat()}
    recent=sorted((e for e in dated.values() if e[2]>=since),key=lambda e:(e[2],e[0]),reverse=True)
    return {'count':len(recent),'previous':len(dated)-len(recent),'companies':len({e[8] for e in recent}),
            'latest': [e[:5] for e in recent[:3]]}


def catalogue(rows):
    # Exact ID plus exact name. A renamed, split or newly merged entity needs rechecking.
    result=defaultdict(list)
    for tag,label,url,members in json.loads(Path('institution-catalogue.json').read_bytes()):
        if tag not in ('state','industrial','vc') or not url.startswith('https://www.chinaventure.com.cn/rank/'):
            raise ValueError('Invalid institution list '+label)
        for key,name in members.items():
            if key in rows and rows[key][0]==name:
                result[key].append((tag,label,url))
    return result


def publish(out):
    data=out/'records'
    def load(key):
        return json.loads((data/(key+'.json')).read_bytes())
    def write(key,payload):
        (data/(key+'.json')).write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')))
    today=date.fromisoformat(load('today')['through'])
    scope={}
    grouped=defaultdict(list)
    roots=load('industry-taxonomy')['roots']
    for key,title in roots.items():
        path=data/('industry-current-events-'+key+'.json')
        if path.exists():
            grouped[title].extend(json.loads(path.read_bytes()))
    for key,title in roots.items():
        scope[key]=pulse(grouped[title],today)
    for path in sorted(data.glob('answer-concept-*.json')):
        scope['topic-'+path.stem.removeprefix('answer-concept-')]=pulse(json.loads(path.read_bytes())['currentEvents'],today)
    write('watch-pulse',dict(through=today.isoformat(),scope=scope))
    curated=json.loads(Path('institution-sources.json').read_bytes())
    meta=load('institution-directory')
    by_id={r[1]:r for r in meta['rows']}
    lists=catalogue(by_id)
    index=load('capital-index')
    funds=currencies(index)
    fund_evidence(data,index,funds)
    units,allocations=deal_index(data)
    verified={}
    out_rows=[]
    sources={}
    paths=meta['scopePaths']
    codes={(r,s,tuple(ids)):i for i,(r,s,ids) in enumerate(paths)}
    for part in sorted(data.glob('institution-??.json')):
        facts={}
        for key,row in json.loads(part.read_bytes()).items():
            if key not in by_id:
                continue
            name,_,kind,initial,aliases,_,sectors,_=by_id[key]
            if row['name']!=name or row.get('redirect') or row.get('evidenceOnly'):
                raise ValueError('Inconsistent institution directory '+key)
            entries=cases(row['events'])
            records=[*curated.get(name,()),*lists.get(key,())]
            flags,notes=labels(name,kind,records,funds.get(key,{}))
            attested=sorted({tag for tag,_,_ in records if tag in ('state','industrial','vc')})
            if attested:
                verified[key]=attested
            if kind==4 and 'vc' in flags:
                kind=0
            if kind==4 and not UNNAMED.search(name):
                # A recognizable legal form alone says nothing about control or mandate.
                if re.search(r'引导基金|政府母基金',name):
                    kind=2
                    notes.append(['名称含引导基金或政府母基金标识，未穿透出资人',''])
                elif re.search(r'(?:银行|证券|信托|财产保险|人寿保险|基金管理)(?:股份有限|有限责任|有限)公司$',name):
                    kind=3
                    notes.append(['名称含金融业务标识，未核验牌照',''])
                elif re.search(r'(?:[A-Za-z]Ventures|[A-Za-z]VentureCapital|PrivateEquity)(?:LLC|Ltd|LP)?$'
                               r'|风投$|股权投资(?:股份有限|有限责任|有限)公司$',name):
                    kind=0
                    notes.append(['名称含创业投资或私募股权标识',''])
            rounds,checks,receipts=signals(entries,key,name,units,allocations)
            if flags or rounds or receipts or notes:
                facts[key]=dict(tags=flags,sources=notes,kind=kind,
                                counts=[rounds.count('r'),rounds.count('y'),rounds.count('u')],
                                payments=receipts)
            if notes:
                sources[key]=notes
            # Each number represents one distinct participation. Keep both dimensions
            # on the same event so a B in healthcare cannot match a seed in robotics.
            packed=[]
            for e in entries:
                scope_key=(e[5],e[6] or '',tuple(e[8]))
                if scope_key not in codes:
                    codes[scope_key]=len(paths)
                    paths.append(scope_key)
                packed.append(4*codes[scope_key]+phase(e[3]))
            out_rows.append([name,key,kind,initial,aliases,sectors,flags,packed,rounds,checks])
        write('investor-facts-'+part.stem[-2:],facts)
    if len(out_rows)!=len(by_id):
        raise ValueError('Missing institution records')
    out_rows.sort(key=lambda r:(-len(r[7]),r[0],r[1]))
    document=dict(types=meta['types'],directions=meta['directions'],paths=paths,through=today.isoformat(),
                  rows=out_rows,sources=sources,verified=verified)
    write('investor-directory',document)
    # First page never waits on the full search index.
    first=out_rows[:20]
    write('investor-start',dict(document,rows=first,paths=[],directions=dict.fromkeys(meta['directions'],[]),count=len(out_rows),
          sources={r[1]:sources[r[1]] for r in first if r[1] in sources},
          verified={r[1]:verified[r[1]] for r in first if r[1] in verified}))
