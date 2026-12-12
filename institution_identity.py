"""Resolve disclosed participants without inferring legal or fund identity from name similarity."""

from dataclasses import dataclass
import re

# The brand explicitly identifies itself as 高瓴创投（GL Ventures） in its recruitment
# material published by Xidian University. Hillhouse funds and managers keep their own IDs.
REVIEWED_ALIASES = {
    '中央企业乡村产业投资基金股份有限公司': {
        'aliases': ('中央企业贫困地区产业投资基金股份有限公司',),
        'source': 'https://static.cninfo.com.cn/finalpage/2021-07-29/1210591189.PDF#page=29',
    },
    '杭州阿米巴晖瀚创业投资合伙企业（有限合伙）': {
        'aliases': ('苏州威马投资管理合伙企业（普通合伙）',),
        'source': 'https://statichk.iqdii.com/stockdata/notice/newprospectus/sehk22060100033_c.pdf#page=154',
    },
    '每日互动': {
        'aliases': ('每日互动股份有限公司', '浙江每日互动网络科技股份有限公司', '浙江每日互动网络科技有限公司'),
        'source': 'https://static.cninfo.com.cn/finalpage/2026-04-29/1225238403.PDF#page=3',
    },
    '宁波华强睿哲投资合伙企业（有限合伙）': {
        'aliases': ('宁波华强睿哲创业投资合伙企业（有限合伙）',),
        'source': 'https://disc.static.szse.cn/download/disc/disk03/finalpage/2025-09-27/c4ab61fe-80a2-458d-b4e0-83905468c662.pdf#page=46',
    },
    '宁波华强睿富投资管理合伙企业（有限合伙）': {
        'aliases': ('宁波华强睿富创业投资合伙企业（有限合伙）',),
        'source': 'https://reportdocs.static.szse.cn/UpFiles/rasinfodisc1/202212/RAS_202212_000184E22519A93FE157774D6827C03F.pdf#page=167',
    },
    '常高新金隆控股（集团）有限公司': {
        'aliases': ('常高新金隆控股', '常高新金隆控股有限公司', '常金控'),
        'source': 'https://static.sse.com.cn/bond/bridge2/disclosure/announcement/c/202503/e68e60_20250321_6OFO.pdf#page=32',
    },
    '上海村华中景投资合伙企业（有限合伙）': {
        'aliases': ('村华中景',),
        'source': 'https://10585731.s21i.faiusr.com/61/ABUIABA9GAAggaTDiAYowL2i1QI.pdf#page=18',
    },
    '高瓴创投': {
        'aliases': ('GL Ventures', '高瓴创投（GL Ventures）', '高瓴创投(GL Ventures)'),
        'source': 'https://job.xidian.edu.cn/company/view/id/816512',
    },
    '南京精智达清源创业投资合伙企业（有限合伙）': {
        'aliases': ('南京精智达清源投资基金',),
        'source': 'https://static.cninfo.com.cn/finalpage/2026-07-18/1225430330.PDF#page=2',
    },
    '厦门联和三期集成电路产业股权投资基金合伙企业（有限合伙）': {
        'aliases': ('联和三期基金',),
        'source': 'https://lanhor.com/news/217.html',
    },
    '深创投': {
        'aliases': ('深圳市创新投资集团有限公司', 'SCGC'),
        'source': 'https://www.szvc.com.cn/',
    },
    'IDG资本': {
        'aliases': ('IDG Capital',),
        'source': 'https://www.idgcapital.com/',
    },
    '毅达资本': {
        'aliases': ('Addor Capital',),
        'source': 'https://www.addorcapital.com/',
    },
    '红杉中国': {
        'aliases': ('HongShan',),
        'source': 'https://www.hongshan.com/',
    },
    '道禾元启': {
        'aliases': ('道禾长期旗下道禾元启',),
        'source': 'https://news.pedaily.cn/202610/569884.shtml',
    },
    'Prosperity7Ventures': {
        'aliases': ('Prosperity7', 'Prosperity7 Ventures'),
        'source': 'https://www.aramco.com/en/news-media/news/2022/aramco-announces-prosperity7-ventures',
    },
    'Sea Limited': {
        'aliases': ('SeaLimited',),
        'source': 'https://www.noematrix.ai/news/Noematrix-A%20series%202026',
    },
    '璞跃中国': {
        'aliases': ('PlugandPlayChina', 'Plug and Play China', '璞跃中国（Plug and Play China）'),
        'source': 'https://www.noematrix.ai/news/noematrix_pre-a%2B',
    },
    '无限基金SEE Fund': {
        'aliases': ('SEEFund无限基金',),
        'source': 'https://www.noematrix.ai/news/noematrix_pre-a',
    },
    '上海交通大学AI未来基金（创业基金）': {
        'aliases': ('上海交通大学AI未来基金创业基金',),
        'source': 'https://www.noematrix.ai/news/Noematrix-A%2B%2B',
    },
    '清流资本': {
        'aliases': ('Crystal Stream Capital',),
        'source': 'https://www.crystalstreamcap.com/',
    },
}
REVIEWED_FUND_SHORT_NAMES = {'南京精智达清源投资基金', '联和三期基金'}
ALIAS_TO_NAME = {alias.casefold(): name
                 for name, entry in REVIEWED_ALIASES.items() for alias in entry['aliases']}
ROLES = r'老股东(?:继续|持续)?(?:跟投|追投|追加投资)?|投资方|财务顾问|独家财务顾问|出让方|卖方|独家领投|共同领投|联合领投|领投|跟投|参投|参与投资|追加投资|追加|追投|续投'
ROLE_SUFFIX = re.compile(r'\s*[（(]\s*(' + ROLES + r')\s*[）)]$')
# Match only a complete trailing role. A registered name may itself contain 跟投.
NEWS_ROLE = re.compile(
    r'^(?P<name>[\w·.& \-]{2,90}?)\s*[:：]?\s*'
    r'(?P<role>独家领投|共同领投|联合领投|战略领投|领投|跟投|参投|追投|续投|共同参与|战略参与|参与)$')
NEWS_NOTE = re.compile(r'[（(](参与|公司声明联合领投|公司声明跟投|首批领投|新领投|最终交割领投|股权联合领投)[）)]$')
UNRESOLVED_NEWS = re.compile(
    r'未列单一领投|原发未指定领投|正文未明确领投角色|领跟投角色未披露|市场化头部机构|'
    r'原投资人领投（未列名单）|近\d+家未具名机构跟投|另有具名机构从业者以个人身份参与')
ROLE_PREFIX = re.compile(r'^(' + ROLES + r')\s*[:：]\s*')
UNNAMED = re.compile(
    r'^(?:(?:部分|其他|原有|原|老|既有|现有|未披露|未具名|某|数家|多家|多位|若干)*'
    r'(?:投资机构|产业投资方|产业资本|投资人|投资方|机构投资者|股东|财务投资者|机构|资方|个人投资者|个人|战略投资者)'
    r'(?:共同|继续|联合)?(?:' + ROLES + r'|参与|增资)?|未披露|未公开|未具名|未透露|不详|暂无|未知)$'
)


@dataclass(frozen=True)
class Participant:
    name: str | None
    raw_name: str
    roles: tuple[str, ...]
    status: str


def public_participant(item, protected_names=()):
    # Publication cleanup must not change ingestion, transaction matching or frozen batch checks.
    return participant(item, protected_names, parse_news=True)


def participant(item, protected_names=(), *, parse_news=False):
    raw = (item.get('name') if isinstance(item, dict) else item) or ''
    if not isinstance(raw, str):
        return Participant(None, '', (), '未识别')
    name = raw.strip()
    explicit_role = item.get('role') if isinstance(item, dict) else None
    roles = [explicit_role.strip()] if isinstance(explicit_role, str) and explicit_role.strip() else []
    for pattern in ((ROLE_PREFIX, ROLE_SUFFIX) if name not in protected_names else ()):
        if match := pattern.search(name):
            roles.append(match.group(1))
            name = pattern.sub('', name).strip()
    if parse_news and name not in protected_names:
        if UNRESOLVED_NEWS.fullmatch(name):
            return Participant(None, raw, tuple(roles), '未具名')
        note = NEWS_NOTE.search(name)
        bare = NEWS_ROLE.fullmatch(name)
        if note or bare:
            stem = (name[:note.start()] if note else bare['name']).strip()
            if re.search(r'老股东|机构$|投资方$|继续$|共同$|联合$|以及|领投|跟投|等$|未具名|未指定|旗下|及账户|管理的|未披露|未明确', stem):
                return Participant(None, raw, tuple(roles), '身份待核')
            roles.append((note[1] if note else bare['role']).removeprefix('公司声明'))
            name = stem
    role_only = re.fullmatch(r'(' + ROLES + r')(?:身份未披露|未披露|见公司原稿)?[）)]?', name)
    if not name or role_only or UNNAMED.fullmatch(name) or name in {'创始团队', '管理团队'}:
        if role_only:
            roles.append(role_only.group(1))
        if not roles and (match := re.search(r'(' + ROLES + r')$', name)):
            roles.append(match.group())
        return Participant(None, raw, tuple(dict.fromkeys(roles)), '未具名')
    if re.match(r'^(?:老股东|原股东|现有股东|未具名|某(?:具身智能领域|头部|知名|产业|战略|财务|大型|国内|海外))', name):
        return Participant(None, raw, tuple(dict.fromkeys(roles)), '身份待核')
    if re.search(r'[；;]', name):
        return Participant(None, raw, tuple(dict.fromkeys(roles)), '身份待核')
    if name not in protected_names or name in REVIEWED_FUND_SHORT_NAMES:
        name = ALIAS_TO_NAME.get(name.casefold(), name)
    non_investor = any(re.search(r'财务顾问|融资顾问|财顾|出让方|卖方|^FA$', role, re.I) for role in roles)
    return Participant(name, raw, tuple(dict.fromkeys(roles)), '非投资参与方' if non_investor else '具名')
