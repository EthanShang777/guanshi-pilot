"""Apply approved, fixed-ID product proofs through the existing classification workflow."""
import argparse
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin

from classification_worker import (
    DEFAULT_BASE, GOOD, UTC, FetchError, PublicFetcher, atomic_json, company_context, iso,
    public_output, published_verified, rule_version, source_ownership,
)
from company_classification import _excerpt, classification_catalog, validate_proposal


def evaluate(case, task, profile, fetcher, checked_at):
    company = company_context(task['company'], profile)
    pages, products, evidence = {}, [], []
    for row in case['products']:
        url = row['url']
        if url not in pages:
            page = fetcher.page(url, checked_at)
            page['sourceOwnership'] = source_ownership(company, page, url)
            pages[url] = page
        page = pages[url]
        if page['sourceOwnership']['kind'] not in {'official', 'regulatory'}:
            raise ValueError('Publisher identity is unproven')
        ref = 'e' + str(len(evidence) + 1)
        quote = next((text for text in [row['quote'], *row.get('alternateQuotes', [])]
                      if _excerpt(text, page['text'])), row['quote'])
        evidence.append({'id': ref, 'url': url, 'quote': quote,
                         'subjectQuote': page['sourceOwnership'].get('ownerQuote') or quote,
                         'publishedOn': row.get('publishedOn', '')})
        products.append({key: row[key] for key in ('rootId', 'group', 'direction', 'productName')}
                        | {'evidenceRefs': [ref]})
    result = validate_proposal(company, {'products': products, 'evidence': evidence}, pages, iso(checked_at))
    expected = {(p['rootId'], p['group'], p['direction'], p['productName']) for p in products}
    actual = {(p['rootId'], p['group'], p['direction'], p['productName']) for p in result.get('products', [])
              if p.get('pathVerified')}
    if result['status'] not in GOOD or not expected <= actual:
        diagnostics = {'status': result['status'], 'notes': result.get('validationNotes', []),
                       'sourceMatches': {row['url']: _excerpt(row['quote'], pages[row['url']]['text'])
                                         for row in evidence},
                       'verifiedProducts': sorted(actual)}
        raise ValueError(json.dumps(diagnostics, ensure_ascii=False))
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
            result = evaluate(case, task, profile, fetcher, checked_at)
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
    return {'schemaVersion': 1, 'companies': entries, 'inventoryCoverage': inventory,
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
    report = {'sourceRun': plan['sourceRun'], 'frozenIds': plan['targetCount'],
              'ruleVersion': plan['ruleVersion'], 'reviewed': receipts, 'newlyVerified': len(updates)}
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


if __name__ == '__main__':
    main()
