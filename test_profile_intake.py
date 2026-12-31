import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from profile_intake import original, screen, digest


class Intake(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = 'a'*24
        self.url = 'https://paper.cnstock.com/html/2026-04/29/content_2209470.htm'
        self.legal = '建科智能装备制造（天津）股份有限公司'
        self.title = '公司主要从事智能化钢筋加工机器人装备及配套软件的研发、设计、生产和销售'
        heading = self.legal+'2025年年度报告摘要'
        text = heading+' '+self.title
        path = self.root/digest(self.url)
        path.write_text(text)
        self.p = dict(sha256=digest(text), rawHash=digest(text), quote=self.title, offset=len(heading)+1,
                      url=self.url, issuer=self.legal, heading=heading, role='disclosure', cache=str(path))
        self.item = dict(id=self.key, field='business', proposal=dict(title=self.title,url=self.url),
                         legal=self.legal, evidence=[self.p])

    @unittest.skipUnless(__import__('importlib.util').util.find_spec('bs4'), 'offline HTML reader')
    def test_exact_bytes_and_ownership(self):
        def read(**changes):
            return original(dict(self.item,evidence=[dict(self.p,**changes)]),self.root,{}, {})
        self.assertEqual(read()['title'],self.title)
        for field,bad in [('sha256','0'*64),('rawHash','0'*64),('offset',0),('cache',__file__),
                          ('issuer','另一企业'),('role','directory'),('quote','机器人装备')]:
            with self.assertRaises(ValueError):
                read(**{field:bad})
        self.item['evidence'].append(dict(self.p,role='identity',offset=0,quote=self.legal))
        self.assertEqual(len(original(self.item,self.root,{}, {})['support']),2)
        self.item['evidence'][1]['offset']=1
        with self.assertRaises(ValueError):
            original(self.item,self.root,{}, {})

    def test_requires_current_approval_and_empty_target(self):
        k=self.key
        receipt=dict(run='12',rows={k:[3,3,0]},websites={})
        rows={k:dict(registeredName=self.legal,name='建科智能')}
        state=dict(companies={k:dict(company={})},sourceDirectory=dict(tickers={}))
        def check(tokens=(),prev=None):
            return screen([self.item]*2,receipt,rows,prev or {},state,{},self.root,'v1',tokens)
        with patch('profile_intake.original',return_value={'title':self.title}), \
             patch('company_enrichment._check_statement',return_value=True):
            report,pins=check()
            self.assertFalse(pins)
            token=report['pending'][0][1]
            self.assertEqual(set(check([token])[1]),{k})
            self.assertFalse(check([token],{k:{'terms':['existing']}})[1])
            state['companies'][k]['status']='queued'
            self.assertFalse(check([token])[1])
            state['companies'][k]['company']['namesakes']=['another']
            self.assertEqual(check()[0]['isolated'],[(k,'business')])

    def test_portfolio_is_keyed_by_legal_investor_event(self):
        from portfolio_audit import portfolio_ids
        a,b='a'*24,'b'*24
        def event(i,k,stage='A轮'):
            return ['deal.html?id='+i,'','',stage,'','','','company.html?id='+k]
        row=dict(events=[event(a,a),event(a,b),event(b,b,'股权转让')])
        self.assertEqual(portfolio_ids(row),{a})
        self.assertFalse(portfolio_ids(dict(row,evidenceOnly=True)))

    def test_product_hold_needs_signed_existing_title(self):
        from company_enrichment import retain_directory_title
        import directory_paths as dp
        k=self.key
        url='https://m.pedaily.cn/vc/company/121.html'
        title='智能决策整体方案服务商'
        info=dict(name='样本',rootId='ai',companyId=k)
        row=dict(name='样本',registeredName=self.legal,primaryId='ai',sub='供应链决策AI',
                 classification=dict(info,status='queued'))
        counts=dict(boundPages=0,matchedProducts=0,ambiguousMatches=0)
        result=dict(info,status='identity_conflict',diagnostics=dict(counts=counts),
                    reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                    sourceAssessments=[dict(companyId=k,kind='unresolved')])
        task=dict(active=True,status=result['status'],result=result,company=dict(info,id=k))
        fact=dict(url=url,source=url,provider='direct',headline=title,row='a'*64,brand='样本')
        state=dict(profileChecks={url:dict(id=k,legal=self.legal,fact=fact)})
        pin=['样本','应用软件与智能体','智能决策整体方案','06.04']
        pin.append(dp.binding(k,pin[0],'ai',row['sub'],self.legal,url,fact['row'],title,*pin[1:]))
        def attempt(prior=None):
            return retain_directory_title(k,row,task,state,{url:(title,[],fact['row'])},prior,set())
        prior={k:dict(title=title,url=url)}
        with patch.object(dp,'reviews',return_value={k:pin}):
            needed=set()
            self.assertIsNone(retain_directory_title(k,row,task,state,{url:(title,[],fact['row'])},None,needed))
            self.assertEqual(needed,{k})
            self.assertTrue(attempt({i:prior[i] for i in needed}))
            self.assertTrue(attempt(prior))
            self.assertFalse(attempt({k:dict(prior[k],title='不同的标题')}))
            self.assertFalse(attempt({k:dict(prior[k],terms=['未证实的词项'])}))
            existing=dict(prior[k],terms=['智能决策'])
            accepted=retain_directory_title(k,row,task,state,{url:(title,['智能决策'],fact['row'])},{k:existing},set())
            self.assertEqual(accepted,dict(existing,hash=fact['row']))
            with patch.object(dp,'reviews',return_value={}):
                self.assertFalse(attempt(prior))
            self.assertFalse(attempt())
            for obj,changes in [(fact,dict(row='b'*64)),(task,dict(identityWarning=True)),
                                (counts,dict(boundPages=1)),(row,dict(namesakes=['other'])),
                                (result,dict(products=[{}])),(result,dict(sourceAssessments=[]))]:
                with patch.dict(obj,changes):
                    self.assertFalse(attempt(prior))
