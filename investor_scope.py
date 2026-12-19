"""Reading filters. Never rewrite published legal identities, evidence or the financing ledger."""
import json
import re


# Keep non-funding disclosures on the original timeline and out of investment counts.
OUT_OF_FINANCING = frozenset({
    '股权转让', '介绍上市', '拟增资', '股改折股', '资产作价',
    '多轮汇总', '母公司上市', '架构调整', '持股披露',
})


# The exact same predicates are emitted to search, profiles, company history and the FA tool.
# A role is only meaningful for one event. Do not create a cross-company investor from it.
ROLE = re.compile(
    r'^(?:(?:公司|本公司|在册|在职|内部|部分|核心|全体|现有|现任|原有|其他|新增|外部|普通|主要|原|老|新)*'
    r'(?:员工|职工|职工持股会|员工持股(?:计划|平台)?|股东|高管|董监高|董事|监事|管理层|管理团队|创始团队|'
    r'核心人员|核心技术人员|实际控制人|控股股东|自然人(?:投资者|股东)?|个人(?:投资人|投资者|投资)?|'
    r'投资者|投资人|投资方|天使投资人|天使投资者|机构投资者|机构股东|战略投资者|做市商)'
    r'(?:及(?:员工|个人投资者|核心员工))?(?:[0-9]+[人名家])?|在册|不公开的投资者|未公开|未具名|未披露|'
    r'未披露投资方|投资方未披露|知名投资人|地方国资|央企国资|匿名投资人|其他投资机构|其他投资者|'
    r'(?:某|知名|头部|一家|多家|若干|数家|多位|多名|未具名)[^（）()]{0,20}'
    r'(?:机构|投资者|投资人|基金|投资方|资本|大厂|产业方|企业|公司|国资|央企|股东|团队|家族办公室))$'
)
PLACEMENT = re.compile(r'定向增发|定向发行|定增')
GUIDANCE = re.compile(r'引导基金|政府母基金|政府投资基金|政府投资引导')
INDUSTRY_GUIDANCE = re.compile(r'产业(?:投资|发展|创业投资|转型升级|专项|升级)?引导基金')
FUND_OPERATOR = re.compile(r'引导基金(?:投资)?管理|政府投资基金管理|引导基金.+管理中心')


def role_only(name):
    return bool(ROLE.fullmatch(name.strip()))


def placement(stage):
    return bool(PLACEMENT.search(stage or ''))


def event_group(stage):
    if placement(stage):
        return '1'
    return 's' if stage=='员工持股增资' else '0'


def scope_script(slices=None):
    tests = []
    for name, pattern in [('isInvestorRole', ROLE), ('isPlacement', PLACEMENT)]:
        pattern_js = json.dumps(pattern.pattern, ensure_ascii=False)
        tests.append('globalThis.' + name + '=((p)=>s=>p.test((s||"").trim()))(RegExp(' + pattern_js + '));')
    if slices:
        value=json.dumps(slices,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
        tests.append('globalThis.archiveSlices='+value+';')
    return '<script>' + ''.join(tests) + '</script>'


def policy_tag(name, kind):
    if not (kind == 2 or GUIDANCE.search(name)):
        return ''
    if FUND_OPERATOR.search(name):
        return ''
    if INDUSTRY_GUIDANCE.search(name):
        return '产业引导基金'
    if '引导' in name:
        return '引导基金'
    if '政府母基金' in name:
        return '政府母基金'
    return '政府投资基金'


def search_slices(records):
    """Publish narrow, ordered subsets for direct links without changing the master or annual files."""
    from hashlib import sha256
    import unicodedata

    def load(key):
        return json.loads((records/(key+'.json')).read_bytes())

    def normalize(name):
        return re.sub(r'\s+', '', unicodedata.normalize('NFKC', name)).lower()

    meta = load('manifest')
    aliases = meta.get('institutionAliases', {})
    terms = sorted({normalize(name) for name, *_ in load('institution-directory')['rows'] if role_only(name)})
    pattern = re.compile('|'.join(map(re.escape, terms))) if terms else None
    flags = {}
    placements, roles = [], []
    for year in meta['years']:
        for row in load('search-'+str(year)):
            if placement(row[5]):
                placements.append(row)
            # Querying a role may also find a named plan or an alias containing that word.
            # Keep every potential hit, then run the original filters on these rows.
            for name in row[7]:
                if name not in flags:
                    flags[name] = pattern and any(pattern.search(normalize(n))
                                                  for n in [name, *aliases.get(name, [])])
                if flags[name]:
                    roles.append(row)
                    break
    versions = {}
    for tag, rows in [('placements', placements), ('roles', roles)]:
        body = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()
        (records/('archive-'+tag+'.json')).write_bytes(body)
        versions[tag] = sha256(body).hexdigest()[:12]
    return dict(versions=versions, terms=terms)
