"""Read only the already collected issuer rows. No new deals or identity merges."""
from collections import defaultdict, Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from unicodedata import normalize

from record_identity import normalized_name, stable_id
from company_names import reviewed_names
from sector_taxonomy import ROOTS

PE = re.compile(r'https://m\.pedaily\.cn/vc/company/\d+\.html')
UNAVAILABLE = re.compile(r'抱歉|对不起|无法回答|无法提供|无法给到(?:相关)?(?:内容|信息)|无法确定|没有找到|未找到|未查到|没有相关结果|请稍后重试')
LISTING = re.compile(r'https://m\.pedaily\.cn/vc/(?:invest/v|vc/)(\d+)(?:\.html|-p\d+)?/?')
QCC = re.compile(r'https://www\.qcc\.com/investor/([a-f0-9]{32})\.html')
KR = re.compile(r'https://pitchhub\.36kr\.com/project/\d+')
LEGAL = re.compile(r'.{3,}(?:有限公司|有限责任公司)$')
# Exact source fields. A company's spelling, city or investor is never a sector signal.
GROUPS = {
    'chips-computing': '芯片半导体 半导体 芯片设计 集成电路 第三代半导体 半导体设备 半导体制造 存储芯片 半导体硅片 EDA 车规级系统芯片',
    'health': '医疗健康 医疗服务 医疗信息化 医疗技术 生物技术 医疗器械 医药 健康管理 创新药 医疗器械与药物递送',
    'materials': '新材料 化工产业 钢铁和有色金属',
    'energy-environment': '新能源 环保 公用事业 石油矿采 储能 光伏 固废处理',
    'industrial': '智能装备 机械设备 先进制造 工业制造 高端装备制造 轻工制造 3D打印 工业4.0',
    'ai': 'AI 人工智能',
    'robotics-automation': '机器人 具身智能 工业机器人',
    'aerospace': '航空航天 无人机 商业航天',
    'auto-mobility': '汽车出行 汽车交通 自动驾驶 汽车后市场 汽车制造 新能源汽车 车载系统 网约车',
    'communications-electronics': '3C电子 通信制造 物联网 AR/VR 电子元器件 通信器件',
    'software-enterprise': '大数据 大数据服务 云计算 企业服务 行业信息化 信息安全服务 广告营销 创业服务',
    'finance': '金融服务 金融科技 投融资 支付 保险 理财 互联网金融',
    'internet-it': '区块链 新一代信息技术',
    'agriculture-food': '农业 农业生产 农业科技',
    'media': '动漫 影视视频 游戏 社交 文娱传媒',
    'property-construction': '建筑 房地产开发 产业地产开发',
    'consumer-retail': '批发零售 新消费 大消费 电子商务 跨境电商 餐饮 生活服务 电商服务 B2C电商 B2B电商',
    'logistics': '物流服务 跨境物流',
    'education-talent': '在线教育 人力资源服务 K12',
    'tourism-hospitality': '旅游户外',
}
SECTORS = {label: root for root, labels in GROUPS.items() for label in labels.split()}
GENERIC = set(SECTORS) | set(ROOTS.values()) | set(
    '科技 科技公司 智能 智能科技 生物 生物医药 生物科技 创新 投资 控股 集团 电子 通信 虚拟现实 增强现实 生命科学 医疗 软件 新能源科技 未披露 不详 未知 暂无 中国 半导体设备'.split())


def key_name(value):
    return re.sub(r'[\s·,，.。\-()（）]+', '', normalized_name(value))


def distinctive(brand, legal):
    if not isinstance(brand, str) or not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9][\u3400-\u9fffA-Za-z0-9 .·&+\-]{1,27}', brand):
        return False
    if (key_name(brand) == key_name(legal) or brand in GENERIC or brand.isdigit()
            or re.search('有限公司|有限责任|股份公司|未披露|待核|匿名|不详|^公司$', brand)):
        return False
    # Brand/product columns can contain unrelated product titles. Require a
    # distinctive shared stem, even when the row belongs to the right entity.
    stem = re.sub(r'有限责任公司|股份有限公司|有限公司|科技|智能|技术|生物|电子|医疗|信息|股份|网络|工业|材料|集团|能源|软件|中国|北京|深圳|杭州|上海|广州|南京|苏州|武汉|成都|天津|重庆|西安', ' ', brand)
    return any(part[i:i+2] in legal for part in stem.split() for i in range(len(part)-1))


def references(directory, targets):
    events = {}
    urls = defaultdict(set)
    for path in sorted(directory.glob('*.csv')):
        with path.open(encoding='utf-8-sig', newline='') as fp:
            for row in csv.DictReader(fp):
                cid = row.get('company_id')
                if not cid:
                    continue
                key = stable_id('company', cid)
                if key not in targets or normalized_name(row['company_name']) != normalized_name(targets[key]):
                    continue
                links = set(json.loads(row['sources_json'] or '[]'))
                events[key, row['event_id']] = (row['date'], row['round'], links)
                urls[key].update(url for url in links if PE.fullmatch(url) or KR.fullmatch(url))
    return events, urls


def read_archive(folder, targets, events):
    """Use an exact ID, legal name and immutable capture identifier for each row."""
    records = defaultdict(list)
    owners = defaultdict(set)
    for path in sorted((folder/'observations').glob('*.json')):
        entry = json.loads(path.read_bytes())
        link = entry['source']
        match = LISTING.fullmatch(link)
        if (not match or entry['profile'] != 'pedaily:' + match[1] or
                sha256((entry['profile']+'|'+link).encode()).hexdigest() != path.stem):
            continue
        for x in entry['rows']:
            links = x.get('companyLinks') or []
            if len(links) != 1:
                continue
            url = links[0].get('url','')
            legal = x['company']
            if not PE.fullmatch(url) or links[0]['text'] != legal:
                continue
            owners[url].add(normalized_name(legal))
            if not x.get('companyId') or x.get('action') not in ('candidate','match','cross_reference'):
                continue
            key = stable_id('company', x['companyId'])
            if (key not in targets or normalized_name(targets[key]) != normalized_name(legal)
                    or x.get('source') != link or x.get('provider') != '投资界' or x.get('mixedTransfer')):
                continue
            row = x['raw']
            brand = x['sourceBrand']
            prefix = f"{brand} {legal} 融资时间 {x['date']} 当前轮次 {row['round']} 融资金额 {x['amount']} "
            if not row['text'].startswith(prefix) or not re.fullmatch(r'\d+', str(row['sourceRow'])):
                continue
            field, marker, _ = row['text'][len(prefix):].partition(' 涉及机构')
            if not marker:
                continue
            records[key].append(dict(source=link, url=url, row=str(row['sourceRow']),
                                     brand=brand, label=field, provider='pedaily'))
    for path in sorted((folder/'qcc-candidates').glob('*.json')):
        for x in json.loads(path.read_bytes()):
            key = stable_id('company', x['cid'])
            match = QCC.fullmatch(x['source'])
            if (key not in targets or not match or match[1] != path.stem or not x['firm']
                    or not re.fullmatch(r'https://www\.qcc\.com/firm/[0-9a-f]{32}\.html',x['firm'])
                    or normalized_name(targets[key]) != normalized_name(x['company'])):
                continue
            day, stage, urls = events.get((key, x['eid']), ('','',set()))
            if (day,stage) != (x['day'],x['stage']) or not {x['source'],x['firm']} <= urls:
                continue
            records[key].append(dict(source=x['source'], url=x['firm'], row=f"{int(x['page'])}.{int(x['row'])}",
                                     brand=x['brand'], label='', provider='qcc'))
    return records, owners


def direct_page(legal, url, page):
    """Read publisher header and registration fields only, excluding related projects and AI summaries."""
    if page.get('finalUrl') != url:
        return
    text = normalize('NFKC', page['text'])
    lines = [v.strip() for v in text.splitlines() if v.strip()]
    if not lines:
        return
    label, site, headline = '', '', ''
    if PE.fullmatch(url):
        head = text.split('AI市场洞察')[0][:3500]
        if not lines[0].endswith('|投资界') or '_' not in lines[0]:
            return
        brand = lines[0].split('_',1)[0]
        m = re.search(r'工商信息显示,\s*(.+?)\s*法定代表人', head)
        field = re.search(r'最新轮次[^\n]*?所属行业\s+([^\s]+)', head)
        label = field[1] if field else ''
        description = lines[0].split('_',1)[1].removesuffix('|投资界')
        if any(lines[i]==brand and lines[i+1]==description for i in range(1,min(30,len(lines)-1))):
            headline = description
        if brand not in lines[1:30]:
            return
    elif KR.fullmatch(url):
        if not lines[0].endswith(' | 项目信息-36氪'):
            return
        brand = lines[0].split(' | ')[0]
        m = re.search(r'工商全称\s+(.+?)\s+英文全称', text[:12000])
        if not any(v.startswith(brand+' ') or v==brand for v in lines[1:35]):
            return
        header = text.split('项目简介')[0][:1500]
        website = re.search(r'官方网址:\s*((?:https?://|www\.)[a-zA-Z0-9.-]+/?)\s', header+' ')
        site = website[1] if website else ''
        if site.startswith('www.'):
            site='https://'+site
        for i in range(1,min(35,len(lines)-2)):
            if lines[i].startswith(brand+' ') and lines[i+2]=='项目推荐':
                headline = lines[i+1]
                break
    else:
        return
    if not m or normalized_name(m[1]) != normalized_name(legal):
        return
    from profile_business import objects
    if PE.fullmatch(url):
        start=field.end() if field else m.start()
        intro=head[start:m.start()].strip()
    else:
        intro=text[:m.start()].partition('项目简介')[2].split('工商信息')[0].strip()
    terms=objects(intro) if intro.startswith((brand,normalize('NFKC',legal),'公司','该公司')) else []
    return dict(source=url, url=url, row=page['contentHash'], brand=brand, label=label, objects=terms,
                provider='direct', website=site, headline=headline if len(headline)<=48 else '')


def sector_review_key(key, name, legal, label, proof, capture, reference):
    """Bind one offline review to its exact public event reference and archived table."""
    fields = [key, name, legal, label, proof['source'], proof['url'], proof['row'], capture, reference]
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def archived_sector(key, co, old, rows, reviews):
    """Only fill an empty sector on a previously approved, unchanged company."""
    review = reviews.get(key)
    if (not review or co.get('rootId') != 'unknown' or co.get('originalDirection')
            or not old.get('legal') or old.get('root') or not old.get('name') or old['name'] != co['name']
            or co.get('registeredName') not in (None, '', old['legal'])
            or any(co.get(f) for f in ('namesakes', 'identityWarning', 'legalCandidates',
                                      'identityCandidates', 'redirect'))):
        return
    if not isinstance(review, list) or len(review) != 4:
        return
    label, capture, reference, pin = review
    if not isinstance(reference, list) or len(reference) != 3:
        return
    url, location, anchor = reference
    if (not all(isinstance(t, str) and t.strip() for t in reference)
            or not re.fullmatch(r'https://(?:static\.sse\.com\.cn|static\.cninfo\.com\.cn|'
                                r'big5\.sse\.com\.cn|money\.finance\.sina\.com\.cn|'
                                r'www\.leice\.com|www\.jwtherapeutics\.com|kw\.beijing\.gov\.cn|'
                                r'www\.xinchensemi\.com|www\.sipac\.gov\.cn)/\S*', url)):
        return
    if label not in SECTORS or not re.fullmatch('[a-f0-9]{64}', capture):
        return
    # An additional label, a second entity or a changed brand requires a new review.
    if (len({r['url'] for r in rows if r['provider'] == 'qcc'}) != 1
            or any(r.get('label') not in ('', '-', label) or r['brand'] != old['name']
                   for r in rows)):
        return
    for rec in rows:
        if rec['provider'] != 'qcc':
            continue
        proof = {field: rec[field] for field in ('source', 'url', 'row', 'provider')}
        if (proof in old.get('proof', []) and QCC.fullmatch(proof['source'])
                and re.fullmatch(r'https://www\.qcc\.com/firm/[a-f0-9]{32}\.html', proof['url'])
                and re.fullmatch(r'[0-9]+\.[0-9]+', proof['row'])
                and sector_review_key(key, co['name'], old['legal'], label, proof, capture, reference) == pin):
            return label


def resolve(inventory, aliases, manual, frozen, records, owners, links, prior):
    path = Path(__file__).with_name("reviewed-archive-sectors.json")
    reviews = json.loads(path.read_bytes()) if path.is_file() else {}
    names = defaultdict(set)
    for k, company in inventory.items():
        for text in [company['name'],company.get('registeredName',''),*aliases.get(k,[])]:
            if text:
                names[key_name(text)].add(k)
    for k, entry in manual.items():
        for text in [entry['name'],entry['registeredName'],*entry.get('aliases',[])]:
            if isinstance(text,str) and text:
                names[key_name(text)].add(k)
    candidates = defaultdict(set)
    for k, rows in records.items():
        for row in rows:
            candidates[key_name(row['brand'])].add(k)
    for k,entry in prior.items():
        if entry.get('name'):
            names[key_name(entry['name'])].add(k)
    result = {}
    holds = Counter()
    for k, rows in sorted(records.items()):
        if k not in inventory or k in frozen:
            continue
        co = inventory[k]
        legal = prior.get(k,{}).get('legal') or co['name']
        if not LEGAL.fullmatch(legal) or names[key_name(legal)] - {k} or co.get('identityCandidates'):
            holds['ambiguousEntity'] += 1
            continue
        pe = [r for r in rows if PE.fullmatch(r['url'])]
        urls = {r['url'] for r in pe}
        if len(urls) > 1 or any(owners.get(url,set()) - {normalized_name(legal)} for url in urls):
            holds['sourceConflict'] += 1
            continue
        # Two distinct investor listings, a link tied to a published transaction,
        # or a live header with the exact legal registration. Not two copies of a URL.
        anchored = (len({LISTING.fullmatch(r['source'])[1] for r in pe if LISTING.fullmatch(r['source'])}) >= 2
                    or bool(urls & links.get(k,set())) or any(r['provider']=='direct' for r in pe))
        valid = [r for r in rows if r['provider'] in ('qcc','direct') or anchored]
        if not valid:
            holds['needSecondSource'] += 1
            continue
        decision = {'legal':legal}
        brands = {key_name(r['brand']) for r in rows}
        brand = valid[0]['brand']
        token = key_name(brand)
        if k not in manual:
            if (len(brands)==1 and distinctive(brand, legal)
                    and not (names[token] | candidates[token]) - {k}):
                decision['name'] = brand
            else:
                holds['nameConflictOrGeneric'] += 1
        if co['rootId']=='unknown' or prior.get(k,{}).get('root'):
            labels = {r['label'] for r in valid if r['label'] and r['label']!='-'}
            if not labels and k not in manual and decision.get('name') == co['name']:
                reviewed = archived_sector(k, co, prior.get(k, {}), rows, reviews)
                if reviewed:
                    labels.add(reviewed)
            from directory_paths import OWNER_TITLES, header_label
            if (k in OWNER_TITLES and k not in manual and not prior.get(k, {}).get('root')
                    and not co.get('originalDirection') and co.get('registeredName') in (None, '', legal)
                    and not any(co.get(f) for f in ('identityWarning', 'redirect', 'legalCandidates', 'namesakes'))):
                headers = [x for x in valid if x['provider'] == 'direct']
                if len(headers) == 1:
                    fact = headers[0]
                    name = co['name']
                    brand_key = key_name(fact['brand'])
                    label = header_label(k, name, legal, fact)
                    if (label and len(urls) == 1 and not (names[brand_key] | candidates[brand_key]) - {k}
                            and all(x.get('brand') in (legal, fact['brand'])
                                    and x.get('label') in ('', '-', fact['label'])
                                    and (x['provider'] == 'qcc' or x['url'] == fact['url']) for x in rows)):
                        labels = {label}
                        if name == legal:
                            decision.pop('name', None)
            roots = {SECTORS.get(v) for v in labels}
            existing = co.get('originalDirection','')
            if (len(roots)==1 and None not in roots and
                    (not existing or SECTORS.get(existing) in roots)):
                decision.update(root=next(iter(roots)), label=sorted(labels)[0])
            elif labels:
                holds['sectorUnresolved'] += 1
        if not ('name' in decision or 'root' in decision):
            continue
        proof = sorted(valid, key=lambda r:(r['provider']!='direct',r['label']!=decision.get('label',''),r['source'],r['row']))
        decision['proof'] = []
        seen = set()
        for row in proof:
            m = LISTING.fullmatch(row['source'])
            ref = m[1] if m else row['source']
            if ref not in seen:
                decision['proof'].append({key:row[key] for key in ('source','url','row','provider')})
                seen.add(ref)
            if len(seen)>=3:
                break
        result[k] = decision
    return result, dict(holds)
