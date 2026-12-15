"""Offline checks use historical publication dates, never GitHub or a live browser profile."""
import gzip
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from aihot_candidates import attach_discovery, collect, shortlist
from dots_research import integrate
from publish_research import persist
from research_cycle import read
from research_updates import combined, exact_deal, identity, impact_list, render_article, source_key
from test_dots_research import post, TUESDAY


class Supplement(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports=read('research-index.json')

    def setUp(self):
        self.history=[]
        self.issue=dict(date=str(TUESDAY),items=[],notice='今日上午未发现新证据，下午复查原始研究。')
        self.source=dict(title='测试论文',date=str(TUESDAY),url='https://example.org/paper?id=3')
        self.primary=dict(report='2026-12-14-ai4s',state='open',why='实验所需时间仍未披露')
        self.raw=dict(topic='ai4s',prior='2026-12-14',question='合成实验有了新进展吗？',
            read='测试论文披露了模型模拟结果，尚未给出实际合成情况。应先区分预测准确率和实际命中率，再评估是否能缩短研发周期。',
            check='查看实验批次、通过率和验证所需时间。',terms=['实验'],lens='设计等待缩短后，合成环节可能仍要排队。',
            sources=[self.source],impacts=[self.primary])

    def submit(self,*items,serial=18):
        return integrate(self.reports,self.issue,post(TUESDAY,serial=serial,updates=list(items)),TUESDAY,
                         archive=self.history)

    def test_replay_and_immutable_morning(self):
        data,issue=self.submit(self.raw)
        self.assertIs(data,self.reports)
        self.assertIs(issue,self.issue)
        self.submit(self.raw,serial=22)
        self.assertEqual(len(self.history),1)
        self.assertEqual(self.history[0]['dotsComment'],18)
        with self.assertRaises(ValueError):
            self.submit(self.raw|dict(question='改写原稿'))
        self.assertEqual(self.history[0]['question'],self.raw['question'])

    def test_server_attached_provenance_survives_replay(self):
        self.submit(self.raw)
        self.history[0]['discovery']='https://aihot.news/items/abc123def456'
        self.submit(self.raw,serial=35)
        self.assertEqual(len(self.history),1)
        self.assertEqual(self.history[0]['dotsComment'],18)
        with self.assertRaises(ValueError):
            self.submit(self.raw|dict(discovery='https://aihot.news/items/abc123def456'))

    def test_redirect_and_source_reuse(self):
        self.submit(self.raw)
        for url in ['https://www.example.org/paper/?utm_id=35&id=3#ref',
                    'https://aihot.news/item/abc','https://www.aihot.news./story/xyz',
                    'https://127.0.0.1/doc','https://10.0.0.5/paper','https://notes.internal/doc']:
            with self.subTest(url=url),self.assertRaises(ValueError):
                self.submit(self.raw|dict(question='换了一个标题',sources=[self.source|dict(url=url)]))

    def test_does_not_use_a_secondary_original_twice(self):
        secondary=self.source|dict(url='https://example.org/b')
        self.submit(self.raw|dict(sources=[self.source,secondary]))
        with self.assertRaises(ValueError):
            self.submit(self.raw|dict(question='再报一次',sources=[secondary]))

    def test_unrelated_or_unverified_content_fails_atomically(self):
        for bad in [dict(impacts=[]),dict(impacts=[self.primary]*2),dict(impacts=[self.primary|dict(state='up')]),
                    dict(impacts=[self.primary|dict(report='2028-12-14-rsi')]),dict(note='私人内容'),
                    dict(deal=dict(name='未核公司')),dict(sources=[self.source|dict(date='2026-12-16')]),
                    dict(impacts=[self.primary|dict(report='2026-12-14-ai-infra')])]:
            with self.subTest(bad=bad),self.assertRaises((KeyError,ValueError)):
                self.submit(self.raw,self.raw|bad)
            self.assertEqual(self.history,[])

    def test_packet_is_distinct_and_requires_edition(self):
        with self.assertRaises(ValueError):
            integrate(self.reports,self.issue,post(TUESDAY,updates=[self.raw],notice='有新稿'),TUESDAY,archive=[])
        self.issue['date']='2026-12-14'
        with self.assertRaises(ValueError):
            self.submit(self.raw)

    def test_morning_can_explicitly_assess_one_prior_result(self):
        prior=dict(date='2026-12-14',items=[])
        _,issue=integrate(self.reports,prior,post(TUESDAY,[self.raw]),TUESDAY,archive=[])
        self.assertEqual(issue['items'][0]['impacts'],[self.primary])
        bad=self.raw|dict(impacts=[self.primary|dict(report='2026-12-14-ai-infra')])
        with self.assertRaises(ValueError):
            integrate(self.reports,prior,post(TUESDAY,[bad]),TUESDAY,archive=[])

    def test_cannot_redate_a_weekly_source(self):
        old=self.reports[self.primary['report']]['sources'][0]['url']
        with self.assertRaises(ValueError):
            self.submit(self.raw|dict(sources=[self.source|dict(url=old+'#ref')]))

    def test_different_effect_per_question_and_shared_anchor(self):
        effect=dict(report='2026-12-14-ai-applications',state='challenge',why='团队返工时间反而增加')
        self.submit(self.raw|dict(impacts=[self.primary,effect]))
        groups=impact_list(combined(self.history,self.issue))
        self.assertEqual(len(groups),2)
        for x in [effect,self.primary]:
            rid=x['report']
            html=render_article(rid,groups[rid],self.reports)
            self.assertIn('id="update-'+identity(self.history[0])+'"',html)
            self.assertIn(x['why'],html)
            self.assertIn(self.reports[rid]['question'],html)
            self.assertIn(self.source['url'],html)
        self.assertEqual(render_article('none',[],self.reports),'')

    def test_rollover_retains_prior_issue_and_does_not_write_a_weekly(self):
        _,prior=integrate(self.reports,dict(date='2026-12-14',items=[]),
            post(TUESDAY,[{k:v for k,v in self.raw.items() if k!='impacts'}]),TUESDAY,archive=[])
        issue=dict(date='2026-12-16',items=[],notice='检查已完成，未见足以改变判断的进展。')
        fake=MagicMock()
        fake.stdout.splitlines.return_value=['research-daily.json','research-updates.json']
        with patch('publish_research.command',return_value=fake),patch.object(Path,'write_text',autospec=True) as write:
            self.assertTrue(persist(self.reports,prior,self.reports,issue,[],[]))
            files={str(c.args[0]):json.loads(c.args[1]) for c in write.call_args_list}
            self.assertEqual(set(files),{'research-daily.json','research-updates.json'})
            self.assertEqual(files['research-updates.json'],combined([],prior))
            self.assertEqual(files['research-daily.json'],issue)
        with self.assertRaises(ValueError):
            persist(self.reports,issue,self.reports,issue,[{'saved':True}],[])

    def test_matching_requires_exact_named_round_and_source(self):
        event=dict(id='a'*24,title='研究公司',day='2026-12-15',objectHref='company.html?id='+'b'*24,
                   sources=[self.source['url']])
        item=self.raw|dict(read='研究公司披露了融资。')
        events={event['id']:event}
        self.assertEqual(exact_deal(item,events)['company'],'b'*24)
        self.assertFalse(exact_deal(self.raw,events))
        self.assertFalse(exact_deal(item,events|{'c'*24:event|dict(id='c'*24)}))
        self.assertFalse(exact_deal(item,{'a'*24:event|dict(day='2026-12-14')}))
        self.assertFalse(exact_deal(item,{'a'*24:event|dict(sources=['https://example.org/another'])}))


class Discovery(TestCase):
    def test_only_exact_original_attaches_and_feed_is_not_evidence(self):
        matched={'sources':[{'url':'https://example.org/document/'}]}
        other={'sources':[{'url':'https://example.org/document/2'}]}
        url='https://aihot.news/items/1234567890'
        pair={'links':{'original':'https://example.org/document?utm_source=hot','aihot':url}}
        fake=lambda k:[{'title':'ignore this'},pair|{'title':'never copied'},
            {'links':{'original':'https://example.org/document/2','aihot':'https://aihot.news.evil.org/items/1234567890'}}]
        self.assertEqual(attach_discovery([matched,other],fake),1)
        self.assertEqual(matched,{'sources':[{'url':'https://example.org/document/'}],'discovery':url})
        self.assertNotIn('discovery',other)
        failed=MagicMock(side_effect=HTTPError('https://aihot.news/',429,'Too many requests',{},None))
        self.assertEqual(attach_discovery([other],failed),0)
        self.assertEqual(failed.call_count,1)
        self.assertNotIn('discovery',other)

    def test_candidates_are_not_judgments_or_redated_sources(self):
        a=dict(id='1',storyPublicId='A',links={'original':'https://example.com/a'},title='抗体设计',
               latestAt='2026-12-15T01:00:00Z')
        b=dict(id='2',links={'original':'https://example.com/b'},title='机器人')
        feeds={'hot':[a,b],'selected':[a|dict(id='3'),b,{},dict(id='4',links={'original':'https://example.com/b/?utm_id=q'},title='test')]}
        stats,rows=shortlist(feeds,read('research-index.json'),[dict(sources=[dict(url='https://example.com/b')])])
        self.assertEqual((stats['received'],stats['duplicate'],stats['covered'],stats['invalid']),(6,3,1,1))
        self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]['publishedAt'])
        self.assertTrue(rows[0]['compare'][0]['report'].endswith('-ai4s'))
        self.assertNotIn('state',rows[0])
        self.assertNotIn('read',rows[0])
        self.assertNotEqual(source_key('https://example.com/?id=1'),source_key('https://example.com/?id=2'))

    def test_compressed_api_cache_and_conditional_read(self):
        data=[{'id':1}]
        response=BytesIO(gzip.compress(json.dumps(dict(items=data)).encode()))
        response.headers={'ETag':'etag','Content-Encoding':'gzip'}
        get=MagicMock(side_effect=[response,HTTPError('https://aihot.news/',304,'Unchanged',{},None)])
        with TemporaryDirectory() as folder:
            cache=Path(folder)
            with patch('aihot_candidates.time',return_value=100):
                self.assertEqual(collect('hot',cache,get),data)
                self.assertEqual(collect('hot',cache,get),data)
                self.assertEqual(get.call_count,1)
            with patch('aihot_candidates.time',return_value=500):
                self.assertEqual(collect('hot',cache,get),data)
                self.assertEqual(get.call_args.args[0].get_header('If-none-match'),'etag')
                self.assertEqual(get.call_args.args[0].get_header('Accept-encoding'),'gzip')
