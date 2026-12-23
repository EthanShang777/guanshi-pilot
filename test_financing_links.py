import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import financing_feed
import page_layouts
from publish_master import financing_table
from update import link


class FinancingLinks(unittest.TestCase):
    def test_repeated_company_distinct_rounds_and_snapshot_refresh(self):
        # The round, not the company, identifies a position in a timeline.
        with TemporaryDirectory() as tmp, patch('institution_views.publish'):
            out = Path(tmp)
            (out / 'records').mkdir()
            for page in ('changes', 'institutions', 'reports', 'search'):
                (out / (page + '.html')).write_text('')
            profile = 'company.html?id=' + 'c'*24
            deals = [dict(company='甲 & 乙', companyHref=profile, href='deal.html?id='+key*24,
                          day='2026-12-22', stage=stage, amount='', sub='', sector='',
                          parties=[], investors=[]) for key,stage in [('a','A轮'),('b','')]]
            rows = ''.join('<tr><th scope="row">'+link(profile,d['company'])+'</th><td>'+
                           link(d['href'], d['stage'] or '事件详情')+'</td></tr>' for d in reversed(deals))
            path = out/'index.html'
            path.write_text(financing_table(rows))
            financing_feed.publish(out, deals)
            page_layouts.publish(out, deals)
            html = path.read_text()
            self.assertEqual(html.count(link(profile,'甲 & 乙')), 2)
            self.assertLess(html.index(link(deals[1]['href'],'事件详情')), html.index(link(deals[0]['href'],'A轮')))
            page_layouts.publish(out, deals)
            self.assertEqual(html, path.read_text())
            path.write_text('<div class="financing-feed"><li><div>'+link(deals[0]['href'],'甲 & 乙')+'</div></li></div>')
            page_layouts.publish(out, deals)
            self.assertIn(link(profile,'甲 & 乙'), path.read_text())
