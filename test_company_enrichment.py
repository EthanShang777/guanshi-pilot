import unittest.mock
import unittest
from company_enrichment import evidence, relations, clean


class Projection(unittest.TestCase):
    def test_publisher_error_is_never_a_new_business_statement(self):
        from business_queue import suitable, shared_keys
        for error in ('抱歉,没有找到相关的结果。','抱歉,我无法回答这个问题。','这个问题未找到相关结果。',
                      '你好,我无法给到相关内容。','无法给到信息。'):
            self.fact.update(headline=error,objects=[])
            self.assertFalse(clean(error,True))
            self.assertFalse(suitable(error))
            self.assertFalse(shared_keys(self.state,{'k':self.check['legal']}))
            requested=set()
            self.assertEqual(list(evidence(self.state,{'k':self.row},recheck=requested)),
                             [('k','fragment',None)])
            self.assertEqual(requested,{'k'})
            prior={'k':dict(title=error,url=self.url)}
            self.assertEqual(list(evidence(self.state,{'k':self.row},prior))[0][1],'retained')
            prior['k']['url']=self.url+'1'
            self.assertEqual(list(evidence(self.state,{'k':self.row},prior))[0][1],'fragment')

    def test_quarantined_intro_is_archived_and_marker_clears_on_replacement(self):
        from company_enrichment import mark_review
        source = dict(title='你好,我无法给到相关内容。', url=self.url)
        info = {'intro': dict(source)}
        self.assertTrue(mark_review(info, True))
        self.assertTrue(info['introUnderReview'])
        self.assertEqual(info['intro'], source)
        info['intro'] = dict(title='精密传动系统研发商', url=self.url)
        self.assertFalse(mark_review(info, True))
        self.assertNotIn('introUnderReview', info)
        info = {'introUnderReview': True}
        self.assertFalse(mark_review(info, False))
        self.assertEqual(info, {})

    def test_reviewed_body_requires_identical_owner_roster_and_both_page_digests(self):
        from company_enrichment import body_reviews
        k,item=next(iter(body_reviews().items()))
        url=item['url']
        proof=[dict(provider='pedaily',url=url,source='https://m.pedaily.cn/vc/invest/v'+str(i),
                    row=str(i)) for i in (123,456)]
        profile=dict(name=item['name'],legal=item['legal'],proof=proof)
        row=dict(name=item['name'],registeredName=item['legal'],profileEvidence=profile,
                 nameSources=[url]+[p['source'] for p in proof])
        fact=dict(brand=row['name'],headline=item['error'],provider='direct',source=url,
                  url=url,row=item['archiveHash'],objects=[])
        state=dict(companies={k:dict(active=True)},profileDecisions={k:profile},
                   profileChecks={url:dict(id=k,legal=item['legal'],fact=fact)},
                   subsectorChecks={},issuerChecks={},primaryReviewPending=[])
        def result():
            return list(evidence(state,{k:row}))
        self.assertEqual(result()[0][2],dict(title=item['title'],url=url,hash=item['contentHash']))
        for field in ('title','url','legal','name','archiveHash','contentHash','error'):
            with unittest.mock.patch.dict(item,{field:item[field]+'1'}):
                self.assertNotEqual(result()[0][1],'headline',field)
        for target,delta in [(row,dict(nameSources=row['nameSources'][:2])),
                             (fact,dict(row='a'*64)),(fact,dict(brand='同名企业')),
                             (state,dict(deferredPublication={k:True})),
                             (state['companies'][k],dict(quarantinedClassifications=['pending']))]:
            with unittest.mock.patch.dict(target,delta):
                self.assertNotEqual(result()[0][1],'headline')

    def setUp(self):
        self.url='https://m.pedaily.cn/vc/company/706042.html'
        self.row={'name':'泽攸仪器','registeredName':'测试仪器有限公司'}
        self.fact=dict(url=self.url,headline='台式扫描电子显微镜制造商',objects=['设计','制造'],row='b'*64)
        self.check=dict(id='k',legal=self.row['registeredName'],fact=self.fact)
        self.state=dict(companies={},primaryReviewPending=[],profileChecks={self.url:self.check},
                        subsectorChecks={},issuerChecks={})

    def result(self):
        return list(evidence(self.state,{'k':self.row}))

    def test_legal_and_source(self):
        self.assertEqual(self.result()[0][1],'headline')
        self.assertFalse(self.result()[0][2]['terms'])
        self.check['legal']='另一主体'
        self.assertEqual(self.result(),[])
        self.check['legal']=self.row['registeredName']
        self.fact['url']='https://example.org/'
        self.assertEqual(self.result(),[])

    def test_withhold(self):
        self.state['primaryReviewPending']=['k']
        self.assertEqual(self.result()[0][1: ],('pending',None))
        self.row['classification']={'status':'identity_conflict'}
        self.assertEqual(self.result()[0][1: ],('identity',None))

    def test_product_source_gap_preserves_independent_legal_evidence(self):
        task=dict(status='identity_conflict', active=True,
                  company=dict(name=self.row['name'], registeredName=''),
                  result=dict(reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                              diagnostics=dict(counts=dict(ambiguousMatches=0)), products=[]))
        self.state['companies']['k']=task
        self.assertEqual(self.result()[0][1], 'headline')
        self.row['classification'] = dict(task['result'], status='identity_conflict')
        self.assertEqual(self.result()[0][1], 'headline')
        self.row['classification']['reason'] = '主体确有歧义'
        self.assertEqual(self.result()[0][1], 'identity')
        self.row['classification']['reason'] = task['result']['reason']
        task['company']['identityCandidates']=['other']
        self.assertEqual(self.result()[0][1], 'identity')
        task['company'].pop('identityCandidates')
        task['result']['reason']='证据不足以区分同名主体并核准产品。'
        self.assertEqual(self.result()[0][1], 'identity')

    def test_reviewed_display_name_preserves_only_matching_business_evidence(self):
        legal=self.row['registeredName']
        name=self.row['name']
        proof=[dict(url=self.url)]
        self.row['profileEvidence']=dict(name=name,proof=proof)
        task=dict(status='identity_conflict',active=True,company=dict(name=legal,companyId='k',id='k'),
                  result=dict(reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                              diagnostics=dict(counts=dict(ambiguousMatches=0)),products=[]))
        self.state['companies']['k']=task
        self.state['profileDecisions']={'k':dict(name=name,legal=legal,proof=proof)}
        self.row['classification']=dict(task['result'],status='identity_conflict')
        self.assertEqual(self.result()[0][1],'headline')
        for obj,field,value in [(task['company'],'id','other'),(task['company'],'name','近似公司'),
                                (self.state['profileDecisions']['k'],'proof',[]),
                                (self.row['profileEvidence'],'name','另一个简称'),
                                (task['result']['diagnostics']['counts'],'ambiguousMatches',1)]:
            before=obj[field]
            obj[field]=value
            self.assertEqual(self.result()[0][1],'identity')
            obj[field]=before

    def test_fragments(self):
        for term in ['销售','制造','销售业务的中国公司','销售服务等于一体的专业通用飞机制造业务','联系电话13000000000','打造*影响力的读书自媒体平台']:
            self.assertFalse(clean(term))
        self.assertTrue(clean('线性驱动系统'))

    def test_full_legal_name_without_an_extra_registered_field(self):
        self.row={'name':self.check['legal']}
        task=dict(status='identity_conflict',company=dict(name=self.row['name']),
                  result=dict(reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。'))
        self.state['companies']['k']=task
        self.assertEqual(self.result()[0][1],'headline')
        task['company']['registeredName']='另一主体有限公司'
        self.assertEqual(self.result()[0][1],'identity')
        self.row['name']=self.check['legal']='简称'
        task['company']=dict(name='简称')
        self.assertEqual(self.result()[0][1],'identity')

    def test_research_still_requires_the_current_document(self):
        from business_queue import identity
        title='星蓝官网列示医学影像诊断辅助系统'
        url='https://www.xinglan.cn/'
        claim=dict(text=title,sources=[url])
        self.row=dict(name='星蓝医疗',research=dict(documents=[dict(claims=[claim])]))
        self.state['profileChecks']={}
        self.state['businessQueue']=dict(facts={'k':dict(id='k',identity=identity(self.row['name']),method='research',text=title,url=url,hash='a'*64)})
        self.state['companies']['k']=dict(status='identity_conflict',company=dict(name=self.row['name']),
            result=dict(reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。'))
        self.assertEqual(self.result()[0][1],'headline')
        claim['sources']=[url+'other']
        self.assertFalse(self.result())

    def test_reverse_and_multiple(self):
        a,b=['institution.html?id='+x*24 for x in 'ab']
        data={a:dict(name='主体',relatedInstitutions=[['机构',b,'来源','管理或品牌关系']]),b:dict(name='机构')}
        self.assertFalse(relations(data)[0])
        data[b]['relatedInstitutions']=[['主体',a,'来源','关联投资主体']]
        self.assertEqual(relations(data)[0],{a:['主体','机构',b]})
        data[a]['relatedInstitutions'].append(['另一机构','other','来源','管理或品牌关系'])
        self.assertEqual(relations(data),({},{a}))


class IndependentHeadline(unittest.TestCase):
    def test_current_direct_introduction_needs_bound_proof_even_after_a_review(self):
        from company_enrichment import intro_binding
        u=self.fact['url']
        legal=self.row['registeredName']
        self.fact.update(source=u,provider='direct',brand='测试')
        linked='https://m.pedaily.cn/vc/invest/v9999'
        self.row['nameSources']=[u,linked]
        self.state['primaryReviewPending']=['k']
        self.task['status']='fetch_error'
        for r in (self.row['classification'],self.task['result']):
            r.update(name='测试',status='fetch_error',inputFingerprint='9'*64,
                     diagnostics=dict(counts=dict(ambiguousMatches=0)))
        proof=[dict(provider='direct',row=self.fact['row'],source=u,url=u),
               dict(provider='pedaily',row='1234',source=linked,url=u)]
        self.row['profileEvidence']['proof']=proof
        self.state['profileDecisions']['k']['proof']=proof
        pin=intro_binding('k','测试',legal,u,self.fact['headline'],self.fact['row'])
        self.assertEqual(self.check(),'pending')
        with unittest.mock.patch('company_enrichment.introduction_reviews',return_value={'k':pin}):
            item,why,fact=next(evidence(self.state,{'k':self.row}))
            self.assertEqual((item,why,fact['title'],fact['url']),('k','headline',self.fact['headline'],u))
            self.assertEqual(self.state['primaryReviewPending'],['k'])
            for record,field,value in ((self.state,'deferredPublication',{'k':{}}),
                        (self.row,'nameSources',[u]),(self.row,'legalCandidates',['其他']),
                        (self.task['company'],'identityCandidates',['其他']),
                        (self.task['result'],'inputFingerprint','2'*64),
                        (self.fact,'headline','用于另一个行业'),(self.fact,'brand','其他品牌'),
                        (self.fact,'row','3'*64),(proof[1],'source',u),
                        (self.state['profileDecisions']['k'],'legal','其他材料有限公司')):
                with self.subTest(field=field),unittest.mock.patch.dict(record,{field:value}):
                    self.assertIn(self.check(),('pending','identity'))

    def setUp(self):
        url='https://m.pedaily.cn/vc/company/123.html'
        legal='测试科技有限公司'
        proof=[dict(url=url)]
        self.row=dict(name='测试',registeredName=legal,profileEvidence=dict(name='测试',proof=proof))
        self.task=dict(active=True,status='queued',company=dict(id='k',companyId='k',name='测试'),
                       result=dict(status='queued',companyId='k'))
        self.fact=dict(row='a'*64,url=url,headline='光学元件研发商')
        self.state=dict(companies={'k':self.task},profileChecks={},issuerChecks={},primaryReviewPending=[],
                        subsectorChecks={url:dict(id='k',legal=legal,fact=self.fact)},
                        profileDecisions={'k':dict(name='测试',legal=legal,proof=proof)})
        self.row['classification']=dict(companyId='k',name=legal,status='identity_conflict',
            reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',products=[],
            diagnostics=dict(counts=dict(ambiguousMatches=0)))

    def check(self):
        return next(evidence(self.state,{'k':self.row}))[1]

    def test_deferred_fetch_error_can_only_retain_the_bound_prior(self):
        from history_queue import digest
        from unittest.mock import patch
        row, task = self.row, self.task
        old = row['classification']
        url, legal = self.fact['url'], row['registeredName']
        self.fact.update(provider='direct',source=url,brand=row['name'],objects=['高频覆铜板设计'])
        prior = dict(title=self.fact['headline'],url=url,terms=['高频覆铜板设计'])
        task.update(status='fetch_error')
        task['result'].update(status='fetch_error',name=row['name'],products=[],evidence=[],
                              fetchErrors=[dict(url=url,reason='source paused after rate limit')],
                              diagnostics=dict(counts=dict(readablePages=0,ambiguousMatches=0,boundPages=0)))
        change = dict(base=digest(dict(present=True,value=old)))
        self.state['deferredPublication']={'k':dict(dependencies=['frozen'],changes={'companies':change})}
        pin = digest(['k',legal,row['profileEvidence'],old,self.fact,prior])

        def result(source):
            return next(evidence(self.state,{'k':row},{'k':source}), (None, 'missing', None))[1:]

        self.assertEqual(result(prior),('identity',None))
        with patch('company_enrichment.DEFERRED_HEADLINES', {'k':pin}):
            requested=set()
            self.assertEqual(next(evidence(self.state,{'k':row},recheck=requested))[1],'identity')
            self.assertEqual(requested,{'k'})
            self.assertEqual(result(prior),('retained',dict(prior,hash=self.fact['row'])))
            for source in [{},dict(prior,title='另一种业务'),dict(prior,url=url+'x'),
                           dict(prior,terms=[]),dict(prior,terms=['高频覆铜板设计','外推业务'])]:
                self.assertEqual(result(source),('identity',None))
            for obj, field, value in [
                    (change,'base','0'*64),(task['result'],'companyId','other'),
                    (task['result'],'name','另一主体'),(self.fact,'row','b'*64),
                    (row,'registeredName','其他科技有限公司'),(row,'identityCandidates',['other']),
                    (old,'reason','主体冲突'),(task['result'],'products',[{}]),
                    (task['result'],'fetchErrors',[]),(task['result'],'evidence',[{}]),
                    (task['result']['diagnostics']['counts'],'ambiguousMatches',1),
                    (task['result']['diagnostics']['counts'],'readablePages',1),
                    (self.state,'deferredPublication',{}),(self.state,'primaryReviewPending',['k'])]:
                with patch.dict(obj,{field:value}):
                    self.assertEqual(result(prior), ('missing' if field == 'registeredName' else 'identity', None), field)

    def test_requeued_with_same_verified_legal_identity(self):
        from unittest.mock import patch
        self.assertEqual(self.check(),'headline')
        public=self.row['classification']
        for obj,field,value in [(public,'name','异名'),(public,'companyId','other'),
            (public,'reason','同名主体'),(public,'products',[{}]),(self.task,'active',False),
            (self.row['profileEvidence'],'proof',[]),(self.task['company'],'identityCandidates',['x']),
            (self.task['result'],'companyId','other'),(public['diagnostics']['counts'],'ambiguousMatches',1)]:
            with self.subTest(field=field),patch.dict(obj,{field:value}):
                self.assertEqual(self.check(),'identity')

    def test_changed_product_reason_requires_bound_prior(self):
        self.row['classification']['name'] = '测试'
        prior = {'k':dict(title=self.fact['headline'],url=self.fact['url'])}
        for status in ('identity_conflict', 'rule_unmatched'):
            self.task['status'] = status
            self.task['result'].update(name='测试',status=status,products=[],
                reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。')
            self.assertEqual(self.check(),'identity')
            def verdict():
                return next(evidence(self.state,{'k':self.row},prior))[1]
            self.assertEqual(verdict(),'retained')
            for obj,field,value in [(self.task['result'],'companyId','other'),
                    (prior['k'],'title','不一致'),(self.row['classification'],'reason','同名主体'),
                    (self.task['result'],'products',[{}]),(self.row,'namesakes',['other'])]:
                with unittest.mock.patch.dict(obj,{field:value}):
                    self.assertEqual(verdict(),'identity')

    def test_requeued_alias_requires_exact_accepted_text_and_source(self):
        self.task['result']['name']='测试'
        old=self.row['classification']
        old['name']='测试'
        title=self.fact['headline']
        url=self.fact['url']
        accepted={'title':title,'url':url,'terms':['光学玻璃','陈旧产品']}
        self.fact['objects']=['光学玻璃']
        def verdict(prior):
            return next(evidence(self.state,{'k':self.row},{'k':prior}))[1:]
        self.assertEqual(self.check(),'identity')
        kind,obj=verdict(accepted)
        self.assertEqual((kind,obj['title'],obj['terms']),('retained',title,['光学玻璃']))
        for wrong in (dict(accepted,title='不同介绍'),dict(accepted,url=url+'x'),{}):
            self.assertEqual(verdict(wrong),('identity',None))
        for obj,field,val in [(self.row,'namesakes',['other']),(self.row,'legalCandidates',['other']),
                (self.task['company'],'registeredName','另一主体'),(self.task['result'],'name','不同简称'),
                (self.task['result'],'products',[{}]),(self.task['result'],'companyId','other'),
                (self.task,'active',False),(self.state,'primaryReviewPending',['k']),
                (self.row['profileEvidence'],'proof',[]),(old,'reason','主体重名'),
                (old,'companyId','other'),(old,'products',[{}]),
                (old['diagnostics']['counts'],'ambiguousMatches',1)]:
            with self.subTest(field=field), unittest.mock.patch.dict(obj,{field:val}):
                self.assertEqual(verdict(accepted),('identity',None))
        # A registered company without a profile rename still needs the same
        # owner ID, current bound source and the accepted exact headline.
        self.row.pop('profileEvidence')
        self.state['profileDecisions']={}
        self.assertEqual(verdict(accepted)[0],'retained')
        self.assertEqual(self.check(),'identity')

    def test_pending_short_name_only_retains_exact_accepted_legal_headline(self):
        from unittest.mock import patch
        self.row.pop('profileEvidence')
        for record in (self.row,self.row['classification'],self.task['company'],self.task['result']):
            record['name']=self.row['registeredName']
        prior={'k':dict(title=self.fact['headline'],url=self.fact['url'])}
        def verdict():
            return next(evidence(self.state,{'k':self.row},prior))[1]
        self.assertEqual(self.check(),'identity')
        self.assertEqual(verdict(),'retained')
        for obj,field,value in [(prior['k'],'url','wrong'),(prior['k'],'title','不同主营'),
                (self.row,'namesakes',['x']),(self.state['profileDecisions']['k'],'legal','其他有限公司'),
                (self.task['result'],'diagnostics',dict(counts=dict(ambiguousMatches=1))),
                (self.task['company'],'companyId','other')]:
            with patch.dict(obj,{field:value}):
                self.assertEqual(verdict(),'identity')

    def test_full_legal_display_name_needs_unchanged_prior_and_no_collision(self):
        legal=self.row.pop('registeredName')
        self.row['profileEvidence'].pop('name')
        self.state['profileDecisions']['k'].pop('name')
        for record in (self.row,self.row['classification'],self.task['company'],self.task['result']):
            record['name']=legal
        prior={'k':dict(title=self.fact['headline'],url=self.fact['url'])}
        self.assertEqual(self.check(),'identity')
        self.assertEqual(next(evidence(self.state,{'k':self.row},prior))[1],'retained')
        self.assertNotIn('registeredName',self.row)
        self.assertEqual(next(evidence(self.state,{'k':self.row,'j':dict(name=legal)},prior))[1],'identity')
        self.task['company']['identityCandidates']=['different']
        self.assertEqual(next(evidence(self.state,{'k':self.row},prior))[1],'identity')

    def test_primary_review_pending_keeps_only_bound_business(self):
        del self.row['classification']
        self.state['primaryReviewPending']=['k']
        self.assertEqual(self.check(),'pending')
        for status in ('verified','multi_business'):
            self.task['status']=self.task['result']['status']=status
            self.assertEqual(self.check(),'headline')
        self.task['company']['namesakes']=['other']
        self.assertEqual(self.check(),'pending')
        self.task['company'].pop('namesakes')
        self.fact.update(headline='',objects=['光学元件'])
        self.assertEqual(self.check(),'pending')

    def test_same_row_and_profile_with_rotated_investor_directory(self):
        def citation(i, row='111'):
            return dict(provider='pedaily',url=self.fact['url'],row=row,
                        source='https://m.pedaily.cn/vc/invest/v'+str(i))
        a=[citation(1),citation(2),citation(3,'222')]
        b=[citation(3,'222'),citation(1),citation(4)]
        self.row['profileEvidence']['proof']=a
        d=self.state['profileDecisions']['k']
        d['proof']=b
        self.assertEqual(self.check(),'headline')
        for change in [dict(row='333'),dict(url='https://m.pedaily.cn/vc/company/456.html'),
                       dict(provider='other'),dict(source='https://example.com/')]:
            d['proof']=b[:2]+[b[2]|change]
            self.assertEqual(self.check(),'identity')
        d['proof']=[citation(5,'222'),citation(1)]
        self.assertEqual(self.check(),'identity')


class HeldProducts(unittest.TestCase):
    def test_earlier_product_gap_does_not_cancel_independent_legal_headline(self):
        from company_enrichment import held_product_headline
        row=dict(name='示例',registeredName='示例科技有限公司',
                 classification=dict(status='identity_conflict',companyId='k',name='示例',
                                     reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。'))
        task=dict(status='multi_business',active=True,company=dict(name='示例',id='k',companyId='k'),
                  result=dict(status='multi_business',companyId='k'))
        sources={'https://m.pedaily.cn/vc/company/706042.html':('台式扫描电子显微镜制造商',[],'b'*64)}
        check=lambda:held_product_headline('k',row,task,sources)
        self.assertTrue(check())
        task['company']['registeredName']='另一公司'
        self.assertFalse(check())
        del task['company']['registeredName']
        row['classification']['diagnostics']=dict(counts=dict(ambiguousMatches=1))
        self.assertFalse(check())
        del row['classification']['diagnostics']
        row['classification']['reason']='主体重名'
        self.assertFalse(check())


class HeadlineContinuity(unittest.TestCase):
    def setUp(self):
        self.k='a'*24
        self.row={'name':'材料企业','registeredName':'示例新材料有限公司'}
        self.urls=['https://m.pedaily.cn/vc/company/123.html','https://pitchhub.36kr.com/project/5678']
        self.prior={'title':'PVP系列产品生产商','url':self.urls[0]}
        checks={url:dict(id=self.k,legal=self.row['registeredName'],
                         fact=dict(headline=title,url=url,row='1'*64,objects=[]))
                for url,title in zip(self.urls,[self.prior['title'],'药用辅料企业'])}
        self.state=dict(primaryReviewPending=[],companies={},issuerChecks={},profileChecks=checks,subsectorChecks={})

    def proposed(self,prior):
        return list(evidence(self.state,{self.k:self.row},{self.k:prior}))[0][1:]

    def test_retain_exact_prior_without_blending_sources(self):
        self.assertEqual(self.proposed(self.prior),('retained',dict(self.prior,hash='1'*64)))
        self.state['profileChecks']=dict(reversed(list(self.state['profileChecks'].items())))
        self.assertEqual(self.proposed(self.prior)[0],'retained')
        for prior in ({},dict(self.prior,url=self.urls[1]),dict(self.prior,title='旧版过时介绍')):
            self.assertEqual(self.proposed(prior),('conflict',None))

    def test_conflict_cannot_override_other_guards(self):
        self.row['namesakes']=['other']
        self.assertEqual(self.proposed(self.prior),('identity',None))
        self.row.pop('namesakes')
        self.state['primaryReviewPending']=[self.k]
        self.assertEqual(self.proposed(self.prior),('pending',None))
        self.state['primaryReviewPending']=[]
        self.state['profileChecks'][self.urls[0]]['legal']='非关联有限公司'
        self.assertNotEqual(self.proposed(self.prior)[1]['title'],self.prior['title'])

    def test_guarded_consistent_release_only(self):
        from company_enrichment import accepted_intros
        marker=dict(publicationGuard=1,run='11',companies=1)
        rows={self.k:[2,2,3]}
        data={'company-coverage.json':marker,'publication-coverage.json':dict(run='11',rows=rows),
              'company-overview-aa.json':{self.k:dict(intro=self.prior)}}
        self.assertEqual(accepted_intros([self.k],data.get),{self.k:self.prior})
        rows[self.k][-1]=0
        self.assertEqual(accepted_intros([self.k],data.get),{})
        marker['run']='12'
        with self.assertRaises(ValueError):accepted_intros([self.k],data.get)


class IssuerStatementTests(unittest.TestCase):
    def test_issuer_restore_is_bound_to_published_pair_after_failed_product_check(self):
        for args in [('67a80d9f6634c583190023bc', '继峰股份', 'auto-mobility', '整车与零部件', '汽车内饰件'),
                     ('4420fd1f8ad9879edd16d34c', 'ST葫芦娃', 'health', '药品与生物制品', '中成药'),
                     ('5b5fa9b765281b8feb87bdfe', '卓郎智能', 'industrial', '生产装备', '智能化纺织成套设备'),
                     ('64d87b29c52f38e9cded6905', '华达科技', 'auto-mobility', '整车与零部件', '乘用车车身零部件'),
                     ('6e96293f781973042b4141e0','宁水集团','industrial','生产装备','机械水表'),
                     ('d6fb894dd30f6ecaa31d036a','德宏股份','auto-mobility','整车与零部件','车用交流发电机'),
                     ('606948a0e51ebfa004554c3a','弘元绿能','industrial','生产装备','机床'),
                     ('b6274e8aaa512db8736d72c9','中持股份','energy-environment','','污水处理'),
                     ('6d32abe1caf7f5edadc8d6d5','银河微电','chips-computing','半导体','分立器件')]:
            with self.subTest(name=args[1]):
                self._check_retained_statement(*args)

    def _check_retained_statement(self, key, name, root, group, direction):
        from company_enrichment import issuer_reviews, ISSUER
        from profile_sources import identity
        from profile_business import objects
        legal,code,digest,line=issuer_reviews()[key]
        url=ISSUER.format(code)
        registry='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'
        prior=dict(title=line,url=url)
        common=dict(companyId=key,name=name,rootId=root)
        card=dict(common,status='queued',products=[])
        row=dict(name=common['name'],registeredName=legal,primaryId=common['rootId'],
                 nameSources=[registry+'?COMPANY_CODE='+code],classification=card,
                 subsector=dict(url=url,group=group,direction=direction))
        result=dict(common,status='identity_conflict',products=[],
                    reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                    diagnostics={'counts':{'ambiguousMatches':0,'matchedProducts':0}},
                    sourceAssessments=[dict(companyId=key,url=registry,kind='regulatory',sourceUrl=registry)])
        task=dict(active=True,status=result['status'],company=dict(common,id=key),result=result)
        fact=dict(url=url,hash=digest,terms=objects(line,True))
        issuer=dict(identity=identity(legal),code=code,fact=fact)
        def evaluate(prev=prior,company=row,scan=task,check=issuer,extra=None,isolated=False):
            state=dict(profileChecks={},subsectorChecks={},companies={key:scan},
                       issuerChecks={key:check},primaryReviewPending=[])
            state.update(extra or {})
            recheck=set()
            values=list(evidence(state,{key:company},{key:prev},recheck=recheck,
                                 isolated={key} if isolated else set()))
            return [obj for _,reason,obj in values if reason in ('headline','retained')],recheck
        self.assertEqual(evaluate(None),([], {key}))
        self.assertEqual(evaluate(),([dict(prior,hash=digest)], {key}))
        if name=='德宏股份':
            card403=dict(card,status='fetch_error',fetchErrors=[dict(url=registry,reason='source HTTP 403')],
                         diagnostics=dict(counts=dict(readablePages=0,boundPages=0,matchedProducts=0,ambiguousMatches=0)))
            self.assertEqual(evaluate(company=dict(row,classification=card403)),([dict(prior,hash=digest)],{key}))
            for change in (dict(evidence=[{}]),dict(sourceAssessments=[{}]),dict(fetchErrors=[]),dict(diagnostics={})):
                self.assertFalse(evaluate(company=dict(row,classification=card403|change))[0])
        if group:
            for changes in [dict(group='其他'),dict(direction='器件'),dict(direction=''),dict(url=url+'x')]:
                self.assertFalse(evaluate(company=dict(row,subsector=row['subsector']|changes))[0])
        for prev in [dict(prior,url=url+'x'),dict(prior,title=line+'扩产'),dict(prior,terms=['未审核'])]:
            self.assertFalse(evaluate(prev)[0])
        for changes in (dict(nameSources=[]),dict(registeredName='其他公司股份有限公司'),
                        dict(classification=dict(card,status='identity_conflict')),
                        dict(classification=dict(card,companyId='b'*24)),dict(identityCandidates=[key]),
                        dict(subsector=dict(url=url,direction='电力工程')),dict(name='他人')):
            self.assertFalse(evaluate(company=row|changes)[0])
        for changes in (dict(reason='主体冲突'),dict(products=[{}]),dict(companyId='c'*24),
                        dict(sourceAssessments=[]),dict(diagnostics={'counts':{'ambiguousMatches':1}})):
            self.assertFalse(evaluate(scan=dict(task,result=result|changes))[0])
        for changes in (dict(hash='1'*64),dict(url=url+'x'),dict(terms=['污水处理运营']),
                        dict(businessCandidate=line+'其他')):
            self.assertFalse(evaluate(check=dict(issuer,fact=fact|changes))[0])
        for changes in (dict(identity='d'*64),dict(code='600000')):
            self.assertFalse(evaluate(check=issuer|changes)[0])
        for extra in (dict(primaryReviewPending=[key]),dict(deferredPublication={key:{}})):
            self.assertFalse(evaluate(extra=extra)[0])
        self.assertFalse(evaluate(isolated=True)[0])
        self.assertFalse(evaluate(scan=dict(task,quarantinedClassifications=[key]))[0])

    def test_exact_issuer_statement_and_ambiguity_holds(self):
        import copy
        from company_enrichment import issuer_reviews, ISSUER
        from profile_sources import identity
        from profile_business import objects
        k,(legal,code,digest,text)=next(iter(issuer_reviews().items()))
        url=ISSUER.format(code)
        row=dict(name='受核验主体',registeredName=legal,subsector=dict(url=url))
        company=dict(companyId=k,id=k,registeredName=legal)
        task=dict(active=True,company=company,result=dict(companyId=k))
        fact=dict(url=url,hash=digest,terms=objects(text,True))
        check=dict(identity=identity(legal),code=code,fact=fact)
        s=dict(companies={k:task},profileChecks={},subsectorChecks={},primaryReviewPending=[],
               issuerChecks={k:check})
        def project(state,r=row):
            return list(evidence(state,{k:r},isolated=set()))
        self.assertEqual(project(s),[(k,'headline',dict(title=text,url=url,hash=digest))])
        for field,value in [('hash','0'*64),('terms',['电力巡检机器人']),('businessCandidate',text+'另有其他业务')]:
            changed=copy.deepcopy(s)
            changed['issuerChecks'][k]['fact'][field]=value
            self.assertEqual(project(changed)[0][1],'terms')
        for field,value in [('identityCandidates',[k]),('subsector',{}),
                            ('classification',{'status':'identity_conflict'})]:
            self.assertFalse(any(reason=='headline' for _,reason,_ in project(s,row|{field:value})))
        for field,value in [('deferredPublication',{k:{}}),('primaryReviewPending',[k])]:
            self.assertFalse(any(reason=='headline' for _,reason,_ in project(s|{field:value})))
        for field,value in [('quarantinedClassifications',[k]),('company',dict(company,id='b'*24))]:
            self.assertFalse(any(reason=='headline' for _,reason,_ in project(s|{'companies':{k:task|{field:value}}})))

    def test_issuer_field_requires_the_delimiter_and_rejects_other_sections(self):
        from business_queue import issuer_statement
        line='储能电池的研发、生产和销售'
        for tail in ('','。其他业务 ↑',' 已停止经营 ↑',' 主营业务:其他 ↑'):
            self.assertIsNone(issuer_statement({'text':'主营业务:'+line+tail}))
        self.assertEqual(issuer_statement({'text':'主营业务:'+line+' ↑'}),line)

class RetainSameLegalEntity(unittest.TestCase):
    def test_new_namesake_never_inherits_an_intro(self):
        import company_enrichment as ce
        key='d9a3671499c02c370ed519d7'
        name='卫蓝新能源'
        legal='北京卫蓝新能源科技股份有限公司'
        url='https://m.pedaily.cn/vc/company/32904.html'
        digest='8dc3f7757b3e3548dd8ed8a91537779005e7397fb149b70023cba92f77fe3d44'
        title='混合固液全固态锂电池制造商'
        terms=['混合固液电解质锂离子电池','全固态锂电池研发']
        fact=dict(brand=name,row=digest,provider='direct',url=url,source=url,headline=title,objects=terms)
        r=dict(name=name,registeredName=legal,namesakes=[['other','']],classification={'companyId':key})
        t=dict(active=True,company=dict(name=name,companyId=key),
               result={'reason':'已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。'})
        prior=dict(title=title,url=url,terms=terms)
        def check(row=r,old=prior):
            return ce.pinned_existing_intro(key,row,t,{url:(title,terms,digest)},
                    {'subsectorChecks':{url:dict(id=key,legal=legal,fact=fact)}},{key:old},set())
        self.assertEqual(check(),dict(prior,hash=digest))
        self.assertIsNone(check(old={}))
        self.assertIsNone(check(dict(r,registeredName='其他有限公司')))
        self.assertIsNone(check(dict(r,namesakes=[['other',legal]])))
        self.assertIsNone(check(old=dict(prior,title='更换原文')))
        fact['row']='a'*64
        self.assertIsNone(check())

class RetainPinnedIntro(unittest.TestCase):
    def test_only_exact_previous_terms_with_unchanged_owner(self):
        import company_enrichment as m
        k='1'*24
        c=dict(name='星蓝',companyId=k,id=k)
        r=dict(c,status='fetch_error')
        t=dict(company=c,result=r,status='fetch_error',active=True)
        row=dict(c,registeredName='北京星蓝科技有限公司',classification=r)
        intro=dict(url='https://example.org/',terms=['设备'])
        h='f'*64
        pin=m.sha256(m.json.dumps([k,c['name'],row['registeredName'],intro,h],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        def run(old=intro,digest=h,subject=row):
            return m.retained_scan_intro(k,subject,t,{intro['url']:(None,['设备'],digest)},{k:old},set())
        with unittest.mock.patch.dict(m._RECHECK_INTROS,{k:pin}):
            self.assertEqual(run(),dict(intro,hash=h))
            self.assertFalse(run(old={}))
            self.assertFalse(run(old=dict(intro,terms=[])))
            self.assertFalse(run(digest='e'*64))
            self.assertFalse(run(subject=dict(row,registeredName='其他有限公司')))
            self.assertFalse(run(subject=dict(row,namesakes=['other'])))


class HeldIssuerTerms(unittest.TestCase):
    def test_exact_accepted_terms_only(self):
        from company_enrichment import retained_scan_intro
        self.check_held('1d053f26d9a3df638bcecf04','新莱应材','昆山新莱洁净应用材料股份有限公司',
                        '300260',['洁净不锈钢集成系统关键部件'],'1036e10e19c06b13b4be89737c1024d22be9f4075112daa09e61b247895c74ea')
        self.check_held('1716690ac447f1b61be4ca98','TCL中环','TCL中环新能源科技股份有限公司',
                        '002129',['半导体电子信息产业','半导体节能产业','新能源产业'],
                        'c664a886055a25be7ae0fb212510da4d90bb9b73fd6d77fc7caba9c2ec8016d6')

    def check_held(self,k,name,legal,code,terms,digest):
        from company_enrichment import retained_scan_intro, ISSUER
        intro=dict(terms=terms,url=ISSUER.format(code))
        co=dict(companyId=k,name=name)
        row=dict(name=name,registeredName=legal,classification=dict(co,status='fetch_error'))
        task=dict(active=True,company=dict(co,id=k),status='multi_business',
                  result=dict(co,status='multi_business',products=[{}]))
        def run(old=intro,fp=digest,subject=row,scan=task):
            return retained_scan_intro(k,subject,scan,{intro['url']:(None,intro['terms'],fp)},{k:old},set())
        self.assertEqual(run(),dict(intro,hash=digest))
        self.assertFalse(run(old=None))
        self.assertFalse(run(old=dict(intro,title='新增主营')))
        self.assertFalse(run(fp='a'*64))
        self.assertFalse(run(subject=dict(row,registeredName='其他股份有限公司')))
        self.assertFalse(run(scan=dict(task,quarantinedClassifications=['hold'])))

        row['classification']['status']='queued'
        self.assertFalse(run())
        held=dict(sourceField='lastVerified',fingerprint='cbdd309b350a0d32bb420f19c62a1d3f80bcc071f276fc61e6765b071f164fba')
        task['quarantinedClassifications']=[held]
        task['lastVerified']=task['result']
        if code=='002129':
            self.assertEqual(run(),dict(intro,hash=digest))
            self.assertFalse(run(old=None))
            self.assertFalse(run(fp='b'*64))
            self.assertFalse(run(scan=dict(task,profileHolds=['blocked'])))
        else:
            self.assertFalse(run())
        if code=='300260':
            held['fingerprint']='925bde4db572e56f2212fe680a184b2076148e4a951353df45bcfa80aa773a46'
            self.assertEqual(run(),dict(intro,hash=digest))
            self.assertFalse(run(old=None))
            self.assertFalse(run(scan=dict(task,profileHolds=['blocked'])))
        held['fingerprint']='0'*64
        self.assertFalse(run())

class ExchangeRetention(unittest.TestCase):
    def test_accepted_statement_survives_only_exact_exchange_read(self):
        key='a20226b087b43c863e328b4f'
        row={'classification': {'companyId': 'a20226b087b43c863e328b4f',
                            'diagnostics': {'counts': {'ambiguousMatches': 0,
                                                       'boundPages': 0,
                                                       'matchedProducts': 0,
                                                       'productStatements': 0,
                                                       'readablePages': 0,
                                                       'unmatchedStatements': 0}},
                            'fetchErrors': [{'reason': 'source connection failed: OSError',
                                             'url': 'https://www.szse.cn/market/product/stock/list/index.html'}],
                            'name': '尤夫股份',
                            'products': [],
                            'reason': '部分候选来源未能读取，产品证据待核。',
                            'rootId': 'materials',
                            'status': 'fetch_error'},
         'name': '尤夫股份',
         'nameSources': ['https://www.szse.cn/market/product/stock/list/index.html'],
         'primaryId': 'materials',
         'registeredName': '浙江尤夫高新纤维股份有限公司',
         'subsector': {'direction': '涤纶工业长丝',
                       'group': '基础材料与化工',
                       'url': 'https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpInfo/stockid/002427.phtml'}}
        task={'active': True,
         'company': {'companyId': 'a20226b087b43c863e328b4f',
                     'id': 'a20226b087b43c863e328b4f',
                     'name': '尤夫股份',
                     'rootId': 'materials'},
         'result': {'companyId': 'a20226b087b43c863e328b4f',
                    'diagnostics': {'counts': {'ambiguousMatches': 0,
                                               'boundPages': 0,
                                               'matchedProducts': 0,
                                               'productStatements': 0,
                                               'readablePages': 1,
                                               'unmatchedStatements': 0}},
                    'name': '尤夫股份',
                    'products': [],
                    'reason': '已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                    'rootId': 'materials',
                    'sourceAssessments': [{'companyId': 'a20226b087b43c863e328b4f',
                                           'kind': 'regulatory',
                                           'reason': '监管原文，需另行核对文件中的公司主体。',
                                           'sourceUrl': 'https://www.szse.cn/market/product/stock/list/index.html',
                                           'url': 'https://www.szse.cn/market/product/stock/list/index.html'}],
                    'status': 'identity_conflict'},
         'status': 'identity_conflict'}
        issuer={'code': '002427',
         'fact': {'hash': 'c80db6126f93cc293b7e1ad82fd97080c1e0173e12069f8dd72859b218435842',
                  'terms': ['涤纶工业长丝'],
                  'url': 'https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpInfo/stockid/002427.phtml'},
         'identity': 'f3f9e342b38045db1f99836e522e4944af16a4d421f1569ba13347f7cbcc4c6e',
         'next': '2027-01-15T04:31:28Z'}
        accepted={'title': '涤纶工业长丝的研发、生产和销售',
         'url': 'https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpInfo/stockid/002427.phtml'}
        def retained(previous,subject=row,check=issuer):
            state=dict(profileChecks={},subsectorChecks={},companies={key:task},
                       issuerChecks={key:check},primaryReviewPending=[])
            return [fact['title'] for _,reason,fact in evidence(state,{key:subject},{key:previous})
                    if reason=='retained']
        self.assertEqual(retained(accepted),[accepted['title']])
        self.assertFalse(retained(None))
        self.assertFalse(retained(dict(accepted,title='不同原文')))
        self.assertFalse(retained(accepted,dict(row,nameSources=[])))
        self.assertFalse(retained(accepted,check=dict(issuer,code='600001')))
        task['result']['sourceAssessments'][0]['kind']='third_party'
        self.assertFalse(retained(accepted))

class RegistryBusiness(unittest.TestCase):
    def test_regulatory_only_product_gap_requires_pinned_business_and_same_scan(self):
        import company_enrichment as m
        k=next(iter(m.registry_business()))
        legal,code,fp,line=m.issuer_reviews()[k]
        origin='https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml'
        if not code.startswith('6'):
            origin='https://www.szse.cn/market/product/stock/list/index.html'
        anchor=origin+'?COMPANY_CODE='+code if code.startswith('6') else origin
        co=dict(id=k,companyId=k,name='同一企业',rootId='materials')
        counts=dict(readablePages=1,matchedProducts=0,boundPages=0,ambiguousMatches=0)
        result=dict(co,status='identity_conflict',checkedAt='2026-12-19T00:00:00Z',inputFingerprint='1'*64,
                    diagnostics=dict(counts=counts),reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')
        page=dict(companyId=k,kind='regulatory',url=origin,sourceUrl=origin)
        task=dict(company=co,result=dict(result,sourceAssessments=[page]),status='identity_conflict')
        row=dict(name=co['name'],registeredName=legal,classification=result,nameSources=[anchor],primaryId='materials')
        def run(r=row,t=task):
            return m.registry_business_only(k,r,t,code)
        self.assertTrue(run())
        self.assertFalse(run(dict(row,nameSources=[])))
        for change in [dict(checkedAt='later'),dict(inputFingerprint='x'),dict(reason='主体不符'),dict(products=[{}])]:
            self.assertFalse(run(dict(row,classification=result|change)))
        for change in [dict(kind='third_party'),dict(companyId='other'),dict(ownerQuote='其他企业')]:
            self.assertFalse(run(t=dict(task,result=dict(result,sourceAssessments=[page|change]))))

class BoundStatements(unittest.TestCase):
    def test_public_business_original_cannot_transfer_to_an_alias(self):
        import company_enrichment as m
        for k,item in m.public_statements().items():
            base=dict(companyId=k,name=item['name'],rootId='root')
            row=dict(name=item['name'],registeredName=item['legal'],classification=base,
                     nameSources=[item.get('anchor')],primaryId='root')
            task=dict(active=True,company=dict(base,id=k),result=base)
            if item.get('sectorPin'):
                self.assertIsNone(m.bound_public_statement(k,row,task))
                continue
            proof=m.bound_public_statement(k,row,task)
            self.assertEqual(proof,{field:item[field] for field in ('url','hash','title')})
            self.assertNotIn('qcc.com',proof['url'])
            for mutation in (dict(registeredName='无关有限公司'),dict(redirect='other'),
                             dict(classification=base|dict(status='source_conflict')),
                             dict(classification=base|dict(companyId='other'))):
                self.assertIsNone(m.bound_public_statement(k,row|mutation,task))
            if item.get('anchor'):
                self.assertIsNone(m.bound_public_statement(k,row|dict(nameSources=[]),task))

class ExchangeOriginals(unittest.TestCase):
    def test_bound_exchange_field_rejects_changed_owner_and_duplicate_code(self):
        import company_enrichment as m
        from unittest.mock import patch
        k,item=next(iter(m.exchange_originals().items()))
        co=dict(id=k,name=item['name'],registeredName=item['legal'])
        task=dict(active=True,company=co)
        codes={k:item['code']}
        state=dict(sourceDirectory=dict(tickers=codes))
        with patch.object(m,'registry_business_only',return_value=True):
            self.assertEqual(m.exchange_original(k,co,task,state)['hash'],item['hash'])
            for field in ('name','registeredName','identityWarning','identityCandidates','redirect'):
                self.assertIsNone(m.exchange_original(k,co|{field:'other'},task,state))
            self.assertIsNone(m.exchange_original(k,co,task,state|dict(issuerChecks={k:{}})))
            codes['other']=item['code']
            self.assertIsNone(m.exchange_original(k,co,task,state))
        with patch.object(m,'registry_business_only',return_value=False):
            codes.pop('other')
            self.assertIsNone(m.exchange_original(k,co,task,state))

class ReviewedDirectoryTests(unittest.TestCase):
    def test_directory_scan_never_transfers_after_check_or_evidence_changes(self):
        import company_enrichment as m
        from unittest.mock import patch
        import json
        from hashlib import sha256
        k,item=next((k,d) for k,d in m.public_statements().items() if d.get('reviewInput'))
        source=dict(companyId=k,kind='unresolved',url=item['url'])
        digest=sha256(json.dumps([source],sort_keys=True).encode()).hexdigest()
        co=dict(id=k,companyId=k,name=item['name'],registeredName=item['legal'],rootId='root')
        result=dict(co,status='identity_conflict',reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。',
                    inputFingerprint=item['reviewInput'],checkedAt=item['reviewedAt'],sourceAssessments=[source])
        row=dict(co,primaryId='root',classification=result,nameSources=[item['url']])
        task=dict(company=co,result=result,status='identity_conflict',active=True)
        with patch.object(m,'public_statements',return_value={k:dict(item,checks=digest)}):
            self.assertTrue(m.bound_public_statement(k,row,task))
            for change in (dict(checkedAt='new'),dict(inputFingerprint='other'),dict(products=[{}]),
                           dict(sourceAssessments=[dict(source,ownerQuote='另一家企业')]),dict(reason='主体不符')):
                self.assertIsNone(m.bound_public_statement(k,row,dict(task,result=result|change)))
            self.assertIsNone(m.bound_public_statement(k,dict(row,nameSources=[]),task))

class CachedIssuerTest(unittest.TestCase):
    def test_ticker_revision_and_terms_are_jointly_required(self):
        import company_enrichment as m
        from hashlib import sha256
        k,e=next((k,v) for k,v in m.public_statements().items() if v.get('cachedTicker') and v['terms'])
        code=e['cachedTicker']
        co=dict(id=k,companyId=k,name=e['name'],rootId='root',registeredName=e['legal'])
        row=dict(co,primaryId='root',classification=co,nameSources=[e['anchor']])
        task=dict(active=True,result=co,company=co)
        fact={f:e[f] for f in ('terms','url','hash')}
        check=dict(code=code,identity=sha256(m.normalized_name(e['legal']).encode()).hexdigest(),fact=fact)
        state=dict(companies={k:task},sourceDirectory=dict(tickers={k:code}),issuerChecks={k:check})
        sources={e['url']:(None,e['terms'],e['hash'])}
        def verify():
            return m.cached_issuer_review(k,row,task,state,sources,e)
        self.assertTrue(verify())
        for change in (dict(hash='0'*64),dict(terms=[]),dict(url='https://other.example/')):
            check['fact']=fact|change
            self.assertIsNone(verify())
        check['fact']=fact
        sources['another']=sources[e['url']]
        self.assertIsNone(verify())
        sources.pop('another')
        state['sourceDirectory']['tickers']['other']=code
        self.assertIsNone(verify())

class RetainRegulatory(unittest.TestCase):
    def test_prior_text_is_required_and_product_conflict_stays(self):
        import company_enrichment as m
        from hashlib import sha256
        k='d830c1ae311471d73d72c329'
        e=m.public_statements()[k]
        code=e['cachedTicker']
        co=dict(id=k,companyId=k,name=e['name'],rootId='root',registeredName=e['legal'])
        base=e['anchor'].split('?')[0]
        page=dict(companyId=k,kind='regulatory',url=base,sourceUrl=base)
        counts=dict(ambiguousMatches=0,matchedProducts=0,boundPages=0,productStatements=0)
        public=dict(co,status='fetch_error',inputFingerprint='same',diagnostics=dict(counts=counts))
        result=dict(public,status='identity_conflict',sourceAssessments=[page],
                    reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')
        row=dict(co,primaryId='root',classification=public,nameSources=[e['anchor']])
        task=dict(active=True,result=result,company=co,status='identity_conflict')
        fact={f:e[f] for f in ('terms','url','hash')}
        check=dict(code=code,identity=sha256(m.normalized_name(e['legal']).encode()).hexdigest(),fact=fact)
        state=dict(companies={k:task},sourceDirectory=dict(tickers={k:code}),issuerChecks={k:check})
        sources={e['url']:(None,e['terms'],e['hash'])}
        old={k:dict(title=e['title'],url=e['url'])}
        todo=set()
        def check_old(prior=old):
            return m.retained_cached_exchange(k,row,task,state,sources,e,prior,todo)
        self.assertIsNone(check_old({}))
        self.assertEqual(todo,{k})
        self.assertEqual(check_old()['title'],e['title'])
        self.assertEqual(result['status'],'identity_conflict')
        self.assertIsNone(check_old({k:dict(old[k],title='其他')}))
        for change in [dict(products=['x']),dict(inputFingerprint='new'),
                       dict(sourceAssessments=[page,page]),dict(sourceAssessments=[page|dict(kind='third_party')])]:
            task['result']=result|change
            self.assertIsNone(check_old())
        task['result']=result
        state['sourceDirectory']['tickers']['other']=code
        self.assertIsNone(check_old())

class TestEmptyRetry(unittest.TestCase):
    def test_empty_retry_is_prior_only(self):
        import company_enrichment as m
        from unittest.mock import patch
        k='a'*24
        url='https://m.pedaily.cn/vc/company/218.html'
        co=dict(companyId=k,id=k,name='星蓝芯片',rootId='unknown')
        before=dict(co,status='fetch_error',inputFingerprint='c'*64,diagnostics=dict(counts=dict(ambiguousMatches=0)))
        row=dict(co,registeredName='宁波星蓝芯片科技有限公司',primaryId='unknown',classification=before)
        task=dict(company=co,active=True,status='evidence_gap',result=dict(before,status='evidence_gap'))
        text=dict(title='光通信芯片研发商',url=url)
        fact=dict(url=url,headline=text['title'],row='a'*64)
        state=dict(companies={k:task},primaryReviewPending=[k],issuerChecks={},subsectorChecks={},
                   profileChecks={url:dict(id=k,legal=row['registeredName'],fact=fact)})
        def check(old):
            return next(m.evidence(state,{k:row},{k:old}))[1]
        with patch.object(m,'reviewed_introduction',return_value=dict(text,hash=fact['row'])):
            self.assertEqual(check(text),'retained')
            for old in [{},dict(text,url='other'),dict(text,title='不同')]:
                self.assertEqual(check(old),'pending')
            task['result']['sourceAssessments']=[dict(kind='unresolved')]
            self.assertEqual(check(text),'pending')


class ResetRetention(unittest.TestCase):
    def test_requires_exact_prior_and_preserves_no_product_decision(self):
        import company_enrichment as m
        key='a'*24
        row=dict(name='issuer',registeredName='issuer legal',classification=dict(companyId=key))
        task=dict(status='queued',active=True,result=dict(status='queued'),company=dict(id=key))
        state=dict(primaryReviewPending=[])
        intro=dict(title='verified prior title',url='https://example.org/')
        digest='b'*64
        sources={intro['url']:(intro['title'],[],digest)}
        binding=m.reset_binding(key,row,task,state,sources,intro,digest)
        with unittest.mock.patch.object(m,'reset_reviews',return_value={key:dict(binding=binding,hash=digest)}):
            def replay(r=row,t=task,s=sources,p=intro):
                return m.retained_reset(key,r,t,state,s,{key:p},set())
            self.assertEqual(replay(),dict(intro,hash=digest))
            self.assertIsNone(replay(p=None))
            self.assertIsNone(replay(p=dict(intro,title='changed')))
            self.assertIsNone(replay(r=dict(row,registeredName='other')))
            self.assertIsNone(replay(t=dict(task,status='verified')))
            self.assertIsNone(replay(s={}))
            self.assertIsNone(replay(t=dict(task,profileHolds=['hold'])))
            self.assertEqual(task['status'],'queued')

class PairedHeadlines(unittest.TestCase):
    def test_two_exact_owner_records_or_no_review(self):
        import company_enrichment as m
        key='f'*24
        pe='https://m.pedaily.cn/vc/company/123.html'
        kr='https://pitchhub.36kr.com/project/1234567890123456'
        row={'nameSources':[pe,kr]}
        records={u:dict(url=u,source=u,brand='示例',headline=h,provider='direct',row='1'*64)
                 for u,h in [(pe,'养殖服务商'),(kr,'水产品品牌')]}
        state={'profileChecks':{u:dict(id=key,legal='示例有限公司',fact=f)for u,f in records.items()}}
        sources={u:(f['headline'],[],f['row'])for u,f in records.items()}
        entry=dict(name='示例',legal='示例有限公司',url=kr,title='水产品品牌',
                   hash=m.sha256('水产品品牌'.encode()).hexdigest(),
                   directoryPair=m.sha256(m.json.dumps(records,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
        def check(st=state,subject=row,src=sources,pin=entry):
            return m.reviewed_pair_matches(key,subject,st,src,pin)
        self.assertTrue(check())
        self.assertFalse(check(st={}))
        self.assertFalse(check(src={pe:sources[pe]}))
        self.assertFalse(check(subject=dict(nameSources=[kr])))
        self.assertFalse(check(pin=dict(entry,title='替代主业')))
        self.assertFalse(check(st=dict(state,subsectorChecks={pe:dict(state['profileChecks'][pe],id='other')})))
        records[pe]['row']='a'*64
        self.assertFalse(check())

class ExchangeListingRegression(unittest.TestCase):
    def test_listing_cannot_supply_or_replace_an_intro(self):
        import company_enrichment as m
        k='2eb0aebc816abf6962991a76'
        a=dict(companyId=k,name='海天瑞声')
        r=dict(a,status='identity_conflict',sourceAssessments=[dict(kind='regulatory')],
               reason='已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')
        task=dict(company=dict(a,id=k),status=r['status'],result=r,active=True)
        row=dict(name=a['name'],classification=r,registeredName='北京海天瑞声科技股份有限公司',
                 nameSources=['https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE=688787'])
        intro=dict(title='AI训练数据的研发设计、生产及销售业务',url=m.ISSUER.format('688787'))
        def check(old=intro,t=task,co=row,codes=None):
            state=dict(sourceDirectory=dict(tickers=codes or {k:'688787'}))
            return m.retained_listing(k,co,t,state,{k:old},set())
        self.assertEqual(check()['title'],intro['title'])
        self.assertFalse(check(None))
        self.assertFalse(check(dict(intro,title='替换')))
        self.assertFalse(check(t=dict(task,profileHolds=['hold'])))
        self.assertFalse(check(co=dict(row,namesakes=['other'])))
        self.assertFalse(check(codes={k:'688787','other':'688787'}))
        self.assertFalse(check(t=dict(task,result=dict(r,sourceAssessments=[dict(kind='third_party')]))))

class H14ProductScope(unittest.TestCase):
    def test_non_products(self):
        from profile_quality import risk
        for text in ('人形机器人商业落地先锋奖','FerrDB数据库实操','研发目标相对创新药更加明确',
                     'In the next few years, we’d like to build a code editor'):
            self.assertEqual(risk(dict(description=text)),'reference_not_product')
        self.assertFalse(risk(dict(productName='Mech-Hand',description='Mech-Hand灵巧手')))


class OriginalAfterIsolation(unittest.TestCase):
    def test_only_accepted_identical_titles_survive_rejected_scans(self):
        import company_enrichment as m
        for k in ('a200894486ac48abf8cb1663', '04e4e3c328ac9c4a67cfb7e6'):
            entry = m.public_statements()[k]
            old = {field: entry[field] for field in ('title', 'url')}
            identity = dict(companyId=k, name=entry['name'], rootId='health')
            public = dict(identity, status='queued', checkedAt='2026-12-29T10:11:40Z')
            row = dict(name=identity['name'], registeredName=entry['legal'], primaryId='health', classification=public)
            page = dict(companyId=k, kind='third_party', method='copyright', url='https://www.ueworld.com/')
            result = dict(identity, status='identity_conflict', sourceAssessments=[page])
            task = dict(active=True, company=dict(identity, id=k), result=result, status=result['status'])
            state = dict(companies={k: task}, profileChecks={}, subsectorChecks={}, issuerChecks={}, primaryReviewPending=[])
            if 'cachedTicker' in entry:
                code = entry['cachedTicker']
                page['url'] = 'https://www.xuerong.com/'
                row['nameSources'] = [entry['anchor']]
                state['sourceDirectory'] = dict(tickers={k: code})
                fact = dict(url=entry['url'], hash=entry['hash'], terms=entry['terms'])
                state['issuerChecks'][k] = dict(code=code, fact=fact,
                    identity=m.sha256(m.normalized_name(entry['legal']).encode()).hexdigest())
            def restored(prior=old):
                return [o for _, r, o in m.evidence(state, {k: row}, {k: prior}) if r == 'retained']
            pin = m.original_digest(k, entry, public, task)
            self.assertFalse(restored())
            with unittest.mock.patch.dict(m._ORIGINAL_REVIEWS, {k: pin}):
                needed = set()
                list(m.evidence(state, {k: row}, recheck=needed))
                self.assertEqual(needed, {k})
                self.assertEqual(restored(), [dict(old, hash=entry['hash'])])
                self.assertFalse(restored(None))
                for f in ('title', 'url'):
                    self.assertFalse(restored(dict(old, **{f: 'changed'})))
                for obj in (row, task, task['company'], public, result):
                    for field in ('identityCandidates', 'namesakes', 'legalCandidates', 'identityWarning', 'redirect'):
                        with unittest.mock.patch.dict(obj, {field: True}):
                            self.assertFalse(restored())
                for obj, change in [(page, dict(ownerQuote='other')), (public, dict(status='verified')),
                                    (task, dict(profileHolds=['hold'])), (row, dict(registeredName='other')),
                                    (entry, dict(hash='a'*64)), (state, dict(deferredPublication={k: {}}))]:
                    with unittest.mock.patch.dict(obj, change):
                        self.assertFalse(restored())
                if 'cachedTicker' in entry:
                    with unittest.mock.patch.dict(state['sourceDirectory']['tickers'], {'duplicate': code}):
                        self.assertFalse(restored())
                    with unittest.mock.patch.dict(fact, hash='b'*64):
                        self.assertFalse(restored())


class PreviouslyPublishedLegalTitle(unittest.TestCase):
    def test_empty_product_recheck_needs_exact_prior_and_unanimous_source(self):
        import company_enrichment as ce
        name='北京念念分享科技发展有限公司'
        url='https://m.pedaily.cn/vc/company/43192.html'
        title='高价值物品同城极速配送'
        company=dict(name=name,companyId='k',rootId='unknown')
        result=dict(company,status='evidence_gap',inputFingerprint='a'*64,
                    diagnostics=dict(counts=dict(ambiguousMatches=0)))
        row=dict(name=name,primaryId='unknown',classification=dict(result,status='fetch_error'))
        task=dict(active=True,status='evidence_gap',company=dict(company,id='k'),result=result)
        fact=dict(brand='念念分享',url=url,source=url,headline=title,row='b'*64,provider='direct')
        check=dict(id='k',legal=name,fact=fact)
        state=dict(companies={'k':task},profileChecks={url:check},subsectorChecks={},
                   issuerChecks={},primaryReviewPending=['k'])
        def status(label=title):
            prior={'k':dict(title=label,url=url)} if label else {}
            return list(ce.evidence(state,{'k':row},prior,isolated=set()))[0][1]
        self.assertEqual(status(),'retained')
        self.assertEqual(status(''),'pending')
        self.assertEqual(status('其他既有介绍'),'pending')
        state['subsectorChecks'][url]=dict(check,fact=dict(fact,row='c'*64))
        self.assertEqual(status(),'pending')
        state['subsectorChecks'].clear()
        state['deferredPublication']={'k':{}}
        self.assertEqual(status(),'pending')
