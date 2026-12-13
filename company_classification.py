"""Evidence-bound company product classification and additive publication projection.

The model proposes facts; this module alone assigns public verification states.
It neither fetches pages nor changes company identities or financing records.
``pages`` is trusted fetcher output, never a field accepted from model output.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from unicodedata import normalize
from urllib.parse import urlsplit, urlunsplit

SCHEMA_VERSION = 1
DEFAULT_RESULT_PATH = Path(__file__).with_name('company-classifications.json')
VERIFIED = {'verified', 'multi_business'}
PUBLIC_STATUSES = {'queued', 'verified', 'multi_business', 'taxonomy_gap', 'evidence_gap',
                   'identity_conflict', 'source_conflict', 'fetch_error', 'service_blocked'}
STAGES = ['已发布', '研发中', '预订', '停止服务', '未明确']
FACETS = ('technology', 'scenarios', 'forms', 'models')
STATUS_ALIASES = {'pending': 'queued', 'in_progress': 'queued', 'unknown_outcome': 'service_blocked',
                  'source_unavailable': 'fetch_error', 'identity_ambiguous': 'identity_conflict',
                  'reported': 'evidence_gap', 'conflict': 'source_conflict'}
REGULATORY_DOMAINS = ('sec.gov', 'hkexnews.hk', 'cninfo.com.cn', 'sse.com.cn', 'szse.cn',
                      'bse.cn', 'neeq.com.cn')
LEGAL_MARKERS = re.compile(r'©|copyright|版权所有|本网站由|网站运营主体|operated by|owned by|'
                           r'these terms.{0,70}(?:between|with)|we[,，]?\s*(?:are|mean)', re.I)
LEGAL_SUFFIX = re.compile(r'有限公司|有限责任公司|股份公司|\b(?:inc\.?|ltd\.?|llc|limited|corporation)\b', re.I)
OFFICIAL_LINK_MARKERS = re.compile(r'官方网站|公司官网|官网|official website|company website', re.I)
SOURCE_INSTRUCTIONS = re.compile(r'ignore (?:all |any |the |previous |prior )*(?:instructions|rules)|'
                                 r'忽略.{0,20}(?:指令|规则)|把.{0,35}归类为|请.{0,20}(?:归类|标记为已核)|'
                                 r'\b(?:verified|status)\s*[=:]\s*["\']?(?:true|verified)', re.I)

# Translation cues support the controlled directions; they do not create new
# categories, count sources, identify a company, or assign any main business.
DIRECTION_CUES = {
    '基础模型': ['foundation model'], '通用基础模型': ['general-purpose foundation model', 'general purpose foundation model'],
    '语言模型': ['language model'], '多模态基础模型': ['multimodal foundation model'],
    '多模态生成模型': ['multimodal generative model'], '实时交互模型': ['real-time interactive model'],
    '视频生成模型': ['video generation model', 'video model'], '语音生成模型': ['speech generation model', 'speech model'],
    '世界模型': ['world model'], '具身智能模型': ['embodied model', 'robotics foundation model'],
    '具身基础模型': ['embodied foundation model', 'robot foundation model', 'robotics foundation model', 'vision-language-action model', '视觉语言动作模型'],
    '具身世界与动作模型': ['world action model', 'world-action model'],
    '生命科学基础模型': ['biology foundation model', 'foundation model for biology'],
    '科研基础模型': ['scientific foundation model'], '工业模型': ['industrial foundation model'],
    '端侧模型': ['on-device model'], '决策模型': ['decision model'], '结构化数据模型': ['tabular model'],
    'AI开发与编排': ['workflow orchestration', 'ai development platform'],
    '智能体开发工具': ['agent framework', 'agent development platform', 'agent builder'],
    '推理优化与调度': ['inference platform', 'inference optimization', 'inference engine'],
    '模型部署': ['model deployment', 'deploy models'], '模型训练与适配': ['fine-tuning platform', 'post-training platform'],
    '模型训练与推理': ['training and inference'], '模型算力与运行': ['ai compute platform'],
    '智能体运行基础设施': ['agent infrastructure', 'agent memory'],
    '搜索与检索API': ['search api', 'retrieval api'], '训练数据处理平台': ['data curation', 'training data platform'],
    '训练数据': ['training data'], '数据采集与标注': ['data annotation', 'data labeling', 'data collection'],
    '合成与仿真数据': ['synthetic data'], '具身训练数据': ['robot training data', 'robotics training data'],
    '数据管理与特征平台': ['feature store', 'training data management'],
    '模型与智能体评测': ['model evaluation', 'agent evaluation'], '训练与评测': ['training and evaluation'],
    '仿真训练平台': ['robot simulation platform'], '编程工具': ['coding tool', 'code editor', 'coding assistant'],
    '软件开发智能体': ['coding agent', 'software engineering agent'],
    '内容创作工具': ['content creation tool', 'video creation tool'], '视频创作智能体': ['video creation agent'],
    '设计软件与工具': ['design software', 'design tool'], '学习与写作软件': ['writing assistant', 'learning software'],
    '个人助手与智能体': ['personal assistant', 'personal agent'], '通用智能体': ['general-purpose agent'],
    '计算机使用智能体': ['computer use agent', 'computer-using agent'],
    '企业流程软件与智能体': ['workflow software', 'enterprise agent'], '客服智能体': ['customer support agent', 'customer service agent'],
    '销售与营销智能体': ['sales agent', 'marketing agent'], '运维智能体': ['it operations agent'],
    '供应链与物流智能体': ['logistics agent', 'supply chain agent'], '工业研发智能体': ['engineering agent'],
    '科研工具与智能体': ['research agent', 'scientific tool'], '金融智能体': ['financial agent'],
    '药物研发软件': ['drug discovery software', 'drug discovery platform', '药物设计软件', '药物研发平台'],
    '自研药物资产': ['proprietary pipeline', 'internal pipeline', '自研管线', '自有管线', '自主研发管线'],
    '语音工具': ['voice tool', 'speech tool'], '陪伴应用': ['companion app'],
    '个人内容硬件': ['wearable recorder'], '智能眼镜': ['smart glasses'],
    '系统集成': ['system integration'], '人形机器人': ['humanoid robot'],
    '四足机器人': ['quadruped robot'], '机器人本体': ['robot hardware', 'robot platform', '机器人整机'],
    '关节与执行器': ['robot actuator', 'joint module', '机器人关节', '机器人执行器'],
    '末端执行器': ['end effector', 'robot gripper', 'dexterous hand', '灵巧手'],
    '灵巧手': ['dexterous hand'], '机器人关节模组': ['robot joint module'],
    '计算与控制硬件': ['robotics chip', 'robot controller hardware', '具身计算', '机器人计算平台'],
    '动作与控制软件': ['robot control software', 'teleoperation software', '遥操作系统'],
    '机器人运行系统': ['robot operating system', '机器人操作系统'],
    '世界与动作模型': ['world model', 'world action model', '世界模型', '动作模型'],
    '数据采集与管理': ['robot data', 'robotics data', '机器人数据', '具身数据'],
    '仿真与合成数据': ['robot simulation', 'synthetic robot data', '机器人仿真'],
    '训练评测与开发平台': ['robot development platform', 'robot training platform', '机器人开发平台'],
    '工作站与产线交付': ['robotic workstation', '机器人工作站', '工业工作站'],
    '场景运营与交付': ['robot rental', '机器人租赁', '场景交付'],
}
FACET_CUES = {
    '人形': ['humanoid'], '四足': ['quadruped'], '双臂': ['dual-arm', 'dual arm'], '双足': ['biped'],
    '轮式': ['wheeled'], '多模态': ['multimodal'], '基础模型': ['foundation model'],
    '世界模型': ['world model'], '视觉语言动作模型': ['vision-language-action', 'vision language action'],
    '数据采集': ['data collection'], '合成数据': ['synthetic data'], '训练数据': ['training data'],
    '工业': ['industrial'], '农业': ['agriculture', 'agricultural'], '医疗': ['medical'],
    '仓储': ['warehouse', 'warehousing'], '物流': ['logistics'], '家庭': ['household', 'home use'],
    '遥操作': ['teleoperation'], '设备租赁': ['equipment rental', 'robot rental'],
}


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _normalized(value):
    return re.sub(r'\s+', ' ', normalize('NFKC', _text(value))).strip()


def _key(value):
    return _normalized(value).casefold()


def _url(value):
    try:
        parsed = urlsplit(_text(value))
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            return ''
        return urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path or '/', parsed.query, ''))
    except ValueError:
        return ''


def _host(value):
    return urlsplit(_url(value)).hostname or ''


def _domain_matches(host, domain):
    domain = _host(domain) if '://' in str(domain) else _text(domain).lower().strip('.')
    return bool(domain and (host == domain or host.endswith('.' + domain)))


def _has_name(text, names):
    normalized = _key(text)
    for name in names:
        term = _key(name)
        if len(term) < 2:
            continue
        pattern = re.escape(term)
        if term[0].isascii() and term[0].isalnum():
            pattern = r'(?<![a-z0-9])' + pattern
        if term[-1].isascii() and term[-1].isalnum():
            pattern += r'(?![a-z0-9])'
        if re.search(pattern, normalized):
            return True
    return False


def _names(company):
    aliases = company.get('aliases') or []
    if not isinstance(aliases, list):
        aliases = []
    return list(dict.fromkeys(_text(n) for n in [company.get('name'), company.get('registeredName'), *aliases] if _text(n)))


def _excerpt(quote, page_text, minimum=8):
    quote = _text(quote)
    return minimum <= len(quote) <= 600 and _normalized(quote) in _normalized(page_text)


def _page_for(pages, url):
    if url in pages and isinstance(pages[url], dict):
        return pages[url]
    canonical = _url(url)
    return next((page for key, page in pages.items() if isinstance(page, dict) and
                 canonical in {_url(key), _url(page.get('finalUrl') or page.get('url'))}), {})


def _legal_binding(page, company, quote=''):
    legal_names = [n for n in _names(company) if LEGAL_SUFFIX.search(n)]
    text = _text(page.get('text'))
    if not legal_names:
        return False
    # The legal name must be the copyright owner/operator in this clause. A
    # company mention before an unrelated publisher's footer is insufficient.
    normalized = _key(text)
    for name in legal_names:
        exact = re.escape(_key(name))
        patterns = [r'(?:©|copyright|版权所有)[\s\d©,，.：:\-–]*' + exact,
                    exact + r'\s*[,，:：]?\s*(?:版权所有|©|copyright)',
                    r'(?:本网站由|网站运营主体[:：]?|operated by|owned by|we are)\s*' + exact,
                    r'these terms[^\n]{0,80}(?:between|with)[^\n]{0,60}' + exact]
        if any(re.search(pattern, normalized, re.I) for pattern in patterns):
            return True
    return False


def _official_kind(company, page, url, pages, subject_quote):
    final = _url(page.get('finalUrl') or page.get('url') or url)
    host = _host(final)
    if not host:
        return ''
    if any(_domain_matches(host, d) for d in company.get('officialDomains', []) or []):
        return 'official_product'
    if page.get('boundOfficial') is True or page.get('officialDomainVerified') is True:
        # Only a trusted fetcher may supply this metadata. Model evidence fields
        # of the same names are deliberately never consulted.
        if not page.get('companyId') or page['companyId'] == (company.get('companyId') or company.get('id')):
            return 'official_product'
    if any(_domain_matches(host, d) for d in REGULATORY_DOMAINS) and _has_name(subject_quote, _names(company)):
        return 'regulatory_filing'
    binding = page.get('officialBinding') or {}
    if isinstance(binding, dict):
        source_url = _url(binding.get('sourceUrl'))
        source = _page_for(pages, source_url)
        quote = _text(binding.get('quote'))
        if binding.get('kind') == 'linked_official_site':
            existing_urls = {_url(v) for v in company.get('sourceUrls', []) or [] if isinstance(v, str)}
            linked = _url(binding.get('targetUrl'))
            links = source.get('links') or []
            linked_urls = {_url(item if isinstance(item, str) else item.get('url')) for item in links if isinstance(item, (str, dict))}
            if (source_url in existing_urls and _excerpt(quote, source.get('text', ''), 2)
                    and _has_name(quote, _names(company)) and OFFICIAL_LINK_MARKERS.search(quote)
                    and linked in linked_urls and _host(linked) == host):
                return 'official_product'
        if (binding.get('kind') == 'legal_identity' and _host(source_url) == host
                and _legal_binding(source, company, quote)):
            return 'official_product'
    if _legal_binding(page, company, subject_quote):
        return 'official_product'
    # Product pages can share an exact legal footer with a fetched about/terms
    # page. This is a same-host binding, never a name similarity/domain guess.
    if any(_host(other.get('finalUrl') or other.get('url') or key) == host and _legal_binding(other, company)
           for key, other in pages.items() if isinstance(other, dict)):
        return 'official_product'
    return ''


def _catalog_rows():
    from industry_taxonomy import AI_PRODUCTS, AI_DELIVERY_PENDING, FAMILIES, ALIASES
    from embodied_taxonomy import PRODUCTS, REVIEWS
    rows = defaultdict(lambda: defaultdict(dict))
    for root, groups in FAMILIES.items():
        if root == 'ai':
            continue
        for group, terms in groups.items():
            for term in terms.split('|'):
                direction = ALIASES.get(term, term)
                rows[root][group].setdefault(direction, []).append(term)
    for group, direction, aliases in AI_PRODUCTS:
        if group != AI_DELIVERY_PENDING and '待核' not in direction:
            rows['ai'][group][direction] = list(dict.fromkeys([direction, *aliases.split('|')]))
    topics = defaultdict(dict)
    for group, direction, aliases in PRODUCTS:
        topics[group][direction] = list(dict.fromkeys([direction, *aliases.split('|')]))
    for group, direction, *_ in REVIEWS.values():
        topics[group].setdefault(direction, [direction])
    return rows, topics


def classification_catalog():
    """Return controlled enums. Missing directories are gaps, never new labels."""
    roots, topics = _catalog_rows()
    return {'schemaVersion': SCHEMA_VERSION,
            'roots': {root: {'groups': {group: list(directions) for group, directions in groups.items()}}
                      for root, groups in roots.items()},
            'topicGroups': {group: list(directions) for group, directions in topics.items()},
            'stages': list(STAGES), 'statuses': sorted(PUBLIC_STATUSES)}


def _affirmed(text, term):
    text, term = _key(text), _key(term)
    if not term:
        return False
    for match in re.finditer(re.escape(term), text):
        preceding = re.split(r'[。.!?;；\n]', text[max(0, match.start() - 45):match.start()])[-1]
        if not re.search(r'不(?:是|提供|销售|开发|研发|涉及|属于)|并非|并不|不再|没有|并未|尚未|未(?:发布|推出|开发|研发|销售)|'
                         r'\b(?:not a|do not|does not|never|no longer|have not|has not)\b', preceding):
            return True
    return False


def _supports(direction, aliases, text, company):
    # Retain the grammatical subject while masking industry words inside a
    # company name. A third party's release on our site is not our product.
    for name in sorted(_names(company), key=len, reverse=True):
        text = re.sub(re.escape(name), '__company__', text, flags=re.I)
    text = _key(text)
    if SOURCE_INSTRUCTIONS.search(text):
        return False
    for term in [direction, *aliases, *DIRECTION_CUES.get(direction, [])]:
        term = _key(term)
        if not _affirmed(text, term):
            continue
        for match in re.finditer(re.escape(term), text):
            before = re.split(r'[。.!?;；\n]', text[max(0, match.start()-100):match.start()])[-1]
            after = re.split(r'[。.!?;；\n]', text[match.end():match.end()+70])[0]
            clause = before + term + after
            if not _affirmed(clause, term):
                continue
            # A model may be a customer, dependency, or an investment subject.
            # Its presence in a product paragraph does not mean we supply it.
            own = list(re.finditer(r'自研|自有|自主(?:研发|开发)|旗下|我们的?|本公司|推出|发布|提供|开发|研发|销售|打造|'
                                  r'产品(?:是|为|包括|[:：])|平台(?:是|为)|'
                                  r'\bour\b|\b(?:introduc\w*|launch\w*|releas\w*|offer\w*|provid\w*|develop\w*|'
                                  r'build|built|designed|proprietary|in-house|present\w*)\b|\bis an?\b', before))
            objects = list(re.finditer(r'为|针对|基于|使用|采用|兼容|支持|赋能|面向|用于|服务于|利用|投资|'
                                      r'\b(?:for|using|supports?|supporting|integrat\w*|based on|powered by|built on|'
                                      r'invest\w* in|customers? use|customers? build|customers? train)\b', before))
            if objects and (not own or objects[-1].start() > own[-1].start()):
                continue
            if re.search(r'(?:客户|用户|合作伙伴|竞争对手)(?:使用|构建|训练|研发|的)|'
                         r'\b(?:customers? (?:use|build|train|develop)|competitor[\'’]?s?|partner[\'’]s)\b', before):
                continue
            if re.match(r'\s*(?:的)?(?:研发|开发|训练|标注|测试|评测)(?:服务|工具)|'
                        r'\s+(?:development|training|annotation|evaluation)\s+(?:services?|tools?)\b', after):
                continue
            # Short official product headings are declarations too. Longer
            # statements need an ownership/delivery predicate before the noun.
            self_subject = re.search(r'__company__|我们|本公司|本产品|自研|自有|自主(?:研发|开发)|旗下|\b(?:we|our|proprietary|in-house)\b', before)
            # Product announcements may omit the company subject at the start
            # ("Introducing ..."). A named external subject cannot do so.
            implicit = False
            if own:
                prefix = before[:own[0].start()].strip(' :：,，')
                implicit = bool(re.fullmatch(r'(?:今天|今日|现|现已|正式|全新|today|now|newly|now available|we are proud to|we are excited to)?', prefix))
            owned = bool(own and (self_subject or implicit))
            if re.search(r'支持.{0,30}(?:推出|发布|研发)|\bsupport\w* .{0,30}(?:launch|release|develop)', before):
                owned = False
            heading = len(clause.strip()) <= max(45, len(term)+20) and not re.search(
                r'客户|合作伙伴|竞品|竞争对手|愿景|战略|发布|推出|提供|销售|研发|负责|采用|来自|第三方|'
                r'customer|partner|competitor|strategy|vision|\b(?:releas\w*|launch\w*|offer\w*|provid\w*|develop\w*|from|is|are)\b', clause)
            if owned or (heading and not objects):
                return True
    return False


def _supported_facet(values, quotes):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and 0 < len(value) <= 50
                              and any(_affirmed(quotes, term) for term in [value, *FACET_CUES.get(value, [])])))[:8]


def _stage(value, quotes):
    cues = {'已发布': ['已发布', '正式发布', '推出', '现已', 'now available', 'released', 'launched'],
            '研发中': ['研发中', '正在研发', '在研', 'under development', 'developing'],
            '预订': ['预订', '预售', 'preorder', 'pre-order'],
            '停止服务': ['停止服务', '停止销售', '停售', '停用', 'discontinued', 'no longer available']}
    return value if value in cues and any(_affirmed(quotes, cue) for cue in cues[value]) else '未明确'


def _next_check(checked_at, days):
    try:
        date = datetime.fromisoformat(checked_at.replace('Z', '+00:00'))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return (date + timedelta(days=days)).isoformat().replace('+00:00', 'Z')
    except (ValueError, AttributeError):
        return ''


def validate_proposal(company, proposal, pages, checked_at):
    """Validate a model proposal against fetched text and return a public entry.

    No network calls, clock reads, record writes, or model-declared positive
    statuses are used. A single bound official source can establish a disclosed
    product; no count of repeated/rewritten articles can establish ownership.
    """
    company = company if isinstance(company, dict) else {}
    proposal = proposal if isinstance(proposal, dict) else {}
    pages = pages if isinstance(pages, dict) else {}
    checked_at = checked_at.isoformat() if isinstance(checked_at, datetime) else _text(checked_at)
    company_id = _text(company.get('companyId') or company.get('id'))
    fingerprint_fields = {key: company.get(key) for key in ('name', 'registeredName', 'aliases', 'rootId', 'sourceUrls')}
    entry = {'companyId': company_id, 'name': _text(company.get('name')), 'rootId': _text(company.get('rootId')),
             'inputFingerprint': company.get('inputFingerprint') or sha256(json.dumps(fingerprint_fields, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
             'status': 'evidence_gap', 'reason': '', 'checkedAt': checked_at,
             'nextCheckAt': _next_check(checked_at, 7), 'attempts': int(company.get('attempts') or 0),
             'products': [], 'evidence': []}
    errors, accepted, official = [], {}, set()
    identity_failed = False
    source_failed = False
    seen_evidence = {}
    if not company_id or not _names(company):
        entry.update(status='identity_conflict', reason='公司 ID 或已知主体名称缺失，无法绑定原文。')
        return entry
    for candidate in proposal.get('evidence', []) if isinstance(proposal.get('evidence'), list) else []:
        if not isinstance(candidate, dict):
            continue
        evidence_id, url = _text(candidate.get('id')), _url(candidate.get('url'))
        page = _page_for(pages, url)
        text = _text(page.get('text'))
        if not evidence_id or not url or evidence_id in accepted:
            errors.append('证据 ID 或 URL 无效或重复')
            continue
        if not text or page.get('error') or (isinstance(page.get('status'), int) and page['status'] >= 400):
            source_failed = True
            errors.append('证据页面未成功读取：' + url)
            continue
        quote, subject = _text(candidate.get('quote')), _text(candidate.get('subjectQuote'))
        if SOURCE_INSTRUCTIONS.search(quote):
            errors.append('来源引句含分类指令而非产品事实：' + evidence_id)
            continue
        if not _excerpt(quote, text) or not _excerpt(subject, text, 2):
            errors.append('引句未逐字匹配实际来源：' + evidence_id)
            continue
        source_kind = _official_kind(company, page, url, pages, subject)
        if not _has_name(subject, _names(company)) and not source_kind:
            identity_failed = True
            errors.append('原文无法绑定已知公司主体：' + evidence_id)
            continue
        legal_names = [n for n in _names(company) if LEGAL_SUFFIX.search(n)]
        prebound = any(_domain_matches(_host(page.get('finalUrl') or page.get('url') or url), domain)
                       for domain in company.get('officialDomains', []) or [])
        if (company.get('namesakes') or company.get('identityCandidates')) and not (
                prebound or _has_name(subject, legal_names) or _legal_binding(page, company)):
            identity_failed = True
            errors.append('存在同名主体且缺少精确法律名称或官网绑定：' + evidence_id)
            continue
        final_url = _url(page.get('finalUrl') or page.get('url') or url)
        digest = sha256(text.encode('utf-8')).hexdigest()
        published = _text(candidate.get('publishedOn'))
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', published) or not (
                published in text or published == page.get('publishedOn')):
            published = ''
        evidence = {'id': evidence_id, 'url': final_url, 'title': _text(page.get('title'))[:240] or _host(final_url),
                    'quote': quote, 'subjectQuote': subject, 'sourceKind': source_kind or 'third_party',
                    'contentHash': digest, 'retrievedAt': _text(page.get('retrievedAt') or page.get('fetchedAt')),
                    'publishedOn': published}
        evidence_key = (final_url, digest, _normalized(quote), _normalized(subject))
        duplicate = seen_evidence.get(evidence_key)
        accepted[evidence_id] = accepted[duplicate] if duplicate else evidence
        if not duplicate:
            seen_evidence[evidence_key] = evidence_id
            entry['evidence'].append(evidence)
        if source_kind:
            official.add(evidence_id)
    roots, topics = _catalog_rows()
    gap, missing, product_seen = False, False, set()
    stage_by_product = defaultdict(set)
    for proposed in proposal.get('products', []) if isinstance(proposal.get('products'), list) else []:
        if not isinstance(proposed, dict):
            continue
        refs = [ref for ref in proposed.get('evidenceRefs', []) if isinstance(ref, str)] if isinstance(proposed.get('evidenceRefs'), list) else []
        bound_refs = [ref for ref in refs if ref in official]
        if not bound_refs:
            missing = True
            continue
        refs = list(dict.fromkeys(accepted[ref]['id'] for ref in bound_refs))
        evidence_rows = [accepted[ref] for ref in bound_refs]
        quotes = '\n'.join(dict.fromkeys(e['quote'] for e in evidence_rows))
        root = _text(proposed.get('rootId')) or entry['rootId']
        group, direction = _text(proposed.get('group')), _text(proposed.get('direction'))
        allowed = roots.get(root, {}).get(group, {})
        valid_path = direction in allowed and _supports(direction, allowed[direction], quotes, company)
        topic_group, topic_direction = _text(proposed.get('topicGroup')), _text(proposed.get('topicDirection'))
        topic_allowed = topics.get(topic_group, {})
        valid_topic = topic_direction in topic_allowed and _supports(topic_direction, topic_allowed[topic_direction], quotes, company)
        if not valid_path:
            gap = True
            errors.append('产品事实已核，但行业路径缺少受控目录或原文支持')
        if (topic_group or topic_direction) and not valid_topic:
            errors.append('具身专题路径缺少受控目录或原文支持')
        name = _text(proposed.get('productName'))
        if name and not _has_name(quotes, [name]):
            name = ''
        description = _text(proposed.get('description'))
        if not description or not any(_excerpt(description, e['quote'], 2) for e in evidence_rows):
            description = evidence_rows[0]['quote']
        product = {'rootId': root, 'group': group if valid_path else '', 'direction': direction if valid_path else '',
                   'productName': name, 'description': description, 'stage': _stage(_text(proposed.get('stage')), quotes),
                   'evidenceRefs': refs, **{facet: _supported_facet(proposed.get(facet), quotes) for facet in FACETS},
                   'topicGroup': topic_group if valid_topic else '', 'topicDirection': topic_direction if valid_topic else '',
                   'factsVerified': True, 'pathVerified': bool(valid_path), 'topicVerified': bool(valid_topic)}
        signature = json.dumps([root, product['group'], product['direction'], name, product['topicGroup'], product['topicDirection'], description], ensure_ascii=False)
        if signature in product_seen:
            continue
        product_seen.add(signature)
        product['id'] = sha256(signature.encode()).hexdigest()[:16]
        entry['products'].append(product)
        if name:
            stage_by_product[_key(name)].add(product['stage'])
    conflict = any('停止服务' in stages and ('已发布' in stages or '预订' in stages) for stages in stage_by_product.values())
    if conflict:
        entry.update(status='source_conflict', reason='同一产品存在相互冲突的在售或停用披露，需要补充时点证据。')
    elif entry['products'] and gap:
        entry.update(status='taxonomy_gap', reason='已核准产品原文事实；部分业务路径尚无受控分类或缺少精确分类依据。')
    elif entry['products'] and missing:
        entry.update(status='evidence_gap', reason='已核准部分产品；其余候选业务缺少可绑定的官方原文证据。')
    elif entry['products']:
        status = 'multi_business' if len(entry['products']) > 1 else 'verified'
        entry.update(status=status, reason='已按可绑定主体的官方产品资料核准；产品披露不代表收入、性能或市场份额得到验证。',
                     nextCheckAt=_next_check(checked_at, 30))
    elif identity_failed:
        entry.update(status='identity_conflict', reason='可读来源无法与现有公司主体可靠绑定。')
    elif source_failed or (pages and not any(_text(p.get('text')) for p in pages.values() if isinstance(p, dict))):
        entry.update(status='fetch_error', reason='候选来源读取失败，尚不能完成原文核准。')
    else:
        entry.update(status='evidence_gap', reason='缺少包含明确产品事实、并可绑定公司主体的官方原文短引句。')
    entry['sourceCount'] = len({e['contentHash'] for e in entry['evidence']})
    if errors:
        entry['validationNotes'] = list(dict.fromkeys(errors))
    return entry


def public_index(entries):
    """Compact public result, preserving a last good result during failed checks."""
    if isinstance(entries, dict) and 'companies' in entries:
        entries = entries['companies']
    result = {}
    for key, entry in (entries or {}).items():
        if not isinstance(entry, dict):
            continue
        original_status = entry.get('status', 'queued')
        status = STATUS_ALIASES.get(original_status, original_status)
        if status not in PUBLIC_STATUSES:
            status = 'evidence_gap'
        current_facts = any(p.get('factsVerified') for p in entry.get('products', []) if isinstance(p, dict))
        previous = entry.get('lastVerified') or {}
        using_previous = status not in VERIFIED and isinstance(previous, dict) and previous.get('status') in VERIFIED
        already_projected = status not in VERIFIED and entry.get('usingLastVerified') is True and bool(entry.get('verifiedAt'))
        source = previous if using_previous else entry
        # Legacy reviewed entries with verified status are supported, but an
        # unverified proposal's products never overwrite a current display path.
        expose = source.get('status') in VERIFIED or already_projected or (current_facts and status in {'taxonomy_gap', 'evidence_gap'})
        products = deepcopy(source.get('products', [])) if expose else []
        evidence = deepcopy(source.get('evidence', [])) if expose else deepcopy(entry.get('evidence', []))
        if using_previous and current_facts and status in {'taxonomy_gap', 'evidence_gap'}:
            # A partial new review may discover a real additional business. Keep
            # its facts together with unaffected previous paths; evidence IDs
            # from separate reviews must never silently refer to each other.
            current_products = deepcopy(entry.get('products', []))
            current_evidence = deepcopy(entry.get('evidence', []))
            def identity(product):
                return (product.get('rootId'), product.get('group'), product.get('direction'),
                        product.get('productName') or product.get('description'))
            known = {identity(p) for p in current_products}
            previous_products = [p for p in products if identity(p) not in known]
            for item in evidence:
                item['id'] = 'last-' + item['id']
            for product in previous_products:
                product['evidenceRefs'] = ['last-' + ref for ref in product.get('evidenceRefs', [])]
                product['usingLastVerified'] = True
                product['verifiedAt'] = _text(previous.get('checkedAt'))
            products = current_products + previous_products
            evidence = current_evidence + evidence
        result[key] = {'companyId': key, 'name': _text(entry.get('name')), 'rootId': _text(entry.get('rootId')),
                       'inputFingerprint': _text(entry.get('inputFingerprint')),
                       'status': status, 'reason': _text(entry.get('reason')), 'checkedAt': _text(entry.get('checkedAt')),
                       'nextCheckAt': _text(entry.get('nextCheckAt')), 'attempts': entry.get('attempts', 0),
                       'products': products, 'evidence': evidence, 'usingLastVerified': bool(using_previous or already_projected),
                       'verifiedAt': (_text(entry.get('verifiedAt')) if already_projected else _text(source.get('checkedAt'))) if expose else ''}
        if original_status != status:
            result[key]['taskState'] = original_status
        elif entry.get('taskState'):
            result[key]['taskState'] = entry['taskState']
        if entry.get('sourceLinks'):
            result[key]['sourceLinks'] = deepcopy(entry['sourceLinks'])
    return result


def load_public_index(records):
    path = Path(records) / 'company-classifications.json'
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding='utf-8'))
    if value.get('schemaVersion') != SCHEMA_VERSION or not isinstance(value.get('companies'), dict):
        raise ValueError('Unsupported company classification projection')
    return value['companies']


def apply_to_records(records, result_path=DEFAULT_RESULT_PATH):
    """Add managed business facts while preserving every existing manual field."""
    records, result_path = Path(records), Path(result_path)
    if not result_path.exists():
        return {'companies': 0, 'products': 0, 'statusCounts': {}}
    raw = json.loads(result_path.read_text(encoding='utf-8'))
    if raw.get('schemaVersion') != SCHEMA_VERSION or not isinstance(raw.get('companies'), dict):
        raise ValueError('Unsupported company classification result')
    source_hash = sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    index = public_index(raw['companies'])
    grouped = defaultdict(dict)
    for key, entry in index.items():
        grouped[key[:2]][key] = entry
    changed, products = 0, 0
    for prefix, entries in grouped.items():
        path = records / ('company-' + prefix + '.json')
        if not path.exists():
            continue
        shard = json.loads(path.read_text(encoding='utf-8'))
        before = deepcopy(shard)
        for key, entry in entries.items():
            row = shard.get(key)
            if not isinstance(row, dict) or row.get('redirect'):
                continue
            row['classification'] = entry
            accepted = [p for p in entry['products'] if isinstance(p, dict) and
                        (p.get('factsVerified') or entry['status'] in VERIFIED or entry['usingLastVerified'])]
            if not accepted:
                # A temporary error must not erase previously published facts.
                continue
            research = row.setdefault('research', {})
            if research is None:
                research = row['research'] = {}
            fields = research.setdefault('fields', {})
            business = fields.setdefault('business', [])
            preserved = [fact for fact in business if not (isinstance(fact, dict) and fact.get('classificationProductId'))]
            evidence = {e['id']: e for e in entry['evidence'] if isinstance(e, dict) and e.get('id')}
            additions = []
            for product in accepted:
                refs = [evidence[r] for r in product.get('evidenceRefs', []) if r in evidence]
                if not refs or not product.get('description'):
                    continue
                product_id = product.get('id') or sha256(json.dumps(product, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                additions.append({'text': product['description'], 'kind': '官方产品资料',
                                  'date': max((e.get('publishedOn', '') for e in refs), default='') or entry['verifiedAt'][:10],
                                  'sources': list(dict.fromkeys(e['url'] for e in refs)),
                                  'classificationProductId': product_id, 'classificationStatus': entry['status'],
                                  'usingLastVerified': entry['usingLastVerified']})
            fields['business'] = preserved + additions
            products += len(additions)
        if shard != before:
            path.write_text(json.dumps(shard, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
            changed += 1
    coverage = {'companies': len(index), 'products': sum(len(v['products']) for v in index.values()),
                'statusCounts': dict(Counter(v['status'] for v in index.values()))}
    (records / 'company-classifications.json').write_text(json.dumps(
        {'schemaVersion': SCHEMA_VERSION, 'sourceHash': source_hash, 'companies': index, 'coverage': coverage},
        ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return {**coverage, 'changedShards': changed, 'projectedProducts': products}
