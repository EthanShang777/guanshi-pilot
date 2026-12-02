"""Derive time-ordered financing disclosures once for all public views."""
import calendar
from datetime import date
import re

# The announcement reports that both rounds had already been completed.
# Its publication day bounds the angel round; it is not its closing date.
BOUNDS = {
    'db2670168a47e75cdec56ee6': {
        'notAfter': '2024-09-06',
        'source': 'https://www.noematrix.ai/news/noematrix_pre-a',
    },
}
UNKNOWN = {'', '未披露', '轮次未披露', '新一轮融资', '融资', '未知', '未透露'}


def period(raw):
    try:
        if re.fullmatch(r'\d{4}', raw):
            year = int(raw)
            return date(year, 1, 1).isoformat(), date(year, 12, 31).isoformat()
        if re.fullmatch(r'\d{4}-\d{2}', raw):
            year, month = map(int, raw.split('-'))
            return date(year, month, 1).isoformat(), date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
            day = date.fromisoformat(raw).isoformat()
            return day, day
    except ValueError:
        pass
    return '', ''


def explicit_round(value):
    return bool(re.search(r'天使|种子|angel|seed|(?:^|[^a-z])(?:pre[- ]*)?(?:series\s*)?[a-z][+\d-]*(?:轮|系列|融资|$)', value, re.I))


def derive_stage(events, conflicts=None):
    """Input tuples (event ID, disclosed date, round); never order by round."""
    conflicts = conflicts or {}
    dated, unordered, bounds = [], {}, {}
    for key, day, stage in events:
        low, high = period(day or '')
        stage = '未披露' if (stage or '').strip() in UNKNOWN else stage.strip()
        if low:
            dated.append((low, high, key, day, stage))
        else:
            unordered[key] = stage
            if key in BOUNDS:
                bounds[key] = BOUNDS[key]
    if not dated and not unordered:
        return None

    def frontier(rows):
        if not rows:
            return []
        cutoff = max(r[0] for r in rows)
        return sorted((r for r in rows if r[1] >= cutoff), key=lambda r: r[2])

    latest = frontier(dated)
    periods = {r[3] for r in latest}
    stages = {r[4] for r in latest}
    if not dated:
        stages = set(unordered.values())
    day = next(iter(periods)) if len(periods) == 1 else ''
    stage = next(iter(stages)) if len(stages) == 1 else '未披露'
    status = ('undated' if not latest else 'tie' if len(latest) > 1 else
              'partial' if len(day) != 10 else 'undisclosed' if stage == '未披露' else 'dated')
    meta = {'status': status, 'latest': [r[2] for r in latest]}
    latest_ids = meta['latest'] or list(unordered)
    if any(key in conflicts for key in latest_ids):
        meta['conflicts'] = {key: conflicts[key] for key in latest_ids if key in conflicts}
        meta['status'] = 'conflict'
        stage = '未披露'
    if unordered:
        cutoff = max((r[0] for r in latest), default='')
        unknown_order = sorted(k for k in unordered if not cutoff or bounds.get(k, {}).get('notAfter', '9999') >= cutoff)
        if unknown_order:
            meta['unordered'] = unknown_order
    if bounds:
        meta['bounds'] = bounds
    known = frontier([r for r in dated if r[2] not in conflicts and explicit_round(r[4])])
    if known and len({(r[3], r[4]) for r in known}) == 1:
        meta['known'] = [known[0][3], known[0][4], [r[2] for r in known]]
    return [day, stage, meta]


def conflicting_disclosures(records):
    """Find disagreements about a single event, excluding explicitly adjudicated rounds."""
    import json
    from record_identity import reviewed_rules, stable_id

    resolved = {stable_id('event', event['id']) for event in reviewed_rules()['events']
                if 'round' in event.get('fields', {})}
    conflicts = {}
    for path in records.glob('deal-??.json'):
        for key, deal in json.loads(path.read_bytes()).items():
            observations = deal.get('observations', [])
            if not observations or key in resolved:
                continue
            variants = {}
            for item in observations:
                raw = item.get('raw', {})
                stage = raw.get('round', '')
                if explicit_round(stage):
                    normalized = re.sub(r'[\s-]+|轮$', '', stage.casefold())
                    variants[normalized] = stage
            if len(variants) > 1:
                conflicts[key] = sorted(variants.values())
    return conflicts
