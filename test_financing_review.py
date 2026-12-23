import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from financing_review import OUT_OF_FINANCING, audit, money, nearby, project_reviews, signals
from record_identity import stable_id


class FinancingReviewTests(unittest.TestCase):
    def test_non_financing_scope_matches_browser_filters(self):
        from sector_atlas import eligible
        for stage in OUT_OF_FINANCING:
            self.assertFalse(eligible(stage), stage)
        self.assertTrue(eligible('B轮'))
        # These views also run standalone without the generated page shell.
        for view in ('answer-work', 'company-research', 'fa-match', 'fa-navigation',
                     'fa-projects', 'institution-portfolio', 'institution-views',
                     'investor-compare', 'investor-directory', 'master-detail', 'watch-reader'):
            code = Path(__file__).with_name(view+'.js').read_text()
            filters = re.findall(r"\[('[^'\n]+'(?:,\s*'[^'\n]+')+)\]", code)
            stages = [set(re.findall(r"'([^']+)'", v)) for v in filters if "'股权转让'" in v]
            self.assertTrue(stages, view)
            for values in stages:
                self.assertEqual(values, OUT_OF_FINANCING, view)

    def test_total_requires_all_subscribers_or_all_transferees(self):
        src = 'https://example.org/report'
        row = dict(event_id='x', company_id='c', date='2020-01-01', round='B轮',
                   amount='1万元', investors_json='[{"name":"甲"}]', sources_json='[]')
        pin = dict(id=stable_id('event','x'), signature=[row['date'],'B轮','1万元'], investors=['甲'])
        for stage,basis in [('B轮','认购金额'), ('股权转让','转让对价')]:
            paid = {k:dict(basis=basis, amountFen=500000, source=src) for k in '甲乙'}
            rule = dict(owner=stable_id('company','c'), reports=[pin], sources=[src], reason='核对',
                        fields=dict(round=stage), reconciledBasis=basis, verifiedInvestors=['甲','乙'],
                        allocations=paid, add=['乙'])
            self.assertEqual(project_reviews({'x':row}, [rule]), {})
            for bad in [dict(fields=dict(round=stage,amount='10000.01元')),
                        dict(fields=dict(round='持股披露')), dict(verifiedInvestors=['甲']),
                        dict(allocations={'甲':dict(paid['甲'], amountFen=1000000)}),
                        dict(allocations=dict(paid, 乙=dict(paid['乙'],amountIsApproximate=True))),
                        dict(allocations=dict(paid, 乙=dict(paid['乙'],basis='实际出资')))]:
                with self.assertRaises(ValueError):
                    project_reviews({'x':row}, [dict(rule,**bad)])

    def test_exact_prices_do_not_mix_units_or_currencies(self):
        self.assertEqual(money('2亿人民币'),money('20,000万元'))
        self.assertEqual(money('1,000万美元'),('USD',1000000000))
        self.assertNotEqual(money('1万美元'),money('1万人民币'))
        for label in ['数千万元','约1000万元','超1亿','1200万欧元','2000元（多轮）',None]:
            self.assertIsNone(money(label))

    def test_one_party_and_total_are_not_automatically_interchangeable(self):
        d = dict(stage='B轮', investors=['管理人','载体'],amount='100万元',
                 partyAllocations=[dict(amountFen=100000000,basis='实际出资')])
        self.assertIn('single_party_total',set(signals(d)))
        self.assertFalse(set(signals(dict(d,investors=['载体']))))
        self.assertFalse(set(signals(dict(d,amount='100万美元'))))
        d['partyAllocations'].append(dict(amountFen=2300,basis='认购金额'))
        self.assertIn('allocations_exceed_total',set(signals(d)))

    def test_mixed_rounds_and_conflicting_investors_are_leads_only(self):
        a=('a','甲','2022-01-01','A轮','一千万',['基金'],'c',True)
        b=('b','甲','2022-01-01','B轮','一千万',['基金'],'c',True)
        c=('c','甲','2022-01-01','A轮','未披露',['另一家'],'c',True)
        result=set(nearby([a,b,c]))
        self.assertIn(('round_conflict','a','b'),result)
        self.assertIn(('investor_conflict','a','c'),result)
        self.assertEqual(result,set(nearby([c,b,a])))

    def test_projection_rejects_drift_without_changing_input(self):
        rows={k:dict(event_id=k, company_id='c',date='2020-01-01',round='B轮',
                     amount='1亿元',investors_json='[{"name":"甲"}]',sources_json='[]') for k in 'ab'}
        pins=[dict(id=stable_id('event',k),signature=['2020-01-01','B轮','1亿元'],investors=['甲']) for k in 'ab']
        rule=dict(owner=stable_id('company','c'), reports=pins, reason='公告', sources=['https://example.com/a'],
                  fields=dict(round='股权转让'))
        for bad in [dict(amount='2亿元'),dict(company_id='different'),dict(investors_json='[]'),dict(round='A轮')]:
            candidate=dict(rows,b=dict(rows['b'],**bad))
            with self.assertRaises(ValueError):
                project_reviews(candidate,[rule])
            self.assertEqual(len(candidate),2)
        with self.assertRaises(ValueError):
            project_reviews(dict(rows),[rule,rule])
        with self.assertRaises(ValueError):
            project_reviews({'a':rows['a']},[rule])
        candidate=dict(rows)
        self.assertEqual(project_reviews(candidate,[rule]),{pins[1]['id']:pins[0]['id']})
        self.assertEqual(candidate['a']['observations'],list(rows.values()))
        self.assertEqual(rows['a']['round'],'B轮')

    def test_correct_misfiled_report_only_for_exact_issuer_pair(self):
        rows={k:dict(event_id=k,company_id=k,company_name='公司'+k,date='2020-01-01',
                     round='天使轮',amount='数千万元',investors_json='[{"name":"甲"}]',sources_json='[]')
              for k in 'ab'}
        pins=[dict(id=stable_id('event',k),signature=['2020-01-01','天使轮','数千万元'],investors=['甲']) for k in 'ab']
        pins[1]['misfiledOwner']=stable_id('company','b')
        rule=dict(owner=stable_id('company','a'),reports=pins,issuers=['公司a','公司b'],fields={},
                  sources=['https://a.org/report','https://b.org/notice'],reason='融资方与投资方')
        candidate=dict(rows)
        self.assertEqual(project_reviews(candidate,[rule]),{pins[1]['id']:pins[0]['id']})
        self.assertEqual(candidate['a']['identityDecision']['archiveOwners'],
                         {stable_id('event',k):stable_id('company',k) for k in 'ab'})
        self.assertNotIn('sharedBrand',candidate['a']['identityDecision'])
        for bad in [dict(issuers=['公司a','公司c']),dict(issuers=[]),dict(fields=dict(amount='1元')),
                    dict(sources=['https://a.org/a','https://a.org/b']),dict(reports=pins[::-1]),
                    dict(reports=[pins[0],dict(pins[1],misfiledOwner=rule['owner'])])]:
            with self.assertRaises(ValueError):
                project_reviews(dict(rows),[dict(rule,**bad)])
        for field,value in [('date','2020-01-03'),('amount','100万元'),('investors_json','[{"name":"乙"}]'),
                            ('investors_json','[{"name":"甲","amount":"2元"}]')]:
            changed=dict(rows,b=dict(rows['b'],**{field:value}))
            pin=dict(pins[1],signature=[changed['b'][k] for k in ('date','round','amount')],
                     investors=[p['name'] for p in json.loads(changed['b']['investors_json'])])
            with self.assertRaises(ValueError):
                project_reviews(changed,[dict(rule,reports=[pins[0],pin])])
            self.assertEqual(set(changed),set(rows))

    def test_primary_and_secondary_must_reconcile_in_fen_before_redirect(self):
        rows={k:dict(event_id=k,company_id='c',date='2020-01-01',round='C+轮',
                     amount='2.8亿元',investors_json='[{"name":"甲"}]',sources_json='[]') for k in 'ab'}
        pins=[dict(id=stable_id('event',k),signature=['2020-01-01','C+轮','2.8亿元'],investors=['甲']) for k in 'ab']
        src='https://issuer.org/report'
        price=dict(amountFen=8666666667,basis='认购金额',source=src)
        rule=dict(owner=stable_id('company','c'),reports=pins,fields=dict(amount='193,333,333.33元'),
                  secondaryFen=8666666667,allocations={'甲':price},verifiedInvestors=['甲'],
                  sources=[src,'https://issuer.org/notice'],reason='含老股')
        self.assertEqual(project_reviews(dict(rows),[rule]),{pins[1]['id']:pins[0]['id']})
        for bad in [dict(secondaryFen=8666666666),dict(secondaryFen=0),dict(sources=[src]),
                    dict(fields=dict(amount='193333333.33美元')),dict(fields=dict(amount='2.8亿元')),
                    dict(allocations={'甲':dict(price,basis='转让对价')}),
                    dict(allocations={'甲':dict(price,amountFen=19333333334)})]:
            candidate=dict(rows)
            with self.assertRaises(ValueError):
                project_reviews(candidate,[dict(rule,**bad)])
            self.assertEqual(candidate,rows)

    def test_complete_subscriptions_require_matching_currency_basis_and_total(self):
        src='https://example.org/filing'
        row=dict(event_id='x',company_id='c',date='2022-02-01',round='增资',amount='1万元',
                 investors_json='[]',sources_json='[]')
        pin=dict(id=stable_id('event','x'),signature=[row['date'],row['round'],row['amount']],investors=[])
        paid={k:dict(basis='实际出资',amountFen=500000,source=src) for k in '甲乙'}
        rule=dict(owner=stable_id('company','c'),reports=[pin],fields={},sources=[src],reason='验资',
                  fullAllocation=True,add=list(paid),verifiedInvestors=list(paid),allocations=paid)
        self.assertEqual(project_reviews({'x':row},[rule]),{})
        for change in (dict(amountFen=500001),dict(amountIsApproximate=True),dict(basis='认购金额'),
                       dict(basis='转让对价'),dict(source='https://example.org/unknown')):
            with self.assertRaises(ValueError):
                project_reviews({'x':row},[dict(rule,allocations=dict(paid,甲=dict(paid['甲'],**change)))])
        for amount in ('1万美元','约1万元','2万元'):
            with self.assertRaises(ValueError):
                project_reviews({'x':row},[dict(rule,fields=dict(amount=amount))])

    def test_archive_resolution_preserves_earlier_participants_and_requires_exact_buyer_prices(self):
        src='https://example.org/transfer'
        old='https://example.org/archive'
        row=dict(event_id='x',company_id='c',date='2022-01-01',round='D轮',amount='1万元',
                 investors_json='[{"name":"甲"},{"name":"乙"}]',sources_json=json.dumps([old]))
        prior=dict(id='x',companyId='c',members=[],sources=[old],sourceGroup='机构投资事件原表股权转让列名',
                   participants={'甲':dict(name='甲',archiveProfile=True,source=old)},reason='列名')
        original=dict(row,observations=[row],identityDecision=prior)
        pin=dict(id=stable_id('event','x'),signature=[row['date'],row['round'],row['amount']],investors=['甲','乙'])
        rule=dict(owner=stable_id('company','c'),reports=[pin],fields=dict(round='股权转让',amount='1.0001万元'),
                  sources=[src],reason='公告',resolveTransfer=True,add=['丙'],verifiedInvestors=['丙'],
                  allocations={'丙':dict(amountFen=1000100,basis='转让对价',source=src)},evidenceOnly={'乙':'历史列名'})
        rows={'x':original}
        self.assertEqual(project_reviews(rows,[rule]),{})
        self.assertEqual(rows['x']['identityDecision']['participants'],prior['participants'])
        self.assertEqual(rows['x']['observations'],[row])
        for override in (dict(extendAllocation=True),dict(fields=dict(round='股权转让',amount='1万元')),
                         dict(evidenceOnly={'甲':'方向未披露'}),dict(add=[]),dict(verifiedInvestors=['乙','丙']),
                         dict(allocations={'丙':dict(rule['allocations']['丙'],basis='认购金额')})):
            with self.assertRaises(ValueError):
                project_reviews({'x':original},[dict(rule,**override)])
        for bad in ({},dict(prior,members=['y']),dict(prior,id='z'),dict(prior,fields={})):
            with self.assertRaises(ValueError):
                project_reviews({'x':dict(original,identityDecision=bad)},[rule])

    def test_publication_rejects_old_stock_as_new_funding(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            def save(stem,data):
                (root/(stem+'.json')).write_text(json.dumps(data))
            save('manifest',dict(years=['2024']))
            save('identity',dict(deal={}))
            row=['ab','甲',[],'2024-01-01','','B轮','100万元',['甲基金'],'','','','company.html?id=c']
            save('search-2024',[row])
            d=dict(key='ab',company='甲',day=row[3],stage=row[5],amount=row[6],investors=row[7],
                   parties=[['甲基金','x']],companyHref=row[11],
                   partyAllocations=[dict(basis='转让对价',amountFen=100000000)])
            save('deal-ab',{'ab':d})
            self.assertIn(('transfer_as_funding','ab'),audit(root,{})['errors'])
            for stage in OUT_OF_FINANCING:
                d['stage']=stage
                save('deal-ab',{'ab':d})
                self.assertIn(('wrong_scope','ab'),audit(root,{})['errors'])
            save('search-2024',[])
            self.assertFalse(audit(root,{})['errors'])
            self.assertEqual(audit(root,{})['indexed'],0)

    def test_reviewed_daily_disclosures_keep_their_original_scope(self):
        from issuer_review import reviews
        from sync_financing import daily_row
        root=Path(__file__).parent
        events={v['id']:v for v in json.loads((root/'ledger.json').read_bytes())['events']}
        rules=json.loads((root/'historical-financing/reviewed-identities.json').read_bytes())
        specs={s['reports'][0]['id']:s for s in rules['scopeReviews']}
        for flash,amount,count in [('90385','未单列',2),('90386','6亿元人民币',16),
                                   ('90387','2亿元人民币',3),('90388','数千万元',4),('90389','亿元级',12)]:
            raw=daily_row(events[flash])
            key=raw['event_id']
            event=stable_id('event',key)
            spec=specs[event]
            self.assertEqual(len(spec['reports']),1)
            active={key:raw}
            self.assertEqual(project_reviews(active,[spec]),{})
            self.assertEqual(active[key]['observations'],[raw])
            decision=active[key]['identityDecision']
            self.assertEqual(decision['fields'].get('amount',raw['amount']),amount)
            self.assertEqual(len(set(spec['verifiedInvestors'])),count)
            if flash=='90385':
                self.assertEqual(spec['verifiedInvestors'],['鲁信创投','福广鸿泽'])
            if flash in ('90386','90389'):
                group,=[g for g in reviews() if g['canonical']==spec['publishedOwner']]
                self.assertEqual(group['archives'][spec['owner']],[event])
                self.assertEqual(decision['archiveOwners'][event],spec['owner'])
            for diff in [dict(amount='新增披露'),dict(investors_json='[{"name":"另一机构"}]'),dict(company_id='other')]:
                with self.assertRaisesRegex(ValueError,'input changed'):
                    project_reviews({key:dict(raw,**diff)},[spec])
