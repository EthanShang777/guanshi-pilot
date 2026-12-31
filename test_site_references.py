import unittest
from hashlib import sha256
from unittest.mock import patch
import site_references as r


class References(unittest.TestCase):
    def setUp(self):
        self.url = 'https://example.org/deal/1'
        self.row = dict(name='甲', registeredName='甲乙丙有限公司', nameSources=[self.url, 'https://example.org/extra'],
                        classification=dict(companyId='x', status='queued'))
        self.plan = dict(allowed=[sha256(self.url.encode()).hexdigest()], links=[
            'https://www.qcc.com/profile','http://example.org/unsafe','https://localhost/'])
        self.identity = ['甲','甲乙丙有限公司',[]]

    def test_requires_exact_identity_and_direct_document(self):
        for change in [dict(registeredName='乙丙丁有限公司'),dict(namesakes=['甲']),dict(redirect=True),
                       dict(classification=dict(companyId='x',status='identity_conflict'))]:
            self.assertEqual([], r.links('x',self.identity,dict(self.row,**change),self.plan))
        self.assertEqual([], r.links('y',self.identity,self.row,self.plan))
        self.assertEqual([self.url], r.links('x',self.identity,self.row,self.plan))

    def test_reuse_and_pause(self):
        with (patch.object(r,'SharedFetcher') as f, patch.object(r,'fetch') as fetch,
              patch.object(r.time,'sleep'), patch.object(r.Path,'read_bytes') as manifest):
            manifest.return_value = r.json.dumps({'x':dict(self.plan,links=[self.url+'#page=8',self.url+'b'])})
            f.return_value.json.return_value = {'x': self.row}
            fetch.side_effect = r.w.FetchError('source HTTP 403')
            docs = r.collect({'x':self.identity})['documents']
            self.assertEqual(1,fetch.call_count)
            self.assertEqual(['403','paused'],[v['reason'] for v in docs.values()])

    def test_page_context(self):
        pages = ['封面','甲 乙丙有限公司主营业务为特种设备研发','电话：010-00000000']
        rows = r.excerpts(pages,*self.identity[:2])
        self.assertEqual([dict(page=2,context='甲乙丙有限公司主营业务为特种设备研发')],rows)

    def test_only_exact_unbound_product_version_can_be_investigated(self):
        cur = self.row['classification']
        cur.update(status='identity_conflict', checkedAt='then', inputFingerprint='a'*64,
                   reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。')
        self.plan['unboundProduct']=['then','a'*64]
        self.assertEqual([self.url],r.links('x',self.identity,self.row,self.plan))
        for change in [dict(status='queued'),dict(checkedAt='now'),dict(reason='other'),dict(products=[1])]:
            row = dict(self.row,classification=dict(cur,**change))
            self.assertEqual([],r.links('x',self.identity,row,self.plan))

    def test_discovery_rejects_weak_or_unapproved_links(self):
        k = 'x'
        n,l = '甲乙丙','甲乙丙有限公司'
        stamp = sha256(r.json.dumps([k,n,l],ensure_ascii=False).encode()).hexdigest()
        data = {k:[n,l,[]]}
        plan = {k:dict(discovery=stamp)}
        ok = 'https://36kr.com/p/123'
        with patch('site_cloud.Channel') as ch:
            ch.return_value.lookup.return_value=dict(status='ok',pages=[
              [n,ok,'',[]],['无关','https://36kr.com/p/222','',[]],
              [n,'https://36kr.com.other.org/p/3',l,[]],
              [n,'https://www.qcc.com/1',l,[]],[n,'https://x.pedaily.cn/y',l,[]]])
            found = r.discover(data,plan,1,{'x.pedaily.cn'})
            self.assertEqual([ok],found[k]['documents'])
            self.assertEqual({},r.discover({k:[n,'其他有限公司',[]]},plan,1,set()))
            self.assertEqual(1,ch.return_value.lookup.call_count)

    def test_delimited_issuer_fields(self):
        text='公司名称：甲乙丙有限公司 所属地域：浙江 主营业务：风机制造和销售。 产品名称：工业风机 控股股东：甲'
        self.assertEqual({'field':'风机制造和销售','products':'工业风机'},r.issuer_field('甲乙丙有限公司',text))
        self.assertFalse(r.issuer_field('另一家公司',text))
        self.assertFalse(r.issuer_field('甲乙丙有限公司',text+text))
        self.assertFalse(r.issuer_field('甲乙丙有限公司',text.split('产品名称')[0]))
        self.assertFalse(r.links('x',self.identity,self.row,dict(disclosureCode='600111')))
        self.assertFalse(r.issuer_page('../unsafe'))
