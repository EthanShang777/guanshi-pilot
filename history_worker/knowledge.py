"""Separate exact aliases, fund management evidence and issuer timelines."""
from collections import defaultdict
from pathlib import Path
import json
from institution_identity import REVIEWED_ALIASES
from record_identity import normalized_name

def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True))

class Knowledge:
    def __init__(self,history,root):
        from onboarding import Registry
        self.registry=Registry(history)
        self.history=history
        self.aliases=defaultdict(set)
        self.managers=json.loads((root/'institution-fund-managers.json').read_bytes())
        for name,entry in REVIEWED_ALIASES.items():
            for alt in (name,*entry['aliases']):
                self.aliases[alt.casefold()].add(name)
        self.labels={}
        self.index=defaultdict(set)
        for eid,row in history.rows.items():
            names={a['name'] for a in json.loads(row['investors_json'] or '[]') if isinstance(a,dict) and a.get('name')}
            self.labels[eid]=sorted(names)
            for n in names:
                self.index[self.canonical(n)].add(eid)

    def canonical(self,name):
        choices=self.aliases.get(name.casefold(),())
        return next(iter(choices)) if len(choices)==1 else name

    def enrich(self,row):
        names={a['text'] for a in row.get('sourceActors',[])+row.get('sourceCoInvestors',[]) if a.get('text')}
        labels={self.canonical(n) for n in names}
        for c in row['candidates']:
            old=self.labels.get(c['eventId'],[])
            c['sourceOverlap']=sorted(labels & {self.canonical(n) for n in old})
            c['managerEvidence']=sorted({self.managers.get(n,{}).get('brand') for n in old} & names)
        return row

    def resolve(self,row):
        result=self._resolve(row)
        if result[0]=='review' and result[2] in ('跨来源日期或轮次差异','同轮或相邻披露待排重','同月已有同轮或共同出资方','邻近轮次需核对'):
            from event_bridge import bridge
            return bridge(self,row,result[1]) or result
        return result

    def _resolve(self,row):
        from datetime import date
        from reuse import cny
        h=self.history
        if row.get('companyLinks') and row.get('company') and len(row['companyLinks'])==1:
            reason=self.registry.check(row)
            if reason:return 'review','',reason
            row=dict(row,registryChecked=True)
        action,cid,value=h.decide(self.enrich(row))
        if action not in ('candidate','match'):
            return action,cid,value
        day=date.fromisoformat(row['date'])
        stage=row['round']
        if len(h.names.get(normalized_name(row['company']),()))>1:
            return 'review',cid,'同名多主体'
        if action=='candidate':
            for old_day,old_stage,eid in h.timeline.get(cid,()):
                gap=abs((day-old_day).days)
                if gap<=90 or (gap<=730 and old_stage==stage):
                    return 'review',cid,'同轮或相邻披露待排重'
            if not row.get('sourceActors') or any(not a.get('text') for a in row['sourceActors']):
                return 'review',cid,'缺具名出资方'
        else:
            old=h.rows.get(value)
            if not old or not cid or old['company_id']!=cid:
                return 'review',cid,'缺可复核的原事件'
            a,b=cny(row['amount']),cny(old['amount'])
            if a and b and a!=b:
                return 'review',cid,'金额不一致'
            if (old['date_key'],old['round'])!=(row['date'],stage):
                ref=next((c for c in row['candidates'] if c['eventId']==value),None)
                if not ref or old['round']!=stage or len(ref['sourceOverlap'])<2:
                    return 'review',cid,'跨来源日期或轮次差异'
        return action,cid,value

    def export(self,out):
        h=self.history
        refs={k:sorted(v) for k,v in h.names.items() if k}
        dump(out/'companies.json',dict(names=refs,links={k:sorted(v) for k,v in h.links.items()}))
        dump(out/'institutions.json',dict(aliases=REVIEWED_ALIASES,management=self.managers,
             byInstitution={k:sorted(v) for k,v in self.index.items()}))
        dump(out/'events.json',{eid:{k:r.get(k) for k in ('company_id','company_name','date_key','round','amount','sources_json','date_kind')}|dict(actors=self.labels[eid]) for eid,r in h.rows.items()})
        print(dict(files=h.files,names=len(refs),companies=len({x for v in refs.values() for x in v}),ambiguous=sum(len(v)>1 for v in refs.values()),aliases=len(self.aliases),management=len(self.managers),actors=len(self.index),events=len(h.rows)))

if __name__=='__main__':
    from reuse import Decisions
    import sys
    Knowledge(Decisions(Path('historical-financing'),None,Path(sys.argv[1])),Path('.')).export(Path(sys.argv[2]))
