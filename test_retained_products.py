import unittest
from company_enrichment import retained_h12, public_statements, ISSUER


class RetainText(unittest.TestCase):
    def test_no_new_text_or_rebinding(self):
        for k,name,legal,root,current,old in (
            ('3680eac948582ce1b22f2608','恒之未来','恒之未来（重庆）创新科技有限公司',
             'robotics-automation','identity_conflict','queued'),
            ('158eb1dee154ba6eb0957123','宝兰德','北京宝兰德软件股份有限公司',
             'software-enterprise','multi_business','rule_unmatched')):
            c=dict(companyId=k,id=k,name=name,rootId=root)
            row=dict(name=name,registeredName=legal,primaryId=root,classification=dict(c,status=old))
            task=dict(company=c,result=dict(c,status=current),active=True,status=current)
            s=dict(primaryReviewPending={},sourceDirectory=dict(tickers={k:'688058'}))
            if old=='queued':
                fact=public_statements()[k]
                sources={}
                task['result'].update(reason="已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。",sourceAssessments=[dict(companyId=k,kind='unresolved',
                    url='https://www.36kr.com/p/2902650272537473')],products=[],
                    diagnostics=dict(counts=dict(ambiguousMatches=0,boundPages=0,matchedProducts=0)))
                intro=dict(title=fact['title'],url=fact['url'])
            else:
                task['result']['products']=[dict(productName='CacheServer')]
                intro=dict(url=ISSUER.format('688058'),terms=['基础软件中的中间件软件产品','云管理平台软件','应用性能管理软件等智能运维产品'])
                sources={intro['url']:(None,intro['terms'],'1b9a9aad85c713321c18ca5f832545f35874d6bb2cc29e430c7f34ab004670f4')}
            def check(prior,r=row):
                return retained_h12(k,r,task,s,sources,prior,set())
            self.assertIsNone(check({}))
            self.assertIsNone(check({k:dict(intro,url='https://invalid.example/')}))
            for patch in (dict(namesakes=['x']),dict(registeredName='其他股份有限公司'),dict(primaryId='unknown')):
                self.assertIsNone(check({k:intro},dict(row,**patch)))
            self.assertTrue(check({k:intro}),name)
            task['result']['diagnostics']=dict(counts=dict(ambiguousMatches=1))
            self.assertIsNone(check({k:intro}))

    def test_news_and_downstream_markets(self):
        from profile_quality import risk
        for name,direction,text in [
            ('新势力','人形机器人','人形机器人“新势力”崛起,中美角力下的产业变革与未来蓝图'),
            ('','智能装备','开发机器人零部件,进入智能装备领域'),
            ('','光伏','提供户外储能、家庭光伏储能、移动电源、电动车电池')]:
            self.assertTrue(risk(dict(productName=name,direction=direction,description=text)))
        for direction,text in [('储能系统','发布家庭及户外储能系统'),('光伏','提供光伏组件及光伏储能')]:
            self.assertFalse(risk(dict(direction=direction,description=text)))

    def test_archived_solar_intro_stays_on_original_id(self):
        from company_enrichment import pinned_existing_intro
        k='a390da8d7c62a29a709f3717'
        legal='安吉光翼创新能源科技有限公司'
        title='新兴能源技术研发商'
        u='https://m.pedaily.cn/vc/company/714695.html'
        digest='af0eba713b162b6d0297efcdf572b4159ade1a8f9add1430225b379ca1cd4d4c'
        c=dict(companyId=k,name='光翼创新')
        r=dict(name=c['name'],registeredName=legal,primaryId='energy-environment',namesakes=[['new','']],classification=c)
        t=dict(active=True,status='queued',company=c,result=dict(status='queued'))
        fact=dict(brand=c['name'],headline=title,url=u,source=u,row=digest,provider='direct')
        s=dict(subsectorChecks={u:dict(id=k,legal=legal,fact=fact)})
        def check(row=r,prev={k:dict(url=u,title=title)}):
            return pinned_existing_intro(k,row,t,{u:(title,[],digest)},s,prev,set())
        self.assertTrue(check())
        self.assertIsNone(check(prev={}))
        self.assertIsNone(check(dict(r,namesakes=[['new',legal]])))
        self.assertIsNone(check(dict(r,registeredName='其他有限公司')))
        fact['row']='0'*64
        self.assertIsNone(check())

    def test_false_products_from_customer_and_component_context(self):
        from profile_quality import risk
        for direction,text in [('新能源汽车','打造新能源汽车研产供销服协同平台'),
                               ('新能源汽车','提供新能源汽车动力总成研发测试、第三方认证'),
                               ('汽车制造','产品应用汽车制造'),('健康管理','新能源汽车体检设备'),
                               ('光刻胶','研发半导体光刻胶单体'),('锂电池','提供铝塑膜完成锂电池包装'),
                               ('自动化设备','公司前身自动化设备厂正式成立'),('数据分析','数据分析和工程咨询。')]:
            self.assertTrue(risk(dict(direction=direction,description=text)),text)
        self.assertTrue(risk(dict(productName='膜王',description='报道锂电池“膜王”连签大单')))
        for direction,text in [('健康管理','提供个人健康管理服务'),('光刻胶','研发光刻胶单体及光刻胶'),
                               ('锂电池','自主研发锂电池'),('新能源汽车','生产新能源汽车')]:
            self.assertFalse(risk(dict(direction=direction,description=text)))
