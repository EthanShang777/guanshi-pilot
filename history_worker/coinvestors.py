"""Find unvisited public investor profiles via verified co-investment rows.

Only schedule source reads. Event decisions belong to the financing preflight.
"""
from collections import defaultdict
from hashlib import sha256
import re
from institution_identity import participant, public_participant
from record_identity import normalized_name

PROFILE = re.compile(r'https://m\.pedaily\.cn/vc/vc/([0-9]+)\.html')
LIST = re.compile(r'https://m\.pedaily\.cn/vc/(?:vc/([0-9]+)\.html|invest/v([0-9]+)(?:-p[0-9]+)?/?)')


class CoInvestors:
    def __init__(self):
        self.names = defaultdict(set)
        self.identities = defaultdict(set)
        self.observed = set()
        self.mentions = defaultdict(set)
        self.signatures = defaultdict(set)

    def observe(self, path, page):
        src = page.get('source', '')
        m = LIST.fullmatch(src)
        if not m:
            return
        owner = 'pedaily:' + (m[1] or m[2])
        if (owner != page.get('profile') or path.stem != sha256((owner+'|'+src).encode()).hexdigest()
                or not page.get('institution')):
            return
        self.observed.add(owner)
        for row in page['rows']:
            raw = row.get('raw') or {}
            eid = str(raw.get('sourceRow',''))
            if (not eid.isdigit() or row.get('provider')!='投资界' or row.get('source')!=src
                    or row.get('mixedTransfer')):
                continue
            people = set()
            for actor in row.get('sourceActors', []):
                link = PROFILE.fullmatch(actor.get('url') or '')
                name = (actor.get('text') or '').strip()
                if not link or not name:
                    continue
                key = 'pedaily:'+link[1]
                self.names[key].add(name)
                self.identities[normalized_name(name)].add(key)
                people.add((key,name))
            signature = tuple(row.get(f) for f in ('company','date','round','amount'))
            self.signatures[eid].add(signature)
            if (not all(signature) or (owner,page['institution']) not in people
                    or any(v not in raw.get('text','') for v in (row['company'],row['date'],page['institution']))):
                continue
            for key,name in people:
                if key!=owner and name in raw['text']:
                    self.mentions[key].add((eid,owner))

    def ranked(self, state):
        known = {normalized_name(v['name']) for v in state.values() if v.get('name')}
        result = []
        for key,pairs in self.mentions.items():
            if key in state or key in self.observed or len(self.names[key])!=1:
                continue
            name, = self.names[key]
            norm = normalized_name(name)
            if (not norm or norm in known or self.identities[norm]!={key} or len(name)>100
                    or re.search(r'未披露|其他投资|自然人|未透露|匿名|不公开|财务顾问|未具名|[<>\x00-\x1f]|^[=+@-]',name)
                    or participant(name).status!='具名' or public_participant(name).name!=name):
                continue
            witnesses = sorted((eid,owner) for eid,owner in pairs
                               if len(self.signatures[eid])==1 and len(self.names[owner])==1)
            if not witnesses:
                continue
            result.append((key, name, len({e for e,_ in witnesses}), len({p for _,p in witnesses}), witnesses[0]))
        return sorted(result,key=lambda row:(-row[2],-row[3],row[0]))

    def seed(self, state, limit=48, directory=(), targets=None):
        # Bound outstanding work across repeated calls, even if called before
        # any checkpoint has been drained. Never change an existing retry date.
        queued=sum(1 for v in state.values() if v.get('coInvestment') and not v.get('status'))
        ranked=self.ranked(state)
        if targets is not None:
            ranked=[row for row in ranked if targets.get(row[0])==row[1]]
        slots=max(0,limit-queued)
        # Prioritize gaps in the current public directory. Retain part of the
        # slice for high-coverage existing investors whose portfolios are thin.
        # This is a read priority only. The full identity check still runs later.
        if directory and slots:
            from identity_check import normalized
            from institution_identity import REVIEWED_ALIASES
            listed={normalized(n) for row in directory for n in (row[0],*row[4]) if n}
            for canonical,rule in REVIEWED_ALIASES.items():
                names={normalized(n) for n in (canonical,*rule['aliases'])}
                if names & listed:
                    listed.update(names)
            gaps=[row for row in ranked if normalized(row[1]) not in listed]
            first=gaps[:slots-slots//4]
            selected={row[0] for row in first}
            ranked=first+[row for row in ranked if row[0] not in selected]
            print('Unlisted co-investor leads',len(gaps),'prioritized',len(first),flush=True)
        batch=ranked[:slots]
        for key,name,events,owners,(event,parent) in batch:
            state[key]=dict(name=name, generation=state.get(parent,{}).get('generation',0)+1,
                            coInvestment=dict(parent=parent,sourceRow=event,events=events,owners=owners))
        return len(ranked),[r[0] for r in batch]


def audit_existing(rows, pins, offline):
    """Compare only on exact public event, legal issuer, date, stage and amount.
    No investment changes or raw candidate rows leave this comparison.
    """
    from collections import Counter
    import json
    from record_identity import stable_id
    from portfolio_review import token
    from institution_identity import REVIEWED_ALIASES
    equivalents=defaultdict(set)
    for name,record in REVIEWED_ALIASES.items():
        names={normalized_name(a) for a in [name,*record['aliases']]}
        for n in names:
            equivalents[n].update(names)
    by_id=defaultdict(list)
    for candidate in offline:
        eid=stable_id('event',candidate['eid'])
        if eid in pins:
            by_id[eid].append(candidate)
    counts=Counter(requested=len(pins))
    held={}
    seen=set()
    for row in rows:
        eid=stable_id('event',row['event_id'])
        if eid not in pins:
            continue
        if eid in seen:
            raise ValueError('Non-unique comparison event')
        seen.add(eid)
        terms=[stable_id('company',row['company_id'] or ''),normalized_name(row.get('company_name') or ''),
               row['date_key'],row['round'],row['amount']]
        if token(terms)!=pins[eid]['terms']:
            counts['changedTerms']+=1
            continue
        counts['exactTerms']+=1
        actors=json.loads(row.get('investors_json') or '[]')
        present=set()
        for actor in actors:
            name=normalized_name(actor.get('name') if isinstance(actor,dict) else actor)
            if name:
                present.update({name}|equivalents[name])
        if not present:
            counts['noNamedActor']+=1
            continue
        diff=set(pins[eid]['pe'])-{token([eid,n]) for n in present}
        counts['peBackedByDatabase']+=len(pins[eid]['pe'])-len(diff)
        # Never append a second investor when the original field might be a
        # combined label or a spelling variant. Flag the source for a separate
        # identity review without making a global alias or splitting a name.
        compact={token([eid,n.replace(' ','')]) for n in present}
        variants={h for h in diff if pins[eid].get('spacing',{}).get(h,h) in compact}
        joined=set()
        for n in present:
            parts=re.split(r'和|与|及|、|,',n)
            tokens={token([eid,p.strip()]) for p in parts}
            if len(parts)==len(tokens)==2 and tokens<=diff and all(p.strip() for p in parts):
                joined.update(tokens)
        if variants or joined:
            print('Co-investor identity hold',eid,'spacing',len(variants),'combined',len(joined),flush=True)
        counts['spacingReview']+=len(variants)
        counts['combinedReview']+=len(joined-variants)
        diff-=variants|joined
        counts['peReview']+=len(diff)
        if diff:
            held[eid]=len(diff)
        groups={frozenset(normalized_name(n) for n in x['actors']) for x in by_id[eid]
                if (x['cid'],x['company'],x['day'],x['stage'],x['amount'])==
                   (row['company_id'],row['company_name'],*terms[2:])}
        if len(groups)==1:
            labels=next(iter(groups))
            if labels&present:
                counts['offlineMatchedEvents']+=1
                counts['offlineReview']+=len(labels-present)
    counts['notInDatabase']=len(set(pins)-seen)
    return dict(counts=dict(counts), publicDifferences=held)
