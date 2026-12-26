"""Product taxonomy. Preserve dated source classes and company identity as separate inputs."""
from collections import defaultdict,Counter
from pathlib import Path
from hashlib import sha256
import json,os,re
HERE=Path(__file__).parent
VERSION='products-22.1'
SLUGS='chips-computing cloud-infra communications-electronics devices ai software-enterprise robotics-automation industrial auto-mobility aerospace energy-environment materials health agriculture-food consumer-retail media finance professional-services education-talent property-construction logistics tourism-hospitality'.split()
LABELS={}
TERMS={}
PATHS={}
def load(path):
    return json.loads(path.read_bytes())
def dump(path,v):
    data=json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()[:12]
for line in (HERE/'industry-v2.txt').read_text().splitlines():
    head,*lines,boundary=line.split('｜')
    n,name=head.split()
    slug=SLUGS[int(n)-1]
    LABELS[slug]=name
    PATHS[n]=(slug,'待细分','')
    for i,line in enumerate(lines,1):
        group,examples=line.split('=')
        path=n+'.%02d'%i
        PATHS[path]=(slug,group,'')
        for term in examples.split('、'):
            if term in TERMS:raise ValueError(term)
            TERMS[term]=(slug,group,term)
LABELS['unknown']='待归类'
for word,key in load(HERE/'industry-terms.json').items():
    root,group,_=PATHS[key]
    if word in TERMS and TERMS[word][:2]!=(root,group):
        raise ValueError(word)
    TERMS[word]=(root,group,word if '.' in key else '')
NONE=('unknown','待细分','')
ALIASES={'consumer':'consumer-retail','consumer-services':'consumer-retail','consumer-lifestyle':'consumer-retail','transport':'auto-mobility'}
# An unambiguous existing industry can carry over. Never use a parent alone for splits.
SPLIT={'communications-electronics','software-enterprise','chips-computing','education-talent','ai'}
GROUPS={
 '芯片设计':'01.01','制造与封测':'01.02','算力系统':'02',
 '消费与智能终端':'04','电子器件':'03','通信设备与网络':'03.01',
 '基础与专用模型':'05.01','数据与评测':'05.03','模型工程与运行':'05.02',
 '应用软件与智能体':'06','智能终端':'04','技术与开发服务':'06.06',
 '企业运营服务':'18','管理与行业软件':'06','网络与信息安全':'06.02','供应链软件':'06.04',
 '人才服务':'18.04','教育产品与服务':'19','机器人整机':'07.01','自动化设备与集成':'07.04',
 '感知与控制系统':'07.03','机器人运营服务':'07.05','药品与生物制品':'13.01','医疗器械与诊断':'13.02',
 '诊疗与健康服务':'13.04','生产装备':'08.01','车辆流通与服务':'09.04','智能驾驶系统':'09.03',
 '储能与电池':'11.02','发电与能源开发':'11.01','供能与公用设施':'11.03','零售与交易平台':'15.03',
 '餐饮与食品':'15.01','功能材料':'12.03','支付与清算':'17.02','保险与风险服务':'17.03',
 '物业与交易服务':'20.03','种植与养殖':'14.01','农资与装备':'14.02','运输与履约':'21.01',
 '住宿与接待':'22.01','旅行产品与预订':'22.02','动力与航空部件':'10.03','航天运营与在轨服务':'10.04',
 '半导体':'01','新材料':'12','新能源':'11','轻工制造':'08','环境保护':'11.04',
 '开发工具与基础设施':'06.01','生物技术':'13','证券与交易服务':'17.04','工业自动化':'07.04'}
# Reviewed company-specific product evidence in sector_atlas.PROOFS. Match both ID and identity.
REVIEW={
 'd2d61d982935e7c0ff19f757':('宇树科技','07.01','人形机器人'),
 'acb9f616effb2ffd908a93b2':('源升智能机器人（深圳）有限公司','07.02','灵巧手'),
 'e57574ab5170a9866e8718f3':('擎天智连','07.05','机器人运维'),
 '47250aee9f2c3ccce614189b':('LatentWorlds AI B.V.','05.03','训练数据'),
 '0043154267d0b9469e96f8c3':('极目天舒GEMTRIX','07.03','机器人导航控制'),
 '4618316df8709dcc8a0c3168':('若愚科技','07.03','机器人控制软件')}
SOURCES={
 # Both product lines are medical rehabilitation devices for the same issuer.
 '1b0e76cb21cdcecacd81e4c6':('迈步机器人','13.02','医疗器械','https://www.milebot.com.cn/zh-cn/news/4378/'),
 'f201b3f0ba10a4161dd3efa2':('鹿客科技（北京）股份有限公司','04.02','智能门锁','https://rent.lockin.com/pc/scenes/gongzu.html'),
 '3663fd4780086fc588c436f3':('哈啰出行','09.04','共享出行','https://hellobike.com/'),
 '588009851dfd0b68154e2351':('Databricks','06.06','数据与分析平台','https://www.databricks.com/company/about-us'),
 '5dccd46f95faa86f7024743c':('佰才邦','03.01','无线接入设备','https://www.baicells.com/about-baicells'),
 '868d25735b234442a27dd5ed':('九章云极','02.03','智算云','https://datacanvas.com/products/cci/'),
 '9348fc47b7494a58f31e2d8c':('硅基流动','05.02','模型推理服务','https://www.siliconflow.cn/about'),
 'e69ca49fb6dd40e7afe2c40f':('长扬科技','06.02','工业网络安全','https://www.cy-tech.net/'),
 '52b7832012b2738bb9250f17':('智平方','07.01','通用智能机器人','https://docs.ai2robotics.com/start/product-introduction/'),
 '054301664619216863cf1bd4':('智元机器人','07.01','人形机器人','https://www.agibot.com/file/ueditor/php/upload/file/20260918/1789725798615894.pdf'),
 'f5fec91189854cd8ecb54f10':('优必选','07.01','人形机器人','https://www.ubtrobot.com/cn/humanoid/solutions/industry')}
# No company name substring, investor, report or website keyword votes.
def resolve(key,name,root,raw,paths=(),proofs=None):
    current=ALIASES.get(root,root)
    if key in SOURCES and name==SOURCES[key][0]:
        _,code,leaf,_=SOURCES[key]
        return (*PATHS[code][:2],leaf,'产品依据')
    if key in REVIEW and key in (proofs or {}) and name==REVIEW[key][0]:
        _,code,leaf=REVIEW[key]
        return (*PATHS[code][:2],leaf,'产品依据')
    hits=set()
    for group,leaf in paths:
        match=term_path(leaf) if leaf else None
        if match:hits.add(match)
        elif group in GROUPS:
            root2,group2,_=PATHS[GROUPS[group]]
            hits.add((root2,group2,leaf if group2!='待细分' and leaf not in (group,group2) else ''))
    exact=term_path(raw)
    if exact and len(paths)<=1:
        if (len(hits)==1 and next(iter(hits))[0]==exact[0] and not exact[2]
                and (exact[1]=='待细分' or next(iter(hits))[1]==exact[1])):
            return (*next(iter(hits)),'档案产品线')
        return (*exact,'档案业务')
    if len(hits)==1 and len(paths)==1:
        return (*next(iter(hits)),'档案产品线')
    # These product descriptions corroborate the archive's broader pharmaceutical
    # sector. Neither product by itself establishes a new primary business.
    if (current=='health' and exact==('health','药物与生物制品','生物医药')
            and {(group,leaf) for group,leaf in paths}=={('药品与生物制品','中药'),('药品与生物制品','医药')}
            and all(hit[:2]==exact[:2] for hit in hits)):
        return (*exact,'档案业务')
    # Multiple labels can corroborate the existing business. Each must
    # resolve independently to the same parent, including the product group.
    if (len(paths)>1 and exact and exact[2] and exact[0]==current and exact in hits
            and all(term_path(leaf) and term_path(leaf)[:2]==exact[:2]
                    and PATHS.get(GROUPS.get(group), ())[:2]==exact[:2]
                    for group,leaf in paths)):
        return (*exact,'档案业务')
    if len(hits)>1 or len(paths)>1:
        return (current if current in LABELS and current not in SPLIT else 'unknown','待细分','','多业务待核')
    if current in LABELS and current not in SPLIT and current!='unknown':
        return current,'待细分','','原行业保留'
    return *NONE,'主业待核'

def term_path(raw):
    if not raw:return
    raw=re.sub(r'(?<=[A-Za-z]) +(?=[一-龥])','',raw)
    if raw in TERMS:
        root,group,leaf=TERMS[raw]
        return root,group,'' if leaf==group else leaf
    if re.fullmatch(r'[\u4e00-\u9fff]{1,10}手术机器人',raw):
        return 'health','医疗器械与诊断',raw
    if re.fullmatch(r'[A-Za-z0-9\u4e00-\u9fff]{1,14}软件',raw) and not re.search('与|和|及|机器人|控制|诊断|嵌入|医疗器械|治疗|仿真|模型|算法|智能驾驶|操作系统|设计自动化',raw):
        return PATHS['06']
    return {'软件':PATHS['06'],'移动操作系统软件':PATHS['06.01'],'国产操作系统软件':PATHS['06.01'],
        '智能操作系统软件':PATHS['06.01'],'建筑信息模型软件':PATHS['06.04'],
        '企业 AI 软件':PATHS['06.03'],'企业 AI软件':PATHS['06.03'],'AI训练软件':PATHS['05.02'],
        '客户关系管理(CRM)':PATHS['06.03'],'大数据服务':PATHS['06.06'],'智能门锁':('devices','家庭终端','智能门锁'),
        '芯片半导体':PATHS['01'],'半导体':PATHS['01'],'集成电路':PATHS['01'],
        '新材料':PATHS['12'],'信息安全服务':PATHS['06.02'],'教育':PATHS['19'],
        '软件和信息技术服务':PATHS['06'],'智慧养殖':None,'机器人':PATHS['07'],
        '工业自动化':PATHS['07.04'],'新能源':PATHS['11'],'3C电子':PATHS['04']}.get(raw)

def classify_population(companies,tax):
    from sector_atlas import PROOFS
    from profile_subsectors import public_path,verified
    result={}
    for key,(root,raw,name,*_) in companies.items():
        products=verified(tax.get('companyClassifications',{}).get(key,{}))
        rows=products or [public_path(tax,key,root,raw)]
        paths=list(dict.fromkeys((g,d) for _,g,d in rows if g and g!='待细分'))
        result[key]=resolve(key,name,root,raw,paths,PROOFS)
    return result

def level_receipt(companies,tax,primary):
    """Keep both taxonomies in one small audit index, outside the page load."""
    from profile_subsectors import public_path,depth
    paths={}
    lookup={}
    if companies.keys()!=primary.keys():
        raise ValueError('Incomplete primary index')
    for key,row in companies.items():
        industry=public_path(tax,key,*row[:2])
        visible=tuple(primary[key][:3])
        pair=((*industry,depth(*industry)),(*visible,depth(*visible,labels=LABELS)))
        lookup[key]=paths.setdefault(pair,len(paths))
    return dict(run=os.getenv('GITHUB_RUN_ID','local'),paths=list(paths),lookup=lookup)


# A broad directory label can appear when a legal name first gains an alias.
# Keep these event-bound paths only while the exact, reviewed source still applies.
EVENT_PATHS = {
    '1ef5587af386ec44388bbde2': (
        'fb76c96784cae8b73380c524', '辽宁希泰科技有限公司', '希泰科技',
        ('industrial','生产设备',''), '08.03', '焊接波纹管', 'https://www.weldedbellows.cn/'),
    '13ec52a1714c9842a2b4aca5': (
        '0827bfcadf6928bec77e8ab0', '华科冷芯（上海）动力科技有限公司', '华科冷芯',
        ('industrial','生产设备',''), '08.03', '液冷微型泵', 'https://www.sxvca.org.cn/newsinfo/11222011.html'),
    '3b79c6a056f4034f35efd5fb': (
        '1ef7940d2e9dddd0e9a1685f', '沂普光电（福建）有限公司', '沂普光电',
        ('devices','待细分',''), '08.02', '光学仪器', 'https://m.pedaily.cn/vc/company/33415.html'),
    'bc19e096d1eb8681b0242169': (
        '39e1f2bb15682a1d4e6dd1e0', '深圳市克洛诺斯科技股份有限公司', '克洛诺斯',
        ('industrial','生产设备',''), '07.02', '直线电机运动平台', 'https://m.pedaily.cn/vc/company/196964.html'),
}


from issuer_review import reviews as issuer_reviews
ISSUER_PATHS = {g['canonical']:(g['name'],g['pathReview']) for g in issuer_reviews() if 'pathReview' in g}


def refine(current, profile, entry, *, key=None, name=None):
    """Narrow an unresolved path without replacing independently verified products."""
    from profile_subsectors import depth, verified
    code=profile.get('code')
    if not code or profile.get('pending'):
        return current
    root,group,_=PATHS[code]
    leaf=profile.get('leaf','')
    if not profile.get('sources') or (leaf and depth(root,group,leaf,labels=LABELS)!=3):
        raise ValueError('Missing financing profile evidence or invalid parent')
    old,second,third,reason=current
    if reason=='多业务待核':
        # Independent product lines can support only their common path.
        products=verified(entry)
        mapped=[term_path(d) or PATHS.get(GROUPS.get(g)) for _,g,d in products]
        if not mapped or not all(m and m[0]==root for m in mapped):
            return current
        if any(m[1]!=group for m in mapped):
            group='待细分'
        leaf=''
    known=depth(old,second,third,labels=LABELS)
    if key in ISSUER_PATHS and not entry.get('products'):
        alias, pin = ISSUER_PATHS[key]
        if (name == alias and list(current) == pin['prior']
                and not (entry.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                and profile.get('codeEvent') == profile.get('businessEvent') == pin['event']
                and (code,leaf) == (pin['code'],pin['leaf']) and pin['url'] in profile['sources']):
            return root,group,leaf,'融资公司资料'
    # Preserve the reviewed December path across the legal-identity redirect.
    # The older directory term is generic. A product or another path takes precedence.
    if (key=='389ac181c964e07e52fe4021' and name=='拓领博泰' and not entry
            and current==('health','药物与生物制品','生物医药','档案业务')
            and profile.get('codeEvent')==profile.get('businessEvent')=='464452a9aac0c264af417759'
            and (code,leaf)==('13.01','自身免疫疾病药物')
            and 'https://m.pedaily.cn/first/201157.shtml' in profile['sources']):
        return root,group,leaf,'融资公司资料'
    if key in EVENT_PATHS and reason=='档案产品线' and not entry.get('products'):
        eid, legal, alias, broad, reviewed, detail, url = EVENT_PATHS[key]
        if (current[:3]==broad and name==alias and entry.get('companyId')==key
                and entry.get('name') in (legal,alias)
                and not (entry.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                and profile.get('codeEvent')==profile.get('businessEvent')==eid
                and (code,leaf)==(reviewed,detail) and url in profile['sources']):
            return root,group,leaf,'融资公司资料'
    if known and old!=root:
        # Only an exact event-bound review may supersede an unrefined legacy root.
        if (known!=1 or profile.get('reviewedRoot')!=old or verified(entry)
                or reason not in ('原行业保留','档案产品线','档案业务')
                or len(set(profile.get('sectorSources',[])))<2):
            return current
    if known>=2 and second!=group:
        return current
    if known>=depth(root,group,leaf,labels=LABELS):
        return current
    return root,group,leaf,'融资公司资料'


def publish(records,players,save):
    """Only build derived indexes. No changes to identity, event or classifier input shards."""
    tax=load(records/'industry-taxonomy.json')
    companies={k:v for p in records.glob('industry-company-?.json') for k,v in load(p).items()}
    result=classify_population(companies,tax)
    reviews=records/'financing-profiles.json'
    if reviews.exists():
        for key,profile in load(reviews).items():
            if key in result:
                result[key]=refine(result[key],profile,tax.get('companyClassifications',{}).get(key,{}),
                                   key=key,name=companies[key][2])
    byroot=defaultdict(list)
    slots={}
    shards=defaultdict(dict)
    choices=defaultdict(set)
    for group in players.values():
        for p in group:
            k=p[0]
            slug,g,d,status=result[k]
            item=[*p, *([''] if len(p)==6 else []), g,d,status]
            byroot[slug].append(item)
            # Use the full canonical ID to index search and profile views.
            slot=slots.setdefault((slug,LABELS[slug],g,d,status),len(slots))
            shards[k[0]][k]=slot
            if g!='待细分':choices[slug].add((g,d))
    refs={}
    paths=list(slots)
    from sector_atlas import PROOFS
    for prefix in '0123456789abcdef':
        shard=shards[prefix]
        rows={}
        for k,i in shard.items():
            row=paths[i]
            if row[4]=='产品依据':
                row=(*row,SOURCES[k][3] if k in SOURCES else PROOFS[k][0])
            rows[k]=row
        refs[prefix]=dump(records/f'primary-{prefix}.json',rows)
    # Same IDs as the company directory. No extra full company payload on initial page load.
    lookup={k:i for shard in shards.values() for k,i in shard.items()}
    for slug in LABELS:
        save('players-v2-'+slug,byroot[slug])
    search={title:sorted({g for g,d in choices[s]}) for s,title in LABELS.items()}
    rev=dump(records/'primary-index.json',dict(paths=paths,lookup=lookup))
    displayed={k:(paths[i][0],*paths[i][2:4]) for k,i in lookup.items()}
    dump(records/'classification-levels.json',level_receipt(companies,tax,displayed))
    manifest=records/'manifest.json'
    preview={}
    if manifest.exists():
        years=load(manifest).get('years',[])
        if years:
            for item in load(records/('search-'+str(years[0])+'.json'))[:24]:
                cid=item[11].partition('?id=')[2]
                preview[cid]=paths[lookup[cid]]
    info=dict(version=VERSION,roots=LABELS,subs=search,revision=rev,refs=refs,preview=preview)
    save('primary',info)
    return result,choices

def published(records):
    p=records/'primary-index.json'
    if not p.exists():return {}
    data=load(p)
    return {k:data['paths'][i] for k,i in data['lookup'].items()}
