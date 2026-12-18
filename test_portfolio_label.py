import unittest
from history_projection_guard import digest, portfolio_label_delta

class PortfolioTest(unittest.TestCase):
    def test_label_only(self):
        row = dict(href='company.html?id=c',name='甲有限公司',kind='portfolio',source='https://example.org/',asOf='2026-10-01')
        company = dict(name='甲',registeredName=row['name'],portfolioDisclosures=[
            row | dict(name='机构',href='institution.html?id=i')])
        item = dict(name='机构',portfolioDisclosures=[row],events=[])
        pin = digest(item | dict(portfolioDisclosures=[row | dict(name='甲')]))
        check = lambda a,b: portfolio_label_delta(a,'i',b,'c',pin)
        self.assertTrue(check(item,company))
        for changes in [dict(events=['new']),dict(redirect='x'),dict(name='乙')]:
            self.assertFalse(check(item | changes,company))
        for field in ['source','href','asOf','kind','name']:
            self.assertFalse(check(item | dict(portfolioDisclosures=[row | {field:'wrong'}]),company))
        for changes in [dict(portfolioDisclosures=[]),dict(registeredName='乙有限公司'),dict(redirect='d')]:
            self.assertFalse(check(item,company | changes))
