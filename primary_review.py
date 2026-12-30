"""Per-ID reconciliation of public evidence. Advisory until normal publication and readback."""
from collections import Counter
from industry_v2 import VERSION,resolve,approved_product_index,approved_product
from sector_atlas import PROOFS
from directory_paths import refine as refine_directory
from industry_v2 import PATHS, issuer_focus, _ISSUER_FOCUS
from profile_projection import validate as validate_profile
from profile_subsectors import validate as validate_detail,verified,current
from industry_taxonomy import classify
from company_classification import public_index

def audit(inventory,data,missing,leads,frozen=()):
    profiles=data.get('profileDecisions',{})
    details=data.get('subsectorDecisions',{})
    products=public_index(data.get('companies',{}))
    rows={}
    approvals=approved_product_index()
    for k,co in inventory.items():
        profile=profiles.get(k,{})
        detail=details.get(k,{})
        urls=[]
        if profile:validate_profile(k,profile)
        if detail:validate_detail(detail,k)
        r,raw=current(co,profile)
        paths=verified(products.get(k,{}))
        if profile.get('root'):
            urls.extend(p['url'] for p in profile['proof'])
        if paths:
            # Match industry_v2.classify_population. Two products in one direction
            # are not competing primary classifications.
            pairs=[p[1:] for p in paths]
            if len(paths)>1 and len(set(paths))==1 and paths[0][0]==r:
                pairs=pairs[:1]
        elif detail and (r,raw)==(detail['root'],detail['raw']):
            pairs=[(detail['group'],detail['direction'])]
            if detail.get('url'):urls.append(detail['url'])
        else:
            default=classify(r,raw)
            pairs=[(default['group'],default['direction'])] if default['group']!='待细分' else []
        ready=(k not in frozen and not paths and not co.get('identityCandidates')
               and products.get(k,{}).get('status')!='identity_conflict'
               and approved_product(k,co['name'],r,raw,pairs,detail,approvals))
        slug,g,d,why=resolve(k,co['name'],r,raw,pairs,PROOFS,translate=ready)
        if (detail and k not in frozen and not paths and not co.get('identityCandidates')
                and products.get(k,{}).get('status')!='identity_conflict'):
            slug,g,d,why=refine_directory((slug,g,d,why),k,co['name'],r,raw,pairs,detail,PATHS)
        reason=missing.get(k,[0,''])[1]
        if (k in _ISSUER_FOCUS and k not in frozen and reason not in ('identityConflict','sourceConflict','familyConflict')
                and not any(co.get(f) for f in ('identityCandidates','identityWarning','redirect','namesakes','legalCandidates'))):
            focus = issuer_focus(k, co['name'], r, raw, paths or [(r,g0,d0) for g0,d0 in pairs], products.get(k,{}))
            if focus:
                slug,g,d,why=focus
                urls.append(_ISSUER_FOCUS[k][3])
        if k in frozen or co.get('identityCandidates') or reason in ('identityConflict','sourceConflict','familyConflict'):
            status='hold'
        elif slug=='unknown':status='needs_evidence'
        elif why=='产品依据' or urls or (len(paths)==1 and why=='档案产品线'):status='source_supported'
        else:status='archive_only'
        rows[k]=[slug,g,d,status,reason,leads.get(k,[]),sorted(set(urls))]
    summary=dict(version=VERSION,total=len(rows),status=dict(Counter(row[3] for row in rows.values())),
                 industries=dict(Counter(row[0] for row in rows.values())))
    return rows,summary
