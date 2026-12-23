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

class Spacing(TestCase):
    def test_single_retry_and_hard_stop(self):
        from site_cloud import Channel
        from unittest.mock import patch
        for status in ('403','202','302','challenge','429'):
            ch=Channel('japan')
            with patch('site_cloud.time.monotonic',return_value=0) as clock, patch(
                    'site_cloud.search',return_value=dict(status=status,pages=[],retry='180')) as fetch:
                self.assertEqual(ch.lookup(NAMES[K],500)['status'],status)
                clock.return_value=179
                ch.resume_after_cooldown()
                self.assertTrue(ch.paused)
                clock.return_value=180
                ch.resume_after_cooldown()
                ch.lookup(NAMES[K],500)
                clock.return_value=370
                ch.resume_after_cooldown()
                self.assertTrue(ch.paused)
                self.assertEqual(fetch.call_count,2 if status=='429' else 1)

    def test_spaced_group_coverage(self):
        from site_cloud import spaced
        from unittest.mock import patch,Mock
        def fake(n,reader,until):
            return dict(status={},proofs=dict(n),facts=dict(n),ranking=dict(n))
        names={str(i):{} for i in range(152)}
        with patch('site_cloud.time.sleep') as sleep,patch('site_cloud.discover',side_effect=fake):
            out=spaced(names,Mock(),float('inf'))
        self.assertEqual([len(x['keys']) for x in out['groups']],[31,31,31,31,28])
        self.assertEqual(list(out['facts']),list(names))
        self.assertEqual(sleep.call_count,4)

class IndependentIdentity(TestCase):
    def test_issuer_join_requires_two_unrelated_sources(self):
        from site_rank import independent_issuers
        from site_decision import ownership
        doc=dict(text=NAME+'官网\n公司简介\n'+'技术研发。'*15+'\n© 2026 '+LEGAL+' 版权所有 京ICP备12345678号')
        page=signals(K,dict(name=NAME,registeredName=NAME),URL,doc)
        sources=[('https://finance.example.cn/',LEGAL),('https://news.example.cn/',LEGAL),(URL,LEGAL)]
        self.assertFalse(independent_issuers(NAME,sources,HOST))
        self.assertFalse(ownership([page],{})[1])
        sources.append(('https://example.org/',LEGAL))
        claims=independent_issuers(NAME,sources,HOST)
        self.assertEqual(ownership([page],dict(corroborated=claims))[1],'issuer_join')
        self.assertFalse(ownership([page,dict(page,issuerClaim='different')],dict(corroborated=claims))[1])
        sources.extend([('https://one.cn/','广东'+LEGAL),('https://two.com/','广东'+LEGAL)])
        self.assertFalse(independent_issuers(NAME,sources,HOST))

    def test_shell_requires_owner_literal_same_origin(self):
        from site_identity import shell
        from unittest.mock import Mock
        reader=Mock()
        def read(url,**kw):
            if url==URL:
                return url,{'content-type':'text/html'},('<title>'+NAME+'</title><meta name="description" content="'+LEGAL+
                    '"><script src="https://another.example.com/app.js"></script><script src="/index.js"></script>').encode()
            self.assertEqual(url,URL+'index.js')
            return url,{},text.encode()
        reader.raw.side_effect=read
        text='customer="'+LEGAL+'"; icp="京ICP备12345678号";'
        self.assertFalse(shell(ROW,URL,reader,float('inf'))['assetOwner'])
        text='footer="© 2026 '+LEGAL+'"; icp="京ICP备12345678号";'
        self.assertTrue(shell(ROW,URL,reader,float('inf'))['assetOwner'])

    def test_explicit_privacy_and_legal_title(self):
        from site_decision import ownership
        u=URL+'privacy'
        row=dict(name='Example Systems',registeredName='Example Systems Inc.')
        legal='Privacy Policy\nThis Privacy Policy applies to Example Systems, Inc. ("we", "us") and our products.\nContact us.'
        p=signals(K,row,u,dict(text=legal))
        self.assertEqual(ownership([p],{})[1],'legal_operator')
        q=signals(K,row,u,dict(text=legal.replace('applies to','lists our customer').replace('("we", "us")','')))
        self.assertFalse(ownership([q],{})[1])
        cn=signals(K,ROW,URL,dict(text=LEGAL+'\n关于我们\n'+'公司技术研发。'*10+'\n© 京ICP备12345678号'))
        self.assertTrue(ownership([cn],{})[1])
        self.assertFalse(ownership([dict(cn,cnConflict=True)],{})[1])

    def test_other_domain_is_only_a_mention(self):
        from site_decision import accepted
        primary=signals(K,ROW,URL,dict(text=LEGAL+'\n公司介绍 通信产品研发。'*8+'\n© '+LEGAL))
        row=rank(NAMES,[('index',{K:{'pages':[PAGE]}})])[K][0]
        for h,expected in [('press-example.cn',True),('star-example.cn',False)]:
            url='https://'+h+'/'
            issue=signals(K,ROW,url,dict(text='行业报道\n有关'+LEGAL+'的消息。'*6+'\n© 北京独立新闻传媒有限公司'))
            ranks=[row,dict(row,host=h)]
            self.assertEqual(bool(accepted(predict(ranks,{HOST:[primary],h:[issue]}))),expected)
            self.assertFalse(accepted(predict(ranks,{HOST:[primary],h:[issue,dict(issue,url=url+'contact')]})))

class OperatorEvidence(TestCase):
    def test_first_party_definition(self):
        from site_decision import ownership
        row=dict(name='Sunbeam Labs',registeredName='Sunbeam Labs, Inc.')
        text='Terms of service\nSunbeam Labs, Inc. (“Sunbeam”, “us” or “we”) provides products and services. Contact support@sunbeam.example.com.'
        url='https://sunbeam.example.com/terms-of-service'
        p=signals(K,row,url,dict(text=text))
        self.assertTrue(p['publisherDefinition'])
        self.assertEqual(ownership([p],{})[1],'legal_definition')
        self.assertFalse(ownership([dict(p,different=True)],{})[1])
        q=signals(K,row,url,dict(text=text.replace('Sunbeam Labs, Inc.', 'Vendor: Sunbeam Labs, Inc.')))
        self.assertFalse(q['publisherDefinition'])
        self.assertFalse(ownership([q],{})[1])

    def test_legal_name_on_two_sections(self):
        from site_decision import ownership
        main=LEGAL+'\n关于我们\n'+'研发光通信技术。'*8+'\n© Xinghe Co., Ltd.\n京ICP备12345678号'
        p=signals(K,ROW,URL,dict(text=main))
        q=signals(K,ROW,URL+'contact',dict(text=main.replace('关于我们','联系方式')))
        self.assertEqual(ownership([p,q],{})[1],'legal_sections')
        self.assertFalse(ownership([p,dict(q,cnConflict=True)],{})[1])
        self.assertFalse(ownership([p,dict(q,hash=p['hash'])],{})[1])

    def test_hourly_order_and_cooldown(self):
        from unittest.mock import patch
        import site_hourly
        data={format(i,'024x'):[NAME,LEGAL,[]] for i in range(152)}
        clock=[100]
        def wait(seconds):clock[0]+=seconds
        def probe(names,reader,until):
            if clock[0]==100:
                reader.indexes.channels[1].paused=True
                reader.paused.add(HOST)
            else:
                self.assertTrue(reader.indexes.channels[1].paused)
                self.assertIn(HOST,reader.paused)
            return dict(proofs={k:{} for k in names},facts={k:None for k in names},ranking={k:[] for k in names})
        with TemporaryDirectory() as tmp,patch('site_hourly.discover',side_effect=probe),patch('site_hourly.time.monotonic',side_effect=lambda:clock[0]),patch('site_hourly.time.sleep',side_effect=wait),patch('builtins.print'):
            folder=Path(tmp)
            for i in range(1,7):
                site_hourly.measure(data,i,folder)
                receipt=json.loads((folder/f'group-{i}.json').read_text())
                self.assertEqual(len(receipt['ranking']),30 if i<6 else 2)
                if i>1:self.assertEqual(receipt['gap'],3600)
            with self.assertRaises(ValueError):
                site_hourly.measure(data,2,folder)
            with self.assertRaises(ValueError):
                site_hourly.measure(dict(data,**{K:[NAME,LEGAL,[HOST]]}),1,folder)

    def test_conflicting_parent_and_copied_sections(self):
        from site_operator import match_operator
        u=dict(legal=True,corporate=True,cn=True,icp=True,isHome=True,brand=True,
               contact=True,translatedCopyright=True,owner='third_party',url=URL,hash='a',different=True)
        c=dict(u,isHome=False,contactPage=True,url=URL+'contact',hash='b')
        self.assertEqual(match_operator([u,c])[1],'legal_sections')
        self.assertFalse(match_operator([u,dict(c,hash='a')])[1])
        self.assertFalse(match_operator([u,dict(c,cnConflict=True)])[1])
        self.assertFalse(match_operator([u,dict(c,translatedCopyright=False)])[1])

    def test_canonical_not_enough_to_accept_a_shell(self):
        from site_decision import ownership
        u=dict(legal=True,full=True,brand=True,strict=False,title=True,owner='unresolved',
               shell=True,hash='a',url=URL,canonicalHome=True,metaIntro=True)
        self.assertFalse(ownership([u],{})[1])
        self.assertEqual(ownership([dict(u,metaSelf=True)],{})[1],'legal_metadata')
        self.assertFalse(ownership([dict(u,metaSelf=True,canonicalHome=False)],{})[1])
