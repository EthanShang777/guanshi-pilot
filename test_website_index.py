from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from classification_worker import FetchError
from website_index import (host,confirm,declared_site,scan,schedule,project,previous,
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
