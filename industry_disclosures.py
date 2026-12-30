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
    '3ca65ca2c2a0ddfdd0bc562a': (
        '灵童机器人', '灵童机器人（杭州）有限公司', 'robotics-automation', '桌面人形机器人',
        ('b5e34ba089eb727c7dc515a7', '2026-12-28', 'Pre-A轮'), 'https://www.zhangtongshe.com/article/detail?id=105182',
        ('859d7958069599f717d84ccf', '2026-05-14', 'B轮')),
    'f90001d57ac0ddde69439311': (
        '质禾科技', '杭州质禾科技有限公司', 'chips-computing', '芯片半导体',
        ('a827dbc5933ad5e28df4f2fa', '2026-12-28', 'A轮'), 'https://www.zhangtongshe.com/article/detail?id=105198',
        ('a28806e1a308d3f5f10c1743', '2026-09-04', 'A+轮')),
    '7f149f03cb36b4d05204fcf7': (
        '易如精智', '北京易如精智医学技术有限公司', 'health', '医疗器械',
        ('0259fba44abf9fcc896bb32b', '2026-12-28', 'Pre-A轮'), 'https://news.pedaily.cn/202612/573762.shtml',
        ('2039f87f3c9d2e6a04418a44', '2025-12-19', 'Pre-A轮')),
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

    def reviewed_archive(row):
        # The 2025 disclosure is flagged adjusted. Match the historical issuer
        # row and the exact event independently of its participant labels.
        return (key == '7f149f03cb36b4d05204fcf7' and event(row) == prior
                and row.get('company') == brand and row.get('aliases') == [legal]
                and row.get('sub') == sub and row.get('sources') == []
                and identity.get('archiveEvidence') == dict(dataset='history_full', section='② 企业库', row=5768)
                and row.get('sectorEvidence') == dict(primary='医疗健康', secondary=sub,
                                                      label=sub, source='② 企业库 第5768行'))

    if (name not in (brand, legal) or identity.get('name') != brand
            or identity.get('registeredName') != legal or identity.get('legalCandidates')
            or not preferred or event(preferred) != recent or preferred.get('sub') != ''
            or preferred.get('company') not in (brand, legal)
            or url not in (preferred.get('sources') or [])
            or not visible or visible[0] != preferred
            or any(row.get('companyHref') != 'company.html?id=' + key
                   or row.get('sectorId') != root or (row.get('identityAdjusted') and not reviewed_archive(row))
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


def agricultural_profile_basis(key, name, preferred, visible, decision):
    """Keep the verified agricultural application separate from this AI financing tag."""
    legal = '北京麦麦趣耕科技有限公司'
    if (key != 'ae68a5530d90b229bfaad7f3' or name != legal
            or decision.get('legal') != legal or decision.get('root') != 'agriculture-food'
            or decision.get('label') != '农业科技' or len(visible) != 2 or not preferred
            or preferred.get('key') != 'c93100fce01fe73296b18be1'
            or preferred.get('company') != legal or preferred.get('sectorId') != 'ai'
            or preferred.get('day') != '2026-12-29' or preferred.get('stage') != 'A轮'
            or preferred.get('sub') or not {
                'https://www.thepaper.cn/newsDetail_forward_34807055',
                'https://kfqgw.beijing.gov.cn/cxyzkfq/cxcg/202612/t20261207_4973524.html'
            }.issubset(preferred.get('sources', []))):
        return preferred
    # Retain the baseline on which profile_projection applies the approved
    # agriculture decision. No event record or financing label is rewritten.
    old = [event for event in visible if event.get('key') == '7aad21f71a81c5734c8ed7c8'
           and event.get('day') == '2025-09-17' and event.get('sectorId') == 'unknown']
    return old[0] if len(old) == 1 else preferred


def biotechnology_profile_basis(key, name, preferred, visible):
    # https://www.lifewe.cn/ identifies this exact issuer and its synthetic
    # biology business. Preserve the separate materials financing disclosure.
    if (key != '4233040e652009c0925901f1' or not visible or preferred != visible[0]
            or name not in ('量维生物','陕西量维生物工程有限公司')
            or preferred.get('company') not in ('量维生物','陕西量维生物工程有限公司')
            or preferred.get('key')!='61d710c7a0764ad21a2654a3'
            or preferred.get('day')!='2026-12-29' or preferred.get('stage')!='战略融资'
            or preferred.get('sectorId')!='materials' or preferred.get('sub')
            or 'https://news.pedaily.cn/202612/573841.shtml' not in preferred.get('sources',[])
            or any(r.get('companyHref')!='company.html?id='+key for r in visible)):
        return preferred
    history = [('75a9ec999c0585a4f46847dd','2024-06-25'), ('9521fca9279e4087f09d9f4f','2023-12-19'),
               ('fd95bc597c670ac3c0c9d87f','2022-07-04'), ('2a21ff9b5773daa2540f0ca2','2021-11-01')]
    if ([(r.get('key'),r.get('day')) for r in visible[1:]] == history
            and all(r.get('sectorId')=='health' and r.get('sub')=='生物技术' for r in visible[1:])):
        return visible[1]
    return preferred
