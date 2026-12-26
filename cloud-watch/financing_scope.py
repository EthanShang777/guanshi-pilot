"""Classify a reported amount without assigning an undisclosed financing round."""
import re

MULTI = re.compile(r'累计|合计|连续|[两二三多]轮融资|轮(?:和|及|、).*轮|系列融资')
# The article gives a current round separately from its cumulative headline.
CURRENT_REPORTS = {
    ('90311', 'https://www.chinaventure.com.cn/flash/20261130-90311.html'):
        ('奇算光启', '超5亿元'),
}

def single_amount(event):
    amount = event.get('amount_display') or ''
    title = event.get('title') or ''
    if not amount or event.get('first_close') or re.search(r'首关|首批|首次交割|拟融资|估值|计划融资', amount):
        return ''
    if MULTI.search(amount):
        return ''
    if MULTI.search(title):
        expected = (event.get('company'), amount)
        if not any(CURRENT_REPORTS.get((str(event.get('id')), url)) == expected
                   for url in event.get('sources', ())):
            return ''
    return amount

def can_project_amount(event, stage):
    # Equality also covers the explicitly undisclosed round on both records.
    return (event.get('round') or '') == (stage or '') and bool(single_amount(event))
