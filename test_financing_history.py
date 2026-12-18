import json
import unittest
from financing_history import reconcile_history
from update import apply, investors

class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.state={'events':[]}
        sample=('/flash/20261201-456.html','2026-12-01','青山智造完成A轮的数千万元融资',
                '青山智造（上海青山智造有限公司）完成A轮的数千万元融资，参投方包括：远山资本、青海基金。此前投资方为老牌资本。')
        apply(self.state,[sample])
        apply(self.state,[sample])
        self.e,=self.state['events']
        self.ref='https://www.qcc.com/firm/example.html'
        self.old=dict(company_id='co:cn_uscc:1',company_name='上海青山智造有限公司',
            event_id='old',round='种子轮',date_key='2026-04-01',sources_json=json.dumps([self.ref]))
        self.new=dict(company_id='',event_id='cv:flash:456',company_name='青山智造',
            round='A轮',date_key='2026-12-01',investors_json='[]',amount='',sources_json=json.dumps(self.e['sources']))

    def test_link(self):
        rows,links=reconcile_history([self.old,self.new],[self.e])
        self.assertEqual(len(links),1)
        self.assertEqual(rows[1]['amount'],'数千万元')
        self.assertEqual([x['name'] for x in json.loads(rows[1]['investors_json'])],['远山资本','青海基金'])
        self.assertEqual(rows[1]['date_key'],'2026-12-01')
        self.assertEqual(self.new['company_id'],'')
        self.assertEqual(reconcile_history(rows,[self.e])[0],rows)

    def test_conflict(self):
        for change in [dict(round='B轮'),dict(sources_json='[]'),dict(company_name='其他公司'),dict(date_key='2026-01-01')]:
            row=dict(self.new,**change)
            self.assertEqual(reconcile_history([self.old,row],[self.e]),([self.old,row],{}))
        self.assertFalse(reconcile_history([self.old,dict(self.old,company_id='co:cn_uscc:2'),self.new],[self.e])[1])
        row=dict(self.new,amount='1亿元',investors_json='[{"name":"原投资人"}]')
        result=reconcile_history([self.old,row],[self.e])[0][1]
        self.assertEqual(result['amount'],'1亿元')
        self.assertEqual(result['investors_json'],row['investors_json'])

    def test_dates(self):
        self.e['timeline']=dict(date='2026-11-01',round='A轮',source=self.ref,report=self.e['sources'][0])
        self.assertEqual(reconcile_history([self.old,self.new],[self.e])[0][1]['date_key'],'2026-11-01')
        earlier=dict(self.old,round='A轮',date_key='2026-11-01')
        self.assertEqual(reconcile_history([earlier,self.new],[self.e])[0][1]['date_key'],'2026-12-01')

    def test_retry(self):
        from update import scan
        from unittest.mock import patch
        self.state['through']='2026-12-02'
        self.e['investors']=[]
        listing='<h1><a href="/flash/20261202-457.html">新闻</a></h1><p>摘要<span'
        article='<div class="fastinfo_slice_pc">投资方包括和谐资本、长青基金。</div>'
        with patch('update.fetch',side_effect=[listing,article]):
            apply(self.state,scan(self.state))
        self.assertEqual(self.e['investors'],['和谐资本','长青基金'])

    def test_amount_with_undisclosed_round_and_multi_report(self):
        self.e['round'] = ''
        self.new['round'] = ''
        self.e['title'] = '青山智造完成数千万元融资'
        result, redirects = reconcile_history([self.new], [self.e])
        self.assertEqual(result[0]['amount'], self.e['amount_display'])
        self.assertEqual(result[0]['round'], '')
        self.assertEqual(result[0]['investors_json'], self.new['investors_json'])
        self.assertFalse(redirects)
        self.e['title'] = '青山智造连续完成两轮融资'
        self.e['amount_display'] = '数千万元（两轮合计）'
        self.assertEqual(reconcile_history([self.new],[self.e])[0][0]['amount'],'')
        self.e['title'] = '青山智造完成数千万元融资'
        self.e['amount_display'] = '数千万元'
        self.e['first_close'] = True
        self.assertEqual(reconcile_history([self.new],[self.e])[0][0]['amount'],'')
