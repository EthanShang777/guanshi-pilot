"""Behaviour of the dated research layer, independent of the browser's private records."""
from pathlib import Path
import json
import unittest
from investor_brief import watch_topics, issues, candidates, lead, recent_hot_research
from datetime import date
from investor_publication import header


def deal(key, company, actor='a'*24, role='领投', amount='近一亿元'):
    return dict(kind='融资', id=key*24, title='公司'+company, href='deal.html?id='+key*24,
                objectHref='company.html?id='+company*24, parties=[['甲', 'institution.html?id='+actor]],
                stage='B轮', roles={'甲':[role]}, amount=amount, sources=['https://example.org/'],
                sectorId='ai', section='人工智能')


class Brief(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports=json.loads(Path('research-index.json').read_bytes())

    def test_reports_are_independent_from_financing_days_and_dates(self):
        rows=issues(self.reports)
        self.assertEqual(set(rows),{r['topic'] for r in self.reports.values()})
        for k,v in rows.items():
            self.assertEqual(v['day'], max(r['week'] for r in self.reports.values()
                                            if r['topic']==k))
        self.assertEqual(watch_topics(self.reports).count('<li data-topic='),len(rows))
        self.assertIn('<template id="watch-topics-data">',watch_topics(self.reports))
        self.assertNotIn('brief-library',watch_topics(self.reports))

    def test_new_topic_uses_own_title_date_and_no_old_verification_text(self):
        r={'week':'2099-01-05','topic':'ai4s','title':'<某公司> & 研究'}
        html=watch_topics({**self.reports,'2099-01-05-ai4s':r})
        self.assertIn('&lt;某公司&gt; &amp; 研究',html)
        self.assertNotIn('药企愿意为虚拟细胞',html)
        self.assertIn('01.05',html)
        self.assertNotIn('最近一期　11.30 发布',html)

    def test_distinct_companies_same_institution_and_lead_required(self):
        def label(a,b):
            return candidates({}, {'2026-12-10':[a,b]},'2026-12-14')[0]['label']
        a=deal('a','1')
        self.assertEqual(label(a,deal('b','2')),'机构动向')
        for other in [deal('b','1'),deal('b','2',actor='b'*24),deal('b','2',role='参投'),
                      {**deal('b','2'),'sectorId':'unknown'},{**deal('b','2'),'sources':[]}]:
            self.assertNotEqual(label(a,other),'机构动向')

    def test_multi_round_disclosure_preserves_amount_scope(self):
        row=deal('a','1',amount='近3亿元（B轮及B+轮合计）')
        material=candidates({}, {'2026-12-09':[row]},'2026-12-14')[0]
        self.assertEqual(material['label'],'融资核对')
        self.assertIn(row['amount'],material['read'])
        self.assertNotIn('单轮近3亿',material['read'])

    def test_expired_future_or_wrong_route_suppressed(self):
        wrong=deal('a','1')
        wrong['href']='https://not-a-local-record.test'
        self.assertFalse(candidates({}, {'2026-11-30':[deal('a','1')],
            '2026-12-06':[wrong], '2026-12-15':[deal('b','2')]},'2026-12-14'))

    def test_research_bridge_is_single_source_bound_and_forward_in_time(self):
        rid='2026-11-30-ai4s'
        r={rid:{'topic':'ai4s','week':'2026-11-30'}}
        target={'type':'company','id':'1'*24}
        p={'targets':[target], 'sources':[{'url':'https://example.org/'}],
           'href':'report-'+rid+'.html#evidence-'+'a'*14,'title':'试点'}
        def story(proof,day='2026-12-05'):
            return candidates(r,{day:[deal('a','1')]},day,[proof])[0]
        self.assertEqual(story(p)['label'],'周报回访')
        for change in [dict(targets=[target,target]),dict(sources=[]),dict(targets=[]),dict(href='bad')]:
            self.assertNotEqual(story(p|change)['label'],'周报回访')
        self.assertNotEqual(story(p,'2026-11-30')['label'],'周报回访')

    def test_untrusted_titles_render_as_text(self):
        row=deal('a','1')|{'title':'<img src=x onerror="oops()">'}
        item=lead(candidates({}, {'2026-12-12':[row]},'2026-12-14')[0],True)
        self.assertNotIn('<img',item)
        self.assertIn('&lt;img',item)

    def test_reader_fallback_is_dated_distinct_and_internal(self):
        def item(n, day='2026-12-20'):
            return dict(edition=day, discovery='https://aihot.news/items/story'+str(n),
                        report='2026-12-14-rsi', sources=[dict(url='https://example.org/'+str(n))],
                        question='Q'+str(n), read='文本 <a>', check='核对')
        rows = [item(n) for n in range(5)] + [item(2), item(7,'2026-12-19'), item(8,'2026-12-23')]
        html = recent_hot_research(rows, date(2026,12,22), [item(0)])
        self.assertEqual(html.count('<details>'),4)
        self.assertEqual(html.count('#update-'),4)
        self.assertIn('文本 &lt;a&gt;',html)
        for value in ['aihot.news', 'Q0', 'Q7', 'Q8']:
            self.assertNotIn(value,html)

    def test_nav_and_backup_location(self):
        menu=header('home')
        self.assertIn('href="reports.html">周报',menu.split('<details')[0])
        self.assertIn('href="sectors.html">赛道',menu)
        self.assertIn('>画布</a>',menu)
        self.assertNotRegex(menu, '研究周报|研究画布')
        self.assertNotIn('我的工作',menu)
        self.assertIn('href="institutions.html">机构',menu)
        page=Path('investor-workbench.html').read_text()
        self.assertNotRegex(page, '全部融资|flow-guide|landscape|changes[.]html|历史复核|赛道画布')
        self.assertIn('<dialog id="workbench-backup"',page)
        self.assertIn('index.html#workbench-backup',page)
        self.assertNotIn('funding-edition',page)
        self.assertNotIn('浏览器数据与备份',page)
