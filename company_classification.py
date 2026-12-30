"""Evidence-bound company product classification and additive publication projection.

Deterministic rules propose facts; this module assigns public verification states.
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
                   'rule_unmatched', 'taxonomy_ambiguous', 'identity_conflict',
                   'source_conflict', 'fetch_error', 'service_blocked'}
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
    '视频生成模型': ['video generation model', 'video model'],
    '语音生成模型': ['speech generation model', 'speech model', 'text to speech model', 'text-to-speech model'],
    '世界模型': ['world model'], '具身智能模型': ['embodied model', 'robotics foundation model'],
    '具身基础模型': ['embodied foundation model', 'robot foundation model', 'robotics foundation model',
                     'robotic foundation model', 'vision-language-action model', 'VLA model', '视觉语言动作模型', '视觉-语言-动作模型'],
    '具身世界与动作模型': ['world action model', 'world-action model'],
    '生命科学基础模型': ['biology foundation model', 'foundation model for biology'],
    '科研基础模型': ['scientific foundation model'], '工业模型': ['industrial foundation model'],
    '端侧模型': ['on-device model', '端侧流式多模态模型'], '决策模型': ['decision model', '决策模型族'],
    '结构化数据模型': ['tabular model'],
    'AI开发与编排': ['workflow orchestration', 'ai development platform'],
    '智能体开发工具': ['agent framework', 'agent development platform', 'agent builder',
                     'platform where you can build AI agents', 'platform for building AI agents',
                     'no-code builder for dialog agents', 'build adaptive agents in', 'agent workforce platform'],
    '推理优化与调度': ['inference platform', 'inference optimization', 'inference engine', '大模型推理服务平台',
                     'serverless gpu inference', 'run our own inference workloads'],
    '模型部署': ['model deployment', 'deploy models'], '模型训练与适配': ['fine-tuning platform', 'post-training platform'],
    '模型训练与推理': ['training and inference'], '模型算力与运行': ['ai compute platform', '异构算力调度平台', '调度平台是企业虚拟ai基础设施'],
    '智能体运行基础设施': ['agent infrastructure', 'agent memory', 'mcp gateway'],
    '搜索与检索API': ['search api', 'retrieval api'], '训练数据处理平台': ['data curation', 'training data platform'],
    '训练数据': ['training data'], '数据采集与标注': ['data annotation', 'data labeling', 'data collection', '数据采集', '数据标注'],
    '合成与仿真数据': ['synthetic data'], '具身训练数据': ['robot training data', 'robotics training data'],
    '数据管理与特征平台': ['feature store', 'training data management'],
    '模型与智能体评测': ['model evaluation', 'agent evaluation', 'platform for ai evaluation'],
    '训练与评测': ['training and evaluation'],
    '仿真训练平台': ['robot simulation platform'], '编程工具': ['coding tool', 'code editor', 'coding assistant',
                                                 'ai-powered legacy discovery & migration platform'],
    '软件开发智能体': ['coding agent', 'software engineering agent'],
    '内容创作工具': ['content creation tool', 'video creation tool', '长音频数字内容生产开放平台'],
    '视频创作智能体': ['video creation agent'],
    '设计软件与工具': ['design software', 'design tool'], '学习与写作软件': ['writing assistant', 'learning software'],
    '个人助手与智能体': ['personal assistant', 'personal agent', '个人智能伴侣平台'], '通用智能体': ['general-purpose agent'],
    '计算机使用智能体': ['computer use agent', 'computer-using agent'],
    '企业流程软件与智能体': ['workflow software', 'enterprise agent'], '客服智能体': ['customer support agent', 'customer service agent'],
    '销售与营销智能体': ['sales agent', 'marketing agent', 'shopping agent', '售前专家智能体'], '运维智能体': ['it operations agent'],
    '供应链与物流智能体': ['logistics agent', 'supply chain agent'], '工业研发智能体': ['engineering agent'],
    '科研工具与智能体': ['research agent', 'scientific tool'], '金融智能体': ['financial agent'],
    '药物研发软件': ['drug discovery software', 'drug discovery platform', '药物设计软件', '药物研发平台'],
    '自研药物资产': ['proprietary pipeline', 'internal pipeline', '自研管线', '自有管线', '自主研发管线'],
    '语音工具': ['voice tool', 'speech tool', '录音转写', '语音转文字软件'], '陪伴应用': ['companion app', '虚拟AI连结、对话'],
    '个人内容硬件': ['wearable recorder'], '智能眼镜': ['smart glasses'],
    '系统集成': ['system integration'], '人形机器人': ['humanoid robot'],
    '协作机器人': ['collaborative robot', 'cobot', '协作六轴机械臂'],
    '四足机器人': ['quadruped robot'], '机器人本体': ['robot hardware', 'robot platform', '机器人整机',
                                                '轮足机器人', '直膝行走机器人'],
    '工业巡检机器人': ['列车智能巡检机器人', '皮带机智能巡检机器人', '防爆轮式智能巡检机器人'],
    '文档解析与结构化': ['文档智能解析接口', '文档智能解析', 'document parsing'],
    '工业机器人': ['并联机器人'],
    '消费机器人': ['全自动变形机器人'],
    '机器人整机': ['双臂型 空间机器人', '单臂型 空间机器人'],
    '仓储搬运机器人': ['智能物流机器人面向集装箱与厢式货车'],
    '工业喷涂机器人': ['具身智能喷涂机器人'],
    '陪伴机器人': ['companion robot'],
    '自动化设备': ['在线式视觉点胶机', '全自动在线式点胶设备', '智能焊接工作站'],
    '通信设备': ['随身 wifi', '随身 wi-fi', '流量采集汇聚与分发设备'],
    'B2B电商': ['机电产品在线交易服务平台', '工业品在线交易服务平台'],
    '数据分析': ['三维空间数据极速浏览与分析软件', '三维空间数据分析软件'],
    '农业设备': ['pollination platform', 'mechanical pollination equipment'],
    '可再生能源项目软件': ['renewable energy planning software',
                  'software platform for planning, selling, and installing renewable energy systems'],
    '金融软件': ['营销自动化平台为金融企业', '金融客户经营平台', 'AI投研工作台'],
    '移动社交应用': ['ai 社交应用', '真实的 ai 社交'],
    '在线教育': ['线上学习平台', '在线学习平台'],
    '水面无人艇': ['测量无人船', '无人测量船'],
    '水下作业机器人': ['工作级ROV', 'work-class rov'],
    '关节与执行器': ['robot actuator', 'joint module', '机器人关节', '机器人执行器'],
    '末端执行器': ['end effector', 'robot gripper', 'dexterous hand', '灵巧手', '二指平行气爪'],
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
    '世界模型': ['world model'], '视觉语言动作模型': ['vision-language-action', 'vision language action', 'VLA', '视觉-语言-动作模型'],
    '数据采集': ['data collection'], '合成数据': ['synthetic data'], '训练数据': ['training data'],
    '工业': ['industrial'], '农业': ['agriculture', 'agricultural'], '医疗': ['medical'],
    '仓储': ['warehouse', 'warehousing'], '物流': ['logistics'], '家庭': ['household', 'home use'],
    '遥操作': ['teleoperation'], '设备租赁': ['equipment rental', 'robot rental'],
    '强化学习': ['reinforcement learning'], '模仿学习': ['imitation learning'],
    '检索增强生成': ['retrieval-augmented generation', 'RAG'], '扩散模型': ['diffusion model'],
    '端到端': ['end-to-end'], '灵巧手': ['dexterous hand'], '机械臂': ['robotic arm', 'robot arm'],
    '智能眼镜': ['smart glasses'], '可穿戴': ['wearable'], '教育': ['education', 'educational'],
    '零售': ['retail'], '金融': ['finance', 'financial'], '科研': ['scientific research'],
    'API': ['api'], 'SaaS': ['saas'], '开源': ['open-source', 'open source'],
    '订阅': ['subscription'], '软件许可': ['software licensing', 'software license'],
    '数据服务': ['data services'], '硬件销售': ['hardware sales'],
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


def _term_pattern(term):
    """Match controlled concepts, without loosening exact company identities."""
    term = _key(term)
    chunks = re.split(r'([\s\-‐‑–—]+)', term)
    pattern = ''.join(r'[\s\-‐‑–—]+' if re.fullmatch(r'[\s\-‐‑–—]+', part or 'x')
                      else re.escape(part) for part in chunks)
    plural_nouns = {'robot', 'model', 'hand', 'tool', 'agent', 'platform', 'module', 'controller',
                    'gripper', 'actuator', 'service', 'system', 'application', 'framework', 'editor',
                    'assistant', 'engine', 'store', 'recorder', 'workstation', 'api', 'team',
                    'warehouse', 'arm'}
    last = re.search(r'([a-z]+)$', term)
    if last and last[1] in plural_nouns:
        pattern += 's?'
    if term.startswith('vision-language-action') or term.startswith('vision language action'):
        # The abbreviation is commonly inserted into the spelled-out name.
        pattern = pattern.replace('action', r'action(?:\s*\(vla\))?', 1)
    if term and term[0].isascii() and term[0].isalnum():
        pattern = r'(?<![a-z0-9])' + pattern
    if term and term[-1].isascii() and term[-1].isalnum():
        pattern += r'(?![a-z0-9])'
    if term == '大数据':
        # "扩大数据规模" contains these characters across two words; it is
        # not a statement about a big-data product or business.
        pattern = r'(?<![扩增放])' + pattern
    return pattern


def _term_matches(text, term):
    return list(re.finditer(_term_pattern(term), _key(text))) if _text(term) else []


def _has_term(text, terms):
    return any(_term_matches(text, term) for term in terms)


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


def _bilingual_copyright(page, company):
    """Bind an exact legal copyright repeated under the same ICP number."""
    legal_name = _key(company.get('registeredName'))
    if not legal_name:
        return ''
    tail = _text(page.get('text'))[-6000:]
    lines = tail.splitlines()
    owner_lines = [i for i, line in enumerate(lines) if re.search(r'©|版权所有|copyright', line, re.I)]
    if not owner_lines:
        return ''
    last = owner_lines[-1]
    owner = _key(lines[last])
    registration = re.search(r'(?:icp record no\.?\s*|icp备)\s*(\d{8,})', owner)
    if not registration or LEGAL_SUFFIX.search(owner):
        return ''
    legal_copyright = re.compile(r'(?:版权所有|©)[\s©]*' + re.escape(legal_name))
    chinese_registration = re.compile(r'icp备\s*' + registration[1] + r'(?!\d)', re.I)
    for index in reversed(owner_lines[:-1]):
        if (legal_copyright.search(_key(lines[index]))
                and chinese_registration.search(_key('\n'.join(lines[index:last])))):
            return lines[index]
    return ''


def _app_policy_operator(page, company):
    """Read the operator named in the introduction of an app's own legal notice."""
    path = urlsplit(page.get('finalUrl', '')).path
    if not re.search(r'/(?:user[-_]?(?:agreement|yinsi|privacy)|privacy[-_]?policy|terms)(?:\.html)?/?$', path, re.I):
        return ''
    head = _text(page.get('text'))[:1800]
    if not re.search(r'用户(?:服务)?协议|隐私政策', head[:160]):
        return ''
    for line in head.splitlines():
        for name in _names(company):
            if not LEGAL_SUFFIX.search(name):
                continue
            exact = re.escape(_key(name))
            if (re.fullmatch(r'适用主体\s*:\s*' + exact, _key(line))
                    and re.search(r'本协议缔约双方为平台用户与' + exact + r'。', _key(head))):
                return line.strip()[:400]
            if re.search(r'(?:^运营公司\s*:\s*' + exact + r'$|'
                         r'是由\s*【' + exact + r'】.{0,120}开发及运营|'
                         r'产品或服务运营方\s*' + exact + r'(?:或其关联方)?[（(].{0,90}之间关于)',
                         _key(line)):
                return line.strip()[:400]
    return ''


def _declared_copyright_holder(line, company):
    """Recognize exact legal ownership in two dated footer formats."""
    normalized = _key(line)
    for name in _names(company):
        if not LEGAL_SUFFIX.search(name):
            continue
        exact = re.escape(_key(name))
        if re.fullmatch(exact + r'\s+20\d{2}\s+版权所有[.。]?', normalized):
            return line
        if re.search(r'©\s*20\d{2}\s+all rights reserved\s+' + exact
                     + r'\s*[-–]\s*[\u4e00-\u9fff]{1,2}icp备\d+号(?:-\d+)?[.。]?$', normalized):
            return line
    return ''


def _bilingual_legal_footer(page, company):
    """A trailing registered name next to the final copyright is the site owner."""
    lines = [line.strip() for line in _text(page.get('text'))[-1800:].splitlines() if line.strip()]
    if len(lines) < 2 or not re.fullmatch(r'©\s*20\d{2}\s+[a-z][a-z .,&-]{2,90}\.\s+all rights reserved\.?',
                                         lines[-2], re.I):
        return ''
    return lines[-1] if any(LEGAL_SUFFIX.search(name) and _key(lines[-1]) == _key(name)
                            for name in _names(company)) else ''


def _legal_binding(page, company, quote=''):
    if isinstance(page.get('sourceOwnership'), dict) and page['sourceOwnership'].get('kind') == 'third_party':
        return False
    legal_names = [n for n in _names(company) if LEGAL_SUFFIX.search(n)]
    text = _text(page.get('text'))
    if not legal_names:
        return False
    if _app_policy_operator(page, company) or _bilingual_legal_footer(page, company):
        return True
    footer_lines = [line.strip() for line in text[-1200:].splitlines()
                    if '版权所有' in line or '©' in line]
    if footer_lines and _declared_copyright_holder(footer_lines[-1], company):
        return True
    # The legal name must be the copyright owner/operator in this clause. A
    # company mention before an unrelated publisher's footer is insufficient.
    normalized = _key(text)
    path = urlsplit(page.get('finalUrl', '')).path
    host = _host(page.get('finalUrl')).removeprefix('www.')
    for name in legal_names:
        exact = re.escape(_key(name))
        if host and re.search(r'/(?:about|intro)(?:\.html|/|$)', path) and re.search(
                exact + r'\s*(?:\(简称|成立于)', normalized) and re.search(
                r'(?:邮箱|销售)\s*:\s*[a-z0-9._%+-]+@' + re.escape(host) + r'(?![a-z0-9.-])', normalized):
            return True
        patterns = [r'(?:©|copyright|版权所有)[\s\d©,，.：:/\-–]*(?:all rights reserved to\s+)?' + exact,
                    exact + r'\s*[,，:：]?\s*(?:版权所有|©|copyright)',
                    r'(?:本网站由|网站运营主体[:：]?|operated by|owned by|we are)\s*' + exact,
                    r'these terms[^\n]{0,80}(?:between|with)[^\n]{0,60}' + exact]
        # Chinese policies can introduce the legal entity, then identify the
        # products it operates. A mere third-party mention is not sufficient.
        if re.search(r'/(?:legal/)?(?:privacy-policy|disclaimer|terms)(?:/|$)',
                     urlsplit(page.get('finalUrl', '')).path):
            patterns.append(exact + r'(?:[（(][^）)]{0,160}[）)])?\s*(?:系|为)[^。；]{1,250}的运营者')
            host = _host(page.get('finalUrl'))
            if host:
                patterns.append(exact + r'.{0,300}(?:我们的网站|本公司网站|本网站)'
                                r'.{0,70}(?<![a-z0-9.-])' + re.escape(host) + r'(?![a-z0-9.-])')
        if any(re.search(pattern, normalized, re.I) for pattern in patterns):
            return True
    return False


def _declared_product_brand(publisher, company, brand, footer, name):
    """Confirm a legal company self-introduces the exact footer brand and named product."""
    if not re.fullmatch(r'/about/?', urlsplit(publisher.get('finalUrl', '')).path):
        return False
    legal = _normalized(company.get('registeredName')).casefold()
    if not legal or not name or not brand or not re.fullmatch(
            r'(?:copyright\s*)?©\s*[\d -]*' + re.escape(brand)
            + r'\s*[\u4e00-\u9fff]{1,2}icp备(?:案)?\d+号(?:-\d+)?', footer):
        return False
    lines = [_normalized(line).casefold() for line in publisher.get('text', '').splitlines() if line.strip()]
    introduction = (re.escape(legal) + r'\s*[（(]\s*(?:以下简称(?:为)?|简称)\s*[“\"]?'
                    + re.escape(brand) + r'[”\"]?\s*[）)]\s*成立于')
    return (footer in lines and any(re.match(introduction, line) for line in lines)
            and any(line.startswith('基于自主研发') and brand in line and _has_name(line, [name]) and '产品线' in line
                    for line in lines))


def _linked_company_profile(publisher, article, company):
    """Bind a first-party article to the exact legal profile linked in its footer."""
    about = _url(publisher.get('finalUrl'))
    article_url = _url(article.get('finalUrl'))
    if (not about.startswith('https://') or not article_url.startswith('https://')
            or _host(about) != _host(article_url) or urlsplit(about).path.rstrip('/') != '/about'
            or not re.fullmatch(r'/news/\d+/?', urlsplit(article_url).path)):
        return False
    links = article.get('links') or []
    if not any(isinstance(link, dict) and _url(link.get('url')) == about
               and _key(link.get('text')) in {'关于我们', '公司介绍'} for link in links):
        return False
    profile = [_key(line) for line in _text(publisher.get('text')).splitlines() if line.strip()]
    body = [_key(line) for line in _text(article.get('text')).splitlines() if line.strip()]
    registered = _key(company.get('registeredName'))
    if not registered or len(profile) < 5 or len(body) < 4:
        return False
    footer = profile[-2:]
    return (footer == body[-2:]
            and footer[0].startswith('© ') and footer[0].endswith('all rights reserved.')
            and bool(re.fullmatch(r'[\u4e00-\u9fff]{1,2}icp备\d+号(?:-\d+)?', footer[1]))
            and any(profile[i:i + 3] == [registered, 'company profile', '公司简介']
                    for i in range(len(profile) - 4))
            and any(registered in line for line in body[:-2]))


def _brand_binding(page, company, url=''):
    """Bind an existing source host to its explicit owner, never a mere mention."""
    if isinstance(page.get('sourceOwnership'), dict) and page['sourceOwnership'].get('kind') == 'third_party':
        return False
    if company.get('namesakes') or company.get('identityCandidates'):
        return False
    host = _host(page.get('finalUrl') or page.get('url') or url)
    known_hosts = {_host(value) for value in company.get('sourceUrls', []) or [] if isinstance(value, str)}
    if not host or host not in known_hosts:
        return False
    generic = {'ai', 'robot', 'robotics', 'technology', 'technologies', 'research', 'labs', '科技', '智能', '公司', '中国', '技术'}
    known_names = _names(company)
    # A source may print the exact legal-name stem in its copyright, omitting
    # only a conventional terminal entity suffix ("Exa Labs, Inc." -> "Exa Labs").
    # This normalization is restricted to ownership binding, never entity IDs.
    stems = [re.sub(r'(?:,\s*|\s+)(?:incorporated|inc\.?|limited|ltd\.?|llc|corporation)\s*$', '', name, flags=re.I)
             for name in known_names]
    names = [name for name in dict.fromkeys([*known_names, *stems]) if _key(name) not in generic and
             (len(_key(name)) >= 3 if name.isascii() else len(_key(name)) >= 2)]
    # Prefer the final explicit owner statement, so an article quoting the
    # company's copyright cannot override the publisher's own footer.
    tail = _text(page.get('text'))[-6000:]
    owner_markers = list(re.finditer(r'©|\bcopyright\b|版权所有|本网站由|网站运营主体|operated by|owned by', tail, re.I))
    if owner_markers:
        owner = owner_markers[-1]
        left = tail.rfind('\n', 0, owner.start()) + 1
        right = tail.find('\n', owner.end())
        owner_text = _key(tail[max(left, owner.start() - 120):right if right >= 0 else owner.end() + 300])
    else:
        owner_text = ''
    for name in names:
        exact = re.escape(_key(name)) + (r'(?![a-z0-9])' if name[-1:].isascii() else '')
        if re.search(r'(?:©|copyright|版权所有)[\s\d©,，.：:/\-–]*(?:all rights reserved to\s+)?' + exact, owner_text) or re.search(
                exact + r'\s*[,，:：]?\s*(?:版权所有|©|copyright)', owner_text) or re.search(
                r'(?:本网站由|网站运营主体[:：]?|operated by|owned by)\s*' + exact, owner_text):
            return True
    # A company profiled in a directory may appear in Organization metadata;
    # it cannot override that directory publisher's explicit copyright.
    if owner_text:
        return False
    for organization in page.get('organizations', []) or []:
        if not isinstance(organization, dict):
            continue
        organization_url = _url(organization.get('url'))
        root_owner = bool(organization_url and urlsplit(organization_url).path in {'', '/'}
                          and not urlsplit(organization_url).query)
        publisher = organization.get('role') in {'publisher', 'copyrightHolder', 'site_owner'}
        if (root_owner or publisher) and _host(organization_url) == host and any(
                _key(organization.get('name')) == _key(name) for name in names):
            return True
    return False


def _app_store_rights_holder(page, company):
    url = urlsplit(page.get('finalUrl', ''))
    if url.scheme != 'https' or url.hostname != 'apps.apple.com' or not re.fullmatch(
            r'/[a-z]{2}/app/(?:[^/]+/)?id[0-9]+/?', url.path):
        return ''
    text = _text(page.get('text'))
    # Apple renders this metadata in its Information section, below reviews.
    section = re.search(r'(?:^|\n)提供者 [^\n]+\n.{0,450}?\n版权 © ([^\n]+)', text, re.S)
    legal_names = {_key(name) for name in _names(company) if LEGAL_SUFFIX.search(name)}
    return section[1].strip() if section and _key(section[1]) in legal_names else ''


def _official_kind(company, page, url, pages, subject_quote, _seen=None):
    final = _url(page.get('finalUrl') or page.get('url') or url)
    host = _host(final)
    if not host:
        return ''
    seen = set(_seen or ())
    if final in seen:
        return ''
    seen.add(final)
    ownership = page.get('sourceOwnership') or {}
    if isinstance(ownership, dict) and ownership.get('kind') == 'third_party':
        return ''
    if ownership.get('method') == 'app_store_listing' and _app_store_rights_holder(page, company):
        return 'official_product'
    if _bilingual_copyright(page, company):
        return 'official_product'
    if any(_domain_matches(host, d) for d in company.get('officialDomains', []) or []):
        return 'official_product'
    # A bare boundOfficial flag is not an ownership credential. Same-host
    # inheritance must identify the fetched parent carrying its real proof.
    if any(_domain_matches(host, d) for d in REGULATORY_DOMAINS) and _has_name(subject_quote, _names(company)):
        return 'regulatory_filing'
    binding = page.get('officialBinding') or {}
    if isinstance(binding, dict):
        source_url = _url(binding.get('sourceUrl'))
        source = _page_for(pages, source_url)
        quote = _text(binding.get('quote') or binding.get('ownerQuote'))
        if binding.get('kind') == 'linked_official_site':
            existing_urls = {_url(v) for v in company.get('sourceUrls', []) or [] if isinstance(v, str)}
            linked = _url(binding.get('targetUrl'))
            links = source.get('links') or []
            linked_urls = {_url(item if isinstance(item, str) else item.get('url')) for item in links if isinstance(item, (str, dict))}
            if (source_url in existing_urls and _excerpt(quote, source.get('text', ''), 2)
                    and _has_name(quote, _names(company)) and OFFICIAL_LINK_MARKERS.search(quote)
                    and linked in linked_urls and _host(linked) == host):
                linked_company = {**company, 'sourceUrls': [*(company.get('sourceUrls') or []), linked]}
                if _legal_binding(page, company, subject_quote) or _brand_binding(page, linked_company, url):
                    return 'official_product'
        if (binding.get('kind') == 'same_host_owner' and _host(source_url) == host and _text(source.get('text'))
                and (not binding.get('companyId') or binding['companyId'] == (company.get('companyId') or company.get('id')))
                and (not quote or _excerpt(quote, source.get('text', ''), 2))
                and (not binding.get('parentContentHash') or binding['parentContentHash'] == sha256(source['text'].encode()).hexdigest())
                and _official_kind(company, source, source_url, pages, quote, seen)):
            return 'official_product'
        if (binding.get('kind') == 'legal_identity' and _host(source_url) == host
                and _legal_binding(source, company, quote)):
            return 'official_product'
        if (binding.get('kind') == 'named_product_brand' and _host(source.get('finalUrl', '')) == host
                and quote in {_normalized(line).casefold() for line in page['text'].splitlines()}
                and _has_name(subject_quote, [binding.get('name')])
                and _declared_product_brand(source, company, binding.get('brand'), quote, binding.get('name'))):
            return 'official_product'
        if binding.get('kind') == 'linked_company_profile' and _linked_company_profile(source, page, company):
            return 'official_product'
    if _legal_binding(page, company, subject_quote):
        return 'official_product'
    if _brand_binding(page, company, url):
        return 'official_product'
    # Product pages can share an exact legal footer with a fetched about/terms
    # page. This is a same-host binding, never a name similarity/domain guess.
    if any(_host(other.get('finalUrl') or other.get('url') or key) == host and
           (_legal_binding(other, company) or _brand_binding(other, company, key))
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
    rows['robotics-automation']['机器人整机']['水面无人艇'] = ['水面无人艇']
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
    for match in _term_matches(text, term):
        preceding = re.split(r'[。.!?;；\n]', text[max(0, match.start() - 45):match.start()])[-1]
        if not re.search(r'不(?:是|提供|销售|开发|研发|涉及|属于)|并非|并不|不再|没有|并未|尚未|未(?:发布|推出|开发|研发|销售)|'
                         r'\b(?:not a|do not|does not|never|no longer|have not|has not)\b', preceding):
            return True
    return False


def _self_subjects(text):
    """Find grammatical self subjects, excluding companies named as objects."""
    pattern = r'__company__|我们|本公司|本产品|自主(?:研发|开发)|\b(?:we|our)\b'
    subjects = []
    for match in re.finditer(pattern, text):
        before, after = text[max(0, match.start() - 70):match.start()], text[match.end():match.end() + 50]
        if match.group() == '__company__' and (
                re.search(r'\b(?:of|at|on|by|from|to|for|with|using)\s*(?:the\s*)?$|(?:基于|使用|来自|服务于)\s*$', before)
                or re.match(r'(?:[\'’]s)?\s*(?:founder|co-founder|ceo|chief|employee)|(?:的)?(?:创始人|联合创始人|董事长|首席|员工)', after)):
            continue
        if match.group() == 'our' and re.match(r'\s+(?:customers?|partners?|clients?|users?)\b', after):
            continue
        subjects.append(match)
    return subjects


def _internal_model_component(direction, text):
    """A model controlling our own product is not a separate model offering."""
    if '模型' not in _text(direction) and not _has_term(direction, ['model']):
        return False
    text = _key(text)
    internal_target = re.search(
        r'\b(?:for|to control|to operate|to power|controlling|inside|within)\s+our\s+'
        r'(?:(?:own|humanoid|quadruped|bipedal|industrial|mobile|service)\s+){0,3}'
        r'(?:robots?|hardware|products?)\b|'
        r'(?:用于|为|给|服务于|控制|驱动)(?:我们(?:的)?|本公司(?:的)?|自家|自身|自有|自研)(?:的)?'
        r'[^，,。；;\n]{0,14}(?:机器人|整机|硬件|产品)', text)
    if not internal_target:
        return False

    def positive(match):
        prefix = re.split(r'[,，。.!?;；\n]', text[max(0, match.start() - 45):match.start()])[-1]
        following = re.split(r'[,，。.!?;；\n]', text[match.end():match.end() + 70])[0]
        return not re.search(
            r'不|未|没有|并非|预计|计划|将|明年|希望|使用|采用|依赖|基于|'
            r'\b(?:not|never|without|no longer|will|plans? to|planning to|hopes? to|using|uses?|based on|powered by)\b', prefix
        ) and not re.search(r'明年|未来|\b(?:next year|in the future)\b', following)

    independent = (
        r'\b(?:standalone|independent)\s+(?:(?:foundation|control|world|whole-body|robot|robotics|general-purpose|multimodal)\s+){0,4}models?\b|'
        r'(?:开源|开放)(?:了|该|这个|这|本|其|我们的|自研|全身控制|控制|基础|具身|世界){0,5}模型(?:权重)?|'
        r'独立模型|模型[^，。；;\n]{0,12}(?:独立产品|独立供应)|'
        r'\bopen[\s-]sourc(?:e|ed|ing)\s+(?:(?:our|the|this|its|foundation|control|world|whole-body|robot|robotics|general-purpose|multimodal)\s+){0,5}models?(?:\s+weights)?\b|'
        r'(?:对外|向其他[^，。；;\n]{0,20})(?:提供|供应|开放|授权)[^，。；;\n]{0,30}(?:模型|模型接口)|'
        r'模型[^，。；;\n]{0,20}(?:对外提供|对外供应|对外开放)|'
        r'\b(?:offer\w*|provid\w*|releas\w*|licens\w*)\b[^.;\n]{0,60}'
        r'\b(?:model api|api access to (?:our|the|this) model|model (?:as|via|through) an? api)\b|'
        r'\b(?:model|controller)\b[^.;\n]{0,45}\b(?:available|provided|licensed|supplied)\b'
        r'[^.;\n]{0,30}\b(?:other|external|customers?|developers?|manufacturers?)\b'
    )
    return not any(positive(match) for match in re.finditer(independent, text))


MODEL_DIRECTORY = re.compile(
    r'\b(?:explore|browse|compare) (?:all |other |more )?(?:[\w-]+ )?models\b', re.I)


def _linked_article_titles(page, url):
    """A linked headline belongs to the article, not the surrounding index."""
    current_path = urlsplit(page.get('finalUrl') or url).path.rstrip('/')
    return {
        _normalized(link.get('text'))
        for link in page.get('links', [])
        if isinstance(link, dict) and link.get('text')
        for path in [urlsplit(_url(link.get('url'))).path]
        if re.match(r'^/(?:[^/]+/)?(?:blog|news|articles)/[^/]+', path)
        and path.rstrip('/') != current_path
    }


def _is_catalog_or_index_quote(quote, linked_titles):
    quote = _normalized(quote)
    return quote in linked_titles or bool(MODEL_DIRECTORY.search(quote))


def _quote_attributable(quote, full_text, company):
    """Do not turn an interviewee's prior-employer work into site-owner products.

    A historical first-person scope remains unresolved until an explicit
    current-company section or product statement changes the attribution.
    Ordinary product announcements without such a scope are unaffected.
    """
    quote, full_text = _normalized(quote), _normalized(full_text)
    position = full_text.find(quote)
    if not quote or position < 0:
        return False
    names = _names(company)

    def explicit_current(fragment):
        for name in names:
            pattern = re.escape(_key(name))
            if name[-1:].isascii():
                pattern += r'(?![a-z0-9])'
            if re.search(pattern + r'\s*(?:(?:has|have|is|are|now|currently|just|recently)\s+)*'
                         r'(?:offer\w*|provid\w*|develop\w*|launch\w*|releas\w*|build\w*|built|'
                         r'正式推出|推出|发布|提供|研发|开发|销售)', _key(fragment)):
                return True
        return False

    # This is explicit attribution to the current company, not an assumption
    # that the speaker's "we" means the publisher of the page.
    if explicit_current(quote):
        return True
    previous = re.compile(
        r'前雇主|前东家|上一家公司|上家公司|此前曾在|此前在.{1,35}任职|曾在.{1,35}任职|'
        r'\b(?:former employer|previous employer|previous company|previous job|previous role|'
        r'before (?:founding|starting)|prior to (?:founding|starting))\b', re.I)
    employment = re.compile(
        r'\b(?:i|you|he|she)\s+(?:(?:had|first|previously|initially)\s+)*'
        r'(?:joined|worked\s+(?:at|for)|was employed by)\s+([a-z][a-z0-9 &\'’.-]{1,70})', re.I)
    historical = False
    # Process events in reading order. Question marks terminate interview
    # questions, and product/company statements can safely reset the scope.
    context = full_text[:position + len(quote)]
    for fragment in re.split(r'(?<=[。.!?！？])\s*', context):
        if not fragment:
            continue
        historical_here = bool(previous.search(fragment))
        for match in employment.finditer(fragment):
            employer = match[1].strip(' .')
            if not re.match(r'(?:our|this|the current)\s+(?:company|team)\b', employer, re.I) and not _has_name(employer, names):
                historical_here = True
        if historical_here:
            historical = True
            continue
        current_question = bool(re.search(r'[?？]\s*$', fragment) and _has_name(fragment, names))
        if explicit_current(fragment) or current_question:
            historical = False
    return not historical


def _supports(direction, aliases, text, company):
    # Retain the grammatical subject while masking industry words inside a
    # company name. A third party's release on our site is not our product.
    for name in sorted(_names(company), key=len, reverse=True):
        text = re.sub(re.escape(name), '__company__', text, flags=re.I)
    text = _key(text)
    if SOURCE_INSTRUCTIONS.search(text):
        return False
    if _internal_model_component(direction, text):
        return False
    for term in [direction, *aliases, *DIRECTION_CUES.get(direction, [])]:
        term = _key(term)
        if not _affirmed(text, term):
            continue
        for match in _term_matches(text, term):
            before = re.split(r'[。.!?;；\n]', text[max(0, match.start()-400):match.start()])[-1]
            after = re.split(r'[。.!?;；\n]', text[match.end():match.end()+160])[0]
            matched = match.group()
            # Require a named series and the bound issuer as developer.
            if term == '流量采集汇聚与分发设备' and not (
                    re.fullmatch(r'[a-z][a-z0-9-]*(?: [a-z0-9-]+){0,2}系列产品是__company__研发的一款高密度', before)
                    and re.match(r'[,，。]|$', after)):
                continue
            clause = before + matched + after
            if not _affirmed(clause, term):
                continue
            prospective = re.search(
                r'愿景|希望|梦想|旨在|目标是|拟|计划|未来|将(?:与|和|要|会|于|在)?|'
                r'\b(?:hope\w*|aspir\w*|aim\w*|intend\w*|wish\w*|vision|mission|goal|objective|ambition|will|would|'
                r'plans? to|planning to|expects? to|expected to|next year)\b', before)
            current_development = re.search(
                r'目前(?:仍)?(?:处于)?研发中|正在研发|已(?:开始|进入)研发|'
                r'\b(?:currently developing|currently under development|already in development)\b', clause)
            if prospective and not current_development:
                continue
            # In "以 X 为底座" the model X is a dependency. The closing
            # complement establishes that role even without a preceding use verb.
            if re.match(r'\s*(?:作为|作|为)(?:底座|基础|依赖|支撑|输入|训练素材|训练数据)', after):
                continue
            # "适配 X 控制的机器人" supplies the robot; X is its dependency.
            # Do not reject "开发适配控制器的 X", whose delivered head is X.
            if re.search(r'适配\s*$', before) and re.match(r'\s*(?:控制|驱动|引导)的', after):
                continue
            if direction in {'训练数据', '数据采集与标注', '合成与仿真数据', '具身训练数据',
                             '数据采集与管理', '仿真与合成数据', '大数据'}:
                # Internal collection/research is an input to a company's
                # product, not automatically an independently supplied data
                # business. Require an explicit deliverable or supply verb.
                carrier = re.search(r'平台|产品|服务|工具|数据集|\b(?:platform|products?|services?|tools?|datasets?|api)\b', clause)
                supplied = re.search(r'提供|交付|销售|售卖|许可|开放|'
                                     r'\b(?:offer\w*|provid\w*|suppl\w*|sell\w*|licens\w*)\b', before)
                internal = re.search(r'内部(?:研发|训练|采集)|自身(?:研发|训练)|用于自(?:有|研)|'
                                     r'\b(?:internal research|our own (?:research|training)|for our (?:robots?|models?)|'
                                     r'to (?:fuel|train|advance|improve|power|support)[^.;\n]{0,90}\bour\b[^.;\n]{0,30}\bmodels?)\b', clause)
                if internal or not (carrier or supplied):
                    continue
            component = direction in {
                '灵巧手', '末端执行器', '关节与执行器', '机器人关节模组', '关节模组', '机器人执行器',
                '精密减速器', '机器人精密传动', '机器人运动控制部件', '机器人伺服电机',
                '机器人减速器', '机器人丝杠', '末端执行器与关节', '机器人灵巧手与执行器'}
            if component:
                internal_part = re.search(
                    r'从[^。；;\n]{0,60}到(?:整机|本体)|全自研|全栈自研|内部(?:团队|研发)|自用|'
                    r'用于自(?:有|研)|\b(?:in-house components?|internal (?:team|development)|for our (?:robots?|hardware))\b', clause)
                separate_release = re.search(r'(?:推出|发布|提供|交付|销售|供应)[^，,。；;\n]{0,32}$|'
                                             r'\b(?:offer\w*|provid\w*|sell\w*|suppl\w*|releas\w*|launch\w*)\b[^,;\n]{0,40}$', before)
                independent_supply = re.search(r'独立(?:供货|交付|产品)|对外(?:提供|销售|供应)|'
                                               r'\b(?:standalone product|sold separately|supplied to customers)\b', after)
                dependent = re.search(r'(?:包含|搭载|配备|采用|使用)[^，,。；;\n]{0,24}$|'
                                      r'\b(?:include\w*|equipped with|using|incorporat\w*)\b[^,;\n]{0,25}$', before)
                if internal_part and not (independent_supply or (separate_release and not dependent)):
                    continue
            # A model may be a customer, dependency, or an investment subject.
            # Its presence in a product paragraph does not mean we supply it.
            own = list(re.finditer(r'自研|自有|自主(?:研发|开发)|旗下|我们的?|本公司|推出|发布|提供|开发|研发|销售|打造|'
                                  r'产品(?:是|为|包括|[:：])|平台(?:是|为)|'
                                  r'\bour\b|\b(?:introduc\w*|launch\w*|releas\w*|offer\w*|provid\w*|develop\w*|'
                                  r'build(?:s|ing)?|built|creat(?:e|es|ed|ing)|designed|proprietary|in-house|present\w*)\b|\bis an?\b', before))
            action_own = [item for item in own if item.group() not in {
                '我们', '我们的', '本公司', 'our', '自有', '旗下', 'proprietary', 'in-house'}
                and not (item.start() and before[item.start() - 1] in '-‐‑–—')]
            objects = list(re.finditer(r'(?<![名称因认成作之])为|针对|基于|使用|采用|兼容|支持|赋能|面向|用于|服务于|利用|投资|'
                                      r'\b(?:for|us(?:e|es|ed|ing)|in which|where|supports?|supporting|integrat\w*|based on|'
                                      r'(?:powered|empowered|enabled|driven) by|built on|build(?:s|ing)? on|'
                                      r'invest\w* in|customers? use|customers? build|customers? train)\b', before))
            if objects and (not action_own or objects[-1].end() >= action_own[-1].end()):
                continue
            relative = re.split(r'\b(?:in which|where)\b', before)
            if len(relative) > 1 and not re.search(
                    r'\b(?:we|our company|__company__)\b.{0,25}\b(?:offer\w*|provid\w*|develop\w*|build|built|launch\w*|releas\w*)\b',
                    relative[-1]):
                continue
            if re.search(r'(?:客户|用户|合作伙伴|竞争对手)(?:使用|构建|训练|研发|的)|'
                         r'\b(?:customers? (?:use|build|train|develop)|customers?[\'’]s?|competitor[\'’]?s?|partner[\'’]s)\b', before):
                continue
            # An earlier "we" must not lend ownership to a later partner's
            # announcement in the same sentence.
            if re.search(r'(?<![为向给对])(?:合作伙伴|客户|用户|竞争对手|第三方)[^，,；;\n]{0,30}'
                         r'(?:推出|发布|提供|开发|研发|销售|打造)|'
                         r'\b(?:partners?|customers?|competitors?|third.part(?:y|ies))\b[^,;\n]{0,40}'
                         r'\b(?:launch\w*|releas\w*|introduc\w*|offer\w*|provid\w*|sell\w*|suppl\w*|develop\w*|build\w*)\b', before):
                continue
            if re.match(r'\s*(?:的)?(?:研发|开发|训练|标注|测试|评测|仿真|模拟|设计|验证|控制|数据采集)'
                        r'(?:(?:与|和|及|、|/)(?:研发|开发|训练|标注|测试|评测|仿真|模拟|设计|验证|控制|数据采集))*'
                        r'(?:服务|工具|软件|平台|系统)|'
                        r'\s+(?:development|training|annotation|evaluation|simulation|design|validation|control|data collection)'
                        r'(?:\s*(?:and|/|&)\s*(?:development|training|annotation|evaluation|simulation|design|validation|control|data collection))*'
                        r'\s+(?:services?|tools?|software|platforms?|systems?)\b', after):
                continue
            if (component or direction in {'人形机器人', '四足机器人', '机器人本体', '机器人整机', '计算与控制硬件'}) and re.match(
                    r'\s*(?:的)?(?:(?:核心|通用|全栈|端到端|高性能|基础|操作|控制|运动|感知|行为|导航|定位|数据|采集|数采|训练|智能)[\s\-]*){0,6}'
                    r'(?:软件|模型|算法|策略|系统|平台|手套|模块|组件|零部件|产业链|行业生态)|'
                    r'\s+(?:(?:generalist|general-purpose|universal|full-stack|foundation|control|motion|manipulation|'
                    r'data|collection|training|simulation)\s+){0,6}(?:software|models?|algorithms?|polic(?:y|ies)|systems?|platforms?|gloves?)\b', after):
                continue
            # Short official product headings are declarations too. Longer
            # statements need an ownership/delivery predicate before the noun.
            subjects = _self_subjects(before)
            self_subject = subjects[0] if subjects else None
            # Product announcements may omit the company subject at the start
            # ("Introducing ..."). A named external subject cannot do so.
            implicit = False
            if action_own:
                prefix = before[:action_own[0].start()].strip(' :：,，')
                implicit = bool(re.fullmatch(r'(?:今天|今日|现|现已|正式|全新|today|now|newly|now available|we are proud to|we are excited to)?', prefix))
            # A distant "our" or "we" in a research/background paragraph
            # does not assign every later keyword to an independently supplied
            # product. Possessive declarations must be adjacent to the object.
            adjacent_possessive = re.search(r'(?:我们的|本公司的|自有|旗下|\bour\b|\bproprietary\b|\bin-house\b)'
                                            r'[^，,。；;\n]{0,45}$', before)
            clause_start = max(before.rfind(','), before.rfind('，')) + 1
            local_actions = [item for item in action_own if item.start() >= clause_start]
            subject_before_predicate = False
            if local_actions:
                predicate = local_actions[-1]
                local_subject = any(clause_start <= subject.start() < predicate.start() for subject in subjects)
                prefix = before[clause_start:predicate.start()].strip()
                inherited = bool(subjects and re.fullmatch(
                    r'(?:并|并且|同时|也|还|进一步|正式|现已|then|also|and|now|officially)?\s*', prefix))
                subject_before_predicate = local_subject or inherited
            appositive = bool(action_own and not local_actions and re.match(
                r'\s*(?:an?\b|our\b|一款|一种|一台|一个)', before[clause_start:])
                and any(subject.start() < action_own[-1].start() for subject in subjects))
            owned = bool((local_actions and (subject_before_predicate or implicit)) or appositive or adjacent_possessive)
            # Chinese company descriptions commonly put the R&D predicate
            # after a list of the objects, e.g. "公司专注于人形机器人的自主研发".
            post_owned = bool(self_subject and re.match(
                r'(?:(?!客户|伙伴|第三方).){0,45}(?:的)?(?:自主研发|自主开发|自研|自主生产|研发[、和及与]生产)', after))
            if not own and post_owned and not re.search(r'为|针对|基于|采用|使用|面向|用于|服务于', before):
                owned = True
            if re.search(r'支持.{0,30}(?:推出|发布|研发)|\bsupport\w* .{0,30}(?:launch|release|develop)', before):
                owned = False
            named_title = (len(clause) <= 90 and not after.strip(' .。') and re.fullmatch(
                r'[a-z][\w.-]*(?: [a-z0-9][\w.-]*){0,3}: (?:[a-z-]+,? ){0,5}', before))
            heading = (len(clause.strip()) <= max(45, len(term)+20) or named_title) and not re.search(
                r'客户|合作伙伴|竞品|竞争对手|愿景|战略|发布|推出|提供|销售|研发|负责|采用|来自|第三方|'
                r'产业链|生态|布局|探索|覆盖|资金用于|从.{0,50}到|'
                r'customer|partner|competitor|strategy|vision|\b(?:releas\w*|launch\w*|offer\w*|provid\w*|develop\w*|from|is|are)\b', clause)
            if owned or (heading and not objects):
                return True
    return False


def _supports_named_definition(direction, aliases, name, quote, page):
    """Match a named definition anchored by the same first-party product introduction."""
    if not name or not re.fullmatch(r'[A-Za-z][A-Za-z0-9 .+°-]{1,45}', name):
        return False
    path = urlsplit(page.get('finalUrl', '')).path
    product_path = re.match(r'^/(?:[a-z]{2}(?:-[a-z]{2})?/)?products?/', path)
    if path not in {'', '/'} and not product_path:
        return False
    name_pattern = re.escape(name)
    headings = [r'^Meet ' + name_pattern + r', (?:our|your) [^\n]{3,60}$']
    if product_path:
        headings.extend((r'^' + name_pattern + r' [–—-] [^\n]{3,85}$',
                         r'^What is ' + name_pattern + r'\?$'))
    definition = r'^' + name_pattern + r' is an? '
    return bool(any(re.search(heading, page.get('text', ''), re.I | re.M) for heading in headings)
                and re.match(definition, quote, re.I) and _supports(direction, aliases, quote, {'name': name}))


def _supports_app_definition(direction, aliases, name, quote, page, company):
    if not name or not _app_policy_operator(page, company):
        return False
    heading = next(iter(_text(page.get('text')).splitlines()), '')
    title = re.escape(_key(name)) + r'\s*(?:[-–—]\s*)?(?:用户(?:服务)?协议|隐私政策)'
    return (bool(re.fullmatch(title, _key(heading))) and _has_name(quote, [name])
            and _supports(direction, aliases, quote, {'name': name}))


def _supports_mobile_robot_spec(direction, name, quote, page):
    """Treat one first-party model's indoor robot spec as a complete product."""
    if direction != '移动机器人' or not re.fullmatch(r'[a-z][a-z0-9. -]{1,40}', name, re.I):
        return False
    if not re.match(r'^/(?:[a-z]{2}(?:-[a-z]{2})?/)?products?/', urlsplit(page.get('finalUrl', '')).path):
        return False
    text = _key(quote)
    return (bool(re.match(re.escape(_key(name)) + r'\s+在\s*3d\s*空间中的移动能力', text))
            and bool(re.search(r'机器人室内最大速度\s*[\d.]+\s*m/s', text))
            and not re.search(r'竞品|第三方|对标|客户的|拟采购|待研', text)
            and any(_key(line) == _key(name) for line in page.get('text', '').splitlines()))


def _supports_power_market_product(direction, name, quote, company):
    if direction != '工程与行业软件' or not name:
        return False
    text = _key(quote)
    owner, _, _ = text.partition('以电力交易垂域模型为核心')
    if not owner.startswith('底层是') or owner[3:].strip() not in {_key(n) for n in _names(company)}:
        return False
    return bool(re.search(r'以电力交易垂域模型为核心.{0,280}这些能力已落地为[^。]{0,120}[“\"]'
                          + re.escape(_key(name)) + r'[”\"](?:智能量化交易系统|交易智能体)(?=[、,，。\s])', text))


def _supports_at(direction, aliases, text, company, start, end):
    """Validate one category occurrence without borrowing another product's verb."""
    normalized = _key(text)
    spans = set()
    for term in [direction, *aliases, *DIRECTION_CUES.get(direction, [])]:
        spans.update((match.start(), match.end()) for match in _term_matches(normalized, term)
                     if match.end() <= start or match.start() >= end)
    for left, right in sorted(spans, reverse=True):
        normalized = normalized[:left] + ('_' * (right - left)) + normalized[right:]
    return _supports(direction, aliases, normalized, company)


def _supported_facet(values, quotes):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and 0 < len(value) <= 50
                              and any(_affirmed(quotes, term) for term in [value, *FACET_CUES.get(value, [])])))[:8]


def _stage(value, quotes):
    cues = {'已发布': ['已发布', '正式发布', '发布', '推出', '现已', 'now available', 'released', 'launched',
                     'introducing', 'introduces', 'introduced'],
            '研发中': ['研发中', '正在研发', '在研', 'under development', 'developing'],
            '预订': ['预订', '预售', 'preorder', 'pre-order', 'early booking'],
            '停止服务': ['停止服务', '停止销售', '停售', '停用', 'discontinued', 'no longer available']}
    if value not in cues:
        return '未明确'
    text = _key(quotes)
    for cue in cues[value]:
        for match in _term_matches(text, cue):
            before = re.split(r'[。.!?;；\n]', text[max(0, match.start() - 80):match.start()])[-1]
            clause = before + match.group()
            if not _affirmed(clause, cue) or re.search(r'(?:尚|暂|仍)?未\s*$|没有\s*$|\bnot\s*$', before):
                continue
            if value != '研发中' and re.search(
                    r'预计|计划|拟|将(?:于|在)?|明年|未来|即将|有望|希望|考虑|'
                    r'\b(?:will|would|plans? to|planning to|expects? to|expected to|aims? to|hopes? to|next year|upcoming)\b', before):
                continue
            return value
    return '未明确'


def _next_check(checked_at, days):
    try:
        date = datetime.fromisoformat(checked_at.replace('Z', '+00:00'))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return (date + timedelta(days=days)).isoformat().replace('+00:00', 'Z')
    except (ValueError, AttributeError):
        return ''


def business_status(products):
    """Count demonstrated businesses without turning ancestor labels into peers.

    This affects only the summary status. Every independently scoped product
    fact and its original classification remains intact.
    """
    rows = [product for product in (products or []) if isinstance(product, dict)]
    named = {_key(product.get('productName')) for product in rows if _text(product.get('productName'))}
    if len(named) > 1:
        return 'multi_business'
    if named and all(_text(product.get('productName')) for product in rows):
        # Multiple supported descriptions of the same named product are not
        # multiple products or businesses merely because their paths differ.
        return 'verified'
    paths = set()
    for product in rows:
        root, group, direction = (_text(product.get(field)) for field in ('rootId', 'group', 'direction'))
        if not group or not direction:
            root, group, direction = 'topic', _text(product.get('topicGroup')), _text(product.get('topicDirection'))
        if not group or not direction:
            continue
        if group == '机器人整机' and direction in {'机器人整机', '机器人本体'}:
            direction = '机器人整机'
        paths.add((root, group, direction))
    # "Foundation model" and "robot hardware" are umbrella disclosures.
    # A more specific path may describe the same unnamed product; the broader
    # statement is neither upgraded nor counted as a separate business.
    for root, group, generic in [('ai', '基础与专用模型', '基础模型'),
                                 ('robotics-automation', '机器人整机', '机器人整机'),
                                 ('topic', '机器人整机', '机器人整机')]:
        if any(path_root == root and path_group == group and direction != generic
               for path_root, path_group, direction in paths):
            paths.discard((root, group, generic))
    return 'multi_business' if len(paths) > 1 else 'verified'



# Exact issuer, canonical product URL, label, model and literal quote reviewed together.
_REVIEWED_DEFINITIONS = frozenset({
    '7bca2ff220247c7d0c6fc90997df55ce503f9539c5bdfb2863a79513b99d8418',  # 宜联生物 YL201
    '8923c944b077ae7655dbc92078ee803a17355d75160df497b7b06f8cc3ce0834',  # 博创智能 BD超级电动注塑机
    'e711daedaf66d4432a85a5cc148caf73c6ead73fa06cfa46515e2694464ce309',  # 中瑞宏芯半导体 碳化硅肖特基二极管
    '09bc3b6b0f6e9c52c2cd534b63e8c97d34e80a66bd0683f53cc676d838e6d237',  # 中瑞宏芯半导体 碳化硅 MOSFET
    '13c99d3be7997da779e0456cb0489b61dad96daf48925783ccac7e2484cc8d9b',  # 芯源微 KS-FT18-300 堆叠式涂胶显影机
    'a6f4ef9f83a1ce65cb958f301b7bd1cda3376929c681be96b4df95b57050e155',  # 正元智慧 易通云平台
})


def _reviewed_definition(company, page, label, name, quote):
    if not page or not name or not company.get('registeredName'):
        return False
    if any(company.get(f) for f in ('namesakes','identityWarning','redirect','identityCandidates','legalCandidates')):
        return False
    url = page.get('finalUrl', '')
    key = [company.get('companyId'), company['registeredName'], company.get('name'), url, name, label, quote]
    raw = json.dumps(key, ensure_ascii=False, separators=(',', ':')).encode()
    if sha256(raw).hexdigest() not in _REVIEWED_DEFINITIONS:
        return False
    if (page.get('sourceOwnership', {}).get('kind') != 'official'
            or not _legal_binding(page, company) or not _excerpt(quote, page.get('text',''))
            or sha256(page['text'].encode()).hexdigest()!=page.get('contentHash')):
        return False
    text = ' '.join(normalize('NFKC', page['text']).split())
    if normalize('NFKC', company['registeredName']) not in text:
        return False
    if label == '机械设备':
        return (name+' 技术居于国际先进水平,直驱电动注塑机 产品特点' in text
                and '直驱开合模技术' in text and '直驱注射技术' in text)
    if label == '半导体设备':
        return name+' KS-FT18为公司自研开发的产品平台' in text and '半导体产线' in text
    if label == '云服务':
        return '云服务解决方案 '+quote+name+'构建了' in text
    if label == '功率半导体':
        return '碳化硅功率半导体' in text[:120] and '自主研发的碳化硅肖特基二极管' in quote
    return label == '抗体药物' and '宣布其自主研发的抗体偶联药物'+name in quote


def validate_proposal(company, proposal, pages, checked_at, *, reviewed_definition=False):
    """Validate a rules proposal against fetched text and return a public entry.

    No network calls, clock reads, record writes, or proposer-declared positive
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
    seen_evidence, linked_titles = {}, {}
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
        if url not in linked_titles:
            linked_titles[url] = _linked_article_titles(page, url)
        if _is_catalog_or_index_quote(quote, linked_titles[url]):
            errors.append('导航清单或转链文章标题不能证明产品归属：' + evidence_id)
            continue
        if not _quote_attributable(quote, text, company):
            errors.append('引句处于访谈或履历的前雇主语境，不能归为当前公司的产品：' + evidence_id)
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
    gap, missing, product_seen = False, False, {}
    stage_by_product = defaultdict(list)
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
        scopes = proposed.get('factQuotes', [])
        scopes = list(scopes) if isinstance(scopes, list) else []
        if proposed.get('factQuote'):
            scopes.append(proposed['factQuote'])
        scopes = list(dict.fromkeys(_text(value) for value in scopes if _text(value)))
        if scopes and any(not any(_excerpt(scope, row['quote'], 2) for row in evidence_rows) for scope in scopes):
            errors.append('产品片段未逐字匹配引用证据')
            missing = True
            continue
        scoped_text = '\n'.join(scopes) if scopes else quotes
        root = _text(proposed.get('rootId')) or entry['rootId']
        group, direction = _text(proposed.get('group')), _text(proposed.get('direction'))
        if _internal_model_component(direction, scoped_text):
            errors.append('模型仅披露为自家产品的内部组件，缺少独立模型供应依据')
            missing = True
            continue
        allowed = roots.get(root, {}).get(group, {})
        def supported_path(label, aliases):
            if not scopes:
                name = _text(proposed.get('productName'))
                return _supports(label, aliases, quotes, company) or any(
                    (_supports_named_definition(label, aliases, name, row['quote'], page)
                     or _supports_app_definition(label, aliases, name, row['quote'], page, company)
                     or _supports_mobile_robot_spec(label, name, row['quote'], page)
                     or _supports_power_market_product(label, name, row['quote'], company)
                     or (reviewed_definition and _reviewed_definition(
                         company, page, label, name, row['quote'])))
                    for row in evidence_rows if row['sourceKind'] == 'official_product'
                    for page in [_page_for(pages, row['url'])])
            terms = [label, *aliases, *DIRECTION_CUES.get(label, [])]
            for row in evidence_rows:
                normalized = _key(row['quote'])
                for scope in scopes:
                    scoped = _key(scope)
                    start = normalized.find(scoped)
                    if start < 0:
                        continue
                    end = start + len(scoped)
                    for term in terms:
                        for match in _term_matches(normalized, term):
                            if start <= match.start() and match.end() <= end and _supports_at(
                                    label, aliases, row['quote'], company, match.start(), match.end()):
                                return True
            return False
        valid_path = direction in allowed and supported_path(direction, allowed[direction])
        topic_group, topic_direction = _text(proposed.get('topicGroup')), _text(proposed.get('topicDirection'))
        topic_allowed = topics.get(topic_group, {})
        valid_topic = topic_direction in topic_allowed and supported_path(topic_direction, topic_allowed[topic_direction])
        if not valid_path:
            gap = True
            errors.append('产品事实已核，但行业路径缺少受控目录或原文支持')
        if (topic_group or topic_direction) and not valid_topic:
            errors.append('具身专题路径缺少受控目录或原文支持')
        name = _text(proposed.get('productName'))
        if name and not _has_name(scoped_text, [name]):
            name = ''
        owns_fact = valid_path or valid_topic or (name and supported_path(name, [])) or (
            direction and supported_path(direction, allowed.get(direction, [])))
        if not owns_fact:
            errors.append('原文无法证明候选产品属于该公司')
            missing = True
            continue
        description = _text(proposed.get('description'))
        if not description or not any(_excerpt(description, e['quote'], 2) for e in evidence_rows):
            description = evidence_rows[0]['quote']
        stage_text = scoped_text
        stage_quote = _text(proposed.get('stageQuote'))
        if stage_quote and any(_excerpt(stage_quote, row['quote'], 2) for row in evidence_rows):
            # A shared launch predicate may apply to a list. Do not borrow it
            # when that same sentence contains multiple lifecycle assertions.
            stated = {stage for stage in STAGES if _stage(stage, stage_quote) == stage and stage != '未明确'}
            if len(stated) <= 1 and (not name or _has_name(stage_quote, [name])):
                stage_text = stage_quote
        stage = _stage(_text(proposed.get('stage')), stage_text)
        product = {'rootId': root, 'group': group if valid_path else '', 'direction': direction if valid_path else '',
                   'productName': name, 'description': description, 'stage': stage,
                   'evidenceRefs': refs, **{facet: _supported_facet(proposed.get(facet), scoped_text) for facet in FACETS},
                   'topicGroup': topic_group if valid_topic else '', 'topicDirection': topic_direction if valid_topic else '',
                   'factsVerified': True, 'pathVerified': bool(valid_path), 'topicVerified': bool(valid_topic)}
        if product['group'] not in {'核心零部件', '机器人整机', '核心硬件与部件', '智能终端'}:
            # A software/model product does not acquire the morphology of the
            # hardware it controls or serves.
            product['forms'] = []
        if scopes:
            product['factQuotes'] = scopes
        # An absent name is not evidence of a shared identity. Keep separately
        # scoped anonymous facts separate so attributes cannot cross products.
        identity = ['name', _key(name)] if name else ['unnamed', _key(scoped_text or description)]
        signature = json.dumps([company_id, root, product['group'], product['direction'], identity,
                                product['topicGroup'], product['topicDirection']], ensure_ascii=False)
        product['id'] = sha256(signature.encode()).hexdigest()[:16]
        stage_by_product[signature].append((stage, max((row.get('publishedOn', '') for row in evidence_rows), default='')))
        prior = product_seen.get(signature)
        if prior is not None:
            for field in ['evidenceRefs', 'factQuotes', *FACETS]:
                prior[field] = list(dict.fromkeys([*prior.get(field, []), *product.get(field, [])]))
            if prior['stage'] == '未明确':
                prior['stage'] = stage
        else:
            product_seen[signature] = product
            entry['products'].append(product)
    conflict = False
    for signature, observations in stage_by_product.items():
        stages = {stage for stage, _ in observations} - {'未明确'}
        if '停止服务' in stages and stages & {'已发布', '预订'}:
            dated = [(stage, date) for stage, date in observations if stage != '未明确']
            if dated and all(date for _, date in dated):
                newest = max(date for _, date in dated)
                latest_stages = {stage for stage, date in dated if date == newest}
                if len(latest_stages) == 1:
                    product_seen[signature]['stage'] = latest_stages.pop()
                    continue
            conflict = True
    if conflict:
        entry.update(status='source_conflict', reason='同一产品存在相互冲突的在售或停用披露，需要补充时点证据。')
    elif entry['products'] and gap:
        entry.update(status='taxonomy_gap', reason='已核准产品原文事实；部分业务路径尚无受控分类或缺少精确分类依据。')
    elif entry['products'] and missing:
        entry.update(status='evidence_gap', reason='已核准部分产品；其余候选业务缺少可绑定的官方原文证据。')
    elif entry['products']:
        # Several anonymous disclosures on one path establish neither equal
        # product identity nor multiple distinct commercial businesses.
        status = business_status(entry['products'])
        entry.update(status=status, reason='已按可绑定主体的官方产品资料核准；产品披露不代表收入、性能或市场份额得到验证。',
                     nextCheckAt=_next_check(checked_at, 30))
    elif identity_failed:
        entry.update(status='identity_conflict', reason='可读来源无法与现有公司主体可靠绑定。')
    elif source_failed or (pages and not any(_text(p.get('text')) for p in pages.values() if isinstance(p, dict))):
        entry.update(status='fetch_error', reason='候选来源读取失败，尚不能完成原文核准。')
    else:
        entry.update(status='evidence_gap', reason='缺少包含明确产品事实、并可绑定公司主体的官方原文短引句。')
        diagnostics = proposal.get('diagnostics')
        if isinstance(diagnostics, dict) and diagnostics.get('status') in {
                'rule_unmatched', 'taxonomy_ambiguous', 'identity_conflict', 'evidence_gap'}:
            entry.update(status=diagnostics['status'], reason=_text(diagnostics.get('reason')) or entry['reason'])
    if isinstance(proposal.get('diagnostics'), dict):
        entry['diagnostics'] = deepcopy(proposal['diagnostics'])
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
        result[key]['validatedRuleVersion'] = _text(entry.get('validatedRuleVersion'))
        result[key]['verifiedRuleVersion'] = (
            _text(entry.get('verifiedRuleVersion')) if already_projected else
            _text(source.get('verifiedRuleVersion') or source.get('validatedRuleVersion'))
            if using_previous else _text(entry.get('validatedRuleVersion')))
        if original_status != status:
            result[key]['taskState'] = original_status
        elif entry.get('taskState'):
            result[key]['taskState'] = entry['taskState']
        if entry.get('sourceLinks'):
            result[key]['sourceLinks'] = deepcopy(entry['sourceLinks'])
        for field in ('diagnostics', 'fetchErrors', 'sourceExclusions'):
            if entry.get(field):
                result[key][field] = deepcopy(entry[field])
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
            research = row.get('research')
            fields = research.get('fields') if isinstance(research, dict) else None
            if isinstance(fields, dict) and isinstance(fields.get('business'), list):
                fields['business'] = [fact for fact in fields['business']
                                      if not (isinstance(fact, dict) and fact.get('classificationProductId'))]
            if not accepted:
                # Reliable fallback facts are already included in accepted by
                # public_index; stale managed facts must not outlive that index.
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
                                  'date': max((e.get('publishedOn', '') for e in refs), default=''),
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
    projection = {'schemaVersion': SCHEMA_VERSION, 'sourceHash': source_hash, 'companies': index, 'coverage': coverage}
    if isinstance(raw.get('inventoryCoverage'), dict):
        projection['inventoryCoverage'] = deepcopy(raw['inventoryCoverage'])
    (records / 'company-classifications.json').write_text(json.dumps(
        projection,
        ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return {**coverage, 'changedShards': changed, 'projectedProducts': products}
