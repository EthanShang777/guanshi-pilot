"""Dated product evidence keyed independently to the company and the financing event."""
import json
from pathlib import Path

RECORDS = json.loads(Path(__file__).with_name('industry-disclosures.json').read_bytes())
EVENT_DIRECTIONS = {row['eventId']:row['eventDirection'] for row in RECORDS if 'eventId' in row}
CURRENT = {row['companyId']:row for row in sorted(RECORDS,key=lambda r:r['asOf'])}


def event_direction(key, recorded):
    return recorded or EVENT_DIRECTIONS.get(key, '')


def company_direction(key, recorded):
    review = CURRENT.get(key)
    if not review:
        return recorded
    # A current-only correction must match the reviewed label. Never apply
    # later product evidence to an earlier financing disclosure.
    if 'replacesDirection' in review:
        return review['currentDirection'] if recorded == review['replacesDirection'] else recorded
    return recorded or review['currentDirection']


def reviewed_company_basis(key, name, identity, preferred, visible):
    """Keep the issuer's sourced business separate from a later financing label.

    The July 2025 event and the publisher's company header both identify the
    silicon anode materials business. Never propagate this to event rows.
    """
    legal = '宁波物科金硅新材料科技有限责任公司'
    # The latest disclosure can use the legal name before archive names are applied.
    if (key != '62c9007ac980d77cf127ee9a' or name not in ('物科金硅', legal)
            or identity.get('name') != '物科金硅' or identity.get('registeredName') != legal
            or identity.get('legalCandidates')
            or not preferred or preferred.get('key') != 'c0854e0d1ad932e7051c767c'
            or preferred.get('day') != '2026-12-25'
            or preferred.get('sectorId') != 'materials' or preferred.get('sub') != ''):
        return preferred
    matches = [row for row in visible
               if row.get('key') == '697aa451d9c3b86bac5dbd03'
               and row.get('day') == '2025-07-28' and row.get('sectorId') == 'materials'
               and row.get('sub') == '新材料'
               and 'https://m.pedaily.cn/vc/company/657370.html' in row.get('sources', [])]
    return matches[0] if len(matches) == 1 else preferred
