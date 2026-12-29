import hashlib
import json
import unittest
from unittest.mock import patch
import disclosure_feeds as feeds
import disclosure_scope as scope
import financing_replay as replay
from disclosure_merge import split
from disclosure_terms import compact, financing_amount, investors

TITLE='甲乙新能源完成Pre-IPO轮融资'
BODY=('2026年12月25日，北京甲乙新能源科技股份有限公司顺利完成Pre-IPO轮融资，合计募集资金约20亿元。'
      '本轮融资汇聚了国家级、省级产业引导基金及头部专业股权投资机构，包括：甲创投、乙资本等。')
TWO=('AI for Science物质科学智能研发企业上海星河智研科技有限公司（下称“星河智研”）已完成种子轮与天使轮两轮早期融资，两轮金额均为数千万人民币。'
     '种子轮由甲创投领投，天使投资人张三、李四参与投资；天使轮由至华投资领投，华福成长投资与复旦科创投跟投，浩观资本担任财务顾问。')


class DisclosureScopeTests(unittest.TestCase):
    def test_single(self):
        self.assertEqual(financing_amount(TITLE,BODY),'约20亿元')
        self.assertEqual(investors(BODY),['甲创投','乙资本'])
        self.assertEqual(scope.subject('甲乙新能源',BODY),'北京甲乙新能源科技股份有限公司')
        self.assertFalse(scope.subject('甲创投',BODY))
        self.assertEqual(scope.canonical('Pre－IPO轮'),'PRE-IPO轮')

    def test_ambiguous(self):
        for suffix in ['上轮融资3亿元。','含老股转让。','计划融资。','累计融资30亿元。']:
            self.assertFalse(scope.scoped_total(TITLE,BODY+suffix))
        self.assertFalse(scope.exclusive_parties('拟完成融资。'+BODY))
        self.assertFalse(scope.exclusive_parties('本轮融资包括：甲产品、乙产品。'))

    def test_roles(self):
        row=('/flash/20261228-123.html','2026-12-28','星河智研完成种子轮融资',TWO)
        self.assertEqual(split([row]),([],[row]))
        state={}
        scope.review_multiple(state,[row])
        first=json.dumps(state)
        scope.review_multiple(state,[row])
        self.assertEqual(first,json.dumps(state))
        a,b=state['roundReviews'][scope.CVA+row[0]]['rounds']
        self.assertEqual(a['participants'],['张三','李四'])
        self.assertEqual(b['participants'],['华福成长投资','复旦科创投'])
        self.assertEqual(b['lead'],['至华投资'])
        self.assertEqual(a['amount'],b['amount'])

    def test_cumulative(self):
        body='甲公司已连续完成三轮融资，累计融资超亿美元。最新一轮天使+轮融资，新增股东包括甲集团、乙资本等产业投资方及头部投资机构。'
        fact=scope.observe('甲公司','甲公司连续完成三轮融资',body,'url')
        self.assertEqual(fact['cumulativeAmount'],'超亿美元')
        self.assertEqual(fact['latest'],dict(stage='天使+轮',newShareholders=['甲集团','乙资本']))

    def test_rss(self):
        for key,url in [('ithome','https://www.ithome.com/0/123/456.htm'),
                        ('qbitai','https://www.qbitai.com/2026/12/123.html')]:
            xml=f'<rss><channel><item><title>星河科技完成A轮融资</title><link>{url}</link><pubDate>Mon, 28 Dec 2026 20:00:00 GMT</pubDate></item></channel></rss>'
            item,=feeds.parse(key,xml)
            self.assertEqual(item[0],'2026-12-29')
            self.assertTrue(feeds.observation(key,*item)['review'])
            self.assertFalse(list(feeds.parse(key,xml.replace('www.', 'untrusted.'))))
            with self.assertRaises(ValueError):
                list(feeds.parse(key,'<!DOCTYPE rss>'+xml))

    def test_existing(self):
        url=scope.CVA+'/flash/20261228-123.html'
        event=dict(id='123',company='甲乙新能源',day=replay.DAY,sources=[url],title=TITLE,
                   round='',sector='待归类',investors=[])
        row=dict(company_id='01',event_id='cv:flash:123',company_name=event['company'],date_key=replay.DAY,
                 sources_json=json.dumps([url]),round='',amount='',primary_sector='',sector='',investors_json='[]')
        with patch.dict(replay.PINS,{'123':(event['company'],hashlib.sha256(compact(BODY).encode()).hexdigest())}):
            changes=replay.existing_patch(event,BODY,row,'01')['fillOnly']
            self.assertEqual(changes['amount'],'约20亿元')
            self.assertFalse(replay.existing_patch(event,BODY,{**row,**changes},'01')['fillOnly'])
            for case in [dict(company_id='02'),dict(amount='30亿元'),dict(sources_json='[]'),dict(round='A轮')]:
                with self.assertRaises(ValueError):
                    replay.existing_patch(event,BODY,{**row,**case},'01')
            with self.assertRaises(ValueError):
                replay.existing_patch(event,BODY+'修改',row,'01')

class StageBinding(unittest.TestCase):
    def test_never_copy_background_or_competing_stage(self):
        self.assertEqual(scope.reported_stage(TITLE,BODY),'PRE-IPO轮')
        self.assertEqual(scope.reported_stage('星河完成天使＋轮融资','星河宣布完成融资。此前完成种子轮。'),'天使+轮')
        self.assertFalse(scope.reported_stage('星河完成融资','星河宣布完成融资。此前已完成天使轮。'))
        self.assertFalse(scope.reported_stage(TITLE,'公司宣布完成A轮融资。'))
        self.assertFalse(scope.reported_stage('星河完成融资',TWO))
