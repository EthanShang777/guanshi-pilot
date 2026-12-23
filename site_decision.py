"""Score name-only hits separately from live ownership evidence. No production write here."""
from pathlib import Path
import json,sys

def bare(h):
    return h.lower().removeprefix('www.')

def predict(rows,proofs):
    evidence=proofs
    ranked=[]
    for row in rows:
        host=row['host']
        pages=[p for p in evidence.get(host) or [] if not p.get('status')]
        official=next((p for p in pages if p['strict']),None)
        # Independent reinforcement: full legal owner within site identity, never snippet-only.
        bound=next((p for p in pages if not p.get('indexed') and p['full'] and p['owner']!='third_party' and p['legal']
                      and ((p['tail'] and p['copyright'] and (p['brand'] or p['title']))
                           or (p['title'] and p['about'] and p['tail']))),None)
        brand=any(p['brand'] and p['about'] for p in pages)
        if not bound and row['votes']>=2:
            bound=next((p for p in pages if not p.get('indexed') and p['full'] and p['legal'] and p['owner']!='third_party'
                        and p['about'] and p['tail'] and (row['root'] or row['lex'] or p['brand'])),None)
        legal=any(p['legal'] for p in pages)
        candidate=bool(row['score']>=6 and (row['root'] or row['field'] or row['lex'] or row['about'] or brand or legal))
        strength=row['score']+6*brand+9*legal+15*bool(bound)+30*bool(official)
        if pages:strength+=3
        if len(host.removeprefix('www.').split('.'))>2 and not host.endswith(('.com.cn','.co.uk','.com.hk','.co.jp','.com.au')):
            strength-=2
        if candidate:
            ranked.append(dict(host=host,score=strength,proof=official or bound,strict=bool(official),
                               available=bool(pages),brand=brand,legal=legal,votes=row['votes']))
    ranked.sort(key=lambda x:-x['score'])
    verified=[r for r in ranked if r['proof']]
    selected=verified[0] if len(verified)==1 else None
    conflict=False
    if selected:
        target=bare(selected['host'])
        conflict=any(r['legal'] and bare(r['host'])!=target and
                     not bare(r['host']).endswith('.'+target) for r in ranked)
        if conflict:
            selected=None
    ambiguous=conflict or len(verified)>1
    strong=None
    if not ambiguous and ranked:
        first=ranked[0]
        gap=first['score']-(ranked[1]['score'] if len(ranked)>1 else 0)
        if first['votes']>=2 and first['score']>=16 and gap>=9:
            strong=first['host']
    return dict(top=[r['host'] for r in ranked[:3]],confirmed=selected,confident=strong,ambiguous=ambiguous,ranking=ranked)

def batch(rank,proofs):
    return {k:predict(rows,proofs.get(k) or {}) for k,rows in rank.items()}

if __name__=='__main__':
    d=Path(sys.argv[1])
    for tag in sys.argv[2:]:
        evidence=d/'evidence/probe.json'
        pred=batch(json.loads((d/(tag+'-rank.json')).read_bytes()),json.loads(evidence.read_bytes()))
        (d/(tag+'-prediction.json')).write_text(json.dumps(pred))
