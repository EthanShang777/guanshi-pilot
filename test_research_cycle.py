from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest

from investor_brief import daily_rows
from research_cycle import TOPICS, check_daily, check_week, missing, read, validate


class ResearchCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Monday inputs arrive independently. Test calendar math on a fixed, complete window.
        cls.reports={k:r for k,r in read("research-index.json").items() if r["week"]<="2026-12-14"}
        cls.day=date(2026,12,15)

    def test_continuity_as_of_last_editorial_run(self):
        validate(self.reports,self.fixture(),self.day)
        next_week=self.day + timedelta(days=7-self.day.weekday())
        self.assertEqual(missing(self.reports,next_week),{str(next_week):[t for t in TOPICS if t!='ai-hardware']})
        self.assertEqual(missing(self.reports,next_week+timedelta(days=2)),missing(self.reports,next_week))

    def test_partial_week_resumes_only_missing_topics(self):
        r=dict(self.reports)
        del r['2026-11-16-ai4s']
        self.assertEqual(missing(r,self.day),{'2026-11-16':['ai4s']})

    def test_backfill_not_disguised_as_original_issue_or_later_evidence(self):
        key='2026-11-23-rsi'
        r=deepcopy(self.reports[key])
        with self.assertRaises(ValueError):
            check_week(key,{**r,"backfilled":None},self.day)
        r['events'][0]['date']='2026-11-23'
        with self.assertRaises(ValueError):
            check_week(key,r,self.day)

    def fixture(self):
        r=self.reports['2026-12-14-ai4s']
        return dict(date='2026-12-15',items=[dict(question='更新？',read='判断',check='复核',
            topic=r['topic'],report='2026-12-14-ai4s',evidence=r['lead_evidence'],
            sources=[dict(date='2026-12-14',title='原文',url='https://example.org/news')],
            lenses=[dict(terms=['里程碑'],text='复核合同')])])

    def test_daily_requires_fresh_sources_with_dated_specific_anchor(self):
        fixture=self.fixture()
        check_daily(fixture,self.reports)
        for data in [dict(topic='rsi'),dict(evidence='不存在'),dict(lenses=[]),
                     dict(sources=[]),dict(sources=[dict(date='2026-12-14',title='a',url='javascript:void(0)')])]:
            with self.subTest(data=data),self.assertRaises(ValueError):
                check_daily(dict(fixture,items=[fixture['items'][0]|data]),self.reports)
        for stamp in ['2026-12-12','2026-12-16']:
            fixture['items'][0]['sources'][0]['date']=stamp
            with self.assertRaises(ValueError):
                check_daily(fixture,self.reports)

    def test_wrong_company_does_not_inherit_a_saved_deal(self):
        fixture=self.fixture()
        ref=fixture['items'][0]['deal']=dict(id='0'*24,name='甲',company='a'*24)
        row=dict(id=ref['id'],title=ref['name'],kind='融资',sources=['https://example.org/'],
                 href='deal.html?id='+ref['id'],objectHref='company.html?id='+'b'*24)
        with tempfile.TemporaryDirectory() as d:
            def actor():
                return daily_rows(fixture,self.reports,{'2026-12-14':[row]},Path(d))[0]['key']
            self.assertEqual(actor(),'sector:topic-ai4s')
            row['objectHref']='company.html?id='+ref['company']
            self.assertEqual(actor(),'company:'+ref['company'])

    def test_dots_links_only_a_unique_named_event_from_the_same_public_source(self):
        issue=self.fixture()
        issue['dotsComment']=73
        b=issue['items'][0]
        b['read']='实验甲公司有了新披露'
        row=dict(kind='融资',id='a'*24,href='deal.html?id='+'a'*24,title='实验甲公司',
                 objectHref='company.html?id='+'b'*24,sources=[b['sources'][0]['url']])
        with tempfile.TemporaryDirectory() as d:
            def key(*rows):
                return daily_rows(issue,self.reports,{'2026-12-14':rows},Path(d))[0]['key']
            self.assertEqual(key(row),'company:'+'b'*24)
            self.assertEqual(key(row,row|dict(id='c'*24)),'sector:topic-ai4s')
            self.assertEqual(key(row|dict(sources=['https://example.org/other'])),'sector:topic-ai4s')
            b['read']='同行资料'
            self.assertEqual(key(row),'sector:topic-ai4s')

    def test_empty_day_needs_explicit_explanation(self):
        with self.assertRaises(ValueError):
            check_daily(dict(date='2026-12-15',items=[]),self.reports)
        check_daily(dict(date='2026-12-15',items=[],notice='无足以改变判断的新证据。'),self.reports)
