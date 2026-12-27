import json
from pathlib import Path
import unittest
from snapshot_readonly import only_select,verify_facts
from research_projection import load_projection
from record_identity import stable_id


class SnapshotReadOnly(unittest.TestCase):
    def test_mutation_blocked(self):
        only_select('SELECT * FROM financing_events WHERE event_id > ?')
        for sql in ('CREATE INDEX x ON t(a)', 'UPDATE a SET b=1', 'SELECT 1; DELETE FROM t',
                    'REPLACE INTO t VALUES(1)', 'INSERT INTO t VALUES(1)'):
            with self.assertRaises(ValueError):
                only_select(sql)

    def test_missing_facts_blocked(self):
        verify_facts([('k','live')],[('k','live')])
        for rows in ([],[('k','something else')]):
            with self.assertRaises(ValueError):
                verify_facts(rows,[('k','live')])

    def test_standalone_research_survives_legal_name_candidate(self):
        name='睿尔曼 / RealMan'
        legal='77ca6ec4c73057ab182eaa0a'
        companies={legal:dict(name='睿尔曼智能科技（北京）股份有限公司',events=[])}
        archive,review=load_projection(companies,{},lambda kind,n:n,stable_id)
        item=next(r for r in review['items'] if r['name']==name)
        old=stable_id('research-company',name)
        self.assertEqual(item['companyId'],old)
        self.assertEqual(item['candidates'],[legal])
        self.assertTrue(archive[old]['documents'])
        self.assertNotIn(legal,archive)
        self.assertNotIn(old,review['redirects'])
        for n,k in json.loads(Path('research-projection-review.json').read_bytes())['independent'].items():
            self.assertEqual(stable_id('research-company',n),k)
            self.assertIn(k,archive)

    def test_page_mode_cannot_sync(self):
        y=Path('.github/workflows/daily.yml').read_text()
        step=y.split('- name: Sync reviewed historical financing batches\n')[1].splitlines()[0]
        self.assertIn("inputs.resume_pages_run == ''", step)
        self.assertIn('python ledger_resume.py verify-synced',y)
        self.assertIn('python snapshot_readonly.py',y)

    def test_readonly_link_rebuild_cannot_mix_with_other_modes_or_run_on_stale_code(self):
        from snapshot_readonly import check_request
        inputs=dict(published_run='1234',synced_links_scope='a'*64,automatic_day='',
                    reconcile_all=False,institution_assets_only=False,history_queue_check=False)
        env=dict(GITHUB_REF='refs/heads/main',GITHUB_RUN_ATTEMPT='1',
                 GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_SHA='b'*40)
        check_request(inputs,env,'b'*40)
        for field in ('history_queue_snapshot','issuer_batch_run','dots_comment_id','automatic_day',
                      'resume_ledger_run','resume_pages_run','classification_queue','reconcile_all',
                      'institution_assets_only','history_queue_check','unknown_option'):
            with self.subTest(field=field),self.assertRaises(ValueError):
                check_request(dict(inputs,**{field:'1'}),env,'b'*40)
        for change in (dict(synced_links_scope=''),dict(synced_links_scope='z'*64),
                       dict(published_run='0'),dict(published_run='')):
            with self.assertRaises(ValueError):
                check_request(dict(inputs,**change),env,'b'*40)
        for change in (dict(GITHUB_RUN_ATTEMPT='2'),dict(GITHUB_REF='refs/heads/test'),
                       dict(GITHUB_EVENT_NAME='push'),dict(GITHUB_SHA='c'*40)):
            with self.assertRaises(ValueError):
                check_request(inputs,dict(env,**change),'b'*40)

    def test_readonly_links_must_restore_the_same_live_receipt(self):
        from snapshot_readonly import check_baseline
        from unittest.mock import patch
        import os
        expected=dict(publicationGuard=1,run='3456',companies=4)
        with patch.dict(os.environ,PUBLISHED_RUN='3456',GITHUB_RUN_ID='1234'), \
                patch('snapshot_readonly.Path') as local_path, \
                patch('publication_guard.live',return_value=expected) as current:
            local_path.return_value.read_bytes.return_value=json.dumps(expected).encode()
            check_baseline()
            local_path.assert_called_once_with('public/records/company-coverage.json')
            current.return_value=dict(expected,run='9999')
            with self.assertRaises(ValueError):
                check_baseline()
            current.return_value=expected
            with patch.dict(os.environ,PUBLISHED_RUN='1234'),self.assertRaises(ValueError):
                check_baseline()

    def test_readonly_links_workflow_is_scoped_and_does_not_sync(self):
        flow=Path('.github/workflows/daily.yml').read_text()
        check=flow.index('s.require_refresh()')
        for action in ('python ledger_resume.py','python dots_intake.py apply','python sync_financing.py',
                       'python history_queue.py prepare'):
            self.assertLess(check,flow.index(action))
        for name in ('Sync changed disclosures to financing master','Sync reviewed historical financing batches'):
            self.assertIn("inputs.synced_links_scope == ''",flow.split('- name: '+name+'\n')[1].split('env:')[0])
        before=flow.index('python classification_scope.py before')
        after=flow.index('python classification_scope.py after')
        self.assertEqual(flow.count('inputs.classification_queue || inputs.synced_links_scope'),2)
        self.assertLess(before,flow.index('s.check_baseline()'))
        self.assertLess(flow.index('s.check_baseline()'),flow.index('REPLAY_ACCEPTED_PROFILES=true python snapshot_readonly.py'))
        self.assertLess(flow.index('REPLAY_ACCEPTED_PROFILES=true python snapshot_readonly.py'),after)
        self.assertLess(after,flow.index('verify_links(Path('))
        self.assertLess(flow.index('verify_links(Path('),flow.index('python3 publication_guard.py'))
        self.assertLess(flow.index('python3 publication_guard.py'),flow.index('uses: actions/upload-pages-artifact@'))

    def test_unpublished_history_stays_out_of_the_readonly_view(self):
        from snapshot_readonly import independent_rows,check_events
        rows=[dict(event_id=x) for x in ('prior','pending','added')]
        old,pending,added=[stable_id('event',r['event_id']) for r in rows]
        prior={old:('company',)}
        key='records/deal-'+pending[:2]+'.json:'+pending
        known='records/deal-'+old[:2]+'.json:'+old
        scope=dict(fingerprint='x',refs=[key,known])
        receipt=dict(scope=scope,records={key:None,known:'old hash'})
        actual=independent_rows(rows,prior,receipt,'x',{added})
        self.assertEqual(actual,[rows[0],rows[2]])
        self.assertEqual(len(rows),3)
        self.assertIsNone(receipt['records'][key])
        accepted=prior|{added:('company',)}
        check_events(prior,accepted,{added})
        for altered in (prior,accepted|{pending:('unexpected',)},accepted|{old:('changed',)},
                        {added:('company',)},accepted|{added:('redirect',old)}):
            with self.assertRaises(ValueError):
                check_events(prior,altered,{added})
        for source,base,stamp,approved in [(rows,prior,'y',{added}),(rows,prior,'x',{pending}),
                (rows,prior,'x',{old}),(rows[:2],prior,'x',{added}),
                (rows+rows,prior,'x',{added}),(rows,prior|{pending:('other',)},'x',{added})]:
            with self.assertRaises(ValueError):
                independent_rows(source,base,receipt,stamp,approved)

    def test_scoped_links_preserve_deals_and_redirects(self):
        from snapshot_readonly import event_inventory
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as name:
            base=Path(name)
            key='a'*24
            alias='b'*24
            (base/'manifest.json').write_text('{"events":1}')
            (base/'deal-aa.json').write_text(json.dumps({key:dict(key=key,companyHref='company.html?id='+'c'*24,
                day='2026-12-01',stage='Seed',amount='未披露',parties=[],sources=[])}))
            (base/'deal-bb.json').write_text(json.dumps({alias:dict(redirect=key)}))
            other='c'*24
            (base/'deal-cc.json').write_text(json.dumps({other:dict(key=other,companyHref='company.html?id='+'d'*24,
                day='2026-12-01',stage='股权转让',amount='未披露',parties=[],sources=[])}))
            inventory=event_inventory(base)
            self.assertEqual(inventory[alias],('redirect',key))
            self.assertEqual(set(inventory),{key,alias,other})
            (base/'manifest.json').write_text('{"events":2}')
            with self.assertRaises(ValueError):
                event_inventory(base)

    def test_only_queued_undisclosed_fund_references_are_isolated(self):
        from snapshot_readonly import check_fund_view
        base=dict(missingEventIds=['old','pending'],totalEvents=3,disclosedEvents=1,
                  cases=[dict(key='signed',amountFen=1500)],totalsFen={'cash':1500},lpStatus='reviewed')
        scoped=dict(base,missingEventIds=['old'],totalEvents=2)
        check_fund_view({'fund':base},{'fund':scoped},{'pending'})
        self.assertEqual(base['missingEventIds'],['old','pending'])
        for changed in ({}, {'fund':base}, {'fund':dict(scoped,totalEvents=3)},
                        {'fund':dict(scoped,missingEventIds=['pending'])},
                        {'fund':dict(scoped,totalsFen={'cash':0})},
                        {'fund':dict(scoped,cases=[dict(key='signed',amountFen=1)])},
                        {'fund':dict(scoped,lpStatus='changed')}):
            with self.assertRaises(ValueError):
                check_fund_view({'fund':base},changed,{'pending'})
        for invalid in (dict(base,missingEventIds=['old','old']),dict(base,totalEvents=4),
                        dict(base,cases=[dict(key='pending',amountFen=1500)])):
            with self.assertRaises(ValueError):
                check_fund_view({'fund':invalid},{'fund':scoped},{'pending'})
        with self.assertRaises(ValueError):
            check_fund_view({'fund':base},{'fund':scoped},{'other'})

    def test_entity_selection_is_independent_of_the_four_new_edges(self):
        from snapshot_readonly import keep_separate
        key='a'*24
        investor='b'*24
        eid='c'*24
        who='company.html?id='+key
        party='institution.html?id='+investor
        link='deal.html?id='+eid
        terms=['2026-11-01','A轮','未披露']
        fact=(who,*terms,(('fund',party),),('a','b'))
        prior={eid:fact}
        other={'d'*24:('different',*terms,(),())}
        old=dict(name='firm',primaryId='materials',events=[[link,*terms,[['fund',party]],['a','b'],'旧行业','']])
        changed=dict(old,events=[[link,*terms,[['fund',party]],['b','a'],'新标签','']])
        self.assertEqual(keep_separate('company',key,old,changed,prior,other),old)
        inst=dict(name='fund',events=[[link,'firm',*terms,'旧行业','',who,[]]])
        rebuilt=dict(inst,events=[[link,'firm',*terms,'新标签','',who,[]]])
        self.assertEqual(keep_separate('institution',investor,inst,rebuilt,prior,other),inst)
        for rejected in ({},dict(old,name='other'),dict(old,events=[]),dict(old,primaryId='unknown'),
                         dict(old,events=old['events']*2),dict(old,aliases=['another']),
                         dict(old,profileEvidence={'root':'other'}),dict(old,redirect=investor),
                         dict(old,events=[[link,*terms,[],['a','b'],'','']]),
                         dict(old,events=[[link,*terms,[['fund',party]],['b'],'','']])):
            with self.assertRaises(ValueError):
                keep_separate('company',key,old,rejected,prior,other)
        for typ,k,before,after in [('company',key,old,changed),('institution',investor,inst,rebuilt)]:
            with self.assertRaises(ValueError):
                keep_separate(typ,k,before,after,prior,{'new':fact})
        with self.assertRaises(ValueError):
            keep_separate('institution',investor,inst,dict(inst,fundCoverage={}),prior,other)

    def test_signed_frozen_entity_selection_cannot_modify_its_receipt(self):
        from snapshot_readonly import retain_independent_entities
        from history_queue import digest
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            temp=Path(d)
            original=temp/'prior-public-snapshot'
            out=temp/'candidate'
            name='records/company-aa.json'
            key='a'*24
            old=dict(name='one',events=[['deal.html?id=x','date','stage','amount',[],[],'prior','']])
            fresh=dict(old,events=[['deal.html?id=x','date','stage','amount',[],[],'rebuilt','']])
            prior=dict(x=('company.html?id='+key,'date','stage','amount',(),()))
            sig='e'*64
            ref=name+':'+key
            receipt=dict(scope=dict(fingerprint=sig,refs=[ref]),records={ref:digest(old)})
            marker=temp/'classification-scope.json'
            marker.write_text(json.dumps(receipt))
            for place,record in [(original,old),(out,fresh)]:
                (place/'records').mkdir(parents=True)
                (place/name).write_text(json.dumps({key:record,'other':dict(name='two')}))
            retain_independent_entities(out,temp,sig,prior,{})
            self.assertEqual(json.loads((out/name).read_bytes()),{key:old,'other':dict(name='two')})
            self.assertEqual(json.loads(marker.read_bytes()),receipt)
            (out/name).write_text(json.dumps({key:dict(fresh,name='wrong')}))
            with self.assertRaises(ValueError):
                retain_independent_entities(out,temp,sig,prior,{})
            self.assertEqual(json.loads((out/name).read_bytes())[key]['name'],'wrong')
            (original/name).write_text(json.dumps({key:fresh}))
            with self.assertRaises(ValueError):
                retain_independent_entities(out,temp,sig,prior,{})

    def test_only_one_exact_backlink_may_be_added_to_pinned_history(self):
        from unittest.mock import patch
        import reviewed_link_append as a
        from history_queue import digest
        prior=dict(name='善达投资', aliases=[],events=[['deal.html?id='+str(i),'old'] for i in range(40)])
        entry=dict(entry='001966',batches=[1966],version=a.VERSION)
        inactive={str(i) for i in range(100,119)}
        deal=dict(key=a.EVENT,href='deal.html?id='+a.EVENT,company='物科金硅',
                  companyHref='company.html?id='+a.COMPANY,day='2026-12-25',stage='B+轮',
                  amount='数亿元人民币',sector='材料与化工',sub='新材料',sectorBranches=[],
                  sources=sorted(a.SOURCES),parties=a.PARTIES)
        link=[deal[k] for k in ('href','company','day','stage','amount','sector','sub','companyHref','sectorBranches')]
        data=dict(prior,events=[link,*prior['events']])
        with patch.object(a,'BEFORE',digest(prior)):
            self.assertEqual(a.prove_append(prior,data,deal,deal,entry,inactive),prior)
            for wrong in [prior,dict(data,events=data['events'][:-1]),dict(data,aliases=['x']),
                          dict(data,events=[link]+data['events']),dict(data,events=[link,*prior['events'][::-1]])]:
                with self.assertRaises(ValueError):
                    a.prove_append(prior,wrong,deal,deal,entry,inactive)
            for change in (dict(parties=a.PARTIES[:1]),dict(sources=[]),dict(company='other'),
                           dict(companyHref='other'),dict(amount='unknown'),dict(key='pending')):
                fake=dict(deal,**change)
                with self.assertRaises(ValueError):
                    a.prove_append(prior,data,fake,fake,entry,inactive)
            with self.assertRaises(ValueError):
                a.prove_append(prior,data,deal,dict(deal,sub='other'),entry,inactive)
            with self.assertRaises(ValueError):
                a.prove_append(prior,data,deal,deal,dict(entry,version='new'),inactive)
            with self.assertRaises(ValueError):
                a.prove_append(prior,data,deal,deal,entry,(inactive-{'100'})|{a.EVENT})

    def test_prior_public_disclosures_must_be_preserved_in_both_directions(self):
        from snapshot_readonly import verify_disclosures
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            a,b=Path(folder)/'a', Path(folder)/'b'
            for root in (a,b):
                (root/'records').mkdir(parents=True)
                for kind in ('company','institution'):
                    (root/'records'/(kind+'-ab.json')).write_text(json.dumps({'ab':dict(portfolioDisclosures=[{'source':'published'}])}))
            verify_disclosures(a,b)
            for kind in ('company','institution'):
                target=b/'records'/(kind+'-ab.json')
                keep=target.read_bytes()
                target.write_text('{}')
                with self.assertRaises(ValueError):verify_disclosures(a,b)
                target.write_bytes(keep)

    def test_only_duplicate_verified_holding_url_retains_the_existing_name_projection(self):
        from company_names import reviewed_names
        from snapshot_readonly import prior_name_projection
        from institution_evidence import SEED
        key='9bf9fcc938e3b86ab7bd4335'
        label=reviewed_names()[key]
        evidence=[r for r in json.loads(SEED.read_bytes()) if r.get('companyId')==key]
        portfolio,=[r['source'] for r in evidence if r['kind']=='portfolio']
        parties=[dict(source=r['source'],name=r['institution']) for r in evidence if r['kind']=='holding']
        holding=parties[0]['source']
        old=dict(name=label['name'],registeredName=label['registeredName'],archiveEvidence=label['archiveEvidence'],
                 nameSources=[portfolio],portfolioDisclosures=[dict(source=portfolio)],shareholdingDisclosures=parties)
        new=dict(old,nameSources=[holding,portfolio])
        self.assertEqual(prior_name_projection(key,old,new),old)
        for invalid in (dict(new,name='other'),dict(new,registeredName='other'),dict(new,nameSources=[holding]),
                        dict(new,nameSources=[portfolio,'https://unknown.invalid/']),dict(new,shareholdingDisclosures=[])):
            with self.assertRaises(ValueError):prior_name_projection(key,old,invalid)
        for attr in (dict(shareholdingDisclosures=[]),dict(portfolioDisclosures=[]),
                     dict(shareholdingDisclosures=[dict(name='incorrect',source=holding)])):
            with self.assertRaises(ValueError):
                prior_name_projection(key,dict(old,**attr),dict(new,**attr))
