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
# These labels apply only to a confirmed pair of archived project records.
PROJECT_SECTORS = {'教育与培训服务': 'education-talent', '房屋租赁与交易': 'property-construction'}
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


_PORTFOLIO_REVIEW_PINS = {
    "0c89bb8ea572676c35e8b5a6": "f95341102ddf7916b1442a91505ccef8280a8c026f087b26378aba896d17aca0",
    "0dd262ceb13dfdb87f81b0e4": "cf9ba570d8ea1f19536a5314b3a5ada331c5796880a8abceede104ae247a0fd2",
    "18b1a41d521d0b2bb544f870": "149a2f47d86b595d62791df1baac0ee3bae71fb865093f1db60c9d24236d8b7a",
    "2022e1a6234eca4ee0862e77": "844ad3bea5436ceb4fcdb21542c8d4f6dbd05471e9d32badb8daed296bd233ba",
    "26c57688c480c5ae1904c94f": "18ec0d1f5b3d971d9fc56205f0bae88b9c1b2e64f56a7326355ab151131c9f47",
    "339ceb2137c6da940c4d3456": "d26168d91b51d3e08e621e94813e0cc1e76d1b975038fa5fbe2bd804eb0d73b7",
    "380fe1ad3b827977d361965e": "86ca993d61bfd076081f4d38995765974d5bbd3f74c5b88c4705e4ef5db8e9cd",
    "40dd4bb87b182a39f9bbeb8a": "d06f5b3a0ce5c972620beaf4a0034e02ff91330b823a856a41237100cb2d6539",
    "4ba6b79293b9f6374a6438e2": "da4a734e5afc9781389d65b2c9efb7b8fad630240932c6c1b2ec052ef7916cb3",
    "5cf6e4a38249958972b7401f": "7b99ce49272df3f7555f319a0e245314abff9f5062dcf569fc7cbff1c358e0c8",
    "691da55772b82ac281bc320b": "84573114a3c01d8da97bd3a0126321302412c06de8f89eee563405b0c3a8e632",
    "6b2b24a8a0881a757ae10199": "c21a4e2e19c8152990856ad2fead7f3a1e97ba27ff6348d465147faa2ebedd5d",
    "6d0433651767e749dda31cc7": "bc2c23fdc4f09a59f643cd48d2144ec760fd28c9dc1638ff1461d74e04146077",
    "707c1b6574cbb8ae1ccddc9d": "be9f6cdf0c41079ddb9e0c1f9dffc9bfcb04689ba41023dabf96d4dad58de363",
    "72adf036190603f77b126efa": "7d9f4eadeeff8c5c25fa6dc30fc81dc9de20162c96cd33fddde4d7a39f885e6c",
    "7358320adceb19ff26a36627": "fce3150cb1a49aad337db292267deea8b3e94939357c5cc20f45417a05d79ab2",
    "7629068cae1a8d345df0fdc0": "fe30e277ef1a02a20b9ddc0c8d5c4162a95c087981ddaabf44d37ef403623dc3",
    "78e7dc945303e3f0462d3b2f": "4f28f7e2b1e82692160da9d1c8fe0016ad30686d6877d60cd4eb5b9bf28884bb",
    "81c3c74d7bf8f39c3220d3f7": "4119579694f3e2300b4a4a1f38fdeada981b790a11b41126a676bdab60fc6c29",
    "8a69b1700577ccf650884f3f": "7ec6f749b1e3b09be8f7ba6ce1db34773a3ec73662ad1329565d10d4546647fb",
    "90cad1b04a42a86eb9489f59": "36b7acb6da206325ce3f4af98505722176c8edcf1ebfdaaa3d32a996d8eb012e",
    "9947c8bac6deda7bb079c9bf": "d9d237507ad9cf4a6aa273b851dc90f70cc18b11009179626480212b499ca43e",
    "995e16add52840b711ac37d2": "d75493d2cf6c71617eb13037e3a1569092384ff8fec7fd64fc91abbc3f9ec0da",
    "99654e50e4b7a3d4ab9b241d": "b5ccd72d07afe860a6dd7068a8323e533460c02cdd06f6866020af0bff84f835",
    "dcef8ed4688012219dfe389e": "dc1f5e83cbff9bc10323213ba041636f9979fc97bd6cf84b444f5c8ff8a84a1a",
    "debc1924d46981759a627c3d": "aec8af112d9c91164a537dc2bc98accd1c31a7bea98ead7b99146e6c5402a0a3",
    "df18af9606d13151c5d36f1f": "6c2242ad19900a6c2a5941d6d89a315e83fb973b52703b363a165453818d341a",
    "dfc5752c4a5c81fada74ae4c": "f7fe2747d66abd877a5725266ec405af352cfad62268b06be996c65fac721eb9",
    "f2eebeefb365d21745d543d1": "19dea7788852c6f2a5ad74f4536de79b37dfd89b6434abb99ee9d08a5f2aa542",
    "fba243dcf26cd62d3f56f7cd": "7521c02518817504b3d0347feeb965200c2b8f77a90a4c6d2c58ae3b4a7f1cd5"
}


_OFFICIAL_SITE_SECTOR_PINS = {
    "1d39a69711328afe97f43290": "009401f13aaa4cd11d6a0ca52366f9694b21e4722b58f8ec8811701c5c66b13d",
    "40376947131eb2ff6fecbe67": "02bc213b2fbf567a9224c10d10a0cb988422f79d42f7596a803f50244164600a",
    "4de44a77ec550d8c271010bb": "95535f6de9e5af869cce09833af8cec521ac79615b6716d83396852dc1eb5eb4",
    "a2fe2ea8ecb6900c6e253c3c": "0507d0285963dca1780050523b7106d5fd611ce4b6cd39422a1f3e7dfe38618a",
    "a7bb576cb4af7bd0d081bac5": "83887910f3f42de4b855ca1e8d66f3c25c5450204cf6e6e558ecf6f77cf97b29",
    "afe5f8f2c842c74f1ed5ebd5": "028a357d172039332382fb5ba14ddb606c14fb112c9538903f4c126e46009432",
    "00b5842be0526a0b5df7a491": "4b51b22e7ad2e26b6b72fdc306c9caf2bea5a71c170432583d96c204afd6108a",
    "251997db0cbcb3c13ab6a386": "2c7cd14dbbc894529b8ee59a3df3a823db23ec5e15c3259350be7664daec1e9d",
    "260f7c20e8f385fe673be8c5": "cfb3ed02e8e3b0af6b0ef5e97267dc3bdd98922786edba0635a76047d215d6db",
    "3ebffccd36999ec8caa3e5ac": "cb9ceb7103f56d657cf9364daea14c84d5906e306eb1be8a27feea2924299124",
    "6a500b8188055a462d9f6763": "9c008d45e0918859a26cae4fb55581c166ea0e2bd44623efde0fa2ef2e8b4f55",
    "76cd56b1a666c018fd636bcc": "7cdec574255d8b94fd4f94465ec92cf0e3fa8ea81b0f71fda9ccab397ddd9839",
    "8350178ebd6da62ac2d0f1fc": "175bed86d5c5ecdba1f29f73962b1a6089224be2b4de947819ddc94d2bc5537d",
    "8ee4d8dd0fe9a82d2daaece1": "e3426942515936b704cd1a585c10b4010bafe851cb0480b0c88fb054ba695b79",
    "917b7081c2609eee1108bc73": "a092b123f1415faeb2763f6c1f0f8d997bc9cb250e3e2e8f4c80ceb5c320c341",
    "9c997174f8487bf49c9584a5": "210d672fe98c65b0dcf1e516df2b70b9fbac4c7cdecef99e0307bb0c20f7cdd1",
    "a484ac05600a079cd683dabc": "c8cf5455ae53784ef863daf5b791d4ed3a3342708e48a12b65b9c98464a21887",
    "c586bbea30b957a585b9acda": "3df5c6b9775410a8ac2ad111842236c91195f0e949309fa4172e71706ce78f21",
    "d204222495ada439e4747620": "00e0437265db1227a70dff893828af6809048b156a9cfd58b2d25255c41104c4",
    "df2b4452e4bc985a2931831f": "f48b07acff257f204c66e1269b275a0ab63867a61d1cff3ddb7417808d68b1e5",
    "e5191c016ef07e0bd2f7ac35": "7ec8f5321b4d07a64f2d575386cabafec439b62b42db6c34ad80b201558ea74a"
}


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
    # Portfolio URLs are shared pages. Permit only the exact approved instance, owner and quote.
    portfolio_owner = {
        'https://www.qimingvc.com/cn/portfolio': '7070f9088e456682f0f84f815ebda761',
        'https://sourcecodecap.com/companies/': 'de7f47e09c8e05e6021ababdf6bc58e7',
    }.get(url) if isinstance(url, str) else None
    if portfolio_owner and _PORTFOLIO_REVIEW_PINS.get(key) != pin:
        return
    if (not all(isinstance(t, str) and t.strip() for t in reference)
            or not portfolio_owner and _OFFICIAL_SITE_SECTOR_PINS.get(key) != pin and not re.fullmatch(r'https://(?:static\.sse\.com\.cn|static\.cninfo\.com\.cn|'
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
        if portfolio_owner and proof['source'] != 'https://www.qcc.com/investor/' + portfolio_owner + '.html':
            continue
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
            from directory_paths import OWNER_TITLES, PROJECT_TITLES, confirmed_project, header_label
            project_root = None
            if (k in OWNER_TITLES and k not in manual and not prior.get(k, {}).get('root')
                    and not co.get('originalDirection') and co.get('registeredName') in (None, '', legal)
                    and not any(co.get(f) for f in ('identityWarning', 'redirect', 'legalCandidates', 'namesakes'))):
                headers = [x for x in valid if x['provider'] == 'direct']
                if len(headers) == 1:
                    fact = headers[0]
                    name = co['name']
                    brand_key = key_name(fact['brand'])
                    label = header_label(k, name, legal, fact)
                    if label and k in PROJECT_TITLES:
                        expected = SECTORS.get(label) or PROJECT_SECTORS.get(label)
                        # The original legal/brand binding and both proofs must survive
                        # the merge. Never borrow the old name after a new ambiguity.
                        if (not expected or not decision.get('name') or decision['name'] != prior.get(k, {}).get('name')
                                or not confirmed_project(k, name, legal, expected, label, valid)
                                or not confirmed_project(k, name, legal, expected, label, prior[k].get('proof', []))):
                            label = None
                    if (label and len(urls) == 1 and not (names[brand_key] | candidates[brand_key]) - {k}
                            and all(x.get('brand') in (legal, fact['brand'])
                                    and x.get('label') in ('', '-', fact['label'])
                                    and (x['provider'] == 'qcc' or x['url'] == fact['url']) for x in rows)):
                        labels = {label}
                        if k in PROJECT_TITLES:
                            project_root = expected
                        if name == legal:
                            decision.pop('name', None)
            if k in PROJECT_TITLES and not project_root and not prior.get(k, {}).get('root'):
                # A changed publisher tag cannot substitute for a lost anchor.
                labels.clear()
                holds['unconfirmedProject'] += 1
            roots = {project_root} if project_root else {SECTORS.get(v) for v in labels}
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
