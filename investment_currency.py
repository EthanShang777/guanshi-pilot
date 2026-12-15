"""Currency signals by evidence owner. Never treat round size as an investor's cheque."""
from collections import defaultdict
import json
import re
import unicodedata

RMB = re.compile('人民币|人民幣|RMB|CNY|CNH')
USD = re.compile(r'美元|美金|美圆|USD|US\$')
OTHER = re.compile(r'港[元币幣]|港[纸圓]|欧元|欧币|日[元圆币]|澳[元币]|加[元币]|新[元币台]|'
                   r'韩[元币]|韩圜|新加坡|纽元|马币|泰铢|卢[布比]|英镑|法郎|比索|'
                   r'HKD|CAD|AUD|NZD|TWD|SGD|JPY|EUR|GBP|KRW|INR|[€£]')
CONVERSION = re.compile('折合|约合|合约人民币|相当于|等值|折算|换算|折为|估值|转让对价|公允价值|每股|元/股|拟认购')
UNNAMED = re.compile('未具名|不公开的投资|匿名|未披露|^某|^(?:头部|知名|一家|多家|若干|数家|多名|国内领先|行业领先)'
                     '|^(?:自然人|个人投资|天使投资人|天使投资者)|^(?:投资者|投资人|在册员工|员工|老股东|管理层|创始团队|投资机构|地方国资|央企国资)$')


def round_currency(amount, country=''):
    """r/u = stated, y = mainland Chinese yuan shorthand, - = no single usable unit."""
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', amount or '')).upper()
    if not text or OTHER.search(text) or CONVERSION.search(text):
        return '-'
    rmb, usd = bool(RMB.search(text)), bool(USD.search(text))
    yuan = bool(re.search(r'[\d十百千万亿]元', text))
    if usd and not (rmb or yuan):
        return 'u'
    if '$' in text or usd:
        return '-'
    if rmb:
        return 'r'
    return 'y' if yuan and country == '中国' else '-'


def payments(deal):
    """Join only original named allocations. Omit ambiguous currencies, transfers and conflicts."""
    grouped = defaultdict(set)
    if deal.get('allocationConflicts'):
        return {}
    for a in deal.get('partyAllocations', []):
        key, source, basis = a.get('institutionId'), a.get('source') or '', a.get('basis')
        if not key or basis not in ('认购金额', '实际出资') or not source.startswith('https://'):
            continue
        for tag, field in (('r', 'amountFen'), ('u', 'amountUsdCents')):
            value = a.get(field)
            if type(value) is int and value > 0:
                grouped[key].add((tag, value, basis, source))
    return {key: min(values) for key, values in grouped.items()
            if len({entry[:3] for entry in values}) == 1}


def deal_index(records):
    units, by_party = {}, {}
    for path in sorted(records.glob('deal-??.json')):
        for deal in json.loads(path.read_bytes()).values():
            if not deal.get('href') or deal.get('redirect'):
                continue
            href = deal['href']
            unit = round_currency(deal.get('amount'), deal.get('country'))
            if unit != '-':
                units[href] = (deal['amount'], unit)
            for key, value in payments(deal).items():
                by_party[key, href] = value
    return units, by_party


def signals(entries, key, name, units, by_party):
    if UNNAMED.search(name):
        return '', '', {}
    amounts, paid, receipts = [], [], {}
    for i, event in enumerate(entries):
        original, unit = units.get(event[0], ('', '-'))
        amounts.append(unit if original == event[4] else '-')
        item = by_party.get((key, event[0]))
        paid.append(item[0] if item else '-')
        if item:
            receipts[i] = [event[0], *item]
    units_found = ''.join(amounts)
    return (units_found if units_found.strip('-') else '', ''.join(paid) if receipts else '', receipts)


def fund_evidence(records, index, funds):
    """Published paid capital, only for this fund and its named manager in the same filing."""
    indexed = {f['id']: f for f in index if f['kind'] == 'fund' and not f.get('currency')}
    for path in sorted(records.glob('capital-fund-??.json')):
        for key, row in json.loads(path.read_bytes()).items():
            fund = indexed.get(key)
            if not fund:
                continue
            if any(v.get('sizeUsd') or v.get('sizeJpy') for v in row['versions']):
                continue
            for v in row['versions']:
                if v.get('fundId') != key:
                    continue
                for item in v.get('publishedStatistics', []):
                    url = item.get('source') or ''
                    if (item.get('paidInCny') or 0) <= 0 or not url.startswith('https://'):
                        continue
                    label = fund['name'] + ' · 实缴披露 ' + (item.get('asOf') or '')
                    funds[key].setdefault('rmb', ['本基金', label, url])
                    manager = v.get('managerId')
                    if manager and manager == fund.get('managerId'):
                        funds[manager].setdefault('rmb', ['管理基金', label, url])
