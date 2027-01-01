"""Offline, read-only reconciliation of review pins with private probe artifacts.

Run next to the project files. Supply each original --probe RUN=probe.json.
Only hashes and public keys are returned. The check says nothing about current
publication, ownership, or whether a business decision is semantically valid.
"""
import argparse
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re
import unicodedata

from site_references import issuer_field, issuer_page


def canonical(text):
    return re.sub(r'[\s，,。\-“”().]', '', unicodedata.normalize('NFKC', text).casefold())


def cited_rows(rows, reference):
    # The probe allows at most ten local excerpts. Keep each page separate,
    # even when several issuers appear in one table or prospectus.
    if not isinstance(rows, list) or len(rows)>10 or not reference.get('pages'):
        return
    pool = [r for r in rows if r.get('page') in reference['pages']]
    for count in range(1, min(len(pool), 4)+1):
        for parts in permutations(pool, count):
            if list(dict.fromkeys(row['page'] for row in parts)) != reference['pages']:
                continue
            body = json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()
            if sha256(body).hexdigest()==reference['context']:
                return parts


def check_document(probe, key, url, digest):
    if key not in probe['requested']:
        raise ValueError('unrequested ID')
    doc = probe['documents'][url]
    if key not in doc['companies'] or doc.get('reason') or doc.get('digest')!=digest:
        raise ValueError('source revision or attribution changed')
    return doc['reviews'][key]


def check_original(probe, key, item):
    text = []
    for ref in item['references']:
        rows = check_document(probe, key, ref['url'], ref['digest'])
        parts = cited_rows(rows, ref)
        if not parts:
            raise ValueError('missing cited excerpt')
        text.extend(r['context'] for r in parts)
    printed = item.get('printedLegal', item['legal'])
    if printed != item['legal']:
        # A reviewed orthography pair is valid for this exact issuer only.
        pairs = {
            '上海挚达科技发展股份有限公司': '上海摯達科技發展股份有限公司',
            '希迪智驾科技股份有限公司': '希迪智駕科技股份有限公司',
        }
        if pairs.get(item['legal']) != printed or not printed:
            raise ValueError('Unreviewed legal name variant')
    name = canonical(printed)
    if not name or not any(name in canonical(q) for q in text):
        raise ValueError('legal name absent from cited excerpts')
    return len(item['references'])


def check_issuer(probe, key, item):
    rows = check_document(probe, key, issuer_page(item['code']), item['digest'])
    if isinstance(rows, list):
        # Earlier probes held excerpts. Reconstruct only delimited fields.
        value = next((m for r in rows if (m:=issuer_field(item['legal'],r['context']))), {})
        products = next((x.group(1) for r in rows if
                         (x:=re.search('产品名称： *(.{2,320}?)控股股东：',r['context']))),'')
    else:
        value = rows
        products = value.get('products') or ''
    field = value.get('field')
    if not field or sha256(json.dumps([field,products],ensure_ascii=False).encode()).hexdigest()!=item['fieldPin']:
        raise ValueError('company field or products changed')
    term = item.get('direction')
    if term and (term not in item['title'] or not (term in field or term in products)):
        raise ValueError('specific business line absent')
    return 1


def audit(reviews, probes):
    results = {}
    for channel,check in [('originalReviews',check_original),('pairedReviews',check_issuer)]:
        for key,item in reviews.get(channel,{}).items():
            if key in results:
                raise ValueError('duplicate review')
            run = item['run']
            proofs = check(probes[run], key, item)
            results[key] = dict(run=run, kind=channel, references=proofs, pin=item['pin'])
    return results


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe',action='append',required=True)
    parser.add_argument('--reviews',default='issuer-business-reviews.json')
    args = parser.parse_args()
    inputs = {run:json.loads(Path(path).read_bytes()) for run,path in (p.split('=',1) for p in args.probe)}
    print(json.dumps(audit(json.loads(Path(args.reviews).read_bytes()),inputs),indent=2))
