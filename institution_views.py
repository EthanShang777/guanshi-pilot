from collections import Counter, defaultdict
from pathlib import Path
from hashlib import sha256
import json
import re
import shutil
import subprocess


TYPES = ['创投与股权投资机构', '产业资本与企业投资方', '政府引导基金与政策性平台', '金融机构及投资平台', '待识别主体']
from investor_scope import OUT_OF_FINANCING
from institution_identity import REVIEWED_ALIASES
from sector_taxonomy import BRANCHES

TYPES += ['具体基金']
EXCLUDED_STAGES = OUT_OF_FINANCING


def category(name, managers, row):
    if any(f['fundId'] == row['id'] for f in row.get('fundDisclosures', [])):
        return 5
    if re.search(r'(?:基金|创业投资|股权投资)(?:合伙企业|中心)\s*[（(]有限合伙[）)]$', name):
        return 5
    if (any(f['managerId'] == row['id'] for f in row.get('fundDisclosures', []))
            or row.get('advisedFundRelations') or any(gp.get('jurisdiction') for gp in row.get('gpFundRelations', []))):
        return 0
    if re.search('政府投资引导|产业引导基金|政府引导|政府投资基金', name):
        return 2
    if name in REVIEWED_ALIASES or name in managers or re.search(r'创业投资|创投|风险投资|私募股权|股权投资管理|\bventures?\b|\bprivate equity\b', name, re.I):
        return 0
    if re.search('银行$|证券$|保险公司$|保险股份有限公司$', name):
        return 3
    if name in {'小米集团', '腾讯', '美的集团', '三七互娱', '阿里巴巴', '百度', '联想集团'} or '产业投资部' in name:
        return 1
    return 4


def remove_view_assets(html):
    """Refresh may start from a previously versioned Pages artifact."""
    return re.sub(
        r'<link rel="stylesheet" href="institution-views\.css(?:\?[^"]*)?">'
        r'|<script src="sector-filter\.js(?:\?[^"]*)?"></script>'
        r'|<script defer src="institution-views\.js(?:\?[^"]*)?"></script>', '', html)



# Reviewed pairs only. Never infer the fund manager, legal entity or currency from participations.
_REVIEWED_TYPES = {
    "0d9e5148a761b6ea37549fea": "大钲资本",
    "11803ebab5bcae355255f6fb": "架桥资本",
    "140aebdabeeedeaab8ceb3cb": "源来资本",
    "174a1184b67fad9cb2188d9e": "明势资本",
    "17d07f8ebafca1186a283b0c": "博将资本",
    "3916338e4aa5d765c3def3a8": "XVC",
    "576105744279244749060e11": "昆仲资本",
    "815c2bccec655a70126ba5ea": "清控银杏",
    "8207dd9372a25f550a396b4e": "小苗朗程",
    "8283128539d1c480254c2e1d": "方源资本",
    "84808b9bff4d568b196728a4": "青山资本",
    "89b881e2389839a223fa8e17": "齐济投资",
    "8a2f5c76294d40fc60d5aa2e": "华创资本",
    "8e80929e1d10c8c5b6f96f52": "和高资本",
    "a4b6d7e0ff0109829e759216": "险峰K2VC",
    "ba27d3364afe7038b6b1a50e": "DCM",
    "c843684f2e91548011b7b3df": "稼沃资本",
    "f7643abfb0849949a339ec38": "麦星投资",
    "04d75b5a24a2135f73b926f3": "中平资本",
    "0726856b5a1735a7a71cb53c": "倚锋资本",
    "0786efa2c6ef0698bd41f0cf": "金镒资本",
    "07b69335be22e74fe7024195": "容亿投资",
    "110279533133fe7cf28bede0": "海达投资",
    "11612b78ec6e882c6b12f5ea": "前海方舟",
    "139fd17e09dbd4526c1396cd": "华方资本",
    "16598b391ef47ad8454843fc": "道彤投资",
    "1733fc34758cfd252375b663": "昊辰资本",
    "19525bd58cc3ccf4f95dd7da": "Monolith砺思资本",
    "1c39879e1d137126648dcae1": "中信资本",
    "1d364d8cf735c4c39720df1e": "鼎兴量子",
    "1df038d1a81ee46bf3ab08e3": "华登国际",
    "1f276bc2cda560e81d975604": "力鼎资本",
    "238c53e8b011a6b354c906f2": "愉悦资本",
    "273f7e96a38ba1a6aecef4c5": "厦门联和资本",
    "28e989b015ba77e74a61cb3f": "高特佳投资",
    "2ce310403d988a06e43bb346": "丰年资本",
    "2fb42e2c484e67fdff4a37e7": "盈峰投资",
    "35801a80979064a06f715421": "湖南高新纵横",
    "388d6f5824f291f0835d4a30": "康桥资本",
    "393ce622e7529ca14b45e930": "真格基金",
    "3cd4cb75e65825eb4f933a1d": "天鹰资本",
    "3e1045e45318b2510c0b6be3": "加华资本",
    "444716e9d95569e742052821": "火山石投资",
    "48f2037825d7d9b63df68e69": "德弘资本",
    "4d7ea40ffb6e298cfc01caa9": "创钰投资",
    "4da7652166e793738a60ff2b": "盛世投资",
    "55905d3c223117bcce365318": "正海资本",
    "56048c66c343385614a9e72e": "普罗资本",
    "5e29ac33d8ca083e7b0c1c26": "清松资本",
    "65821ec371a6ce3491a79271": "渶策资本",
    "67718b075bf11566132e5b43": "山行资本",
    "6995dff9f8696540e3f012be": "中信聚信",
    "6d4a8d4324c5bf5a96239458": "磐霖资本",
    "6e54bf898aa11ebedb658cfb": "一村资本",
    "7009be07c3f26668411e3b64": "唐兴资本",
    "70f03fad7de1b63ca98d8ad0": "方正和生",
    "7205677965f0e2bd5f50de67": "中鑫资本",
    "74ab27f56df5039fa51c54d2": "陆石投资",
    "74d4ebde22209ab9ea9a3dca": "耀途资本",
    "75edc92afeebe251986b32eb": "春华资本",
    "7a11784ebbf613fa858a0229": "天堂硅谷",
    "7aceb2990533d86c1e1f3cca": "君桐资本",
    "7c573876bd0b924694331f60": "弘毅投资",
    "85f72f63ea55f26cf8429547": "德福资本",
    "893607ed747ca640e65fed9c": "元璟资本",
    "8e24fe81b8f34ea788276882": "穗开投资",
    "8f1568cb975630ceb000d74f": "沄柏资本",
    "8f4ce8f047838c5ab63c281d": "黑蚁资本",
    "94cbad07850720194aabaeb0": "十月资本",
    "962c54fa9f340bdf9c0317c3": "元禾厚望",
    "996ec89efb4f3b86661b2ee4": "海松资本",
    "9ccfd0c64c023d0fbede45e4": "联创资本",
    "9e524017da030dd26439449a": "阳光融汇资本",
    "9fe3921b7e38f7d5e711c3d1": "辰德资本",
    "a3cff4b75872ac935ca0b5a0": "华映资本",
    "a95568749a87d40a63ee9c5c": "德同资本",
    "adcfc3e97636c497e60a6078": "澳银资本",
    "afa27caa66410339edf3d0ae": "光速光合",
    "b4ed4fb886b2da2b0e847e5e": "鼎心资本",
    "b61f8e411e1046f4f7dddc44": "博华资本",
    "b643bbe33061f23f8bccd076": "松禾资本",
    "bbf771876cebeafbe65f18b7": "朝希资本",
    "be7405436bf182b95c9a58a9": "祥峰投资",
    "c24852f7e809877e050c60ba": "初心资本",
    "c2511b7a83b0c9b97e3ea10e": "云启资本",
    "c3c03ecfd7c2dfa70e36f210": "金鼎资本",
    "cb60f770acad8d83ef08e6e1": "杏泽资本",
    "cd803d3b5b2ea064e9e6d0b5": "软银中国资本",
    "d67cb1d95c595c19101e5db7": "CPE源峰",
    "d6a7b2291081b74af6f063bc": "清源投资",
    "d6e9c980e35a90b1fd8e2983": "源禾资本",
    "e11aaebdce45ef8876058a55": "临芯投资",
    "e9dff9e1dad7be2b5cf52a67": "复容投资",
    "ed52cf18a164301a1f99c284": "云九资本",
    "f064d5208896dcb7b1ce812a": "启承资本",
    "f2238b3d3222702289298a2b": "华平投资",
    "f6ace3401e96701c1656ee5b": "嘉御资本",
    "f8768d59807b9a0d28b9ba34": "丹麓资本",
    "f92a55a099e71928e1216fb5": "紫金港资本",
    "fd4ca04bafa4e178270ca0b4": "协立投资",
    "fd722dbd1c3c6bdfcf88893e": "远毅资本",
    "fff9550befc07ce8ea77cff1": "瑞力投资",
    "0482fa2007c43618640b26d7": "维梧资本",
    "11893ec526aad05bb6886ea2": "工银投资",
    "12cc8112747366510313a25a": "Granite Asia",
    "28457cd162edfd6741bab1e7": "夏尔巴投资",
    "293bfaa04324d0dfea4f6fe6": "华控基金",
    "2ecccaebd8c367c96b908881": "涌铧投资",
    "337f1b15a91543a55963e143": "纽尔利资本",
    "3733738bba8c82a6ab987bb5": "汉康资本",
    "461e7e3b0d355076a54b7e05": "嘉程资本",
    "4a9a272498b2c58d3f507de7": "博远资本",
    "5e48981cc142260776e55fc0": "上海国投先导",
    "7ac8122825de39c8ad5dc56b": "钟鼎资本",
    "8812695f0d28da1bb0387265": "源码资本",
    "9d5418671835a25f2b5928d0": "华业天成",
    "9fd9604543bb349e21addd83": "RA Capital Management",
    "be65a9426ffb8af59c142e8c": "信宸资本",
    "c9a3a13c9ba7dc7fe2edb1af": "恒旭资本",
    "d508ffff10a78296f7da1d73": "弘晖基金",
    "e51f25168efe68fc2d2123b4": "奥博资本",
    "fe7d89d6f14e846e9176364f": "五源资本"
}
_ADDITIONAL_SOURCES = {
    "嘉程资本": [
        [
            "vc",
            "嘉程资本官网 · 科技早期投资",
            "https://www.jiachengcap.com/p/about-us"
        ]
    ],
    "华业天成": [
        [
            "vc",
            "华业天成官网 · 创业投资与私募股权基金管理",
            "https://www.huacapital.com/news_detail_171.html"
        ],
        [
            "dual",
            "华业天成官网 · 人民币及美元基金",
            "https://huacapital.com/about.html"
        ]
    ],
    "夏尔巴投资": [
        [
            "vc",
            "横琴金融 · 夏尔巴投资私募管理人及股权投资案例",
            "https://www.hengqin.gov.cn/finance/institution/private-equity-companies/content/post_3608296.html"
        ]
    ],
    "工银投资": [
        [
            "financial",
            "工商银行 2025 年报 · 工银投资非银行金融机构牌照及债转股业务",
            "https://v.icbc.com.cn/userfiles/resources/icbcltd/download/2026/2025AnnualReportA.pdf#page=60"
        ]
    ],
    "纽尔利资本": [
        [
            "vc",
            "纽尔利资本官网 · 母基金、直投及私募股权二手份额投资",
            "https://www.nrl-capital.cn/d/about/company.htm"
        ]
    ],
    "Granite Asia": [
        [
            "vc",
            "Granite Asia 官网 · 私募股权投资策略",
            "https://www.graniteasia.com/news/psa-international-and-granite-asia-launch-us50-million-fund-to-scale-global-supply-chain-innovation"
        ]
    ],
    "RA Capital Management": [
        [
            "vc",
            "RA Capital 官网 · 医疗早期风险投资",
            "https://www.racap.com/healthcare"
        ]
    ]
}


def reviewed_sources(key, name):
    return _ADDITIONAL_SOURCES.get(name, ()) if _REVIEWED_TYPES.get(key) == name else ()


def confirmed_types(rows):
    from investor_directory import catalogue
    scoped = {k: [v['name']] for k, v in rows.items()
              if _REVIEWED_TYPES.get(k) == v['name'] and not v.get('redirect') and not v.get('evidenceOnly')}
    if not scoped:
        return {}
    lists = catalogue(scoped)
    sources = json.loads(Path('institution-sources.json').read_bytes())
    mapping = {'vc': 0, 'financial': 3}
    result = {}
    for key, (name,) in scoped.items():
        records = [*sources.get(name, ()), *lists.get(key, ()), *reviewed_sources(key, name)]
        tags = {tag for tag, _, _ in records if tag not in ('dual', 'rmb', 'usd')}
        if (len(tags) == 1 and tags <= mapping.keys()
                and all(title and url.startswith('https://') for _, title, url in records)):
            result[key] = mapping[next(iter(tags))]
    return result


def publish(out):
    records = out / 'records'
    managers = json.loads(Path('institution-fund-managers.json').read_text())
    brands = {v['brand'] for v in managers.values()}
    shards = {path: json.loads(path.read_text()) for path in sorted(records.glob('institution-??.json'))}
    rows = {key: row for shard in shards.values() for key, row in shard.items()
            if not (row.get('redirect') or row.get('evidenceOnly'))}
    # ICU provides Chinese transliteration on the Ubuntu publication runner.
    names = [row['name'] for row in rows.values()]
    roman = subprocess.run(['uconv', '-x', 'Han-Latin; Latin-ASCII; Upper'], input='\n'.join(n.replace('\n', ' ') for n in names),
                           text=True, capture_output=True, check=True).stdout.split('\n')
    assert len(names) == len(roman)
    verified_types = confirmed_types(rows)
    active_names = set(names)
    index = []
    directions = defaultdict(set)
    scope_codes = {}
    for (key, row), spelling in zip(rows.items(), roman):
        name = row['name']
        events = row['events']
        cases = [e for e in events if e[3] not in EXCLUDED_STAGES]
        companies = {e[7]:e for e in reversed(cases)}
        sectors = Counter(e[5] for e in companies.values() if e[5] and e[5]!='待归类')
        reviewed = REVIEWED_ALIASES.get(name, {})
        aliases = set(row.get('aliases', ())) | (set(reviewed.get('aliases', ())) - active_names)
        for fund in row.get('fundDisclosures', []):
            if fund['fundId'] == key:
                source = fund['source']
                aliases.update(source.get('aliases', []))
                if current_name := source.get('currentRegisteredName'):
                    aliases.add(current_name)
        initial = re.search('[A-Z0-9]', spelling)
        letter = initial[0] if initial and initial[0].isalpha() else '#'
        filters = sorted({(e[5], e[6] or '', tuple(e[8])) for e in cases})
        for sector, sub, branches in filters:
            directions[sector]
            if sub:
                directions[sector].add(sub)
            directions[sector].update(BRANCHES[branch] for branch in branches)
        label = category(name, brands, row | {'id': key})
        aliases = sorted(aliases - {name})
        if label == 4:
            label = verified_types.get(key, label)
        row['directoryType'] = TYPES[label]
        row['aliases'] = aliases
        row['aliasSource'] = reviewed.get('source', '')
        codes = [scope_codes.setdefault(scope, len(scope_codes)) for scope in filters]
        index.append([name,key,label,letter,aliases,len(companies),'、'.join(s for s,_ in sectors.most_common(2)),codes])
    for path, shard in shards.items():
        path.write_text(json.dumps(shard, ensure_ascii=False, separators=(',', ':')))
    index.sort(key=lambda r:(r[2],r[3],r[0]))
    (records/'institution-directory.json').write_text(json.dumps({'types':TYPES,'rows':index,
        'scopePaths': list(scope_codes),
        'directions':{sector: sorted(values) for sector, values in directions.items()}},ensure_ascii=False,separators=(',',':')))
    for asset in ('institution-views.js','institution-views.css'):
        shutil.copyfile(asset,out/asset)
    revision = sha256(Path('institution-views.js').read_bytes()).hexdigest()[:12]
    for filename, mode in [('institutions.html','directory'),('institution.html','profile')]:
        path=out/filename
        html=path.read_text()
        default=re.search('data-default="([^"]*)"',html)
        body='<main id="inst-app" data-mode="'+mode+'" data-default="'+(default[1] if default else '')+'"><p>正在读取机构资料…</p></main>'
        html=re.sub(r'<main\b.*?</main>',lambda _: body,html,count=1,flags=re.S)
        html=html.replace('<script src="within-page.js"></script>', '')
        html=remove_view_assets(html)
        html=html.replace('</html>','<link rel="stylesheet" href="institution-views.css"><script src="sector-filter.js?v=1"></script><script defer src="institution-views.js?v='+revision+'"></script></html>')
        path.write_text(html)
