import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import base64
import zlib

from site_search import Results,query
from site_rank import domain,rank
from site_decision import predict
from site_batch import company_home,prepare,write,compile_batch,import_batches
from site_probe import decode,signals

K='3'*24
NAME='星河通信'
LEGAL='北京星河通信科技有限公司'
ROW=dict(name=NAME,registeredName=LEGAL)
NAMES={K:dict(name=NAME,legal=LEGAL)}
HOST='star-example.com'
URL='https://'+HOST+'/'
PAGE=[NAME+'官网',URL,LEGAL+' 版权所有',[]]
RUN='12345678901'

class Discovery(TestCase):
    def test_parsers_and_search_scope(self):
        for provider,html in [('ddg','<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fstar-example.com%2F">星河</a>'),
                ('so','<a data-mdurl="'+URL+'">星河</a>'),
                ('sogou','<a linkurl="'+URL+'">星河</a>')]:
            result=Results(provider)
            result.feed(html)
            self.assertEqual(result.rows[0][1],URL)
        self.assertEqual(query(NAMES[K],'so'),NAME+' 官网')
        self.assertNotIn(HOST,query(NAMES[K],'so-legal'))
        for u in ['https://www.qcc.com/','http://127.0.0.1/','https://www.sohu.com/a','https://www.news.cn/']:
            self.assertFalse(domain(u))

    def test_only_named_site(self):
        hit=rank(NAMES,[('one',{K:{'pages':[['新闻','https://news.qq.com/a','官网 '+HOST,[]]]}})])
        self.assertEqual(hit[K][0]['host'],HOST)
        self.assertFalse(predict(hit[K],{})['confirmed'])

    def test_conflicting_websites(self):
        row=rank(NAMES,[('x',{K:{'pages':[PAGE]}})])[K][0]
        page=signals(K,ROW,URL,dict(text=LEGAL+'\n公司简介 研发科技通信产品和技术。'*4+'\n© '+LEGAL))
        self.assertTrue(page['strict'])
        other='second.example.org'
        result=predict([row,dict(row,host=other)],{HOST:[page],other:[dict(page,strict=False)]})
        self.assertFalse(result['confirmed'])
        self.assertTrue(result['ambiguous'])

    def test_complete_batch(self):
        with TemporaryDirectory() as tmp:
            d=Path(tmp); (d/'local').mkdir()
            write(d/'names.json',NAMES)
            with self.assertRaises(ValueError):prepare(d)
            (d/'local'/'a.jsonl').write_text(json.dumps(dict(id=K,pages=[PAGE]))+'\n')
            self.assertEqual(decode(prepare(d))[K],[NAME,LEGAL,[HOST]])
            write(d/'probe.json',{K:{}})
            with self.assertRaises(ValueError):compile_batch(d,RUN)
            p=signals(K,ROW,URL,dict(text=LEGAL+'\n公司介绍 高速通信系统研发。'*6+'\n© '+LEGAL))
            write(d/'probe.json',{K:{HOST:[p]}})
            data=compile_batch(d,RUN)
            folder=d/'batches';folder.mkdir()
            file=folder/(RUN+'.json')
            write(file,data)
            facts={}
            checks={}
            self.assertEqual(import_batches({K:ROW},facts,folder,checks),1)
            self.assertEqual(checks[K][2],'confirmed')
            self.assertEqual(facts[K]['url'],URL)
            self.assertEqual(import_batches({K:ROW},facts,folder),0)
            self.assertEqual(import_batches({K:dict(ROW,registeredName='浙江其他公司')},{},folder),0)
            self.assertEqual(import_batches({K:dict(ROW,namesakes=['other'])},{},folder),0)
            data['facts'][K]['source']='https://foo.example.org/'
            write(file,data)
            with self.assertRaises(ValueError):import_batches({K:ROW},{},folder)
            write(d/'probe.json',{K:{HOST:[dict(p,strict=False)]}})
            self.assertFalse(compile_batch(d,RUN)['facts'])

    def test_exclude_service_sites(self):
        self.assertTrue(company_home('www.star-example.com.cn'))
        self.assertTrue(company_home('star-example.com'))
        self.assertFalse(company_home('orders.star-example.com.cn'))
        self.assertFalse(company_home('academy.star-example.com'))

    def test_input_boundary(self):
        bad={K:[NAME,LEGAL,['127.0.0.1']]}
        with self.assertRaises(ValueError):
            decode(base64.b64encode(zlib.compress(json.dumps(bad).encode())))
        with self.assertRaises(ValueError):
            decode(base64.b64encode(zlib.compress(b'x'*220000)))

class Ownership(TestCase):
    def setUp(self):
        self.row=rank(NAMES,[('one',{K:{'pages':[PAGE]}}),('two',{K:{'pages':[PAGE]}})])[K][0]

    def page(self,footer,body='',url=URL):
        return signals(K,ROW,url,dict(text=NAME+'官网\n关于我们 联系我们 产品中心\n'+body+
                                     '\n高速通信技术研究与开发，提供完整的高速光通信解决方案。\n浙ICP备12345678号\n© 2026 '+footer))

    def resolve(self,p):
        from site_cloud import resolve
        return resolve(K,ROW,[self.row],{HOST:[p]})

    def test_evidence_types(self):
        self.assertEqual(self.resolve(self.page(LEGAL))['basis'],'legal_owner')
        self.assertIsNone(self.resolve(self.page(NAME)))
        self.assertIsNone(self.resolve(dict(self.page(NAME),domainName=True,contact=True)))
        self.assertTrue(self.resolve(self.page(NAME,LEGAL+'成立于北京'))['basis'].startswith('legal'))
        self.assertIsNone(self.resolve(dict(self.page(LEGAL),indexed=True)))
        self.assertIsNone(self.resolve(self.page('星河通信资讯网')))
        self.assertIsNone(self.resolve(self.page('第三方传媒有限公司',LEGAL+'是我司客户')))
        self.assertIsNone(self.resolve(dict(self.page(NAME),icp=False)))
        self.assertIsNone(self.resolve(self.page('某某媒体',LEGAL+'是我司客户')))

    def test_distinct_documents_for_normalized_legal_footer(self):
        from site_cloud import resolve
        p=dict(self.page(LEGAL),strict=False)
        q=dict(p,url=URL+'about')
        self.assertIsNone(resolve(K,ROW,[self.row],{HOST:[p,q]}))
        self.assertTrue(resolve(K,ROW,[self.row],{HOST:[p,dict(q,hash='a'*64)]}))
        self.assertIsNone(resolve(K,ROW,[self.row],{HOST:[p,dict(q,hash='a'*64,different=True)]}))

    def test_sibling_and_rival(self):
        from site_cloud import resolve
        for site,ok in [('cloud.'+HOST,True),('unrelated.org',False)]:
            ranks=[self.row,dict(self.row,host=site,score=7)]
            proof={HOST:[self.page(LEGAL)],site:[self.page(LEGAL,url='https://'+site+'/')]}
            self.assertEqual(bool(resolve(K,ROW,ranks,proof)),ok)
            self.assertIsNone(resolve(K,ROW,ranks,{HOST:proof[HOST]}))
            self.assertIsNone(resolve(K,dict(ROW,namesakes=['another']),ranks,proof))

    def test_rate_limit_stops_channel(self):
        from site_cloud import Channel
        from unittest.mock import patch
        import time
        engine=Channel('japan')
        with patch('site_cloud.search',return_value=dict(status='429',pages=[])) as search:
            for status in ['429','paused']:
                self.assertEqual(engine.lookup(NAMES[K],time.monotonic()+10)['status'],status)
            self.assertEqual(search.call_count,1)

    def test_production_lookup(self):
        import time
        from unittest.mock import Mock
        from website_index import scan
        reader=Mock()
        reader.indexes.lookup.return_value=[('one',{K:dict(status='ok',pages=[PAGE])})]
        reader.page.return_value=dict(text=LEGAL+'\n公司简介 研发科技通信产品和技术。'*4+'\n© '+LEGAL)
        item,detail=scan(K,ROW,{},None,None,reader,time.monotonic()+10,True)
        self.assertEqual(item['method'],'public_index')
        self.assertEqual(item['url'],URL)
        self.assertEqual(detail['providers'],{'one':'ok'})
