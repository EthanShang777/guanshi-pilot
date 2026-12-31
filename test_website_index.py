from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from classification_worker import FetchError
from website_index import (directory_search,directory,article_sites,host,confirm,declared_site,scan,schedule,project,previous,
                           keyhash,Reader,SINA,write,read,MARKER)

L='浙江星河互联科技有限公司'
K='ab'+'0'*22
ROW=dict(name='星河互联',registeredName=L)
URL='https://www.xinghe.example.com/'
TEXT=L+'\n'+'高速光通信模块研发及生产。'*8+'\n© '+L
DAY=date(2026,12,23)
AUDIT={K:{'latest':DAY.isoformat()}}
CODE='600120'


class Fetch(Reader):
    def raw(self,url,**kwargs):
        if 'www.so.com/' in url:
            return url,{},f'<a data-mdurl="{URL}">星河互联官网</a>'.encode()
        raise FetchError('source HTTP 429')

    def page(self,url,now):
        if url==SINA.format(CODE):
            return dict(contentHash='h',finalUrl=url,text='星河互联(600120)公司资料_新浪财经_新浪网 公司名称： '+L+
                       ' 公司英文名称： Xinghe 公司网址： http://www.xinghe.example.com 主营业务： 光通信模块')
        if url==URL:
            return dict(finalUrl=url,text=TEXT)
        raise FetchError('unavailable')


class Website(TestCase):
    def test_ownership(self):
        self.assertEqual(confirm(K,ROW,dict(text=TEXT),URL),URL)
        for bad in [dict(text=TEXT,finalUrl='https://www.example.net/'),dict(text=TEXT.replace('© '+L,'© 某某其他公司')),
                    dict(text='Domain for sale '+TEXT)]:
            self.assertIsNone(confirm(K,ROW,bad,URL))
        self.assertIsNone(confirm(K,dict(ROW,namesakes=['other']),dict(text=TEXT),URL))
        for url in ['http://www.a.cn/','https://localhost/','https://127.0.0.1/',
                    'https://user@foo.cn/','https://m.qcc.com/','https://example.org/?id=1','https://news.pedaily.cn/']:
            self.assertFalse(host(url))

    def test_issuer_and_fallback(self):
        f=Fetch()
        page=f.page(SINA.format(CODE),None)
        self.assertEqual(declared_site(L,CODE,page),URL)
        self.assertFalse(declared_site('上海'+L,CODE,page))
        self.assertFalse(declared_site(L,'600121',page))
        item,_=scan(K,ROW,{},CODE,None,f,time.monotonic()+5,False)
        self.assertEqual(item['method'],'issuer')
        item,detail=scan(K,ROW,{},None,None,f,time.monotonic()+5,True)
        self.assertEqual(item['method'],'search')
        self.assertEqual(detail['providers']['so'],'candidates')

    def test_disclosure_to_company_page(self):
        news='https://finance.eastmoney.com/a/202612223961305384.html'
        def page(url,now):
            if url==news:
                return dict(text=L+'完成融资，官方网址：www.xinghe.example.com。')
            if url==URL:
                return dict(text='星河互联',links=[dict(text='关于我们',url=URL+'about')])
            if url==URL+'about':
                return dict(text=TEXT)
            raise FetchError('unavailable')
        f=Fetch()
        f.page=page
        fact,_=scan(K,ROW,{'sources':[news]},None,None,f,time.monotonic()+5,True)
        self.assertEqual(fact['method'],'disclosure')
        self.assertEqual(fact['source'],URL+'about')
        self.assertFalse(article_sites(ROW,dict(text='其他法人 官网 www.example.com')))
        self.assertFalse(article_sites(ROW,dict(text=L+' 官网 https://www.qcc.com/')))

    def test_directory_legal_name_and_bare_website(self):
        link='https://pitchhub.36kr.com/project/4288'
        state={'sourceDirectory':{'links':{K:[link]}}}
        index=directory(state,{K:ROW})
        f=Fetch()
        initial=f.page
        def page(url,now):
            if url==link:
                return dict(finalUrl=url,contentHash='h',text='星河互联 | 项目信息-36氪\n星河互联\n官方网址：www.xinghe.example.com\n项目简介\n工商全称 '+L+' 英文全称 Xinghe')
            return initial(url,now)
        f.page=page
        fact,_=scan(K,ROW,{},None,index[K],f,time.monotonic()+5,False)
        self.assertEqual(fact['url'],URL)
        self.assertEqual(fact['source'],link)
        mismatch=dict(ROW,registeredName='其他公司的法定全称有限公司')
        self.assertFalse(scan(K,mismatch,{},None,index[K],f,time.monotonic()+5,False)[0])

    @patch('website_index.time.sleep')
    def test_search_by_label(self,_):
        f=Fetch()
        def data(url,**kwargs):
            if 'wbsearchentities' in url:
                return url,{},'{"search":[{"label":"星河互联","id":"Q1234"},{"label":"星河互联","id":"Q55","description":"Python library"}]}'.encode()
            self.assertIn('property=P856',url)
            return url,{},b'{"claims":{"P856":[{"mainsnak":{"datavalue":{"value":"http://www.xinghe.example.com/"}}}]}}'
        f.raw=data
        self.assertEqual(directory_search(f,ROW['name'],time.monotonic()+5,{}),[URL])
        detail={}
        self.assertEqual(directory_search(f,ROW['name'],time.monotonic()+5,detail),[])
        self.assertEqual(detail['wikidata'],'paused')
        f.wiki_cooldown=0
        self.assertEqual(directory_search(f,'另一家公司',time.monotonic()+5,{}),[])
        f.wiki_cooldown=0
        f.raw=lambda *a,**kw: ('',{},b'{"search":[{"label":"ACME","id":"Q12"},{"label":"Acme","id":"Q3"}]}')
        self.assertEqual(directory_search(f,'ACME',time.monotonic()+5,detail),[])
        self.assertEqual(detail['wikidata'],'ambiguous')

    def test_backlog(self):
        rows={str(i):ROW for i in range(410)}
        rows[K]=ROW
        checks={'0':[DAY.isoformat(),keyhash(ROW),'unconfirmed']}
        ids=schedule(rows,{'1':{}},AUDIT,checks,{}, {},{},DAY)
        self.assertEqual(ids[0],K)
        self.assertNotIn('0',ids)
        self.assertNotIn('1',ids)
        self.assertEqual(len(ids),101)
        later=schedule({'0':ROW},{},{},checks,{},{},{},DAY+timedelta(days=30))
        self.assertEqual(later,['0'])

    @patch.dict('os.environ',GITHUB_ACTIONS='false')
    def test_auto_publish_and_resume(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            audit=dict(run='42',items=AUDIT)
            write(root/'company-ab.json',{K:ROW})
            write(root/'company-overview-ab.json',{K:{'intro':'原有业务'}})
            write(root/'company-coverage.json',dict(companies=1,run='42'))
            write(root/'recent-financing-company-audit.json',audit)
            write(root/'financing-profiles.json',{K:dict(business='已有业务')})
            report=project(root,{},'42',True,Fetch(),review={})
            self.assertEqual(report['automatic'],{'search':1})
            self.assertFalse(project(root,{},'42',True,Fetch(),review={})['runs'])
            info=read(root/'company-overview-ab.json')[K]
            self.assertEqual(info['intro'],'原有业务')
            self.assertEqual(info['officialSite']['url'],URL)
            write(root/'company-ab.json',{K:dict(ROW,registeredName='新的主体有限公司')})
            self.assertEqual(project(root,{},'42',False,review={})['verified'],0)
            write(root/MARKER,dict(shards=['website-a.json'],run='43',verified=0))
            with self.assertRaises(ValueError):
                previous(root,'43')


class ExactWebsiteReadback(TestCase):
    def test_lag_retries_but_never_accepts_mixed_or_stale_markers(self):
        import website_index as w
        from unittest.mock import patch
        from pathlib import Path
        current=dict(run='123',shards=[])
        old=dict(run='122',shards=[])
        with patch.object(w,'read',return_value=current),patch.object(w.time,'sleep'),patch('publication_guard.live') as get:
            get.side_effect=[current,old,current,current]
            w.verify(Path('.'),'123')
            self.assertEqual(get.call_count,4)
            get.side_effect=[old]*4
            with self.assertRaises(ValueError):
                w.verify(Path('.'),'123')


class TenantOwnership(TestCase):
    def test_copyright_inside_directory_is_not_domain_ownership(self):
        self.assertEqual(confirm(K,ROW,dict(text=TEXT),URL),URL)
        for title in ('商铺首页','企业黄页','展商名录','共享展台'):
            self.assertIsNone(confirm(K,ROW,dict(text=title+' '+TEXT),URL,True))
        self.assertIsNone(confirm(K,ROW,dict(text=TEXT),'https://www.ne21.com/'))
