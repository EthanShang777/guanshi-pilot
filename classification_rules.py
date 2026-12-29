"""Deterministic product extraction from identity-bound public documents.

Rules propose only catalogued product paths and literal evidence. Company identity,
ownership, lifecycle and every optional facet are independently checked by the
validator. Missing names and dimensions stay empty; this module calls no services.
"""
import re
from collections import Counter
from functools import lru_cache

# Evidence-contract changes invalidate an in-flight batch before publication.
# The worker fingerprints this file and rechecks affected entries automatically.
RULESET_REVISION = '2026-12-13-speaker-attribution'

from company_classification import (
    DIRECTION_CUES, FACET_CUES, LEGAL_SUFFIX, SOURCE_INSTRUCTIONS,
    _affirmed, _catalog_rows, _has_name, _has_term, _internal_model_component, _is_catalog_or_index_quote, _key, _linked_article_titles, _names, _normalized,
    _official_kind, _quote_attributable, _stage, _supports_at, _term_pattern,
)


# Explicit parent/child relationships resolve a shared synonym, not arbitrary
# scores. A word with two unrelated meanings remains a taxonomy ambiguity.
MORE_SPECIFIC = {
    '灵巧手': {'末端执行器'},
    '具身基础模型': {'具身智能模型', '基础模型'},
    '通用基础模型': {'基础模型'},
    '多模态基础模型': {'基础模型'},
    '生命科学基础模型': {'基础模型'},
    '科研基础模型': {'基础模型'},
    '具身世界与动作模型': {'具身基础模型', '具身智能模型', '基础模型', '世界模型'},
}
FACET_GROUPS = {
    'technology': ('视觉语言动作模型', '多模态', '基础模型', '世界模型', '遥操作',
                   '强化学习', '模仿学习', '检索增强生成', '扩散模型', '端到端'),
    'scenarios': ('工业', '农业', '医疗', '仓储', '物流', '家庭', '教育', '零售', '金融', '科研'),
    'forms': ('人形', '四足', '双臂', '双足', '轮式', '灵巧手', '机械臂', '智能眼镜', '可穿戴'),
    'models': ('API', 'SaaS', '开源', '订阅', '软件许可', '数据服务', '设备租赁', '硬件销售'),
}
PREDICATE = re.compile(
    r'推出|发布|提供|开发|研发|销售|自研|自主生产|打造|产品(?:是|为|包括)|'
    r'\b(?:launch\w*|releas\w*|offer\w*|provid\w*|develop\w*|introduc\w*|build|built|'
    r'design\w*|manufactur\w*|train\w*|creat\w*|is an?)\b', re.I)
TECH_RELATION = re.compile(
    r'采用|基于|使用|搭载|运用|融合|通过|\b(?:using|uses?|based on|powered by|incorporat\w*|'
    r'combines?|with|via|built on|empowered by)\b', re.I)
JOINER = re.compile(r'[,，;；、]|(?:以及|并且|与|和|及)|\b(?:and|plus)\b', re.I)
EXTERNAL_CLAUSE = re.compile(
    r'[,，;；]\s*(?:(?:我们的?)?(?:合作伙伴|客户|用户|竞争对手|第三方)|'
    r'(?:our\s+)?(?:partners?|customers?|competitors?|third.part(?:y|ies))\b)', re.I)
EN_NAME = r'[A-ZΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9]*(?:[._+\-][A-Za-z0-9]+)*(?:\s+[A-Z0-9][A-Za-z0-9._+\-]*){0,3}'
NAME_END = (r'(?=$|\s*[,，。;；:：（(）)」”’"—–|]|\s*\.(?![0-9])|'
            r'\s+(?i:as|our|a|an|the|for|is|are|was|were|with|that|which|has|to)\b|'
            r'是|用于|面向|采用|搭载|具备|开源|已|正式)')
NOUN_MODIFIER = (r'(?:(?:第[一二三四五六七八九十0-9]+代|全新|新一代|通用|专用|高精度|高性能|'
                 r'全尺寸|先进|自主|动作条件|视觉语言动作|旗舰|新款|双臂|双足|智能|多模态|端到端|的)\s*)*')
ASPIRATION = re.compile(r'希望|愿景|致力于未来|计划(?:在|与|将|合作|推出|发布|研发|开发)|'
                       r'未来.{0,120}(?:合作|协同)|将(?:与|和).{0,60}(?:合作|协同)|'
                       r'目标是|目标为|使命是|\b(?:our|the)\s+(?:goal|mission|objective|ambition)\b|'
                       r'\b(?:hopes?|wish(?:es)?|aims?|aspires?|plans?)\b.{0,100}\bto\b|'
                       r'\b(?:will|going to)\b.{0,70}\b(?:launch|release|develop|build)\b', re.I)
FUNDING_PURPOSE = re.compile(
    r'融资|领投|跟投|资金.{0,30}(?:用于|投入)|'
    r'\b(?:funding|financing|fundrais\w*|pre.seed round|seed round|series [a-z] round|'
    r'round led by)\b', re.I)
PRESENT_PRODUCT = re.compile(r'目前.{0,12}(?:研发中|正在研发|已发布|已推出)|正在研发|在研|'
                             r'\b(?:currently (?:develop\w*|offer\w*|provid\w*)|under development|'
                             r'now available|already (?:released|available))\b', re.I)
GENERIC_NAMES = {
    'we', 'our', 'today', 'now', 'new', 'the', 'a', 'an', 'ai', 'api', 'vla', 'saas',
    'robot', 'robots', 'model', 'models', 'platform', 'foundation', 'humanoid',
    'quadruped', 'dexterous', 'introducing', 'product', 'products', 'pro', 'inc',
    'search api', 'retrieval api', 'vision language action', 'vision-language-action',
    'accurate', 'reliable', 'flexible', 'fast', 'secure', 'affordable', 'powerful',
    'advanced', 'simple', 'general', 'generalist', 'intelligent', 'latest', 'efficient',
    'build', 'built', 'train', 'trained', 'develop', 'developed', 'launch', 'launched',
    'release', 'released', 'design', 'designed', 'embodied', 'large', 'visual',
}
PHYSICAL_GROUPS = {'核心零部件', '机器人整机', '核心硬件与部件', '智能终端'}
DEPENDENT_HEAD = re.compile(
    r'^\s*(?:的)?(?:(?:通用|操作|控制|遥操作|视觉|仿真|模拟|数据采集|采集|数采|训练|评测|'
    r'驱动|力反馈|触觉|感知|智能|基础|全栈|生产|与|和|及|/|的)\s*)*'
    r'(?:模型|策略|软件|平台|系统|方案|算法|数据集|手套|采集设备|仿真器)|'
    r'^\s+(?:(?:general.purpose|general|control|manipulation|teleoperation|simulation|'
    r'data collection|training|evaluation|design|and|/|&)\s+)*'
    r'(?:models?|polic(?:y|ies)|software|platforms?|systems?|algorithms?|datasets?|gloves?|simulators?)\b', re.I)
ROBOT_COMPONENT_HEAD = re.compile(
    r'^\s*(?:的)?(?:(?:核心|智能|感知|运动|控制|驱动|执行|关键|通用|内部|底层|硬件|软件)\s*)*'
    r'(?:模块|模组|组件|部件|芯片|控制器|电机|执行器|关节|手部)|'
    r"^\s*(?:['’]s\s*)?(?:(?:core|intelligence|intelligent|control|motion|actuation|internal)\s+)*"
    r'(?:modules?|components?|parts?|chips?|controllers?|actuators?|joints?)\b', re.I)


def index_paths(groups):
    return [(group, direction, aliases, tuple(dict.fromkeys(
        _key(term) for term in [direction, *aliases, *DIRECTION_CUES.get(direction, [])]
        if len(_key(term)) >= 2)))
        for group, directions in groups.items() for direction, aliases in directions.items()]


ROOTS, TOPICS = _catalog_rows()
ROOT_PATHS = {root: index_paths(groups) for root, groups in ROOTS.items()}
TOPIC_PATHS = index_paths(TOPICS)


@lru_cache(maxsize=4096)
def _pattern(term):
    return re.compile(_term_pattern(term), re.I)


def _matches(quote, paths, company, root=''):
    """Keep occurrences separate so a partner cannot borrow our release verb."""
    rows, seen = [], set()
    for group, direction, aliases, terms in paths:
        if _internal_model_component(direction, quote):
            continue
        for term in terms:
            for match in _pattern(term).finditer(quote):
                key = (root, group, direction, match.start(), match.end())
                if key in seen:
                    continue
                seen.add(key)
                # In a compound noun the terminal head determines the
                # deliverable. "Dexterous-hand policy" or a capture glove is
                # not the hardware being controlled, even in a named heading.
                if group in PHYSICAL_GROUPS and DEPENDENT_HEAD.match(quote[match.end():]):
                    continue
                if group == '机器人整机' and ROBOT_COMPONENT_HEAD.match(quote[match.end():]):
                    continue
                before = re.split(r'[,，;；。\n]', quote[:match.start()])[-1]
                after = re.split(r'[,，;；。\n]', quote[match.end():])[0]
                # Chinese dependency and ecosystem phrases have their own
                # objects; a distant release predicate cannot supply these.
                if (re.search(r'以[^，,。；;]{0,60}$', before)
                        and re.search(r'为(?:底座|基础|基座|核心|底层|引擎)', after)):
                    continue
                if (re.search(r'适配\s*$', before)
                        and re.match(r'\s*(?:控制|驱动|引导)的', after)):
                    continue
                if (re.search(r'从[^，,。；;]{0,40}$', before)
                        and re.search(r'到[^，,。；;]{0,60}(?:生态|体系|闭环|布局|积累|能力|自研)', after)):
                    continue
                if re.search(r'(?:提升|优化|改善|提高|增强)\s*$', before):
                    continue
                # The 大 in 扩大/增大/加大/放大 belongs to a verb, not the
                # beginning of the controlled noun 大数据.
                if term == '大数据' and re.search(r'[扩增加放]$', quote[:match.start()]):
                    continue
                # A tool for simulating/designing a thing is not that thing.
                if re.match(r'\s*(?:的)?(?:仿真|模拟|设计)(?:软件|平台|工具|服务)|'
                            r'\s+(?:simulation|design)\s+(?:software|platforms?|tools?|services?)\b',
                            quote[match.end():], re.I):
                    continue
                if not _supports_at(direction, aliases, quote, company, match.start(), match.end()):
                    continue
                quality = 3 if term == _key(direction) else (2 if term in {_key(a) for a in aliases} else 1)
                rows.append({'rootId': root, 'group': group, 'direction': direction,
                             'start': match.start(), 'end': match.end(), 'term': term,
                             'quality': quality})
    return rows


def _resolve(rows, company):
    """Resolve overlapping noun phrases, retaining independent product nouns."""
    components = []
    for row in sorted(rows, key=lambda item: (item['start'], item['end'])):
        if components and row['start'] < max(item['end'] for item in components[-1]):
            components[-1].append(row)
        else:
            components.append([row])
    chosen, ambiguous = [], []
    for component in components:
        length = max(row['end'] - row['start'] for row in component)
        candidates = [row for row in component if row['end'] - row['start'] == length]
        best = max(row['quality'] for row in candidates)
        candidates = [row for row in candidates if row['quality'] == best]
        candidates = [row for row in candidates if not any(
            row['direction'] in MORE_SPECIFIC.get(other['direction'], set())
            for other in candidates if other is not row)]
        # Identical directions can appear under several historical industry
        # roots. Preserve the company's root where it supplies the same path.
        if len({row['direction'] for row in candidates}) == 1:
            same_root = [row for row in candidates if row['rootId'] == company.get('rootId')]
            if same_root:
                candidates = same_root
            elif len({row['rootId'] for row in candidates}) > 1:
                # Product-native roots for explicitly robotic and AI products.
                direction = candidates[0]['direction']
                canonical = ('robotics-automation' if '机器人' in direction or direction == '灵巧手'
                             else 'ai' if '模型' in direction or '智能体' in direction else '')
                native = [row for row in candidates if row['rootId'] == canonical]
                if native:
                    candidates = native
        unique = {(row['rootId'], row['group'], row['direction']): row for row in candidates}
        if len(unique) == 1:
            chosen.append(next(iter(unique.values())))
        elif unique:
            ambiguous.append({'term': component[0]['term'],
                              'paths': [list(path) for path in sorted(unique)]})
    return sorted(chosen, key=lambda row: (row['start'], row['end'])), ambiguous


def _independent_mentions(quote, rows):
    """A relative clause can describe a product again without creating another."""
    result = []
    for row in rows:
        if result:
            previous = result[-1]
            same_path = all(row[key] == previous[key] for key in ('rootId', 'group', 'direction'))
            between = quote[previous['end']:row['start']]
            reference = re.search(r'[,，]\s*(?:(?:which|that|it)\b|它|该产品|该机器人|该型号|这款|其)', between, re.I)
            if same_path and reference and not re.search(
                    r'推出|发布|提供|销售|研发|\b(?:launch\w*|releas\w*|offer\w*|provid\w*|develop\w*)\b',
                    between[reference.end():], re.I):
                continue
        result.append(row)
    return result


def path_for(quote, paths, company):
    """Compatibility helper for callers needing exactly one controlled path."""
    matches, _ = _resolve(_matches(quote, paths, company), company)
    return (matches[0]['group'], matches[0]['direction']) if len(matches) == 1 else (None, None)


def _clean_name(value):
    value = value.strip(' \t\n,，;；:：.。\"“”‘’「」《》（）()')
    value = re.sub(r'^(?:Our|The|New)\s+', '', value)
    if (not 2 <= len(value) <= 64 or _key(value) in GENERIC_NAMES
            or re.fullmatch(r'\d+(?:st|nd|rd|th)?(?: generation)?', value, re.I)
            or len(re.findall(r'[—–→]|->|=>', value)) >= 2):
        return ''
    return value


def _product_name(quote, row, left=0, right=None):
    """Names need an explicit noun relation; category labels are never names."""
    right = len(quote) if right is None else right
    before, after = quote[left:row['start']], quote[row['end']:right]
    if row['term'] == '流量采集汇聚与分发设备':
        series = re.fullmatch(r'(' + EN_NAME + r')系列产品是.{2,60}研发的一款高密度', before)
        return _clean_name(series[1]) if series else ''
    # Do not take the first word of a quoted category description as a brand
    # (e.g. "Embodied" from "Embodied World Model").
    for quoted in re.finditer(r'[「“‘\"]([^\n「」“”‘’\"]{2,70})[」”’\"]', quote):
        if quoted.start() < row['start'] and row['end'] < quoted.end():
            return ''
    # Chinese model identifiers before the product category, e.g. A型 / X1型.
    match = re.search(r'([A-Za-z][A-Za-z0-9_\-]*型)\s*$', before)
    if match:
        return match[1]
    # A product-page title can separate the name from its type with a colon or
    # pipe. The body still has to pass the independent source and path checks.
    title = re.fullmatch(r'\s*(' + EN_NAME + r')\s*[:：|]\s*[^|]{0,60}', before)
    if title:
        return _clean_name(title[1])
    # Named release prefixes and suffixes, including Figure 03 / DexHand021 Pro.
    match = re.match(r'\s*(?:[-—–:]\s*)?(?:[（(「“‘\"])?(' + EN_NAME + r')' + NAME_END, after)
    if match:
        name = _clean_name(match[1])
        if name:
            return name
    match = re.search(r'(' + EN_NAME + r')\s*' + NOUN_MODIFIER + r'$', before)
    if match:
        name = _clean_name(match[1])
        if name:
            return name
    # Quotes may describe a workflow, slogan or customer testimony. Only an
    # adjacent product noun or an explicit naming construction establishes a name.
    quoted = r'[「“‘\"]([^\n「」“”‘’\"]{2,50})[」”’\"]'
    quoted_matches = [re.search(quoted + r'\s*(?:的)?' + NOUN_MODIFIER + r'$', before),
                      re.match(r'\s*' + quoted, after),
                      re.search(r'(?i:名为|命名为|called|named)\s*' + quoted, before)]
    for match in quoted_matches:
        if match:
            name = _clean_name(match[1])
            if name and not _has_term(name, [row['direction'], row['term']]):
                return name
    announcement = re.search(
        r'(?i:(?:introduc\w*|launch\w*|releas\w*|develop\w*|design\w*|built|build|'
        r'train\w*|creat\w*|推出|发布|研发|构建|训练|名为|命名为))\s*'
        r'(?i:(?:our|the|a|an|its|first|new|prototype(?:\s+of)?)\s+)*(' + EN_NAME + r')' + NAME_END, before)
    if announcement:
        return _clean_name(announcement[1])
    appositive = re.search(r'(?:^|[;；])\s*(' + EN_NAME + r'),\s*(?i:our)\s+'
                          r'(?i:(?:ai\s+)?(?:system|model|product|robot|platform))\b', before)
    if appositive:
        return _clean_name(appositive[1])
    # A brand explicitly defined as a product can share the company name.
    definition = re.search(r'(' + EN_NAME + r')\s+(?i:is an?)\s+', before)
    if definition:
        return _clean_name(definition[1])
    return ''


def _strong_heading_name(name, quote):
    # Generic marketing headings often start with a capitalized adjective.
    # A predicate-free heading needs a model number, a distinctive mixed-case
    # token or a quoted name; arbitrary title case is not product identity.
    return bool(name and (re.search(r'\d|[a-z][A-Z]|[A-Za-z]型', name)
                          or any(mark + name in quote for mark in ('“', '「', '"', '‘'))))


def _product_declaration(quote, row):
    """An unnamed concept needs a relevant product declaration.

    A verb after the object may belong to another platform or to internal
    research. Only a bounded Chinese postposed R&D construction can establish
    that relation; shared opening release lists continue to use their verb.
    Ownership and the verb's actual subject remain the validator's checks.
    """
    if PREDICATE.search(quote[:row['start']]):
        return True
    if re.match(r'[^,，。.!?;；\n]{0,45}(?:自主研发|自主开发|自研|自主生产|研发[、和及与]生产)',
                quote[row['end']:]):
        return True
    name = _product_name(quote, row)
    return _strong_heading_name(name, quote) or bool(
        name and re.match(re.escape(name) + r'\s*[:：]', quote)
        and not quote[row['end']:].strip(' .。') and len(quote) <= 100)


def _scopes(quote, rows):
    """Keep each product's modifiers in its own original contiguous fragment."""
    starts, ends = [0], []
    for previous, current in zip(rows, rows[1:]):
        between = quote[previous['end']:current['start']]
        joins = list(JOINER.finditer(between))
        ends.append(previous['end'] + joins[-1].start() if joins else current['start'])
        starts.append(previous['end'] + joins[-1].end() if joins else current['start'])
    ends.append(len(quote))
    scopes = []
    for left, right in zip(starts, ends):
        external = EXTERNAL_CLAUSE.search(quote, left, right)
        if external:
            right = external.start()
        scopes.append((left, right, quote[left:right].strip(' \t,，;；、')))
    return scopes


def _facets(scope, direction, group):
    output = {facet: [] for facet in FACET_GROUPS}
    for facet, values in FACET_GROUPS.items():
        # Forms describe the delivered physical object. A controller or model
        # does not acquire its customer's robot morphology from the same line.
        if facet == 'forms' and group not in PHYSICAL_GROUPS:
            continue
        for value in values:
            terms = [value, *FACET_CUES.get(value, [])]
            if not any(_affirmed(scope, term) for term in terms):
                continue
            if facet == 'technology' and '模型' not in direction:
                # A data provider serving foundation models does not thereby
                # own a foundation model technology stack.
                positions = [match.start() for term in terms
                             for match in _pattern(term).finditer(scope)]
                if not any(TECH_RELATION.search(scope[max(0, start - 55):start]) for start in positions):
                    continue
            output[facet].append(value)
    return output


def _stage_for(scope, quote, shared):
    source = quote if shared else scope
    # Explicit discontinuation/development/preorder outrank a bare release word.
    for value in ('停止服务', '研发中', '预订', '已发布'):
        if _stage(value, source) == value:
            return value, source
    return '未明确', scope


def _merge_same_product(target, incoming):
    for field in ('evidenceRefs', 'factQuotes', *FACET_GROUPS):
        target[field] = list(dict.fromkeys(target.get(field, []) + incoming.get(field, [])))
    if target['stage'] == '未明确' and incoming['stage'] != '未明确':
        target.update(stage=incoming['stage'], stageQuote=incoming['stageQuote'])


def _specific_named_products(products):
    """One named model keeps its most specific supported controlled path.

    This only combines explicit parent/child paths in the same product group.
    Unnamed observations and unrelated product paths are never joined.
    """
    removed = set()
    for index, product in enumerate(products):
        if not product['productName']:
            continue
        targets = [candidate for candidate in products
                   if candidate is not product
                   and candidate['rootId'] == product['rootId']
                   and candidate['group'] == product['group']
                   and _key(candidate['productName']) == _key(product['productName'])
                   and product['direction'] in MORE_SPECIFIC.get(candidate['direction'], set())]
        targets = [candidate for candidate in targets if not any(
            candidate['direction'] in MORE_SPECIFIC.get(other['direction'], set())
            for other in targets if other is not candidate)]
        if len(targets) != 1:
            continue
        target = targets[0]
        # Preserve competing lifecycle observations for the validator rather
        # than choosing an undated release/discontinuation by traversal order.
        if (target['stage'] != '未明确' and product['stage'] != '未明确'
                and target['stage'] != product['stage']):
            continue
        _merge_same_product(target, product)
        removed.add(index)
    return [product for index, product in enumerate(products) if index not in removed]


def _sentences(text):
    # Keep source spelling; normalize only whitespace, as the validator does.
    for line in re.split(r'\n|(?<=[。！？!?；;])\s*|(?<=\.)\s+(?=[A-Z“\"‘])', text):
        line = _normalized(line)
        if 8 <= len(line) <= 600:
            yield line


def propose(company, pages):
    products, evidence, by_product = [], [], {}
    names = _names(company)
    legal_names = [name for name in names if LEGAL_SUFFIX.search(name)]
    requires_legal = bool(company.get('namesakes') or company.get('identityCandidates'))
    counts = Counter(readablePages=0, boundPages=0, productStatements=0, matchedProducts=0,
                     ambiguousMatches=0, unmatchedStatements=0)
    ambiguities = []
    for url, page in pages.items():
        if not isinstance(page, dict) or not isinstance(page.get('text'), str) or page.get('error'):
            continue
        counts['readablePages'] += 1
        lines = list(_sentences(page['text']))[:1800]
        subject = next((line for line in lines if len(line) <= 300 and _has_name(line, legal_names)), '')
        if not subject and not requires_legal:
            subject = next((line for line in lines if len(line) <= 300 and _has_name(line, names)), '')
        if not _official_kind(company, page, url, pages, subject):
            continue
        counts['boundPages'] += 1
        linked_titles = _linked_article_titles(page, url)
        for quote in lines:
            if (_is_catalog_or_index_quote(quote, linked_titles)
                    or not _quote_attributable(quote, page['text'], company)
                    or SOURCE_INSTRUCTIONS.search(quote) or FUNDING_PURPOSE.search(quote)
                    or (ASPIRATION.search(quote) and not PRESENT_PRODUCT.search(quote))):
                continue
            # A controlled label alone may be a navigation item. A product
            # predicate or an explicit named product heading is necessary.
            rows = [row for root, paths in ROOT_PATHS.items()
                    for row in _matches(quote, paths, company, root)]
            selected, unclear = _resolve(rows, company)
            selected = _independent_mentions(quote, selected)
            selected = [row for row in selected if _product_declaration(quote, row)]
            if not selected and not PREDICATE.search(quote):
                continue
            counts['productStatements'] += 1
            counts['ambiguousMatches'] += len(unclear)
            ambiguities.extend(unclear[:3])
            if not selected:
                counts['unmatchedStatements'] += 1
                continue
            scopes = _scopes(quote, selected)
            topic_rows = _matches(quote, TOPIC_PATHS, company)
            # An opening release predicate can apply to an explicit list. Do
            # not share stages if any later object has a separate predicate.
            shared_stage = not EXTERNAL_CLAUSE.search(quote) and not any(
                PREDICATE.search(scope) for _, _, scope in scopes[1:])
            for row, (left, right, scope) in zip(selected, scopes):
                name = _product_name(quote, row, left, right)
                group, direction, root = row['group'], row['direction'], row['rootId']
                topic_candidates = [candidate for candidate in topic_rows
                                    if candidate['start'] < row['end'] and candidate['end'] > row['start']]
                topic, _ = _resolve(topic_candidates, company)
                topic_group, topic_direction = ((topic[0]['group'], topic[0]['direction'])
                                                if len(topic) == 1 else ('', ''))
                stage, stage_quote = _stage_for(scope, quote, shared_stage)
                key = 'e' + str(len(evidence) + 1)
                evidence.append({'id': key, 'url': url, 'quote': quote, 'subjectQuote': subject or quote,
                                 'publishedOn': page.get('publishedOn', '')})
                product = {'rootId': root, 'group': group, 'direction': direction,
                           'productName': name, 'topicGroup': topic_group, 'topicDirection': topic_direction,
                           'stage': stage, 'description': scope, 'factQuote': scope, 'factQuotes': [scope], 'stageQuote': stage_quote,
                           'evidenceRefs': [key], **_facets(scope, direction, group)}
                # Named variants remain distinct. Rewording the same product
                # does not create another business; retain source observations
                # separately when their lifecycle claims actually disagree.
                # Without an explicit name, equal directions do not establish
                # equal products. Keep each original fact fragment independent.
                identity = ('name', _key(name)) if name else ('quote', _normalized(scope))
                signature = (root, group, direction, identity)
                previous = by_product.get(signature)
                conflict = previous and stage != '未明确' and previous['stage'] != '未明确' and stage != previous['stage']
                if previous is not None and not conflict:
                    _merge_same_product(previous, product)
                else:
                    products.append(product)
                    by_product[signature] = product
                counts['matchedProducts'] += 1
    products = _specific_named_products(products)
    if products and not counts['ambiguousMatches']:
        status, reason = '', '已从官方原文识别产品；未出现的名称和维度保留为空。'
    elif counts['ambiguousMatches']:
        status, reason = 'taxonomy_ambiguous', '已读取官方产品描述，但部分术语命中多个同级目录，需要补充分类消歧规则。'
    elif counts['boundPages']:
        status, reason = 'rule_unmatched', '已读取可绑定主体的官方页面，当前规则尚未提取到完整产品路径；不代表公司未披露。'
    elif counts['readablePages']:
        status, reason = 'identity_conflict', '已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。'
    else:
        status, reason = 'evidence_gap', '尚无可读取且可绑定主体的产品来源。'
    # Preserve all evidence referenced by the bounded public product proposal.
    selected_products = products[:24]
    refs = {ref for product in selected_products for ref in product['evidenceRefs']}
    return {'products': selected_products, 'evidence': [item for item in evidence if item['id'] in refs],
            'diagnostics': {'status': status, 'reason': reason, 'counts': dict(counts),
                            'candidates': ambiguities[:6], 'truncatedProducts': max(0, len(products) - 24)}}
