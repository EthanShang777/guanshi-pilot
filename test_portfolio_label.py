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

    def test_same_company_two_sources_same_date_brand_reorders(self):
        a = dict(href='company.html?id=c',name='甲有限公司',kind='portfolio',source='https://example.org/2',asOf='2026-10-01')
        b = a | dict(source='https://example.org/1')
        c = dict(name='甲',registeredName=a['name'],portfolioDisclosures=[
            x | dict(name='机构',href='institution.html?id=i') for x in (a,b)])
        v = dict(name='机构',portfolioDisclosures=[a,b],events=[])
        pin = digest(v | dict(portfolioDisclosures=[b,a | dict(name='甲')]))
        check = lambda item: portfolio_label_delta(item,'i',c,'c',pin)
        self.assertTrue(check(v))
        for bad in ([b,a],[a],[a,a],[a,b|dict(source='changed')]):
            self.assertFalse(check(v | dict(portfolioDisclosures=bad)))
        self.assertFalse(check(v | dict(events=['extra'])))

    def test_every_intermediate_company_pin_and_exact_insert_required(self):
        from history_projection_guard import prove_company_inserts
        ref = 'records/company-cc.json:cc'
        base = dict(name='甲',events=[['existing']])
        mid = base | dict(events=[['a'],['existing']])
        final = mid | dict(events=[['a'],['existing'],['b']])
        entries = [dict(web={ref:digest(row)}) for row in (base,mid,final)]
        links = {(1,'cc'):{'a'},(2,'cc'):{'b'}}
        def check(chain=entries, pins=links, company=final):
            return prove_company_inserts(company,ref,chain[0],chain,pins)
        self.assertTrue(check())
        self.assertFalse(check(pins={}))
        self.assertFalse(check(pins=links | {(1,'cc'):{'other'}}))
        self.assertFalse(check(pins=links | {(1,'cc'):{'a','other'}}))
        self.assertFalse(check([entries[0], entries[0], entries[2]]))
        for changed in (final | dict(name='乙'),final | dict(events=final['events']+[['b']]),
                        final | dict(events=[['a'],['b']])):
            self.assertFalse(check(company=changed))
            self.assertFalse(check([*entries[:2],dict(web={ref:digest(changed)})],company=changed))
