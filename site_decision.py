"""Score name-only hits separately from live ownership evidence. No production write here."""
from pathlib import Path
import json,sys,re

def bare(h):
    return h.lower().removeprefix('www.')

def company_home(h):
    # An issuer-owned shop, course, or order portal is not a corporate home page.
    # Unrecognised suffixes or regional sub-sites stay in the review list.
    d=h.removeprefix('www.')
    return bool(re.fullmatch(r'[a-z0-9-]+\.(?:[a-z]{2,24}|(?:com|net|org)\.cn|co\.(?:uk|jp|kr)|com\.(?:au|hk|tw))',d))

def ownership(pages,row):
    # Only first-party documents qualify. Search metadata never replaces an owner claim.
    valid=[p for p in pages if not p.get('indexed') and p.get('hash') and p.get('url')]
    for p in valid:
        if p['strict'] and p['owner']=='official' and p['legal']:
            return p,'legal_owner'
    # Do not override a failed legacy legal attestation on an identical owner quote.
    if any(p.get('footer') and p['owner']=='official' for p in valid):return None,''
    if any(p.get('different') or p['owner']=='regulatory' for p in valid):
        return None,''
    for p in valid:
        if not p.get('corporate') or not p['legal']:continue
        if p.get('footer') or p.get('legalRole'):
            return p,'legal_footer'
        if p['title'] and p['tail'] and (p.get('icp') or p.get('contact')) and p['owner']=='unresolved':
            return p,'legal_intro'
        if p.get('identityLine') and (p['title'] or p.get('contact') or p.get('icp')) and (
                p['owner']!='third_party' or p.get('brandClaim',p.get('brandOwner') and p['owner']=='official')):
            return p,'legal_intro'
        if p.get('brandClaim',p.get('brandOwner') and p['owner']=='official') and (p['brand'] or p.get('contact') or p.get('domainName')):
            return p,'legal_brand'
    for p in valid:
        # A brand home is a separate assertion from a registered entity.
        if (p.get('brandClaim',p.get('brandOwner') and p['owner']=='official') and p['brand'] and p.get('brandTail') and p.get('corporate')
                and (p.get('domainName') or p.get('contact') or p.get('icp'))
                and (row['votes']>=2 or row['field'] or (p.get('contact') and (p.get('domainName') or p.get('icp'))))):
            return p,'brand_home'
    return None,''

def accepted(result):
    match=result.get('confirmed')
    if (match and match.get('basis') and result['top'] and match['host']==result['top'][0]
            and not result['ambiguous'] and company_home(match['host'])):
        return match

def predict(rows,proofs):
    evidence=proofs
    ranked=[]
    for row in rows:
        host=row['host']
        pages=[p for p in evidence.get(host) or [] if not p.get('status')]
        official,basis=ownership(pages,row)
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
            ranked.append(dict(host=host,score=strength,proof=official or bound,basis=basis,strict=bool(official and official['strict']),
                               available=bool(pages),brand=brand,legal=legal,votes=row['votes']))
    ranked.sort(key=lambda x:-x['score'])
    from urllib.parse import urlsplit
    invalid=any(bare(urlsplit(p['url']).hostname or '')!=bare(h)
                for h,docs in evidence.items() for p in docs if p.get('url') and not p.get('indexed'))
    verified=[r for r in ranked if r['basis'] and company_home(r['host'])]
    selected=verified[0] if len(verified)==1 else None
    conflict=invalid
    if invalid:selected=None
    if selected:
        target=bare(selected['host'])
        conflict=any(r['legal'] and company_home(r['host']) and bare(r['host'])!=target and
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
