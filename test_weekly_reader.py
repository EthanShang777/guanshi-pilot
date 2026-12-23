"""Regression tests for issue navigation and date-only legacy headlines."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from reader import TOPICS
from weekly_reader import ASSETS, Journal, headline, url


class WeeklyReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads(Path('research-index.json').read_bytes())
        cls.temp=TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.journal=Journal(cls.data,TOPICS,Path(cls.temp.name))

    def test_latest_issue_has_real_links_for_current_week_and_keyboard_archive(self):
        j=self.journal
        self.assertEqual(self.data[j.first]['week'],max(r['week'] for r in self.data.values()))
        html=j.page(j.first,'',directory=True)
        self.assertIn('id="archive"',html)
        self.assertIn('aria-label="切换周报期次"',html)
        self.assertIn('aria-label="切换主题"',html)
        for key in self.data:
            self.assertIn(f'href="{url(key)}"',html)
        for asset in ASSETS:
            self.assertIn(asset+'?v=',html)
            self.assertTrue((Path(self.temp.name)/asset).is_file())

    def test_each_report_has_both_adjacent_issues_and_correct_topic(self):
        j=self.journal
        for key,r in self.data.items():
            html=j.page(key,j.article(key,'','',''))
            self.assertNotRegex(html, r'landscape[^"]*\.html|changes\.html|wr-related|历史复核|赛道画布')
            self.assertIn('<span class="wr-name">周报</span>',html)
            self.assertIn('href="compare.html">公司比较</a>',html)
            self.assertIn(f'href="{url(key)}" aria-current="page"',html)
            self.assertIn(f'?topic={r["topic"]}" aria-current="page"',html)
            self.assertEqual(html.count('id="archive"'),0)
            for k in j.by_week(r['week']):
                self.assertIn(f'href="{url(k)}"',html)
            for k in j.archive[r['topic']]:
                self.assertIn(f'href="{url(k)}?topic={r["topic"]}"',html)

    def test_early_display_titles_keep_real_text(self):
        for key,r in self.data.items():
            title=headline(r)
            self.assertTrue(title)
            self.assertFalse(title[0:4].isdigit() and title[4:5] in ('年','-'))
            if r.get('question'):
                self.assertEqual(title,r['question'])
            self.assertIn(r['title'],self.journal.article(key,'','',r['title']))

    def test_new_days_and_partial_topics_do_not_depend_on_pinned_week(self):
        r=self.data['2026-12-14-rsi'].copy()
        name='2099-01-05-rsi'
        r.update(week='2099-01-05',start='2098-12-29',end='2099-01-04',question='新问题 <测试> & 数据')
        data={name:r,'2026-12-14-ai4s':self.data['2026-12-14-ai4s']}
        j=Journal(data,TOPICS,Path(self.temp.name))
        self.assertEqual(j.first,name)
        html=j.page(name,j.article(name,'','',''),directory=True)
        self.assertIn('2098 年 12 月 29 日 – 2099 年 1 月 4 日',html)
        self.assertIn('新问题 &lt;测试&gt; &amp; 数据',html)
        self.assertNotIn('<测试>',html)
        self.assertIn('report-2026-12-14-ai4s.html',html)
        self.assertNotIn('report-2099-01-05-ai4s.html',html)
