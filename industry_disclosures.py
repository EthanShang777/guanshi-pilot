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
