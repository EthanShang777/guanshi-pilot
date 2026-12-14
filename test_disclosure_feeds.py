import unittest,json
from datetime import date
from disclosure_merge import split,merge
from disclosure_feeds import observation,parse
from unittest.mock import patch
with patch.dict('os.environ', {'ACCOUNT':'offline-test'}):
    from sync_financing import daily_row
from update import apply

class DailySources(unittest.TestCase):
    today=date(2026,12,14)
    def setUp(self):
        self.rows=[observation(k,'2026-12-14',url,'测试科技完成1亿元A轮融资','本轮由青山资本领投。')
            for k,url in [('pedaily','https://m.pedaily.cn/first/12.shtml'),('jiemian','https://www.jiemian.com/article/34.html')]]
        self.state={'events':[]}
    def process(self,rows,names=()):
        merge(self.state,[],[{r['source']:{'rows':[r]}} for r in rows],self.today,lambda _:names)
    def test_two_sources(self):
        self.process(self.rows[:1])
        self.assertFalse(self.state['events'])
        self.process(self.rows[1:])
        event,=self.state['events']
        self.assertEqual(len(event['sources']),2)
        self.assertEqual(daily_row(event)['date_kind'],'多来源报道日期')
        before=json.dumps(self.state)
        self.process(self.rows)
        self.assertEqual(before,json.dumps(self.state))
        apply(self.state,[('/flash/20261214-123.html','2026-12-14','测试科技完成1亿元A轮融资','本轮由青山资本领投。')])
        self.assertEqual(len(self.state['events']),1)
    def test_prior_alias(self):
        self.process(self.rows,['上海测试科技有限公司'])
        self.assertFalse(self.state['events'])
    def test_conflict(self):
        self.rows[0]['amount']='两亿元'
        self.process(self.rows)
        self.assertFalse(self.state['events'])
    def test_invalid_source(self):
        self.rows[0]['url']='https://example.org/'
        self.process(self.rows)
        self.assertFalse(self.state['events'])
    def test_multiple_rounds(self):
        self.assertFalse(split([('','',title,'') for title in ('公司半年内完成四轮融资','公司完成A3、A4轮融资')])[0])
    def test_flash(self):
        data='<li data-url="/first/30.shtml" data-title="甲公司完成A轮融资" data-time="2026-12-13 12:14"><div class="txt">新闻</div></li>'
        self.assertEqual(list(parse('pedaily',data))[0][0],'2026-12-13')
