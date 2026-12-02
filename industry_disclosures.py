"""Dated product evidence keyed independently to the company and the financing event."""
import json
from pathlib import Path

RECORDS = json.loads(Path(__file__).with_name('industry-disclosures.json').read_bytes())
EVENT_DIRECTIONS = {row['eventId']:row['eventDirection'] for row in RECORDS}
CURRENT_DIRECTIONS = {row['companyId']:row['currentDirection'] for row in sorted(RECORDS,key=lambda r:r['asOf'])}


def event_direction(key, recorded):
    return recorded or EVENT_DIRECTIONS.get(key, '')


def company_direction(key, recorded):
    return recorded or CURRENT_DIRECTIONS.get(key, '')
