from hashlib import sha256
import time
from unittest import TestCase

from classification_worker import FetchError
from daily_profile import review_hint
from daily_source_profiles import eligible
from official_discovery import Results, discover
from recent_company import Article, allowed

LEGAL='北京星河互联科技有限公司'
SITE='https://xinghe.example.com/'
NEWS='https://finance.eastmoney.com/a/202612223961305384.html'


class Fetch:
    def __init__(self, pages, fail=False):
        self.pages=pages
        self.paused=set()
        self.calls=[]
        self.fail=fail

    def raw(self,url,**opts):
        self.calls.append('search')
        if self.fail:
            raise FetchError('source HTTP 429')
        return url,{},f'<a href="{SITE}" class="result__a">星河互联研发医疗器械</a>'.encode()

    def page(self,url,now):
        self.calls.append(url)
        if url not in self.pages:
            raise FetchError('no page')
        return dict(text=self.pages[url],finalUrl=url)


class Discovery(TestCase):
    def check(self,fetcher,**kw):
        return discover(fetcher,'cid',dict(name=LEGAL,**kw),[NEWS],time.monotonic()+4,{})

    def test_official_first(self):
        f=Fetch({SITE:LEGAL+'（简称“星河互联”）\n星河互联专注于高速互联芯片研发。\n© '+LEGAL})
        item=self.check(f)
        self.assertEqual(f.calls,['search',SITE])
        self.assertEqual((item['displayName'],item['code'],item['sources']),('星河互联','01.01',[SITE]))
        self.assertNotIn('医疗器械',item['business'])
        self.assertEqual(item['website'],SITE)

    def test_unsupported_owner_and_snippet(self):
        f=Fetch({SITE:LEGAL+'（简称“星河互联”）专注于高速互联芯片研发。\n© 其他公司'})
        self.assertIsNone(self.check(f))
        self.assertFalse(eligible(dict(namesakes=['a'])))
        self.assertFalse(eligible(dict(classification=dict(status='identity_conflict'))))

    def test_brand_needs_same_legal_entity_and_product(self):
        site='星河互联 | 互联芯片\n星河互联设计芯片，采用电互联与光互联连接处理器和交换芯片。\n© 2026 星河互联'
        news='星河互联完成种子轮融资\n近日，'+LEGAL+'完成种子轮融资。星河互联聚焦算力互联。'
        item=self.check(Fetch({SITE:site,NEWS:news}))
        self.assertEqual((item['method'],item['code'],item['sources']),('corroborated-site','01.01',[SITE,NEWS]))
        self.assertIsNone(self.check(Fetch({SITE:site,NEWS:news.replace('北京','上海')})))
        self.assertNotIn('business',self.check(Fetch({SITE:site,NEWS:news.replace('聚焦算力互联','研发药物')})))

    def test_fallback_after_rate_limit(self):
        f=Fetch({NEWS:LEGAL+'（简称“星河互联”）\n'+LEGAL+'专注于高速互联芯片研发。'},fail=True)
        item=self.check(f)
        self.assertEqual(f.calls,['search']*3+[NEWS])
        self.assertIn('html.duckduckgo.com',f.paused)
        self.assertEqual(item['sources'],[NEWS])
        self.assertNotIn('website',item)
        self.assertEqual(item['displayName'],'星河互联')

    def test_independent_search_indexes_and_exclusions(self):
        f=Fetch({SITE:LEGAL+'专注于高速互联芯片研发。\n© '+LEGAL})
        def raw(url,**opts):
            if 'duckduckgo.com' in url:
                raise FetchError('source HTTP 202')
            if 'sogou.com' in url:
                return url,{},b'<div class="result_list" data-url="https://www.qcc.com/firm/abc"></div>'
            return url,{},f'<rss><channel><item><title>{LEGAL}</title><link>{SITE}</link></item></channel></rss>'.encode()
        f.raw=raw
        audit={}
        result=discover(f,'cid',dict(name=LEGAL),[NEWS],time.monotonic()+4,audit)
        self.assertEqual(result['website'],SITE)
        self.assertEqual(audit['providers'],{'ddg':'202','sogou':'no-candidates','bing':'candidates'})
        self.assertEqual(f.calls,[SITE])
        parser=Results('sogou')
        parser.feed(f'<div class="result_list" data-url="{SITE}"></div>')
        self.assertEqual(parser.urls,[SITE])

    def test_safe_destinations_only(self):
        results=Results()
        for u in ['https://127.0.0.1/','https://www.qcc.com/x','https://evil.example/?token=x',
                  'https://evil.example/?q=x','//duckduckgo.com/l/?uddg=https%3A%2F%2Fxinghe.example.com%2F']:
            results.feed(f'<a class="result__a" href="{u}">公司官网</a>')
        self.assertEqual(results.urls,[SITE])

    def test_bare_brand_needs_a_disclosed_legal_binding(self):
        pages={SITE:'星河互联专注于高速互联芯片研发。\n© '+LEGAL,NEWS:LEGAL+'（简称“星河互联”）完成融资。'}
        def get():
            return discover(Fetch(pages),'cid',dict(name='星河互联'),[NEWS],time.monotonic()+4,{})
        self.assertEqual(get()['disclosedLegal'],LEGAL)
        pages[NEWS]='上海星河互联科技有限公司（简称“星河互联”）完成融资。'
        self.assertIsNone(get())

    def test_event_pin_and_article(self):
        self.assertTrue(allowed(NEWS))
        self.assertFalse(allowed(NEWS+'?q=x'))
        a=Article()
        a.feed('<div id="ContentBody"><p>原文</p></div><p>推荐</p>')
        self.assertEqual(''.join(a.parts).strip(),'原文')
        row=['eid',LEGAL,[],'2026-12-22']+['']*7+['company.html?id=cid']
        c=dict(name=LEGAL,events=[['deal.html?id=eid',row[3],'','','',[NEWS]]])
        review=dict(company='cid',day=row[3],name=LEGAL,sources=[SITE],business='设计芯片',
                    linkedSourceHash=sha256(NEWS.encode()).hexdigest())
        self.assertIn('business',review_hint(row,c,review,{}))
        c['events'][0][-1]=[SITE]
        self.assertIn('pending',review_hint(row,c,review,{}))
