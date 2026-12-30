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
