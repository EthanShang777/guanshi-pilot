"""Evidence-backed paths for CURRENT companies only. Never rewrite dated events or product facts."""
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
import json
from pathlib import Path
import re
import time

from industry_taxonomy import classify, ROOT_DISPLAY, INDEX, ALIASES
from profile_evidence import LEGAL, PE, KR, direct_page, normalized_name
from sector_taxonomy import classify_sector

VERSION = '2026-12-15.1'
# Broad source labels can narrow a primary sector, never imply a product.
GROUPS = {
    'chips-computing': {'半导体':'芯片半导体 半导体 集成电路 第三代半导体', '芯片设计':'芯片设计 集成电路设计',
                        '算力系统':'数据中心基础设施', '设备与材料':'半导体设备与材料'},
    'health': {'生物技术':'生物技术', '药品与生物制品':'医药研发 创新药研发',
               '数字医疗':'数字医疗', '医疗软件与研发服务':'医疗软件'},
    'industrial': {'轻工制造':'轻工制造', '先进制造':'先进制造', '工业自动化':'工业4.0 工业自动化',
                   '生产装备':'智能制造装备 工程机械 高端装备', '航空制造':'航空制造'},
    'materials': {'新材料':'新材料', '基础材料与化工':'金属材料 农业化工', '功能材料':'电子材料'},
    'energy-environment': {'新能源':'新能源', '环境保护':'环保 环境保护', '储能与电池':'电池材料 储能 新型储能'},
    'communications-electronics': {'物联网':'物联网','电子器件':'光电子器件','通信设备与网络':'5G'},
    'software-enterprise': {'管理与行业软件':'企业软件 企业AI软件', '开发工具与基础设施':'开发者工具 软件基础设施 开发工具',
                            '网络与信息安全':'信息安全', '企业运营服务':'营销科技'},
    'education-talent': {'教育产品与服务':'教育 教育综合 阅读写作','人才服务':'人力资源科技'},
    'finance': {'金融科技':'金融科技 互联网金融','银行服务':'商业银行 银行与货币金融服务',
                '证券与交易服务':'综合证券服务 资本市场服务', '金融基础设施':'金融基础设施'},
    'consumer-retail': {'生活商品与服务':'母婴行业 本地生活服务 消费电子 智能家电',
                        '零售与交易平台':'新兴电商 零售','餐饮与食品':'食品饮料'},
    'internet-it': {'区块链':'区块链'},
    'aerospace': {'商业航天':'商业航天','动力与航空部件':'航空电子系统'},
    'agriculture-food': {'农业科技':'农业科技 农业技术 农业生物技术 数字农业','种植与养殖':'农牧业'},
    'auto-mobility': {'智能驾驶系统':'智能驾驶'},
    'logistics': {'运输与履约':'物流'},
    'tourism-hospitality': {'旅游与户外活动':'旅游户外 旅游出行','旅行产品与预订':'在线旅行 在线旅游',
                            '住宿与接待':'住宿服务 酒店运营'},
    'media': {'活动与互动平台':'体育运动','内容制作与发行':'新闻与出版 影视与广播电视 文学 影视制作'},
    'robotics-automation': {'自动化设备与集成':'工业机器人系统集成 工厂物流自动化', '模型与数据系统':'机器人训练数据'},
}
# Comparable subcategories explicitly supported by company-level labels. Generic
# 医药/医疗器械/游戏/建筑/机械设备 and pending AI delivery types deliberately stop early.
DETAILS = {
    'chips-computing': {
        '芯片设计':'AI计算芯片 AI训练推理芯片 传感器芯片 射频芯片 车规芯片 车载雷达芯片 AI芯片 GPU芯片 高速互联芯片 光互连芯片 AI语音芯片 微波及毫米波芯片 射频前端芯片 电源管理芯片 模拟集成电路 数模混合芯片 存储控制芯片 通信芯片 物联网芯片 图像传感器芯片 碳化硅功率半导体',
        '制造与封测':'晶圆制造 芯片封装测试 半导体封测',
        '设备与材料':'光刻胶 硅片 半导体硅片 半导体检测设备 半导体制程设备 刻蚀设备 CMP抛光材料 光刻机',
        '算力系统':'高性能计算平台 量子计算软件 数据中心基础设施'},
    'health': {
        '医疗器械与诊断':'医学影像 诊断试剂 植入式医疗器械 医疗级智能可穿戴设备 基因测序 分子诊断 体外诊断试剂 医学影像设备 介入医疗器械 心血管介入器械 内窥镜 手术器械 口腔医疗器械 血糖监测设备 骨科植入物',
        '药品与生物制品':'细胞治疗 基因治疗 小分子药物 仿制药 中药 核酸药物 中成药制剂 多肽药物 单克隆抗体药物 双特异性抗体 抗肿瘤药物 细胞治疗药物 抗体偶联药物 靶向药物',
        '诊疗与健康服务':'口腔医疗 互联网医疗 在线心理咨询 眼科医疗 专科医院',
        '医疗软件与研发服务':'临床研究服务 临床试验服务 医院管理软件 医疗信息系统 医学影像AI',
        '生物技术':'基因编辑平台'},
    'industrial': {'生产装备':'数控机床 机床 激光设备 激光加工设备 工业打印机 高端显微仪器 工业机器人 增材制造 工业检测设备 纺织机械 包装机械 注塑机 激光切割设备',
                   '工业软件与集成':'工业互联网 自动化产线 能源管理软件 工业自动化系统',
                   '零部件与材料加工':'精密传动 工业陶瓷 精密铸件 工业轴承'},
    'energy-environment': {'发电与能源开发':'风电 核能 地热能 水力发电 工业余热发电 钙钛矿光伏 光伏电池 光伏组件',
                           '储能与电池':'动力电池 电池电解液 储能系统 储能电池 锂电池 锂离子电池 钠离子电池 锂电池正极材料 户用储能 电池管理系统 锂电池负极材料 液流电池',
                           '燃料与资源循环':'可持续航空燃料 电池回收 污水处理 再生资源回收 固废处理 工业水处理 废水处理 动力电池回收',
                           '供能与公用设施':'电网设备 充电基础设施 充电桩'},
    'materials': {'功能材料':'高温超导材料 电子功能陶瓷 电子胶黏剂 钠离子电池材料 燃料电池催化材料 柔性玻璃 固态电池电解质 碳纤维复合材料 光学薄膜 光刻胶',
                  '基础材料与化工':'生物基化学品 钛及钛合金材料 有色金属合金制造'},
    'communications-electronics': {'通信设备与网络':'射频测试设备 物联网模组 卫星通信设备 光通信设备 5G通信模组',
                                   '电子器件':'光学传感器 柔性压力传感器 射频器件 光通信激光器 量子磁场传感器',
                                   '消费与智能终端':'联网家用监控摄像机 智能手机研发与销售 智能穿戴设备 电子书阅读器 智能眼镜 智能手表 智能音箱 虚拟现实头显'},
    'software-enterprise': {'管理与行业软件':'财税软件 协同办公 财务软件 ERP CRM 人力资源软件 营销自动化 电商软件 客户服务软件 科学计算软件 仿真软件 供应链管理软件',
                            '数据与云服务':'数据治理 数据仓库 容器云 数据治理平台 数据分析平台 云存储',
                            '网络与信息安全':'数据安全 身份认证 云安全 安全审计 安全运营平台',
                            '开发工具与基础设施':'软件开发工具'},
    'finance': {'支付与清算':'移动支付 支付清算', '保险与风险服务':'保险经纪',
                '信贷与资产服务':'消费金融 融资租赁 财富管理 资产管理 汽车金融 信托管理',
                '金融数据与软件':'金融信息服务 保险软件','银行服务':'城市商业银行 农村商业银行',
                '证券与交易服务':'证券经纪与承销 国有产权交易服务'},
    'consumer-retail': {'零售与交易平台':'B2C电商 B2B电商 C2C电商 跨境电商 生鲜电商 二手时尚电商 农业电商 农产品电子商务 服装零售',
                        '餐饮与食品':'餐饮连锁 咖啡 中式糕点 营养补充品 功能营养食品 功能性食品',
                        '生活商品与服务':'护肤 IP玩具 时尚配饰 潮玩IP 宠物服务 宠物用品'},
    'agriculture-food': {'种植与养殖':'园林园艺 生猪育种与养殖 奶牛养殖与生鲜乳 水产养殖 种业 生猪种业 珍稀食用菌',
                         '农资与装备':'农业机械 农用无人机 生物肥料','食品加工与检测':'食品安全检测 葡萄酒酿造 乳制品'},
    'logistics': {'运输与履约':'冷链 跨境物流 城市配送 港口运营 快递收发','供应链软件':'仓储管理软件 货运物流软件 港口物流软件',
                  '仓储与供应链服务':'仓储服务 农产品供应链'},
    'aerospace': {'飞行器与整机':'无人机 电动垂直起降航空器 通用航空器 商用卫星制造',
                  '航天运营与在轨服务':'商业航天发射 卫星通信 卫星测运控 卫星导航服务 卫星遥感数据服务',
                  '动力与航空部件':'航空发动机零部件 航空精密零部件 卫星通信载荷 航天推进系统'},
    'tourism-hospitality': {'住宿与接待':'短租管理平台 精品酒店','旅行产品与预订':'亲子旅行 定制旅行 出境旅行服务 商旅预订与交通贵宾厅'},
    'media': {'活动与互动平台':'体育赛事 电子竞技', '内容制作与发行':'动漫 直播 出版发行 电视剧制作与发行 广播电视节目制作 移动游戏研发 手机游戏研发与运营 网络游戏研发与运营 在线视频平台'},
    'education-talent': {'教育产品与服务':'在线教育 职业教育 早幼教 素质教育 体育培训 语言培训 留学教育 K12 在线英语学习 在线练习题库',
                         '人才服务':'招聘服务 职业招聘 在线招聘与人才信息服务'},
    'property-construction': {'开发与工程':'医药洁净工程 住宅开发 产业地产开发 消防系统工程 家装 保障房开发运营',
                              '物业与交易服务':'房地产中介 物业管理 二手房房源信息服务 长租公寓',
                              '建筑软件与供应链':'建筑项目管理软件 装配式建筑供应链平台'},
    'auto-mobility': {'整车与零部件':'新能源汽车 车载系统 车载显示 电动两轮车 汽车减振器 新能源汽车零部件 汽车座椅 汽车电子控制器',
                      '智能驾驶系统':'辅助驾驶 自动驾驶系统','车辆流通与服务':'共享出行 二手车 网约车 出租车叫车平台 新能源汽车分时租赁'},
    'internet-it': {'网络与系统基础设施':'卫星宽带网络 网络虚拟化与软件定义网络 网络用户身份管理',
                    '开发与应用服务':'移动社交应用 云视频会议 网站设计工具 日历与个人效率应用'},
    'robotics-automation': {'核心零部件':'机器人关节模组 机器人力传感器 机器人执行器 机器人仿生面部',
                            '机器人整机':'移动机器人 农业搬运机器人 建筑机器人 足式机器人 陪伴机器人',
                            '机器人运营服务':'商用机器人租赁 机器人租赁','自动化设备与集成':'实验室自动化 科研实验室自动化 工业机器人产线集成',
                            '感知与控制系统':'机器人视觉感知 工业3D机器视觉 工业机器人集群控制'},
}


def index(groups):
    result = {}
    for root, entries in groups.items():
        for group, words in entries.items():
            for word in words.split():
                if result.setdefault((root,word),group) != group or INDEX.get(root,{}).get(word,group) != group:
                    raise ValueError('Conflicting company category '+word)
    return result


FAMILY = index(GROUPS)
PRODUCT = index(DETAILS)
PENDING = re.compile('待归类|待细分|待核|待确认|待定位|未知|未分类|^其他$')


def depth(root, group='', direction=''):
    if root not in ROOT_DISPLAY or root == 'unknown':
        return 0
    if not group or group == ROOT_DISPLAY[root] or PENDING.search(group):
        return 1
    if not direction or direction in (group, ROOT_DISPLAY[root]) or PENDING.search(direction):
        return 2
    return 3


@lru_cache(maxsize=20000)
def source_path(root, raw):
    base = classify(root, raw)
    group, direction = base['group'], base['direction']
    label = ALIASES.get(raw,raw)
    if depth(root,group,direction)==3 or root in ('ai','unknown'):
        return group,direction
    if (root,label) in PRODUCT:
        return PRODUCT[root,label],label
    if depth(root,group)<2 and (root,label) in FAMILY:
        return FAMILY[root,label],''
    return group,direction


def headline_path(root, headline):
    # One whole noun phrase only. No search inside descriptions or use of client industries.
    if not headline or len(headline)>48:
        return
    term = re.sub(r'(?:产品)?(?:研发生产|生产制造|研发制造|研发销售|设计研发|研发|制造|生产|开发|供应|提供|服务|产销)商?$','',headline)
    for word in (headline,term):
        group,direction = source_path(root,word)
        if depth(root,group,direction)==3:
            return group,direction


def verified(entry):
    return [(p.get('rootId'),p['group'],p['direction']) for p in entry.get('products',[])
            if p.get('pathVerified') and p.get('group') and p.get('direction')]


def current(row, profiles):
    root,raw = row['rootId'], row['originalDirection']
    if root=='unknown' and profiles.get('root'):
        s = classify_sector(profiles['root'],profiles['label'])
        return s.id,s.direction
    return root,raw


def public_path(tax, key, root, raw):
    products = verified(tax.get('companyClassifications',{}).get(key,{}))
    if products:
        return max(products,key=lambda p:depth(*p))
    if key in tax.get('companyLevels',{}):
        i = tax['companyLevels'][key]
        r,label,g,d = tax['levelPaths'][i]
        if (r,label)==(root,raw):
            return root,g,d
    return root,*tax['rows'][root][raw][1:3]


def coverage(rows):
    counts=Counter(rows)
    return {f'L{i}':dict(covered=sum(counts[j] for j in range(i,4)),
                         missing=sum(counts[j] for j in range(i))) for i in range(1,4)}


def targets(inventory, manual, aliases, old, frozen):
    names = defaultdict(set)
    result = {}
    for key,row in inventory.items():
        label = manual.get(key,{})
        legal = label.get('registeredName') or old.get(key,{}).get('legal') or row['name']
        for name in [legal,row['name'],*aliases.get(key,[])]:
            if name:
                names[normalized_name(name)].add(key)
        if (key not in frozen and not row.get('identityCandidates') and LEGAL.fullmatch(legal)
                and (row['name']==legal or legal in aliases.get(key,[]))):
            result[key]=legal
    return {k:v for k,v in result.items() if len(names[normalized_name(v)])==1}


def links_for(legal, rows, owners, links, manual):
    result = {}
    for key,name in legal.items():
        urls = {x['url'] for x in rows.get(key,[]) if PE.fullmatch(x['url'])}
        urls.update(links.get(key,()))
        urls.update(u for u in manual.get(key,{}).get('sources',[]) if PE.fullmatch(u) or KR.fullmatch(u))
        if len(urls)!=1:
            continue
        url = next(iter(urls))
        if not owners.get(url,set()) - {normalized_name(name)}:
            result[key]=(name,url)
    counts=Counter(u for _,u in result.values())
    return {k:v for k,v in result.items() if counts[v[1]]==1}


def lookup(inventory, profiles, sources, state, fetcher, now, limit):
    """Spend a separate, bounded source budget on IDs still lacking detailed evidence."""
    import classification_worker as w
    cache=state.setdefault('subsectorChecks',{})
    queue=[]
    facts={}
    stats=Counter(attempted=0,fetchErrors=0,unbound=0,matched=0,rateLimited=0)
    def usable(fact,k,r):
        from profile_evidence import SECTORS
        if fact and SECTORS.get(fact.get('label'),r)==r and fact.get('headline'):
            facts[k]=fact
    for k,(legal,url) in sources.items():
        r,raw=current(inventory[k],profiles.get(k,{}))
        if r=='unknown' or depth(r,*source_path(r,raw))==3:
            continue
        # Reuse an exact profile fetch when the two queues touch the same page.
        check=cache.get(url,{})
        shared=state.get('profileChecks',{}).get(url,{})
        if 'headline' in (shared.get('fact') or {}) and shared.get('next','')>check.get('next',''):
            check=shared
        if (check.get('id'),check.get('legal'))!=(k,legal):
            check={}
        if w.date_value(check.get('next'))>now:
            usable(check.get('fact'),k,r)
            continue
        queue.append((check.get('next',''),k,r,legal,url,check))
    start=time.monotonic()
    last=0
    paused=set()
    for _,k,r,legal,url,check in sorted(queue):
        host=url.split('/')[2]
        if (stats['attempted']>=limit or host in paused or time.monotonic()-start>(15 if limit<10 else 125)):
            usable(check.get('fact'),k,r)
            continue
        if last:
            time.sleep(max(0,1-(time.monotonic()-last)))
        last=time.monotonic()
        stats['attempted']+=1
        try:
            fact=direct_page(legal,url,fetcher.page(url,now))
            if not fact:
                stats['unbound']+=1
            days=30 if fact else 7
        except w.FetchError as error:
            if re.search(r'HTTP (?:403|429)',str(error)):
                stats['rateLimited']+=1
                paused.add(host)
            stats['fetchErrors']+=1
            fact=check.get('fact')
            days=1
        cache[url]=dict(id=k,legal=legal,fact=fact,next=w.iso(now+timedelta(days=days)))
        usable(fact,k,r)
        stats['matched']+=int(k in facts and bool(headline_path(r,facts[k]['headline'])))
    stats.update({'dueRemaining':len(queue)-stats['attempted'],'availableHeaders':len(facts),
                  'seconds':round(time.monotonic()-start,2)})
    return facts,dict(stats)


def decide(inventory, live, profiles, entries, sources, facts, frozen, previous):
    live_counts, projected, decisions, missing = {}, {}, {}, {}
    changes = Counter()
    for key,row in inventory.items():
        root,raw=row['rootId'],row['originalDirection']
        before=public_path(live,key,root,raw)
        live_counts[key]=depth(*before)
        r,label=current(row,profiles.get(key,{}))
        base=classify(r,label)
        paths=verified(entries.get(key,{}))
        after=max(paths,key=lambda p:depth(*p)) if paths else (r,base['group'],base['direction'])
        reason='incompleteProductPath' if paths else 'needsEvidence'
        if key in frozen or row.get('identityCandidates'):
            reason='reserved' if key in frozen else 'identityConflict'
        elif not paths and r!='unknown' and depth(*after)<3:
            group,direction=source_path(r,label)
            fact=facts.get(key,{})
            detail=headline_path(r,fact.get('headline'))
            proof={}
            if detail and depth(r,group,direction)<3:
                if depth(r,base['group'])==2 and detail[0]!=base['group']:
                    reason='familyConflict'
                else:
                    group,direction=detail
                    legal,url=sources[key]
                    proof=dict(legal=legal,url=url,hash=fact['row'],headline=fact['headline'])
            elif key in sources:
                reason='unmappedHeader' if fact else 'pendingSource'
            if depth(r,group,direction)>depth(*after):
                after=(r,group,direction)
                decisions[key]=dict(root=r,raw=label,group=group,direction=direction,**proof)
                changes['header' if proof else 'archiveLabel']+=1
        elif r=='unknown':
            reason='missingPrimary'
        projected[key]=depth(*after)
        if projected[key]<3:
            missing[key]=[projected[key]+1,reason]
    levels={k:v for k,v in projected.items() if v!=live_counts[k]}
    stats=dict(inventory=len(inventory),version=VERSION,live=coverage(live_counts.values()),
               projected=coverage(projected.values()),evidence=dict(changes),
               reasons=dict(Counter(v[1] for v in missing.values())))
    for i in (1,2,3):
        stats['L'+str(i)]=dict(newVsLive=sum(live_counts[k]<i<=v for k,v in projected.items()),
                                lostVsLive=sum(v<i<=live_counts[k] for k,v in projected.items()),
                                newVsCheckpoint=sum(previous.get(k,live_counts[k])<i<=v for k,v in projected.items()),
                                lostVsCheckpoint=sum(v<i<=previous.get(k,live_counts[k]) for k,v in projected.items()))
    return decisions,missing,levels,stats


def validate(d):
    root,raw=d['root'],d['raw']
    base=classify(root,raw)
    group,direction=d['group'],d['direction']
    if depth(root,group,direction)<=depth(root,base['group'],base['direction']):
        raise ValueError('No additional company detail')
    if 'url' in d:
        if not ((PE.fullmatch(d['url']) or KR.fullmatch(d['url'])) and LEGAL.fullmatch(d['legal'])
                and re.fullmatch('[0-9a-f]{64}',d['hash'])
                and headline_path(root,d['headline'])==(group,direction)
                and depth(root,*source_path(root,raw))<3
                and (depth(root,base['group'])<2 or base['group']==group)):
            raise ValueError('Unbound or conflicting detail')
    elif source_path(root,raw)!=(group,direction):
        raise ValueError('Unsupported company detail')


def project(records, source=Path('company-classifications.json')):
    """Recheck the root, raw label, ID and any issuer evidence at snapshot time."""
    from industry_disclosures import company_direction
    decisions=json.loads(source.read_bytes()).get('subsectorDecisions',{}) if source.exists() else {}
    for path in records.glob('company-??.json'):
        rows=json.loads(path.read_bytes())
        changed=False
        for key,row in rows.items():
            old=row.pop('subsector',None)
            d=decisions.get(key)
            if (d and not row.get('redirect') and row.get('primaryId')==d['root']
                    and company_direction(key,row.get('sub') or '')==d['raw']
                    and not verified(row.get('classification',{}))
                    and ('url' not in d or (row.get('registeredName') or row['name'])==d['legal'])):
                validate(d)
                row['subsector']={f:d[f] for f in ('group','direction','url') if f in d}
            changed |= old!=row.get('subsector')
        if changed:
            path.write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))


def compact(current, details):
    labels={}
    ids={}
    for k,d in sorted(details.items()):
        value=(*current[k][:2],d['group'],d['direction'])
        ids[k]=labels.setdefault(value,len(labels))
    return dict(companyLevels=ids,levelPaths=list(labels))


def verify_index(decisions,read):
    tax=read('industry-taxonomy.json')
    inventory={k:v for prefix in '0123456789abcdef' for k,v in read('industry-company-'+prefix+'.json').items()}
    actual={k:public_path(tax,k,*row[:2]) for k,row in inventory.items()}
    failed=[k for k,d in decisions.items() if k not in actual or inventory[k][:2]!=[d['root'],d['raw']]
            or actual[k]!=(d['root'],d['group'],d['direction'])]
    return dict(inventory=len(inventory),live=coverage(depth(*p) for p in actual.values()),
                confirmed=len(decisions)-len(failed),notConfirmed=failed)
