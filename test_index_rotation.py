from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from test_classification_worker import A, NOW, make_state, Fetcher
from profile_batch import ParallelReview

class Rotation(TestCase):
    def setUp(self):
        self.state=make_state(A)
        self.state['ruleCalibration']['status']='completed'
        self.task=self.state['companies'][A]
        self.owner='北京星河互联科技有限公司'
        self.task['company'].update(name='星河互联',registeredName=self.owner,inputSourceHash='a'*64)
        self.fetch=Fetcher()
        self.fetch.profiles[A].update(name='星河互联',registeredName=self.owner,website='')
        self.fetch.paused={'html.duckduckgo.com','www.sogou.com','www.so.com'}
        self.queries=[]
        def raw(url,**kw):
            self.queries.append(parse_qs(urlsplit(url).query)['q'][0])
            return url,{},b'<rss><channel><item><title>unrelated</title></item></channel></rss>'
        self.fetch.raw=raw

    def scan(self):
        self.task.update(status='evidence_gap')
        worker=ParallelReview(self.state,self.fetch,lambda s:None,now=lambda:NOW)
        with patch('profile_batch.batch_plan',return_value=([A],{A:'single'})):
            worker.run_joint(1,{},coverage=dict(run='1',rows={A:[3,3,0]}),legal={A:self.owner})
        self.task=self.state['companies'][A]
        self.assertFalse(self.task['result'].get('products'))
        return worker.coverage_sample['sourceTrace'][A]

    def test_rotate_only_after_empty(self):
        self.assertEqual(self.scan()['providers']['bing'],'no-candidates')
        self.assertTrue(self.scan()['alternate'])
        self.assertEqual(self.queries,['"'+self.owner+'" 官网','星河互联 '+self.owner+' 官网'])
        self.assertNotIn('emptyBingQuery',self.task)

    def test_new_input_resets(self):
        self.scan()
        self.task['company']['inputSourceHash']='b'*64
        self.assertFalse(self.scan()['alternate'])
        self.assertEqual(len(self.queries),2)
        self.assertEqual(*self.queries)

    def test_paused_not_called(self):
        self.fetch.paused.add('www.bing.com')
        self.assertEqual(self.scan()['index'],'paused')
        self.assertFalse(self.queries)
        self.assertNotIn('emptyBingQuery',self.task)

    def test_bound_homepage_is_never_replaced_by_empty_index_search(self):
        from website_index import keyhash
        self.task.update(status='evidence_gap')
        worker=ParallelReview(self.state,self.fetch,lambda s:None,now=lambda:NOW)
        lead=('https://example.org/',keyhash(self.fetch.profiles[A]))
        with patch('profile_batch.batch_plan',return_value=([A],{A:'single'})):
            worker.run_joint(1,{},coverage=dict(run='1',rows={A:[3,3,0]}),
                             legal={A:self.owner},homepages={A:lead})
        self.assertFalse(self.queries)
        self.assertIn(lead[0],self.fetch.page_calls)
        self.assertTrue(worker.coverage_sample['sourceTrace'][A]['homepageBound'])

class SnippetRouting(TestCase):
    def test_full_legal_snippet_only_routes_to_candidate(self):
        import time
        from official_discovery import destinations
        from unittest.mock import Mock
        owner='北京星河互联科技有限公司'
        f=Mock(paused={'html.duckduckgo.com','www.sogou.com','www.so.com'})
        items=''.join(f'<item><title>首页</title><description>{d}</description><link>{u}</link></item>'
                      for d,u in [(owner,'https://example.org/'),(owner,'https://example.org/'),
                                  (owner,'https://example.org/?q=1'),('星河互联','https://wrong.org/')])
        f.raw.return_value=(None,None,('<rss><channel>'+items+'</channel></rss>').encode())
        audit={}
        self.assertEqual(destinations(f,owner,'星河互联',time.monotonic()+10,audit),['https://example.org/'])
        self.assertEqual(audit['bingItems'],dict(read=4,unrelated=1,filtered=1,duplicate=1,accepted=1,byDescription=3))

class IssuerRoute(TestCase):
    def test_issuer_field_is_only_a_lead(self):
        from profile_batch import issuer_destination
        import profile_sources as ps
        from unittest.mock import Mock
        legal='北京星河互联科技股份有限公司'
        code='600001'
        ref=ps.SINA.format(code)
        text='星河(600001) 新浪财经 公司名称: '+legal+' 公司英文名称: X 公司网址: www.example.org 主营业务: 软件研发'
        row=dict(name='星河',registeredName=legal,nameSources=[
            'https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE='+code])
        task=dict(active=True,company=dict(id=A,companyId=A,name='星河'))
        f=Mock(pending={ref:None})
        def check(r=row,t=task,body=text):
            f.page.return_value=dict(text=body,finalUrl=ref,contentHash='a'*64)
            return issuer_destination(A,code,legal,r,t,f,NOW,{})
        self.assertEqual(check(),dict(row,nameSources=['https://www.example.org/',*row['nameSources']]))
        for r in (dict(row,namesakes=['X']),dict(row,nameSources=[]),dict(row,registeredName='他公司')):
            self.assertIs(check(r),r)
        for t in (dict(task,profileHolds=['x']),dict(task,result=dict(fetchErrors=[dict(reason='HTTP 403')]))):
            self.assertIs(check(t=t),row)
        self.assertEqual(f.page.call_count,1)
        for body in (text.replace(legal,'其他有限公司'),text.replace(code,'600002'),
                     text+' 公司网址: www.other.org ',text.replace('example.org','qcc.com')):
            self.assertIs(check(body=body),row)
