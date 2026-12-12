"""Only reuse a reviewed decision for the same, unchanged source observation."""
from collections import defaultdict
from hashlib import sha256
import json
from history_queue import canonical


def observation(row, source):
    def field(*names):
        return next((row[k] for k in names if k in row), None)
    fields = [source.removesuffix("#investEvent"), field('rawCompany','company'), field('rawDate','date'),
              field('rawRound','round'), field('rawAmount','amount'),
              field('sourceActorRaw','rawActor','originalActor'),
              field('sourceCoInvestorRaw','rawCoInvestors','originalCoInvestors')]
    if any(not isinstance(value,str) for value in fields) or not all(fields[:4]):
        return None
    return sha256(canonical(fields)).hexdigest()


class Reviews:
    def __init__(self):
        self.items = defaultdict(set)
        self.anchors = defaultdict(set)
        self.batches = defaultdict(set)

    def learn(self, row, source, batch):
        key = observation(row, source)
        if not key or not batch:
            raise ValueError('A reviewed observation needs all source fields and its batch')
        disposition = row.get('formalDisposition')
        if disposition:
            ids = disposition.get('eventIds',[])
            resolved = disposition['category']=='已核原事件或同一观察'
        else:
            ids = row.get('eventIds') or [row.get('eventId')]
            resolved = True
        event = ids[0] if resolved and len(ids)==1 and ids[0] else None
        self.items[key].add(event)
        self.batches[key].add(batch)
        for link in row.get('companyLinks',[]):
            if link.get('url'):
                self.anchors[key].add(link['url'])

    def resolve(self, row, active):
        key = observation(row,row['source'])
        if key not in self.items:
            return None
        urls = {link['url'] for link in row.get('companyLinks',[]) if link.get('url')}
        if self.anchors[key] and self.anchors[key]!=urls:
            return 'review','','公司链接变化'
        values = self.items[key]
        if len(values)!=1 or None in values:
            return 'review','','原判断未唯一确认，禁止新建'
        eid=next(iter(values))
        if eid not in active or not active[eid].get('company_id'):
            return 'review','','历史事件待确认现行ID'
        return 'reuse',active[eid]['company_id'],eid

    def export(self):
        return {key:dict(events=sorted(v for v in values if v),blocked=None in values,
                         urls=sorted(self.anchors[key]),batches=sorted(self.batches[key])) for key,values in sorted(self.items.items())}

    @classmethod
    def read(cls,path):
        obj=cls()
        if path.is_file():
            for key,item in json.loads(path.read_bytes()).items():
                obj.batches[key].update(item['batches'])
                obj.items[key].update(item['events'])
                if item['blocked']:
                    obj.items[key].add(None)
                obj.anchors[key].update(item['urls'])
        return obj
