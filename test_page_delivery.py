import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import page_delivery as delivery


class Delivery(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.records = self.site / 'records'
        self.records.mkdir()
        self.out = self.site / 'delivery'
        self.out.mkdir()

    def save(self, key, data):
        delivery.write(self.records, key, data)

    def test_preview_and_month_span_years_without_reordering(self):
        self.save('manifest', dict(years=['2027', '2026'], events=30))
        self.save('today', dict(through='2027-01-02'))
        self.save('institution-brands', {'1':['甲', 'A'], '2':['乙', 'B']})
        self.save('answer-primary', dict(preview={'x':['preview']}))
        self.save('primary-index', dict(paths=[['current']], lookup=dict(x=0)))
        def row(n, day):
            return [str(n), '</script>', [], day, '', '', '', ['甲'], '', '', '', 'company.html?id=x', []]
        self.save('search-2027', [row(0,'2027-01-01')])
        self.save('search-2026', [row(1,'2026-12-04'), row(2,'2026-12-03')] +
                  [row(i,'2026-11') for i in range(3,30)])
        seed = delivery.preview(self.records, self.out)
        self.assertEqual([r[0] for r in seed['rows']], list(map(str, range(24))))
        self.assertEqual(seed['brands'], [['甲','A']])
        self.assertNotIn('<', delivery.compact(seed))
        month = delivery.read(self.out,'month')
        self.assertEqual([r[0] for r in month['rows']], ['0','1'])
        self.assertEqual(month['paths'], {'x':['current']})
        self.save('answer-primary', dict(preview={}))
        self.assertIsNone(delivery.preview(self.records, self.out))

    def test_search_controls_precede_results_and_restore_cleanly(self):
        self.save('industry-taxonomy', {})
        self.save('manifest', dict(years=[]))
        self.save('answer-primary', {})
        (self.site/'sector-filter.js').write_text('const taxonomy = {"directions":{}};')
        (self.site/'master-search.js').write_text(Path(__file__).with_name('master-search.js').read_text())
        page = self.site/'search.html'
        source = ('<meta charset="utf-8"><form id="archive-form"></form><p id="match-count"></p>'
                  '<script defer src="master-search.js"></script>')
        page.write_text(source)
        delivery.build(self.site)
        html = page.read_text()
        self.assertLess(html.index("setupArchiveForm(document."), html.index('id="match-count"'))
        delivery.restore(self.site)
        self.assertEqual(page.read_text(), source)

    def test_replay_compares_with_original_snapshot_before_reprojection(self):
        workflow = Path('.github/workflows/daily.yml').read_text()
        order = ['tar -xf snapshot/artifact.tar', 'cp public/records/company-overview-',
                 'publish_company_entry(out)', 'python company_enrichment.py',
                 'python3 recent_company.py', 'verify_asset_replay(Path(', 'python3 publication_guard.py']
        self.assertEqual(sorted(order, key=workflow.index), order)
        self.assertIn('test -d "$RUNNER_TEMP/accepted-overviews"', workflow)

    def test_asset_replay_keeps_bound_titles_and_brands(self):
        record = {'a': {'intro': {'title':'甲', 'url':'source'}, 'brands':{'x':'name'}}}
        self.save('company-overview-aa', record)
        delivery.write(self.out, 'company-overview-aa', record)
        delivery.verify_asset_replay(self.out, self.records)
        for field in ('intro', 'brands'):
            self.save('company-overview-aa', {'a':{**record['a'], field:{}}})
            with self.assertRaises(ValueError):
                delivery.verify_asset_replay(self.out, self.records)

    def test_projection_scope_and_version(self):
        self.save('industry-taxonomy', dict(primaryVersion='v1',rows={'a':{}},companyClassifications={'x':'private test'}))
        self.save('industry-company-a', dict(a=['a','','甲'], ab=['a','','乙']))
        self.save('primary-a', dict(a=['a','行业']))
        self.save('institution-11', dict(i=dict(events=[[None]*7+['company.html?id=a']])))
        version = delivery.portfolios(self.records,self.out)
        result = delivery.read(self.out,'portfolio-11')
        self.assertEqual(result['revision'],version)
        self.assertEqual(result['companies'], dict(a=['a','','甲']))
        self.assertNotIn('companyClassifications', delivery.read(self.out,'classification'))
        self.save('primary-a', dict(a=['a','新行业']))
        self.assertNotEqual(version,delivery.portfolios(self.records,self.out))

    def test_canvas_delivery_on_old_and_new_navigation(self):
        self.save('industry-taxonomy', {})
        (self.site/'sector-filter.js').write_text('const taxonomy = {"directions":{}};')
        page = self.site/'index.html'
        for tab in ('', '<a href="canvas.html">研究画布</a>',
                    '<a href="canvas.html" aria-label="研究画布"><span>研究</span>画布</a>',
                    '<a href="canvas.html" aria-label="画布">画布</a>'):
            source = ('<meta charset="utf-8"><nav aria-label="工作导航"><a href="reports.html" aria-current="page">研究周报</a>' + tab +
                      '<a href="index.html#today-tracking">我的关注</a></nav>')
            page.write_text(source)
            for _ in range(2):
                delivery.build(self.site)
                visible = re.sub(r'<!--.*?-->', '', page.read_text(), flags=re.S)
                self.assertEqual(visible.count('<a href="canvas.html"'), 1)
                self.assertIn('aria-current="page">周报</a>', visible)
                self.assertIn('>画布</a>', visible)
                self.assertNotIn('研究', visible)
            canvas = (self.site/'canvas.html').read_text()
            self.assertNotIn('<iframe', canvas)
            self.assertEqual(canvas.count('data-investor-shell="1"'), 1)
            self.assertEqual(canvas.count('aria-current="page"'), 1)
            self.assertIn('href="canvas.html" aria-label="画布" aria-current="page"', canvas)
            self.assertIn('id="site-query"', canvas)
            for name in ('studio.js','studio.css'):
                path = self.site/'canvas'/name
                self.assertIn('canvas/'+name+'?v='+delivery.digest(path.read_bytes()), canvas)
            self.assertEqual((self.site/'canvas/sql-wasm.wasm').read_bytes()[:4], bytes([0])+b'asm')
            delivery.restore(self.site)
            self.assertEqual(page.read_text(), source)

    def test_old_pages_snapshot_drops_only_retired_views(self):
        retired = ['landscape.html','landscape-ai4s.html','changes.html','records/shelf-changes.html', 'records/shelf-reports.html',
                   'atlas.js','atlas.css','atlas/graph-abc.json','atlas/graph-abc.json.edges-0-1',
                   'atlas/directory.json','atlas/search.json']
        kept = ['sectors.html','canvas.html','records/investor-changes.json','records/weekly-companies.json']
        (self.site/'atlas').mkdir()
        for name in retired + kept:
            (self.site/name).touch()
        for _ in range(2):
            delivery.remove_retired_views(self.site)
            self.assertFalse(any((self.site/name).exists() for name in retired))
            self.assertTrue(all((self.site/name).is_file() for name in kept))

    def test_repeat_restore_and_update(self):
        self.save('industry-taxonomy', {})
        (self.site/'sector-filter.js').write_text('const taxonomy = {"directions":{}};')
        page = self.site/'index.html'
        source = ('<meta charset="utf-8"><link rel="stylesheet" href="a.css?v=1">'
                  '<script defer src="a.js"></script><script src="shelf.js"></script>')
        page.write_text(source)
        (self.site/'a.css').write_text('body {margin: 0}')
        (self.site/'a.js').write_text('first()')
        (self.site/'shelf.js').write_text('before()')
        delivery.build(self.site)
        initial = page.read_text()
        self.assertEqual((self.site/'view-index.js').read_text(), 'before()\n;\nfirst()')
        delivery.build(self.site)
        self.assertEqual(page.read_text(),initial)
        (self.site/'a.js').write_text('updated()')
        delivery.build(self.site)
        self.assertNotEqual(page.read_text(),initial)
        delivery.restore(self.site)
        self.assertEqual(page.read_text(),source)
