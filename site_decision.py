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

BASES=('legal_owner','legal_intro','legal_footer','legal_brand','legal_operator','legal_title','legal_asset','issuer_join','legal_definition','legal_sections','legal_metadata')

def ownership(pages,row):
    # Only first-party documents qualify. Search metadata never replaces an owner claim.
    valid=[p for p in pages if not p.get('indexed') and p.get('hash') and p.get('url')]
    for p in valid:
        if p['strict'] and p['owner']=='official' and p['legal']:
            return p,'legal_owner'
    from site_operator import match_operator
    operator,basis=match_operator(valid)
    if operator:return operator,basis
    if any(p['owner']=='regulatory' or p.get('cnConflict') for p in valid):
        return None,''
    claims={p['issuerClaim'] for p in valid if p.get('issuerClaim')}
    if len(claims)==1 and claims.intersection(row.get('corroborated',())):
        claim=next(iter(claims))
        if not any(p.get('different') and p.get('issuerClaim')!=claim for p in valid):
            for p in valid:
                if (not p['full'] and p.get('issuerClaim')==claim and p['brand']
                        and p['icp'] and p['corporate'] and p['copyright']):
                    return p,'issuer_join'
    if any(p.get('different') and not (p.get('cn') and p.get('latinFooter')) for p in valid):
        return None,''
    for p in valid:
        if p.get('shell'):
            if (p.get('assetOwner') and p.get('assetHash') and p.get('asset')
                    and p['brand'] and p['legal']):
                return p,'legal_asset'
            if (p.get('canonicalHome') and p.get('title') and p.get('legal') and p.get('brand')
                    and p.get('metaIntro') and (p.get('metaSelf') or p.get('metaContact') or p.get('metaHome'))):
                return p,'legal_metadata'
            continue
        if not p['legal']:continue
        if p.get('operator') and p.get('policy') and p.get('corporate') and not p.get('different'):
            return p,'legal_operator'
        if p.get('cn') and p.get('icp') and p.get('titleStarts') and p.get('corporate'):
            repeated_title=len({v['hash'] for v in valid if v.get('titleStarts') and v.get('icp')})>=2
            if p.get('registrationOnly') or p.get('selfIntro') or (p.get('latinFooter') and repeated_title):
                return p,'legal_title'
        if (p.get('selfIntro') and p.get('brand') and p.get('contact') and p.get('corporate')
                and not p.get('different') and p.get('latinFooter')):
            return p,'legal_intro'
    if any(p.get('different') for p in valid):return None,''
    # Legacy confirmation can reject legal punctuation or a foreign suffix.
    # Require the same normalized full publisher on distinct first-party documents.
    repeated=[p for p in valid if p.get('footer') and p['owner']=='official' and p['legal']]
    if repeated:
        if len({p['url'] for p in repeated})>=2 and len({p['hash'] for p in repeated})>=2:
            return repeated[0],'legal_footer'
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
    # Exact brand, matching domain, ICP marker and company e-mail can all
    # belong to a namesake. Brand-only results are review candidates.
    return None,''

def additional_proof(match):
    if match['basis']=='legal_asset':
        return {key:match['proof'][key] for key in ('asset','assetHash')}
    if match['basis']=='issuer_join':
        return {'issuerClaim':match['proof']['issuerClaim']}
    return {}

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
        # A partner's site explicitly operated by someone else may mention
        # this issuer in a news article. That is not a competing home page.
        mention=legal and not official and sum(p['legal'] for p in pages)==1 and all(
            p.get('cnConflict') and not (p['title'] or p['brand'] or p.get('operator') or p.get('footer'))
            for p in pages if p['legal'])
        candidate=bool(row['score']>=6 and (row['root'] or row['field'] or row['lex'] or row['about'] or brand or legal))
        strength=row['score']+6*brand+9*legal+15*bool(bound)+30*bool(official)
        if pages:strength+=3
        if len(host.removeprefix('www.').split('.'))>2 and not host.endswith(('.com.cn','.co.uk','.com.hk','.co.jp','.com.au')):
            strength-=2
        if candidate:
            ranked.append(dict(host=host,score=strength,proof=official or bound,basis=basis,strict=bool(official and official['strict']),
                               available=bool(pages),brand=brand,legal=legal,mention=mention,votes=row['votes']))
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
        def competing(r):
            other=bare(r['host'])
            if not r['legal'] or not company_home(other) or other==target:
                return False
            # Two similarly named domains can represent different generations
            # of a site. A single third-party mention cannot decide between them.
            if other.split('.')[0]==target.split('.')[0]:
                return True
            return not (selected['strict'] and selected['proof']['title'] and selected['brand'] and r['mention'])
        conflict=any(competing(r) for r in ranked)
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
