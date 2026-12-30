"""Apply approved, fixed-ID product proofs through the existing classification workflow."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit

from classification_worker import (
    DEFAULT_BASE, GOOD, UTC, FetchError, PublicFetcher, atomic_json, company_context, iso,
    public_output, published_verified, rule_version, source_document, source_ownership,
)
from company_classification import (
    _app_store_rights_holder, _declared_product_brand, _excerpt, _has_name, _legal_binding,
    _linked_company_profile, _normalized, classification_catalog, validate_proposal,
)


def bind_reviewed_publisher(row, page, company, pages, fetcher, checked_at):
    """Verify a same-host legal operator for explicitly labeled product pages."""
    url = row.get('publisherUrl', '')
    if not url:
        return
    label = _normalized(page['sourceOwnership'].get('ownerQuote')).casefold()
    name = _normalized(row['productName']).casefold()
    brand = _normalized(row.get('publisherBrand')).casefold()
    brand_only = bool(brand and re.match(
        r'^(?:copyright\s*)?©\s*[\d -]*' + re.escape(brand)
        + r'(?=\s*(?:all rights reserved|[。.]|$|[\u4e00-\u9fff]{1,2}icp备))', label))
    if label not in {name + ' 文档', name + ' docs', name + ' documentation'} and not brand_only:
        return
    hostname = urlsplit(page['finalUrl']).hostname
    if not hostname or urlsplit(url).hostname != hostname:
        return
    if url not in pages:
        pages[url] = fetcher.page(url, checked_at)
    publisher = pages[url]
    if urlsplit(publisher['finalUrl']).hostname != hostname:
        return
    binding = {'kind': 'legal_identity', 'sourceUrl': url}
    if not _legal_binding(publisher, company):
        if brand_only and _declared_product_brand(publisher, company, brand, label, name):
            binding.update(kind='named_product_brand', name=name, brand=brand, quote=label)
        elif brand_only and _linked_company_profile(publisher, page, company):
            binding.update(kind='linked_company_profile')
        else:
            return
    if binding['kind'] == 'named_product_brand' and not _has_name(row['quote'], [row['productName']]):
        return
    page['sourceOwnership'] = {'kind': 'official'}
    if binding['kind'] == 'linked_company_profile':
        page['sourceOwnership']['ownerQuote'] = company['registeredName']
    page['officialBinding'] = binding


def bind_reviewed_brand_site(row, page, company, fetcher, checked_at):
    """Allow a product domain linked explicitly as the legal operator's product."""
    origin = fetcher.page(row['makerUrl'], checked_at)
    brand = row['productBrand']
    product_host = urlsplit(page['finalUrl']).hostname
    if not _legal_binding(origin, company) or not any(
        not link.get('navigation') and _has_name(link.get('text', ''), [brand])
        and re.search(r'我们的产品|本公司的产品|\bour products\b', link.get('context', ''), re.I)
        and urlsplit(link['url']).scheme == 'https' and urlsplit(link['url']).hostname == product_host
        for link in origin.get('links', [])
    ):
        raise ValueError('Manufacturer does not link the named brand product domain')
    if not _has_name(row['productName'], [brand]):
        raise ValueError('Product is not named for the linked brand')
    company['officialDomains'].append(product_host)
    page['sourceOwnership'] = {'kind': 'official'}


def bind_reviewed_manual(row, page, company, fetcher):
    """Recheck the bytes of the manufacturer manual audited in a fixed review."""
    manual = row['publisherManual']
    host = urlsplit(page['finalUrl']).hostname
    if (not host or manual.get('manufacturer') != company.get('registeredName')
            or manual.get('productName') != row['productName']
            or manual.get('domain') != host):
        raise ValueError('Reviewed manual does not identify this manufacturer, product and website')
    final, headers, body = fetcher.raw(manual['url'], 8_000_000, document=True)
    if (urlsplit(final).scheme != 'https' or urlsplit(final).netloc != urlsplit(manual['url']).netloc
            or headers.get('content-type', '').split(';')[0] != 'application/pdf'
            or not body.startswith(b'%PDF-') or sha256(body).hexdigest() != manual['sha256']):
        raise ValueError('Reviewed manufacturer manual changed or could not be verified')
    company['officialDomains'].append(host)
    page['sourceOwnership'] = {'kind': 'official'}


def read_reviewed_product_page(company_id, row, fetcher, checked_at):
    url = row['url']
    try:
        return fetcher.page(url, checked_at)
    except FetchError as error:
        capture = row.get('officialSourceCapture')
        if (company_id != '59e8a21a50369b9ed14f1b61' or row.get('productName') != 'ME120'
                or url != 'https://www.yunzhou-tech.com/info/368.html' or not capture
                or str(error) not in {'source time limit reached', 'source connection failed: TimeoutError'}):
            raise

    # An audited, recent excerpt can carry the same public fact when only the
    # runner's connection times out. Never substitute for an HTTP refusal or changed text.
    retrieved_at = datetime.fromisoformat(capture['retrievedAt'].replace('Z', '+00:00'))
    text = capture['text']
    if (capture['url'] != source_document(url) or not timedelta(0) <= checked_at - retrieved_at <= timedelta(hours=24)
            or not re.fullmatch('[0-9a-f]{64}', capture['htmlSha256'])
            or not _excerpt(row['quote'], text)):
        raise ValueError('Reviewed product capture is no longer applicable')
    return {'text': text, 'contentHash': sha256(text.encode()).hexdigest(), 'finalUrl': url,
            'retrievedAt': iso(retrieved_at), 'links': [], 'organizations': [], 'subjectOrganizations': [],
            'sourceCaptureSha256': capture['htmlSha256']}


def filing_page(company, row, fetcher, checked_at):
    """Read only an exact, reviewed disclosure. Never promote a business summary to product evidence."""
    from io import BytesIO
    from company_enrichment import disclosure_reviews
    from pypdf import PdfReader
    approved=disclosure_reviews().get(company['companyId'])
    number=row.get('filingPage')
    if not approved or type(number)!=int or not 1<=number<=80:
        raise ValueError('Unreviewed filing or invalid page')
    legal,code,url,digest=approved[:4]
    if (company.get('registeredName')!=legal or row['url']!=url or
            not re.fullmatch(r'https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.PDF',url)):
        raise ValueError('Mismatched issuer or filing')
    try:
        final,headers,body=fetcher.raw(url,8_000_000,document=True)
    except FetchError as error:
        # A transient resolver failure precedes any network document request.
        # Retry once with the same resolver and all original public-address checks.
        if str(error)!='source DNS lookup failed':
            raise
        import time
        time.sleep(1)
        final,headers,body=fetcher.raw(url,8_000_000,document=True)
    if final!=url or not body.startswith(b'%PDF-') or sha256(body).hexdigest()!=digest:
        raise ValueError('Unconfirmed filing bytes')
    pdf=PdfReader(BytesIO(body))
    if pdf.is_encrypted or len(pdf.pages)<number:
        raise ValueError('Filing page unavailable')
    def text(i):
        return re.sub(r'\s+','',pdf.pages[i].extract_text())
    page=text(number-1)
    if (legal not in page or not any(re.search(r'(?<![0-9])'+code+r'(?![0-9])',text(i))
                                     for i in range(min(10,len(pdf.pages))))
            or row['quote'] not in page):
        raise ValueError('Unmatched legal entity, ticker or literal product quotation')
    return dict(text=page,contentHash=sha256(page.encode()).hexdigest(),finalUrl=url,
                retrievedAt=iso(checked_at),links=[],title=f'{legal} 半年度报告 第{number}页',
                sourceCaptureSha256=digest)


def evaluate(case, task, profile, fetcher, checked_at):
    company = company_context(task['company'], profile)
    pages, products, evidence = {}, [], []

    def add_evidence(row):
        url = row['url']
        if url not in pages:
            page = (filing_page(company,row,fetcher,checked_at) if 'filingPage' in row else
                    read_reviewed_product_page(company.get('companyId'), row, fetcher, checked_at))
            page['sourceOwnership'] = source_ownership(company, page, url)
            if 'filingPage' in row:
                if page['sourceOwnership']['kind']!='regulatory':
                    raise ValueError('Expected regulatory publication')
                page['sourceOwnership']['ownerQuote']=company['registeredName']
            pages[url] = page
        page = pages[url]
        if row.get('storeListing'):
            holder = _app_store_rights_holder(page, company)
            listing_text = re.split(r'(?:^|\n)评分及评论\s*(?:\n|$)', page['text'], maxsplit=1)[0]
            if not holder or not _excerpt(row['quote'], listing_text[:1400]):
                raise ValueError('App Store developer or listing description is unproven')
            page['sourceOwnership'] = {'kind': 'official', 'method': 'app_store_listing', 'ownerQuote': holder}
        if row.get('makerUrl'):
            bind_reviewed_brand_site(row, page, company, fetcher, checked_at)
        if row.get('publisherManual'):
            bind_reviewed_manual(row, page, company, fetcher)
        if page['sourceOwnership']['kind'] not in {'official', 'regulatory'}:
            bind_reviewed_publisher(row, page, company, pages, fetcher, checked_at)
        if page['sourceOwnership']['kind'] not in {'official', 'regulatory'}:
            raise ValueError('Publisher identity is unproven')
        if page['sourceOwnership']['kind'] == 'official':
            company['sourceUrls'] = list(dict.fromkeys([*company['sourceUrls'], url, page['finalUrl']]))
        ref = 'e' + str(len(evidence) + 1)
        quote = next((text for text in [row['quote'], *row.get('alternateQuotes', [])]
                      if _excerpt(text, page['text'])), row['quote'])
        evidence.append({'id': ref, 'url': url, 'quote': quote,
                         'subjectQuote': page['sourceOwnership'].get('ownerQuote') or quote,
                         'publishedOn': row.get('publishedOn', '')})
        return ref

    for row in case['products']:
        product = {key: row[key] for key in ('rootId', 'group', 'direction', 'productName')}
        product['evidenceRefs'] = [add_evidence(row)]
        if 'stageSource' in row:
            stage = row['stageSource']
            if not _has_name(stage['quote'], [row['productName']]):
                raise ValueError('Lifecycle source names a different product')
            product['evidenceRefs'].append(add_evidence(stage))
            product.update(stage=stage['stage'], stageQuote=stage['quote'],
                           factQuote=evidence[-2]['quote'])
        products.append(product)
    options = {}
    if case.get('reviewedDefinition') is True:
        if (any(profile.get(k) for k in ('identityWarning','namesakes','redirect','identityCandidates','legalCandidates'))
                or case['id'] != company['companyId'] or profile.get('name') != company['name']
                or not profile.get('registeredName')
                or any(p['rootId'] != profile.get('primaryId') for p in products)
                or any(pages[r['url']].get('finalUrl') != r['url'] for r in case['products'])):
            raise ValueError('Reviewed definition identity or source changed')
        options['reviewed_definition'] = True
    result = validate_proposal(company, {'products': products, 'evidence': evidence}, pages, iso(checked_at), **options)
    expected = {(p['rootId'], p['group'], p['direction'], p['productName']) for p in products}
    actual = {(p['rootId'], p['group'], p['direction'], p['productName']) for p in result.get('products', [])
              if p.get('pathVerified')}
    stages = {p['productName']: p['stage'] for p in result.get('products', [])}
    for row in case['products']:
        if 'stageSource' in row and stages.get(row['productName']) != row['stageSource']['stage']:
            raise ValueError('Product lifecycle is unproven')
    if result['status'] not in GOOD or not expected <= actual:
        diagnostics = {'status': result['status'], 'notes': result.get('validationNotes', []),
                       'sourceMatches': {row['url']: _excerpt(row['quote'], pages[row['url']]['text'])
                                         for row in evidence},
                       'verifiedProducts': sorted(actual)}
        raise ValueError(json.dumps(diagnostics, ensure_ascii=False))
    for fact in result['evidence']:
        if capture_sha := pages.get(fact['url'], {}).get('sourceCaptureSha256'):
            fact['sourceCaptureSha256'] = capture_sha
    return result


def contributor_correction(case,task,published,profile,fetcher,checked_at):
    """Replace just the proven publisher/author mix-up. No general edit permission."""
    from profile_quality import risk
    key='56008bf570c2c5f0e4f3ece0'
    name='北京众鸣世纪科技有限公司'
    old='c4c1a6e991c11491'
    url='https://ir.babytree.com/web/cn/about_intro'
    if (case.get('id')!=key or case.get('replaceContributorProduct')!=old
            or case.get('baselineAttemptAt')!=task.get('lastAttemptAt')
            or task.get('quarantinedClassifications') or task.get('status')!='verified'
            or profile.get('name')!=name or profile.get('registeredName') not in (None,'',name)
            or any(profile.get(f) for f in ('namesakes','redirect','identityCandidates','legalCandidates'))
            or any(task['company'].get(f) for f in ('namesakes','identityCandidates','legalCandidates'))
            or case['products']!=[dict(rootId='media',group='活动与互动平台',direction='社区平台',
                    productName='宝宝树',url=url,quote='宝宝树作为中国互联网母婴头部社区平台之一')]):
        raise ValueError('Unapproved publisher correction')
    for v in (task['result'],task.get('lastVerified'),published,profile.get('classification')):
        if (not v or v.get('companyId')!=key or v.get('name')!=name or v.get('status')!='verified'
                or len(v.get('products',[]))!=1 or v['products'][0]['id']!=old
                or risk(v['products'][0])!='patient_education_not_product'
                or len(v.get('evidence',[]))!=1
                or not v['evidence'][0]['url'].startswith('http://www.babytree.com/author/')):
            raise ValueError('Publisher correction no longer matches')
    result=evaluate(case,task,profile,fetcher,checked_at)
    e=result['evidence'][0]
    if (e['sourceKind']!='official_product' or e['url']!=url or name not in e['subjectQuote']
            or result['products'][0].get('productName')!='宝宝树' or risk(result['products'][0])):
        raise ValueError('Unconfirmed community operator')
    return result


def prepare(plan, state, prior, fetcher, checked_at):
    if plan['ruleVersion'] != state['ruleVersion']:
        raise ValueError('Classification checkpoint uses a different rule version')
    cohort = set(plan['cohort'])
    if len(cohort) != plan['targetCount'] or any(not re.fullmatch('[0-9a-f]{24}', key) for key in cohort):
        raise ValueError('Invalid frozen company set')
    cases = plan['cases']
    if not cases or len(cases) != len({row['id'] for row in cases}) or any(row['id'] not in cohort for row in cases):
        raise ValueError('Approved IDs must be unique members of the original batch')
    receipts, updates, profiles = {}, {}, {}
    validator_version = rule_version(classification_catalog())
    for case in cases:
        key = case['id']
        task = state['companies'].get(key)
        if not task or not task.get('active'):
            raise ValueError('The reviewed archive is no longer active: ' + key)
        published = prior['companies'].get(key)
        if case.get('replaceContributorProduct'):
            profile=fetcher.json(urljoin(DEFAULT_BASE,'records/company-'+key[:2]+'.json'))[key]
            result=contributor_correction(case,task,published,profile,fetcher,checked_at)
            result.update(validatedRuleVersion=validator_version,attempts=task['attempts']+1)
            updates[key]=result
            receipts[key]='corrected_contributor_source'
            continue
        if case.get('checkpointDigest') and not published_verified(published):
            from classification_worker import digest
            from profile_quality import risk
            saved=task.get('result') or {}
            previous=prior.get('subsectorDecisions',{}).get(key)
            if (digest([task,published,previous])!=case['checkpointDigest']
                    or not previous or not published or not published_verified(saved)
                    or task.get('lastVerified')!=saved or task.get('status')!='verified'
                    or task.get('lastAttemptAt')!=saved.get('checkedAt')
                    or saved.get('validatedRuleVersion')!=validator_version
                    or task.get('quarantinedClassifications') or len(case['products'])!=1
                    or not case['products'][0].get('filingPage')
                    or any(risk(x) for x in saved['products'])):
                raise ValueError('Changed or unapproved filing checkpoint')
            profile=fetcher.json(urljoin(DEFAULT_BASE,'records/company-'+key[:2]+'.json'))[key]
            if (profile.get('redirect') or profile.get('namesakes') or profile.get('identityCandidates')
                    or profile.get('legalCandidates') or profile.get('name')!=saved.get('name')
                    or (profile.get('classification') or {}).get('products')):
                raise ValueError('Changed filing issuer')
            # Reread the exact bytes, then compare with immutable checkpoint facts.
            again=evaluate(case,task,profile,fetcher,checked_at)
            def proof(r):
                return [{k:v for k,v in e.items() if k!='retrievedAt'} for e in r['evidence']]
            if again['products']!=saved['products'] or proof(again)!=proof(saved):
                raise ValueError('Filing replay disagrees with checkpoint')
            updates[key]=saved
            receipts[key]='reverified_checkpoint'
            continue
        if published_verified(task.get('lastVerified')) or published_verified(published):
            receipts[key] = 'already_verified'
            continue
        if task.get('lastAttemptAt') != case['baselineAttemptAt']:
            raise ValueError('A newer review exists; reconcile it before release: ' + key)
        prefix = key[:2]
        if prefix not in profiles:
            profiles[prefix] = fetcher.json(urljoin(DEFAULT_BASE, 'records/company-' + prefix + '.json'))
        profile = profiles[prefix].get(key)
        if not isinstance(profile, dict) or profile.get('redirect'):
            raise ValueError('Canonical company profile is missing or redirected: ' + key)
        try:
            filing=any('filingPage' in row for row in case['products'])
            if filing:
                from company_enrichment import reviewed_disclosure
                fact=state['issuerChecks'][key]['fact']
                bound=reviewed_disclosure(key,profile,state,{fact['url']:(None,fact['terms'],fact['hash'])})
                if (not bound or len(case['products'])!=1 or task.get('quarantinedClassifications')
                        or not case['products'][0].get('quote')):
                    raise ValueError('Filing is not independently bound to this issuer')
            result = evaluate(case, task, profile, fetcher, checked_at)
            if filing:
                from profile_quality import risk
                if any(risk(x) for x in result['products']):
                    raise ValueError('Product requires further review')
        except (FetchError, ValueError) as error:
            receipts[key] = {'status': 'verification_failed', 'reason': str(error)}
            continue
        expected_dates = {row['publishedOn'] for row in case['products'] if row.get('publishedOn')}
        actual_dates = {row['publishedOn'] for row in result['evidence'] if row.get('publishedOn')}
        if expected_dates != actual_dates:
            receipts[key] = {'status': 'verification_failed', 'reason': 'Unconfirmed disclosure date'}
            continue
        result.update(validatedRuleVersion=validator_version, attempts=task.get('attempts', 0) + 1)
        updates[key] = result
        receipts[key] = 'verified'
    return updates, receipts


def merge(state, prior, updates):
    for key, result in updates.items():
        task = state['companies'][key]
        task.update(result=result, lastVerified=result, status=result['status'], attempts=result['attempts'],
                    lastAttemptAt=result['checkedAt'], nextCheckAt=result['nextCheckAt'])
        task.pop('requeueReason', None)
    calculated = public_output(state, prior['companies'])
    entries = {**prior['companies'], **{key: calculated['companies'][key] for key in updates}}
    counts = Counter(row['status'] for row in entries.values())
    verified = sum(counts[status] for status in GOOD)
    inventory = dict(calculated['inventoryCoverage'], publishedEntries=len(entries))
    # The public renderer omits fallback directions for verified product paths.
    # Do not send an obsolete fallback to the projection verifier.
    from profile_subsectors import verified as has_path
    maps={k:prior[k] for k in ('profileDecisions','subsectorDecisions') if k in prior}
    if 'subsectorDecisions' in maps:
        maps['subsectorDecisions']={k:v for k,v in maps['subsectorDecisions'].items()
                                    if k not in updates or not has_path(entries[k])}
    return {**maps,
            'schemaVersion': 1, 'companies': entries, 'inventoryCoverage': inventory,
            'coverage': {'total': len(entries), 'verified': verified, 'multiBusiness': counts['multi_business'],
                         'awaitingVerification': len(entries) - verified, 'statusCounts': dict(sorted(counts.items()))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path)
    for name in ('state', 'output', 'report'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    prior = json.loads(Path('company-classifications.json').read_text())
    state = json.loads(args.state.read_text())
    # Fixed batches read only the specifically reviewed product pages.
    fetcher = PublicFetcher(timeout=24, max_bytes=1_600_000)
    updates, receipts = prepare(plan, state, prior, fetcher, datetime.now(UTC))
    captured = {key: [fact['url'] for fact in row['evidence'] if fact.get('sourceCaptureSha256')]
                for key, row in updates.items()}
    report = {'sourceRun': plan['sourceRun'], 'frozenIds': plan['targetCount'],
              'ruleVersion': plan['ruleVersion'], 'reviewed': receipts, 'newlyVerified': len(updates),
              'officialSourceCaptures': {key: urls for key, urls in captured.items() if urls}}
    atomic_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False))
    if any(isinstance(result, dict) for result in receipts.values()):
        raise SystemExit(1)
    if updates:
        output = merge(state, prior, updates)
        atomic_json(args.state, state)
        if os.getenv('CLASSIFICATION_CHECKPOINT_COMMAND'):
            subprocess.run(['python3', 'classification_checkpoint.py'], check=True, timeout=90)
        atomic_json(args.output, output)
        if os.getenv('GITHUB_RUN_ID') and os.getenv('CLASSIFICATION_CHECKPOINT_COMMAND'):
            from classification_publish import source_hash
            report.update(run=os.environ['GITHUB_RUN_ID'], kind='fixed-review',
                          verifyOnly=False, outputHash=source_hash(output),
                          planHash=source_hash(plan), updatedIds=sorted(updates))
            atomic_json(args.report, report)


if __name__ == '__main__':
    main()
