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


# These later announcements report the parent sector only. The reviewed
# company identities and last detailed events still support the existing
# company paths. These pairs do not add a direction to a financing event.
_REVIEWED_EVENT_PAIRS = {
    '63840b2d8fabed7299e0d779': (
        '电科星拓', '成都星拓微电子科技股份有限公司', 'chips-computing', '芯片半导体',
        ('ce4999774b405583cd53126b', '2026-12-22', 'Pre-IPO轮'), 'https://www.cls.cn/detail/2573759',
        ('689bc2c273cf56f36943b1bc', '2026-01-12', 'C轮')),
    '80ab71b396c7ce48e274fdd7': (
        '荷声科技', '杭州荷声科技有限公司', 'chips-computing', '芯片半导体',
        ('bc65f55f481b2adeff8f1664', '2026-12-23', 'A1轮'), 'https://news.pedaily.cn/202612/573566.shtml',
        ('985d89ac4184fb4b5ffb0557', '2025-12-10', 'Pre-A轮')),
    '7f542bbd5086e945b6619aa4': (
        '蜻蜓翼行', '蜻蜓翼行（杭州）科技有限公司', 'aerospace', '电动垂直起降飞行器',
        ('32d30c0295b9ee19ec6f7467', '2026-12-27', 'Pre-A+轮'),
        'https://www.puhuacapital.com/mobile/index.php/news/info/308',
        ('b28406943540ec0a5734edc6', '2026-06-04', 'Pre-A轮')),
}


def _event_pair_basis(key, name, identity, preferred, visible):
    brand, legal, root, sub, recent, url, prior = _REVIEWED_EVENT_PAIRS[key]
    def event(row):
        return row.get('key'), row.get('day'), row.get('stage')

    if (name not in (brand, legal) or identity.get('name') != brand
            or identity.get('registeredName') != legal or identity.get('legalCandidates')
            or not preferred or event(preferred) != recent or preferred.get('sub') != ''
            or preferred.get('company') not in (brand, legal)
            or url not in (preferred.get('sources') or [])
            or not visible or visible[0] != preferred
            or any(row.get('companyHref') != 'company.html?id=' + key
                   or row.get('sectorId') != root or row.get('identityAdjusted')
                   or row.get('sub') not in ('', sub) for row in visible)):
        return preferred
    detailed = [row for row in visible if row['sub']]
    if (not detailed or event(detailed[0]) != prior
            or any(sum(row.get('key') == eid for row in visible) != 1 for eid in (recent[0], prior[0]))):
        return preferred
    return detailed[0]


def reviewed_company_basis(key, name, identity, preferred, visible):
    """Keep the issuer's sourced business separate from a later financing label.

    The July 2025 event and the publisher's company header both identify the
    silicon anode materials business. Never propagate this to event rows.
    """
    if key in _REVIEWED_EVENT_PAIRS:
        return _event_pair_basis(key, name, identity, preferred, visible)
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
