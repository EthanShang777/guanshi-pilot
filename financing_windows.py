"""An ephemeral read index for one serialized, reviewed historical CSV."""
from bisect import bisect_left, bisect_right, insort
from datetime import date, timedelta

COLUMNS = ('event_id, company_id, company_name, raw_company_key, date_key, '
           'date_kind, amount, round, investors_json, sources_json')
ELIGIBLE = "round NOT IN ('拟增资', '已合并披露')"
RADIUS = timedelta(days=14)


def bounds(key):
    day = date.fromisoformat(key)
    return (day - RADIUS).isoformat(), (day + RADIUS).isoformat()


def ranges(rows):
    merged = []
    for lo, hi in sorted({bounds(r['date_key']) for r in rows}):
        if merged and merged[-1][1] >= lo:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    return merged


class Windows:
    def __init__(self):
        self.days = []
        self.buckets = {}
        self.identity = {}

    def add(self, row):
        if row['round'] in (None, '拟增资', '已合并披露'):
            return
        key = row['date_key']
        if key not in self.buckets:
            insort(self.days, key)
            self.buckets[key] = []
        self.buckets[key].append(row)

    def near(self, key):
        lo, hi = bounds(key)
        for day in self.days[bisect_left(self.days, lo):bisect_right(self.days, hi)]:
            yield from self.buckets[day]


def preload(db, rows, query):
    # Only generated history packets have these invariants. Existing IDs, partial
    # replays and other inputs must still follow the point-read path.
    ids = [r['event_id'] for r in rows]
    if (len(rows) < 32 or len(set(ids)) != len(rows)
            or any(not k.startswith('public:historical-disclosure:') for k in ids)
            or any(not r['company_id'] or len(r['date_key']) != 10 for r in rows)):
        return None
    for i in range(0, len(ids), 80):
        keys = ids[i:i+80]
        marks = ','.join('?' for _ in keys)
        if query(db, f'SELECT event_id FROM financing_events WHERE event_id IN ({marks}) LIMIT 1', keys):
            return None
    index = Windows()
    for low, high in ranges(rows):
        # Keyset pagination, preserving the original inclusive text comparison.
        args = [low, high]
        cursor = ''
        while True:
            page = query(db, f'''SELECT {COLUMNS} FROM financing_events
                            WHERE date_key BETWEEN ? AND ? AND {ELIGIBLE} {cursor}
                            ORDER BY date_key,event_id LIMIT 800''', args)
            for record in page:
                index.add(record)
            if len(page) < 800:
                break
            last = page[-1]
            cursor = 'AND (date_key,event_id) > (?,?)'
            args = [last['date_key'], high, last['date_key'], last['event_id']]
    return index
