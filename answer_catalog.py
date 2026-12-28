"""Object relations and research topics in the public workspace, keyed by published identity."""
from collections import defaultdict
from urllib.parse import parse_qs, urlparse
import json
import re
import unicodedata

from reader import TOPICS, SUBJECTS, event_url
from investor_scope import OUT_OF_FINANCING
from sector_taxonomy import ROOTS


def normalize(value):
    return unicodedata.normalize('NFKC', value or '').strip().casefold()


def index_id(href):
    return parse_qs(urlparse(href).query).get('id', [''])[0]


# A business label belongs to a concept only on an explicit textual match. Keep the matched label.
CONCEPT_LABELS = {
    'embodied-intelligence': ('具身', '灵巧手', '人形机器人', '机器人本体'),
    'ai4s': ('AI4S', '科学智能', 'AI制药', 'AI药物', '虚拟细胞'),
    'ai-hardware': ('AI硬件','人工智能硬件','AI眼镜','智能眼镜','AI耳机'),
    'world-model': ('世界模型',), 'rsi': ('递归自我改进',),
    'ai-infra': ('AI基础设施', 'AI算力', '人工智能算力', '智算'),
    'ai-applications': ('AI应用', '人工智能应用'),
}


def build_relations(records, companies, players, event_groups, reports, briefs, save):
    names = defaultdict(set)
    labels = {}
    for row in companies:
        key, name, aliases = row[:3]
        labels[key] = name
        for alias in [name, *aliases]:
            names[normalize(alias)].add(key)
    links = {}
    for rid, report in reports.items():
        linked = {}
        for item in report['events']:
            # Bind only explicitly named, unambiguous entities (never infer from an incidental mention).
            title_name = re.split(r'[｜|：]', item['title'], maxsplit=1)[0].strip()
            for name in [item.get('company', ''), title_name]:
                matches = names.get(normalize(name), set())
                if len(matches) == 1:
                    key = next(iter(matches))
                    linked.setdefault(key, [key, labels[key], event_url(rid, item)])
        links[rid] = list(linked.values())
    save('report-objects', links)
    embodied = set()
    for topic, name in TOPICS.items():
        words = [normalize(word).replace(' ', '') for word in CONCEPT_LABELS[topic]]
        def belongs(direction):
            return any(word in normalize(direction).replace(' ', '') for word in words)
        report_ids = sorted((rid for rid, r in reports.items() if r['topic'] == topic), reverse=True)
        matched = {key for rid in report_ids for key, _, _ in links[rid]}
        sourced_companies = {key for key, brief in briefs.items() if brief.get('source') and belongs(brief['business'])}
        population = [p for group in players.values() for p in group if belongs(p[2]) or p[0] in matched or p[0] in sourced_companies]
        events = [e + ['事件业务标签' if belongs(e[5]) else '已核实主营']
                  for group in event_groups.values() for e in group if belongs(e[5]) or e[8] in sourced_companies]
        member_ids = {p[0] for p in population}
        current_events = [e[:7]+[[],e[8],e[9]] for group in event_groups.values() for e in group if e[8] in member_ids]
        extra = {}
        if topic == 'embodied-intelligence':
            embodied = {e[0] for e in current_events}
            from embodied_taxonomy import build
            extra['classifications'] = build(records,population,briefs)
        save('concept-'+topic, {**extra,'currentEvents':sorted(current_events,key=lambda e:(e[2],e[0]),reverse=True),'name':name, 'subjects':SUBJECTS[topic], 'labels':CONCEPT_LABELS[topic],
            'players':sorted(population,key=lambda p:(p[2],p[1])), 'events':sorted(events,key=lambda e:(e[2],e[0]),reverse=True),
            'reports':report_ids, 'linked':sorted(matched)})
    return publish_activity(records, save, embodied)


def publish_activity(records, save, embodied=None):
    # Match institutionPortfolio's companyPaths by company ID before deduplication.
    from industry_v2 import published, LABELS
    current = published(records)
    latest = defaultdict(dict)
    topic_rows = []
    root_ids = {v:k for k,v in ROOTS.items()}
    for shard in sorted(records.glob('institution-??.json')):
        for inst, row in json.loads(shard.read_bytes()).items():
            if row.get('evidenceOnly') or row.get('redirect'):
                continue
            for e in row.get('events', []):
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', e[2]) or e[3] in OUT_OF_FINANCING:
                    continue
                historical = root_ids.get(e[5], 'unknown')
                root, direction, group = historical, e[6], ''
                path = current.get(index_id(e[7]))
                fallback = bool(direction or historical != 'unknown')
                if path and path[0] != 'unknown':
                    root = path[0]
                    group = '' if path[2] == '待细分' else path[2]
                    fallback = not path[3] and root == historical and bool(direction)
                    direction = path[3] or (direction if fallback else group)
                branches = e[8] if root == historical else []
                # Preserve earlier rounds and distinct groups for filtered searches.
                identity = (inst, direction, group, tuple(branches), e[3])
                item = [inst,row['name'],e[2],direction,branches,e[0],e[1],e[3],group,int(fallback),index_id(e[7])]
                if embodied and index_id(e[0]) in embodied:
                    topic_rows.append(item)
                prev = latest[root].get(identity)
                if prev is None or (e[2],e[0]) > (prev[2],prev[5]):
                    latest[root][identity] = item
    if embodied is not None:
        save('activity-topic-embodied', topic_rows)
    labels = {}
    for root in {**ROOTS, **LABELS}:
        rows = list(latest[root].values())
        labels[root] = sorted({v for row in rows for v in (row[3],row[8]) if v})
        save('activity-'+root, rows)
    return labels
