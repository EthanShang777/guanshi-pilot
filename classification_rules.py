"""Propose only unambiguous, source-bound products using the existing taxonomy."""
import re
from collections import defaultdict

from company_classification import (
    DIRECTION_CUES, LEGAL_SUFFIX, STAGES, _catalog_rows, _has_name, _key, _names,
    _official_kind, _stage, _supports,
)


def index_paths(groups):
    return [(group, direction, aliases, tuple(dict.fromkeys(
        _key(term) for term in [direction, *aliases, *DIRECTION_CUES.get(direction, [])]
        if len(_key(term)) >= 3)))
        for group, directions in groups.items() for direction, aliases in directions.items()]


ROOTS, TOPICS = _catalog_rows()
ROOT_PATHS = {root: index_paths(groups) for root, groups in ROOTS.items()}
TOPIC_PATHS = index_paths(TOPICS)


def path_for(quote, paths, company):
    normalized = _key(quote)
    matches = defaultdict(set)
    for group, direction, aliases, terms in paths:
        found = {term for term in terms if _has_name(normalized, [term])}
        if found and _supports(direction, aliases, quote, company):
            matches[group, direction].update(found)
    # A longer specific phrase may subsume a broad synonym on the same line.
    specific = set().union(*matches.values())
    distinct = {term for term in specific if not any(term != other and term in other for other in specific)}
    winners = [path for path, terms in matches.items() if terms & distinct]
    return winners[0] if len(winners) == 1 else (None, None)


def propose(company, pages):
    products, evidence = [], []
    names = _names(company)
    legal_names = [name for name in names if LEGAL_SUFFIX.search(name)]
    requires_legal = bool(company.get('namesakes') or company.get('identityCandidates'))
    root = company['rootId']
    paths = ROOT_PATHS.get(root, ())
    seen = set()
    for url, page in pages.items():
        lines = [line.strip() for line in re.split(r'\n|(?<=[。！？!?])\s*|(?<=\.)\s+', page['text'])
                 if line.strip()]
        subject = next((line for line in lines if 2 <= len(line) <= 300 and _has_name(line, legal_names)), '')
        if not subject and not requires_legal:
            subject = next((line for line in lines if 2 <= len(line) <= 300 and _has_name(line, names)), '')
        source_kind = _official_kind(company, page, url, pages, subject)
        if not source_kind:
            continue
        for quote in lines:
            if not 12 <= len(quote) <= 400:
                continue
            # Explicit product descriptions are required. Navigation labels
            # and headings mentioning only a category remain research leads.
            if not re.search(r'推出|发布|提供|开发|研发|销售|产品(?:是|为|包括)|'
                             r'\b(?:launch\w*|releas\w*|offer\w*|provid\w*|develop\w*|introduc\w*|is an?)\b', quote, re.I):
                continue
            group, direction = path_for(quote, paths, company)
            if not direction:
                continue
            topic_group, topic_direction = path_for(quote, TOPIC_PATHS, company) if company.get('inEmbodiedTopic') else (None, None)
            stage = next((value for value in STAGES if value != '未明确' and _stage(value, quote) == value), '未明确')
            signature = (group, direction, topic_group, topic_direction, stage)
            if signature in seen:
                continue
            seen.add(signature)
            key = 'e' + str(len(evidence) + 1)
            evidence.append({'id': key, 'url': url, 'quote': quote, 'subjectQuote': subject or quote})
            products.append({'rootId': root, 'group': group, 'direction': direction,
                             'topicGroup': topic_group or '', 'topicDirection': topic_direction or '',
                             'stage': stage, 'description': quote, 'evidenceRefs': [key]})
    return {'products': products[:24], 'evidence': evidence[:24]}
