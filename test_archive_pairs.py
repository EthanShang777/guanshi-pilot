import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from disclosure_linkage import candidates, check_archive_links, check_shared_indexes
from record_identity import reconcile_archives, reconcile_disclosures, review_allocations, shared_reports, stable_id


class ArchivePairs(unittest.TestCase):
    def setUp(self):
        self.a, self.b = [stable_id('company',k) for k in ('a','b')]
        self.x, self.y = [stable_id('event',k) for k in ('x','y')]
        self.url = 'https://example.org/round'
        self.sig = ['2023-01-01','B轮','近亿元']
        self.rows = {e:dict(event_id=e,company_id=c,company_name='甲乙',
                            date=self.sig[0],round=self.sig[1],amount=self.sig[2],
                            investors_json='[{"name":"甲基金"}]', sources_json='[]')
                     for e,c in zip('xy','ab')}
        self.pair = dict(primary=self.x,other=self.y,signature=self.sig,otherSignature=self.sig,
                         owners=[self.a,self.b],reason='同轮',reviewSources=[self.url],
                         participantCounts=[1,1],investorCount=1)
        self.group = dict(canonical=self.a,archives={self.a:self.x,self.b:self.y},
                          name='甲乙',reviewedPairs=True,sources=[self.url],matchingRecords=[self.pair])
        self.row = [self.x,'甲乙',[],self.sig[0],'',*self.sig[1:],['甲基金'],'','','','company.html?id='+self.a]

    def test_separate_issuer_reports_require_reviewed_actors_and_independent_evidence(self):
        sources=[self.url, 'https://press.example.net/notice']
        proof=dict(issuers=['甲乙','甲乙科技'],sources=sources,contextOnly={'乙方':'财务顾问'})
        a=['2023-01-01','战略融资','3000万元']
        b=['2023-01-05','A轮','3000万元']
        pair=dict(self.pair,brand='甲乙',signature=a,otherSignature=b,dateEvidence=self.url,
                  roleEvidence=proof,reviewSources=sources,reportedInvestors=[['甲基金'],['甲基金','乙方']],
                  reviewedInvestors=['甲基金'],participantCounts=[1,2])
        rows={'x':dict(self.rows['x'],round=a[1],amount=a[2]),
              'y':dict(self.rows['y'],round=b[1],amount=b[2],date=b[0],company_name='甲乙科技',
                       investors_json='[{"name":"甲基金"},{"name":"乙方"}]')}
        result=dict(rows)
        self.assertEqual(shared_reports(result,[pair]),{self.y:self.x})
        self.assertEqual(result['x']['identityDecision']['contextOnly'],proof['contextOnly'])
        self.assertEqual(result['x']['observations'],list(rows.values()))
        for override in (dict(issuers=proof['issuers'][::-1]),dict(sources=sources[:1]),
                         dict(contextOnly={'甲基金':'股东'}),dict(contextOnly={})):
            with self.assertRaises(ValueError):
                shared_reports(dict(rows),[dict(pair,roleEvidence=dict(proof,**override))])
        for d,amt in [('2023-01-09',b[2]),(b[0],'3000万美元'),(b[0],'约3000万元')]:
            with self.assertRaises(ValueError):
                shared_reports(dict(rows,y=dict(rows['y'],date=d,amount=amt)),
                               [dict(pair,otherSignature=[d,b[1],amt],amountEvidence=self.url)])
        with self.assertRaises(ValueError):
            shared_reports(dict(rows,y=dict(rows['y'],investors_json='[{"name":"甲基金"},{"name":"乙方","amount":"1万元"}]')),[pair])

    def test_different_round_labels_require_common_original_and_exact_transaction(self):
        a = [self.sig[0], '战略投资', '5,000万元']
        b = [a[0], '天使轮', '5000万人民币']
        pair = dict(self.pair,brand='甲乙',signature=a,otherSignature=b,roundEvidence=self.url,
                    amountEvidence=self.url,reportedInvestors=[['甲基金'],['甲基金']],
                    reviewedInvestors=['甲基金'])
        rows = {k:dict(self.rows[k],round=s[1],amount=s[2],sources_json=json.dumps([self.url]))
                for k,s in zip('xy',(a,b))}
        self.assertEqual(shared_reports(dict(rows),[pair]),{self.y:self.x})
        for field,bad in [(0,'2023-01-02'),(2,'5000万美元'),(2,'约5000万元')]:
            changed = b.copy()
            changed[field] = bad
            trial = dict(rows,y=dict(rows['y'],date=changed[0],amount=changed[2]))
            with self.assertRaises(ValueError):
                shared_reports(trial,[dict(pair,otherSignature=changed,dateEvidence=self.url)])
        with self.assertRaises(ValueError):
            shared_reports(dict(rows,y=dict(rows['y'],sources_json='[]')),[pair])
        with self.assertRaises(ValueError):
            shared_reports(dict(rows),[dict(pair,roundEvidence=None)])

    def test_round_scoped_investor_is_not_an_alias(self):
        urls = [self.url, 'https://press.example.org/news']
        correction = dict(reported='甲基金', verified='乙基金', sources=urls)
        pair = dict(self.pair,brand='甲乙',reportedInvestors=[['甲基金'],['甲基金']],
                    reviewedInvestors=['乙基金'],reviewSources=urls,investorCorrection=correction)
        rows = dict(self.rows)
        shared_reports(rows,[pair])
        decision = rows['x']['identityDecision']
        self.assertEqual(decision['investorCorrection'],correction)
        self.assertFalse(decision['participantAliases'])
        self.assertEqual(rows['x']['observations'],list(self.rows.values()))
        for edits in (dict(reported='别家'),dict(sources=[self.url]),dict(verified='甲基金')):
            with self.assertRaises(ValueError):
                shared_reports(dict(self.rows),[dict(pair,investorCorrection=dict(correction,**edits))])

    def test_single_party_prices_remain_separate_from_round_amounts(self):
        def spec(event,owner,name,basis,fen):
            return dict(event=event,owner=owner,signature=self.sig,investor=name,
                        reportedInvestors=['甲基金'],reason='两项独立协议',
                        corroboration='https://issuer.example.org/statement',
                        contribution=dict(amountFen=fen,basis=basis,source=self.url))
        sale = spec(self.x,self.a,'甲基金','转让对价',1251)
        issue = spec(self.y,self.b,'乙基金','认购金额',8749)
        rows = dict(self.rows)
        review_allocations(rows,[sale,issue])
        for key,rule in [('x',sale),('y',issue)]:
            self.assertEqual(rows[key]['observations'],[self.rows[key]])
            self.assertEqual(rows[key]['identityDecision']['allocation'],{rule['investor']:rule['contribution']})
        self.assertEqual(rows['x']['identityDecision']['fields'],dict(round='股权转让',amount='未披露'))
        self.assertNotIn('additionalParticipants',rows['x']['identityDecision'])
        self.assertEqual(rows['y']['identityDecision']['fields'],dict(amount='未披露'))
        self.assertEqual(rows['y']['identityDecision']['additionalParticipants'],[dict(name='乙基金',source=self.url)])
        for edits in (dict(owner=self.a),dict(signature=['','','']),dict(reportedInvestors=['乙基金']),
                      dict(corroboration=self.url),dict(contribution=dict(issue['contribution'],amountFen=1.2))):
            rows = dict(self.rows)
            with self.assertRaises(ValueError):
                review_allocations(rows,[sale,dict(issue,**edits)])
            self.assertEqual(rows,self.rows)

    def test_one_deal_keeps_independent_company_owners(self):
        pair = dict(self.pair,brand='甲乙',reportedInvestors=[['甲基金'],['甲基金','乙基金']],
                    reviewedInvestors=['甲基金','乙基金'],participantCounts=[1,2],investorCount=2)
        rows = dict(self.rows,y=dict(self.rows['y'],investors_json='[{"name":"甲基金"},{"name":"乙基金"}]'))
        active = dict(rows)
        active['z'] = dict(rows['y'], event_id='z')
        self.assertEqual(shared_reports(active,[pair]),{self.y:self.x})
        self.assertEqual(set(active),{'x','z'})
        self.assertEqual(active['z']['company_id'],'b')
        self.assertEqual(active['x']['observations'],list(rows.values()))
        reversed_rows = dict(reversed(list(rows.items())))
        shared_reports(reversed_rows,[pair])
        self.assertEqual(active['x'],reversed_rows['x'])
        for change in [dict(company_id='a'),dict(date='2023-01-02'),dict(round='B+轮'),
                       dict(investors_json='[{"name":"甲基金"},{"name":"丙基金"}]'),dict(amount='一亿元')]:
            trial = dict(rows,y=dict(rows['y'],**change))
            with self.assertRaises(ValueError):
                shared_reports(trial,[pair])
            self.assertEqual(set(trial),{'x','y'})
        with self.assertRaises(ValueError):
            shared_reports(dict(rows),[pair,pair])
        with self.assertRaises(ValueError):
            shared_reports({'x':rows['x']},[pair])

    def test_combined_amount_stays_in_original_report_only(self):
        active = dict(self.rows,x=dict(self.rows['x'],amount=''))
        pair = dict(self.pair,brand='甲乙',signature=[*self.sig[:2],''],
                    reportedInvestors=[['甲基金'],['甲基金']],reviewedInvestors=['甲基金'])
        with self.assertRaises(ValueError):
            shared_reports(active,[pair])
        shared_reports(active,[dict(pair,aggregateOnly=True)])
        self.assertEqual(active['x']['amount'],'')
        self.assertEqual(active['x']['observations'][1]['amount'],self.sig[2])

    def test_two_company_views_but_one_sector_total(self):
        self.pair['reportedInvestors'] = [['甲基金'],['甲基金']]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            row = [self.x,'甲乙',*self.sig,'',[],[],self.a]
            sector = root/'industry-current-events-ai.json'
            sector.write_text(json.dumps([row]))
            for key in [self.a,self.b]:
                overview = root/f'company-overview-{key[:2]}.json'
                overview.write_text(json.dumps({key:dict(events=[self.x])}))
            check_shared_indexes(root,[self.pair])
            sector.write_text(json.dumps([row, row]))
            with self.assertRaisesRegex(ValueError,'Duplicate shared'):
                check_shared_indexes(root,[self.pair])
            sector.write_text(json.dumps([row]))
            overview.write_text(json.dumps({self.b:dict(events=[self.y])}))
            with self.assertRaisesRegex(ValueError,'Missing shared'):
                check_shared_indexes(root,[self.pair])

    def test_different_dates_and_amounts_require_pinned_evidence(self):
        rows = dict(self.rows,y=dict(self.rows['y'],date='2023-01-02',amount='未披露'))
        pair = dict(self.pair,brand='甲乙',otherSignature=['2023-01-02','B轮','未披露'],
                    reportedInvestors=[['甲基金'],['甲基金']],reviewedInvestors=['甲基金'],
                    dateEvidence=self.url,amountEvidence=self.url)
        for change in (dict(dateEvidence=''),dict(amountEvidence='https://example.org/other')):
            with self.assertRaises(ValueError):
                shared_reports(dict(rows),[dict(pair,**change)])
        self.assertEqual(shared_reports(rows,[pair]),{self.y:self.x})
        self.assertEqual(rows['x']['amount'],'近亿元')
        self.assertEqual(rows['x']['observations'][1]['date'],'2023-01-02')

    def test_investor_disclosure_does_not_add_to_round_total(self):
        row = dict(self.rows['x'],event_id='z',date='2023-02-01',round='战略融资',amount='1000万元')
        key = stable_id('event','z')
        extra = dict(id=key,owner=self.a,signature=[row['date'],row['round'],row['amount']],evidence=self.url)
        pair = dict(self.pair,brand='甲乙',reportedInvestors=[['甲基金']]*3,
                    reviewedInvestors=['甲基金'],participantCounts=[1,1,1],additionalReports=[extra])
        rows = dict(self.rows,z=row)
        for change in [dict(owner=self.b),dict(evidence=''),dict(signature=self.sig)]:
            with self.assertRaises(ValueError):
                shared_reports(rows,[dict(pair,additionalReports=[dict(extra,**change)])])
            self.assertEqual(len(rows),3)
        self.assertEqual(shared_reports(rows,[pair]),{self.y:self.x,key:self.x})
        self.assertEqual(rows['x']['amount'],'近亿元')
        self.assertEqual([r['event_id'] for r in rows['x']['observations']],['x','y','z'])

    def test_extension_keeps_prior_originals_and_rejects_changed_archive(self):
        active,_ = reconcile_archives(self.rows,[self.group])
        reconcile_disclosures(active,[self.group])
        active['z'] = dict(self.rows['x'],event_id='z',company_id='c')
        z,c = stable_id('event','z'),stable_id('company','c')
        prior = dict(id=self.y,originalOwner=self.a,owner=self.b,signature=self.sig)
        pair = dict(self.pair,brand='甲乙',other=z,owners=[self.a,c],reportedInvestors=[['甲基金']]*3,
                    reviewedInvestors=['甲基金'],participantCounts=[1,1,1],priorReport=prior)
        # The archived owner of y differs from the live owner of the primary.
        with self.assertRaises(ValueError):
            shared_reports(active,[pair])
        self.assertEqual(len(active),2)
        # Use the real ownership order for a primary from a retired archive.
        active,_ = reconcile_archives(self.rows,[dict(self.group,canonical=self.b)])
        reconcile_disclosures(active,[dict(self.group,canonical=self.b)])
        active['z'] = dict(self.rows['x'],event_id='z',company_id='c')
        self.assertEqual(shared_reports(active,[dict(pair,owners=[self.b,c])]),{z:self.x})
        self.assertEqual(active['x']['company_id'],'b')
        self.assertEqual([r['event_id'] for r in active['x']['observations']],['x','z','y'])

    def test_same_day_single_investor_requires_stage_and_is_only_a_candidate(self):
        other = list(self.row)
        other[0],other[7],other[11] = self.y,['甲 基金'],'company.html?id='+self.b
        self.assertEqual(candidates([other,self.row])[0]['shared'],1)
        for i,value in [(3,'2023-01-02'),(5,''),(5,'A轮'),(7,['未披露']),(11,self.row[11])]:
            changed = list(other)
            changed[i] = value
            self.assertFalse(candidates([self.row,changed]))
        self.assertEqual(reconcile_archives(self.rows,[]),(self.rows,{}))

    def test_premerge_owner_and_sources_checked_independently_of_anchor(self):
        for change in [dict(owners=[self.b,self.a]),dict(reviewSources=['https://example.org/other']),
                       dict(participants={'甲基金':dict(name='甲基金',source='unreviewed',role='财务顾问')})]:
            group = dict(self.group,matchingRecords=[dict(self.pair,**change)])
            with self.assertRaises(ValueError):
                reconcile_archives(self.rows,[group])

    def test_drift_blocks_even_when_review_artifact_enabled(self):
        active,links = reconcile_archives(self.rows,[self.group])
        for change in [dict(amount='亿元'),dict(round='A轮'),dict(investors_json='[]')]:
            rows = dict(active,y=dict(active['y'],**change))
            with self.assertRaises(ValueError):
                reconcile_disclosures(rows,[self.group],review=[])
            self.assertEqual(len(rows),2)
        self.assertEqual(links,{self.b:self.a})
        self.assertEqual(reconcile_disclosures(active,[self.group]),{self.y:self.x})
        self.assertEqual(active['x']['identityDecision']['archiveOwners'],{self.x:self.a,self.y:self.b})
        self.assertEqual(self.rows['y']['company_id'],'b')

    def test_same_archive_requires_exact_owner_date_and_original_source(self):
        # A previous normalization already resolved both reports to a.
        other = dict(self.rows['y'],company_id='a',sources_json=json.dumps([self.url]),amount='')
        rows = dict(self.rows,y=other,z=dict(self.rows['y'],event_id='z'))
        pair = dict(self.pair,owners=[self.a,self.a],sameArchive=True,otherSource=self.url,
                    otherSignature=[*self.sig[:2],''])
        group = dict(self.group,archives={self.a:self.x,self.b:stable_id('event','z')},
                     matchingRecords=[pair])
        active,_ = reconcile_archives(rows,[group])
        self.assertEqual(reconcile_disclosures(active,[group]),{self.y:self.x})
        self.assertIn('z',active)
        for change in [dict(sameArchive=False),dict(otherSource=''),
                       dict(otherSignature=['2023-01-02','B轮',''])]:
            with self.assertRaises(ValueError):
                reconcile_archives(rows,[dict(group,matchingRecords=[dict(pair,**change)])])
        with self.assertRaises(ValueError):
            reconcile_archives(dict(rows,y=dict(other,company_id='b')),[group])
        with self.assertRaises(ValueError):
            reconcile_disclosures(dict(rows,y=dict(other,sources_json='[]')),[group],review=[])

    def test_undated_member_must_keep_the_exact_article(self):
        pair = dict(self.pair,otherSignature=['',*self.sig[1:]],otherSource=self.url)
        group = dict(self.group,matchingRecords=[pair])
        active,_ = reconcile_archives(self.rows,[group])
        other = dict(active['y'],date='',sources_json=json.dumps([self.url]))
        for change in [dict(sources_json='[]'),dict(date='2023-02-01'),dict(amount='过亿元')]:
            with self.assertRaises(ValueError):
                reconcile_disclosures(dict(active,y=dict(other,**change)),[group],review=[])
        active['y'] = other
        self.assertEqual(reconcile_disclosures(active,[group]),{self.y:self.x})
        self.assertEqual(active['x']['observations'][1]['date'],'')

    def test_issuer_proof_is_a_separate_round_with_local_spelling_review(self):
        seed = dict(self.rows['y'],event_id='seed',round='种子轮',
                    sources_json=json.dumps([self.url]),
                    investors_json=json.dumps([{'name':'FundA'},{'name':'Fund A'}]))
        rows = dict(self.rows,seed=seed)
        proof = dict(id=stable_id('event','seed'),owner=self.b,signature=[seed['date'],'种子轮'],
                     source=self.url,participantAliases={'FundA':'Fund A'})
        group = dict(self.group,issuerEvent=proof)
        active,_ = reconcile_archives(rows,[group])
        reconcile_disclosures(active,[group])
        self.assertEqual(set(active),{'seed','x'})
        self.assertEqual(active['seed']['archiveParticipantAliases'],proof['participantAliases'])
        self.assertNotIn('archiveParticipantAliases',active['x'])
        self.assertNotIn('archiveParticipantAliases',seed)
        for change in [dict(owner=self.a),dict(signature=[seed['date'],'B轮']),
                       dict(participantAliases={'FundA':'Fund B'})]:
            with self.assertRaises(ValueError):
                reconcile_archives(rows,[dict(group,issuerEvent=dict(proof,**change))])
        with self.assertRaises(ValueError):
            reconcile_archives(dict(rows,seed=dict(seed,sources_json='[]')),[group])

    def test_current_product_does_not_rewrite_dated_activity(self):
        from industry_disclosures import company_direction, event_direction
        issuer = '9f8612874c151b96e07f8385'
        label = '企业工作流 AI'
        self.assertEqual(company_direction(issuer,label),'大语言模型')
        self.assertEqual(company_direction(issuer,'新方向'),'新方向')
        self.assertEqual(company_direction(self.a,label),label)
        self.assertEqual(event_direction('71ac6779360a11884075aab8',label),label)

    def test_final_gate_rejects_lost_backlink_or_duplicate_search_row(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            def save(stem,value):
                (root/(stem+'.json')).write_text(json.dumps(value))
            def save_record(kind,key,obj):
                save(kind+'-'+key[:2],{key:obj})
            a,b,x,y = self.a,self.b,self.x,self.y
            save('identity',dict(company={b:a},deal={y:x}))
            save('manifest',dict(years=['2023']))
            save('search-2023',[self.row])
            href = 'deal.html?id='+x
            parties = [['甲基金','institution.html?id=ab']]
            save_record('company',a,dict(name='甲乙',events=[[href,*self.sig,parties,[self.url]]]))
            save_record('company',b,dict(redirect=a))
            save_record('deal',y,dict(redirect=x))
            original = dict(zip(('date','round','amount'),self.sig))
            save_record('deal',x,dict(href=href,company='甲乙',companyHref=self.row[11],
                        day=self.sig[0],stage=self.sig[1],amount=self.sig[2],parties=parties,
                        investors=self.row[7],sources=[self.url],observations=[
                            dict(id=x,companyId=a,raw=original),dict(id=y,companyId=b,raw=original)]))
            save_record('institution','ab',dict(events=[[href,'甲乙',*self.sig,'','',self.row[11]]]))
            self.assertEqual(check_archive_links(root,[self.group]),1)
            wrong = dict(self.pair,reviewedInvestors=['乙基金'])
            with self.assertRaisesRegex(ValueError,'Changed investors'):
                check_archive_links(root,[dict(self.group,matchingRecords=[wrong])])
            # A review may fill both blank reports from the linked article.
            # Keep the archival values blank and require every view to agree.
            old_signature = [*self.sig[:2],'']
            corrected = dict(self.pair,signature=old_signature,otherSignature=old_signature,
                             reviewedAmount=dict(value=self.sig[2],source=self.url))
            group = dict(self.group,matchingRecords=[corrected])
            with self.assertRaisesRegex(ValueError,'original disclosure'):
                check_archive_links(root,[group])
            path = root / ('deal-'+x[:2]+'.json')
            data = json.loads(path.read_text())
            for obs in data[x]['observations']:
                obs['raw']['amount'] = ''
            path.write_text(json.dumps(data))
            self.assertEqual(check_archive_links(root,[group]),1)
            corrected['reviewedAmount']['source'] = 'https://example.org/wrong'
            with self.assertRaisesRegex(ValueError,'amount source'):
                check_archive_links(root,[group])
            for obs in data[x]['observations']:
                obs['raw']['amount'] = self.sig[2]
            path.write_text(json.dumps(data))
            save_record('institution','ab',dict(events=[]))
            with self.assertRaisesRegex(ValueError,'backlink'):
                check_archive_links(root,[self.group])
            save('search-2023',[self.row,self.row])
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                check_archive_links(root,[self.group])
