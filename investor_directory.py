"""Read-only projections. Never infer a manager's funds from the currency of a company's round."""
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import re
import unicodedata

from institution_views import EXCLUDED_STAGES, reviewed_sources
from investor_scope import policy_tag, event_group, role_only, FUND_OPERATOR
from investment_currency import deal_index, fund_evidence, signals, UNNAMED


# Source statements are descriptive only, never payment, currency, or stage filters.
_INVESTOR_BACKGROUND = {
    "0d9e5148a761b6ea37549fea": ["大钲资本", "医疗健康、硬科技、消费与企业服务，覆盖早期、成长和并购投资", "https://www.centurium.com/about/"],
    "11803ebab5bcae355255f6fb": ["架桥资本", "聚焦消费与智能装备，参与私募股权投资和并购重组", "https://pitchhub.36kr.com/organization/1678236986749958"],
    "140aebdabeeedeaab8ceb3cb": ["源来资本", "关注前沿科技、企业服务、生物医药与创新消费的早期投资", "https://pitchhub.36kr.com/organization/1678209061434377"],
    "174a1184b67fad9cb2188d9e": ["明势资本", "2014年创立，关注企业服务、智能制造等科技领域的风险投资", "https://www.mingshivc.com/index/article?id=265"],
    "17d07f8ebafca1186a283b0c": ["博将资本", "聚焦一级股权投资，覆盖初创和成长期企业", "https://pitchhub.36kr.com/organization/1678216408691712"],
    "3916338e4aa5d765c3def3a8": ["XVC", "为创业者提供风险投资及业务支持", "https://www.xvc.com/en/"],
    "576105744279244749060e11": ["昆仲资本", "关注早期及成长期的技术创新、消费和企业服务项目", "https://pitchhub.36kr.com/organization/1678210987422729"],
    "815c2bccec655a70126ba5ea": ["清控银杏", "2015年成立，重点投资早期科技创新企业", "https://www.th-vc.com/index.php?a=lists&c=index&catid=9&m=content"],
    "8207dd9372a25f550a396b4e": ["小苗朗程", "以科技企业早期和中期投资为主", "https://pitchhub.36kr.com/organization/1713077992237318"],
    "8283128539d1c480254c2e1d": ["方源资本", "私募股权投资，关注中国企业", "https://pitchhub.36kr.com/organization/1678286925116419"],
    "84808b9bff4d568b196728a4": ["青山资本", "消费及消费科技领域的种子期、天使轮和Pre-A轮投资", "https://pitchhub.36kr.com/organization/1678207655244803"],
    "89b881e2389839a223fa8e17": ["齐济投资", "医疗健康早期投资，关注生物制药、医疗器械及体外诊断", "https://pitchhub.36kr.com/organization/2082169371109120"],
    "8a2f5c76294d40fc60d5aa2e": ["华创资本", "关注金融、工业和消费领域的早期风险投资", "https://pitchhub.36kr.com/organization/1678202890089474"],
    "8e80929e1d10c8c5b6f96f52": ["和高资本", "股权投资管理，重视行业研究和长期价值", "https://pitchhub.36kr.com/organization/1846898877752198"],
    "a4b6d7e0ff0109829e759216": ["险峰K2VC", "早期投资，涉及硬科技、新能源、医疗与消费等方向", "https://pitchhub.36kr.com/organization/1686615965517317"],
    "ba27d3364afe7038b6b1a50e": ["DCM", "重点领投早期创业企业", "https://www.dcm.com/about"],
    "c843684f2e91548011b7b3df": ["稼沃资本", "关注智能技术，涉及云计算、数据、软件及智能硬件", "https://pitchhub.36kr.com/organization/1678208951137282"],
    "f7643abfb0849949a339ec38": ["麦星投资", "2004年成立，从事私募股权投资，关注消费、医疗和科技", "https://www.maisoncapital.com/about/info/"],
    "e888ec227ec79380069d4c3f": ["礼来亚洲基金", "生物医药风险投资，关注生命科学和医疗健康", "https://cn.lillyasiaventures.com/"],
    "337f1b15a91543a55963e143": [
        "纽尔利资本",
        "母基金、直投、私募股权二手份额 · 医疗健康、半导体与智能制造、新能源与碳中和、消费科技",
        "https://www.nrl-capital.cn/d/about/company.htm"
    ],
    "11893ec526aad05bb6886ea2": [
        "工银投资",
        "债转股及配套业务",
        "https://v.icbc.com.cn/userfiles/resources/icbcltd/download/2026/2025AnnualReportA.pdf#page=60"
    ],
    "12cc8112747366510313a25a": [
        "Granite Asia",
        "私募股权、私人信贷、公开市场",
        "https://www.graniteasia.com/news/psa-international-and-granite-asia-launch-us50-million-fund-to-scale-global-supply-chain-innovation"
    ],
    "9fd9604543bb349e21addd83": [
        "RA Capital Management",
        "早期至后期 · 治疗、诊断、医疗技术",
        "https://www.racap.com/healthcare"
    ],
    "fe0fec48e76739c4df68e166": [
        "启明创投",
        "2006年成立 · 早期、成长 · 科技、医疗创新",
        "https://www.qimingvc.com/cn/about"
    ],
    "461e7e3b0d355076a54b7e05": [
        "嘉程资本",
        "早期 · 科技",
        "https://www.jiachengcap.com/p/about-us"
    ],
    "727d38f8afeeb9378d488746": [
        "经纬创投",
        "2008年成立 · 早期、早成长 · 软件、科技、先进制造、消费",
        "https://www.mpc.vc/about"
    ],
    "be65a9426ffb8af59c142e8c": [
        "信宸资本",
        "并购",
        "https://www.citiccapital.com/zh/business/private-equity/"
    ],
    "28457cd162edfd6741bab1e7": [
        "夏尔巴投资",
        "基因技术、生物医药、器械诊断、医疗服务",
        "https://www.hengqin.gov.cn/finance/institution/private-equity-companies/content/post_3608296.html"
    ],
    "9d5418671835a25f2b5928d0": [
        "华业天成",
        "2015年成立 · 半导体、AI 基础设施、智能终端、智能应用",
        "https://huacapital.com/about.html"
    ],
    "8812695f0d28da1bb0387265": [
        "源码资本",
        "2014年成立 · 种子、早期、成长 · AI 与机器人、智能制造、互联网与消费、生命科学",
        "https://sourcecodecap.com/about/"
    ],
    "af2cb0b1e5e9e1dcd85e8d63": [
        "红杉中国",
        "2005年成立 · 种子、成长、并购、公开市场",
        "https://www.hongshan.com/about-us/"
    ],
    "c8bae290d9f449d66458f933": [
        "中信建投资本",
        "2009年成立 · 股权直投基金、市场化母基金及基础设施投资基金 · 高成长企业和产业整合中的并购机会",
        "https://ccmc.csc108.com/company/about"
    ],
    "982840fc9e8a92019f171d93": [
        "元禾控股",
        "2001年成立 · 早期、小型企业、长期投资 · 集成电路、生物医药、高端制造、人工智能等",
        "https://www.oriza.com/p/web/bid-xrgct6iq3yf.html"
    ],
    "b607ecdd8b83e7990e54b6ae": [
        "高榕创投",
        "早期、成长 · AI 与硬科技、互联网与消费、生物科技与医疗服务",
        "https://www.banyanvc.com/"
    ],
    "4c1ab81e658ceccfa14a7aee": [
        "广发信德",
        "2008年成立 · PE、VC、并购和夹层投资 · 半导体、机器人、商业航天、新能源及医疗等",
        "https://www.gfinvestment.cn/about"
    ],
    "c00a9d86884100d8cce46308": [
        "元生创投",
        "早期、成长 · 新药、医疗器械、体外诊断及精准医疗",
        "https://bioventure.com.cn/"
    ],
    "d508ffff10a78296f7da1d73": [
        "弘晖基金",
        "长期价值投资 · 实体经济与科技创新",
        "https://www.hlc.com.cn/"
    ],
    "b606743fd8369b6f8191ecfb": [
        "襄禾资本",
        "早期 · 科技创新",
        "https://www.xianghecap.com/about"
    ],
    "3f40a337aca84f8b07705a17": [
        "本草资本",
        "新药研发、医疗器械、临床诊断、医疗服务",
        "https://3ebiovc.cn/"
    ],
    "293bfaa04324d0dfea4f6fe6": [
        "华控基金",
        "2007年成立 · 私募股权投资 · 人工智能、量子技术、商业航天等",
        "https://www.thcapital.com.cn/"
    ],
    "c9a3a13c9ba7dc7fe2edb1af": [
        "恒旭资本",
        "2019年成立 · 股权投资、资产投资 · 硬科技、健康消费及新能源基础设施",
        "https://www.hengxucapital.com/"
    ],
    "cc070776e701c9ff58fe78f8": [
        "国投创新",
        "2009年成立 · 早期、成长期及并购 · 智能制造、人工智能、集成电路等",
        "https://sdicfund.com/gtcx/gywm/A6201index_1.htm"
    ],
    "dfa9ba04d91c960795361729": [
        "孚腾资本",
        "母基金、S基金和直投基金 · 科技创新",
        "https://www.fortera-capital.com/about.html"
    ],
    "77b4a53f47e4074a592e2e94": [
        "上海科创基金",
        "2017年成立 · 市场化母基金 · 集成电路、生物医药、人工智能等",
        "https://www.sigchina.com/site/news_details/3187"
    ]
}


def investor_background(key, name):
    record = _INVESTOR_BACKGROUND.get(key)
    if record and record[0] == name:
        return [record[1], record[2]]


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
        if code not in {'rmb','usd','dual','state','industrial','vc','financial'} or not url.startswith('https://'):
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
            'latest': [[*e[:5],e[8]] for e in recent[:3]]}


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
    from industry_v2 import published,LABELS
    primary=published(data)
    if primary:
        for slug in LABELS:
            rows=load('sector-view-'+slug)
            events=([e[3],row[1],*e[:3],'',[],[],row[0]] for row in rows for e in row[3])
            scope['v2-'+slug]=pulse(events,today)
    write('watch-pulse',dict(through=today.isoformat(),scope=scope))
    curated=json.loads(Path('institution-sources.json').read_bytes())
    meta=load('institution-directory')
    if primary:meta['directions']=load('answer-primary')['subs']
    # Preserve the original index and IDs for audit/replay. Roles cannot join unrelated companies.
    by_id={r[1]:r for r in meta['rows'] if not role_only(r[0])}
    lists=catalogue(by_id)
    index=load('capital-index')
    funds=currencies(index)
    fund_evidence(data,index,funds)
    fund_index={f['id']:f for f in index if f['kind']=='fund'}
    vehicles={}
    policies={}
    placements={}
    units,allocations=deal_index(data)
    verified={}
    out_rows=[]
    sources={}
    paths=[] if primary else meta['scopePaths']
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
            records=[*curated.get(name,()),*lists.get(key,()),*reviewed_sources(key,name)]
            flags,notes=labels(name,kind,records,funds.get(key,{}))
            attested=sorted({tag for tag,_,_ in records if tag in ('state','industrial','vc','financial')})
            if attested:
                verified[key]=attested
            if 'financial' in flags:
                kind=3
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
            if FUND_OPERATOR.search(name) and kind in (0,2) and 'vc' not in flags:
                # A management company's name alone does not identify a government fund or its mandate.
                kind=4
            policy=policy_tag(name,kind)
            if policy:
                policies[key]=policy
                notes.append(['名称标识 · '+policy+'，不据此推断最终控制权',''])
            if kind==5:
                fund=fund_index.get(key)
                if fund:
                    manager=fund.get('managerId')
                    vehicles[key]='基金主体'
                    if not any(url==fund['href'] for _,url in notes):
                        notes.append(['基金披露资料',fund['href']])
                    if manager in by_id and manager!=key and by_id[manager][0]==fund.get('managerName'):
                        notes.insert(0,['管理人 · '+fund['managerName'],'institution.html?id='+manager])
                else:
                    vehicles[key]='投资合伙企业'
                    notes.append(['全称含投资合伙企业标识，未据此认定已备案或归属某管理人',''])
            mask=''.join(event_group(e[3]) for e in entries)
            if mask.strip('0'):
                placements[key]=mask
            if detail := investor_background(key, name):
                if detail not in notes:
                    notes.append(detail)
            rounds,checks,receipts=signals(entries,key,name,units,allocations)
            if flags or rounds or receipts or notes or "1" in mask or FUND_OPERATOR.search(name):
                facts[key]=dict(tags=flags,sources=notes,kind=kind,policy=policy,vehicle=vehicles.get(key,''),
                                placements=mask.count('1'),
                                counts=[rounds.count('r'),rounds.count('y'),rounds.count('u')],
                                payments=receipts)
            if notes:
                sources[key]=notes
            # Each number represents one distinct participation. Keep both dimensions
            # on the same event so a B in healthcare cannot match a seed in robotics.
            packed=[]
            majors=Counter()
            for e in entries:
                v=primary.get(e[7].split('?id=')[-1])
                scope_key=(v[1],v[2] if v[2]!='待细分' else '',()) if v else (e[5],e[6] or '',tuple(e[8]))
                majors[scope_key[0]]+=1
                if scope_key not in codes:
                    codes[scope_key]=len(paths)
                    paths.append(scope_key)
                packed.append(4*codes[scope_key]+phase(e[3]))
            if primary:
                pending = majors.pop('待归类', 0)
                sectors = '、'.join(s for s,n in majors.most_common(2))
            else:
                pending = 0
            out_rows.append([name,key,kind,initial,aliases,sectors,flags,packed,rounds,checks,pending])
        write('investor-facts-'+part.stem[-2:],facts)
    if len(out_rows)!=len(by_id):
        raise ValueError('Missing institution records')
    out_rows.sort(key=lambda r:(-len(r[7]),r[0],r[1]))
    document=dict(types=meta['types'],directions=meta['directions'],paths=paths,through=today.isoformat(),
                  rows=out_rows,sources=sources,verified=verified,
                  placements=placements,policies=policies,vehicles=vehicles)
    write('investor-directory',document)
    # First page never waits on the full search index.
    def regular_count(r):
        return placements[r[1]].count('0') if r[1] in placements else len(r[7])
    regular=[r for r in out_rows if not r[7] or regular_count(r)]
    first=sorted(regular,key=lambda r:-regular_count(r))[:20]
    small={k:{r[1]:document[k][r[1]] for r in first if r[1] in document[k]}
           for k in ['sources','verified','policies','vehicles','placements']}
    write('investor-start',dict(document,rows=first,paths=[],directions=dict.fromkeys(meta['directions'],[]),
                                count=len(regular),**small))
