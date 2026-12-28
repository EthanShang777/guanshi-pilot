import unittest,sys,os
import io,json
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
os.environ.setdefault('ACCOUNT','offline')
sys.path.insert(0,'history_worker')
import qcc_packet as q,finance_batch as fb
class TestQCC(unittest.TestCase):
    def setUp(self):
        name='Example Holdings, Inc.'
        day='2020-01-01'
        c,e=q.identity(name,day,'B轮')
        self.x=dict(company=name,brand='Example Holdings',cid=c,eid=e,day=day,stage='B轮',amount='',actors=['启明创投'],source='https://www.qcc.com/investor/'+'a'*32+'.html',firm='',page=1,row=1)
    def test_reject(self):
        x=self.x
        self.assertTrue(q.valid(x))
        for v in (dict(source='https://other.com'),dict(eid='wrong'),dict(day='2024-01'),dict(company='-'),dict(stage='股权转让'),dict(actors=['未披露']),dict(actors=['甲，乙']),dict(actors=[]),dict(cookie='x')):
            self.assertFalse(q.valid(x|v))
    def test_replay(self):
        x=self.x
        db=fb.database([])
        self.assertEqual(q.choose([x,x|dict(amount='100万元')],[],8,db),[])
        rows=q.choose([x,x],[],8,db)
        self.assertEqual(len(rows),1)
        self.assertEqual(q.choose([x],rows,8,db),[])
        with TemporaryDirectory() as t:fb.replay([],rows,Path(t)/'dry.csv')
        db.close()
    def test_stage_without_production(self):
        with TemporaryDirectory() as tmp,patch.dict(os.environ,GITHUB_SHA='c'*40),patch.object(fb,'web_scope',return_value=({'records/deal-aa.json:'+'a'*24:'b'*64},[dict(path='deal.html?id=aa',labels=[],links=[])])):
            root=Path(tmp)
            rows=[q.record(self.x)]
            entry,data=fb.packet(root,[],[],rows,[],999999,lambda *a:None)
            self.assertIn('qcc-verified',next(iter(entry['files'])))
            with self.assertRaises(ValueError):fb.stage(root,entry,data,lambda c,p:[])
            fb.stage(root,entry,data,lambda c,p:[i|dict(rows=0) for i in c],commit=False)
            self.assertFalse(list(root.iterdir()))
            fb.stage(root,entry,data,lambda c,p:[i|dict(rows=0) for i in c])
            self.assertEqual(fb.outstanding(root,fb.q.pending(root)),rows)
    def test_ambiguous(self):
        x=self.x
        old=q.record(x)|dict(company_id='existing',event_id='existing')
        db=fb.database([old])
        self.assertFalse(q.choose([x],[old],1,db))
        db.close()
    def test_shadow_has_no_enqueue(self):
        with patch.object(fb,'enqueue',side_effect=AssertionError('Shadow wrote queue')):
            self.assertEqual(len(fb.shadow_qcc([],[self.x])),1)
            self.assertEqual(fb.shadow_qcc([q.record(self.x)],[self.x]),[])

    def test_offline_portfolio_subject_is_checked_before_simulating_insert(self):
        from unittest.mock import patch
        from record_identity import stable_id
        x=self.x
        key=stable_id('company',x['cid'])
        other=stable_id('company','co:other')
        for label in (x['company'],x['brand']):
            with patch.object(q,'disclosed_subjects',return_value={q.short(label):{other}}), \
                 patch.object(q.sync,'sync_rows',side_effect=AssertionError('Conflicting issuer reached replay')):
                self.assertFalse(fb.shadow_qcc([],[x]))
        with patch.object(q,'disclosed_subjects',return_value={q.short(x['company']):{key}}):
            self.assertEqual(len(fb.shadow_qcc([],[x])),1)
        with patch.object(q,'disclosed_subjects',return_value={q.short(x['company']):{key,other}}):
            self.assertFalse(fb.shadow_qcc([],[x]))

    def test_reviewed_disclosure_identity_does_not_require_a_published_round(self):
        ids=q.disclosed_subjects()
        for name,key in [('沈阳精合数控科技开发有限公司','3d597a9a1159600b588a8bb1'),
                         ('万众一芯（苏州）生物科技集团股份有限公司','3cb02e0f1c81c86c39917ce4')]:
            self.assertIn(key,ids[q.short(name)])

    def test_repeated_source_is_one_decision_including_holds(self):
        x=self.x
        other=x|dict(amount='另一金额')
        output=io.StringIO()
        with redirect_stdout(output):
            self.assertFalse(fb.shadow_qcc([],iter([x,x,other])))
        self.assertIn('candidate rows 3 distinct 1 outside D1 1 isolated replay 0 held 1',output.getvalue())
        self.assertEqual(output.getvalue().count('QCC held '),1)
        self.assertIn('QCC hold reasons {"conflicting_disclosures": 1}',output.getvalue())
        self.assertNotIn(x['company'],output.getvalue())
        self.assertNotIn(x['eid'],output.getvalue())

    def test_replay_distinguishes_pending_from_existing_and_reviewed_identity(self):
        x=self.x
        y=x|dict(day='2020-01-02',eid=q.identity(x['company'],'2020-01-02','B轮')[1])
        for base,expected in (([],{'pending_round':2}),([q.record(x)],{'existing_round':1})):
            for order in ([x,y,x],[y,x,x]):
                output=io.StringIO()
                with redirect_stdout(output):
                    self.assertFalse(fb.shadow_qcc(base,order))
                self.assertIn('QCC hold reasons '+json.dumps(expected),output.getvalue())
                self.assertNotIn(x['source'],output.getvalue())
        output=io.StringIO()
        with patch.object(q,'disclosed_subjects',return_value={q.short(x['company']):{'f'*24}}),redirect_stdout(output):
            self.assertFalse(fb.shadow_qcc([],[x,x]))
        self.assertIn('QCC hold reasons {"reviewed_identity": 1}',output.getvalue())

    def test_replay_only_counts_rejected_ids_once_and_keeps_raw_reasons_private(self):
        x=self.x
        blocked=x|dict(amount='多轮合计')
        for order in ([blocked,blocked],[x,blocked],[blocked,x]):
            output=io.StringIO()
            with redirect_stdout(output):
                self.assertFalse(fb.shadow_qcc([],order))
            label='blocked' if order[0]==order[1] else 'conflicting_disclosures'
            self.assertIn('QCC hold reasons '+json.dumps({label:1}),output.getvalue())
            self.assertNotIn(blocked['amount'],output.getvalue())

    def test_source_order_cannot_pick_one_of_two_nearby_rounds(self):
        x=self.x
        for day,stage in [('2020-01-15','C轮'),('2021-12-31','B轮')]:
            y=x|dict(day=day,stage=stage,eid=q.identity(x['company'],day,stage)[1])
            for order in ([x,y],[y,x]):
                with self.subTest(day=day,order=order[0]['day']):
                    self.assertFalse(fb.shadow_qcc([],order))

    def test_one_pass_input_preserves_corroboration_and_independent_events(self):
        x=self.x
        source=x['source'].replace('a'*32,'b'*32)
        other='Unrelated Holdings, Inc.'
        c,e=q.identity(other,x['day'],x['stage'])
        y=x|dict(company=other,brand='Unrelated Holdings',cid=c,eid=e,row=3)
        db=fb.database([])
        self.addCleanup(db.close)
        selected=q.choose(iter([x,x|dict(source=source),y,y|dict(amount='金额差异')]),[],8,db)
        self.assertEqual([r['event_id'] for r in selected],[x['eid']])
        self.assertEqual(json.loads(selected[0]['sources_json']),[x['source'],source])

    def test_failed_trial_removes_partial_changes_and_savepoint(self):
        db=fb.database([])
        self.addCleanup(db.close)
        db.commit()  # End the empty fixture transaction before testing the savepoint.
        def fail(db,rows):
            db.execute("INSERT INTO financing_events(event_id) VALUES ('partial')")
            raise RuntimeError('interrupted')
        with patch.object(q.sync,'sync_rows',side_effect=fail),self.assertRaisesRegex(RuntimeError,'interrupted'):
            q.choose([self.x],[],1,db)
        self.assertFalse(db.in_transaction)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM financing_events').fetchone()[0],0)

    def test_mixed_batch_shares_db_preserves_order_and_continues_after_collision(self):
        def item(company, stage='A轮', amount='1亿'):
            cid,eid=q.identity(company,self.x['day'],stage)
            row=dict(company=company,companyId=cid,result=eid,date=self.x['day'],round=stage,amount=amount,
                     companyLinks=[dict(url='https://m.pedaily.cn/vc/company/'+cid[-4:]+'.html')])
            return ('row',row,['启明创投'],['https://m.pedaily.cn/vc/vc/1.html'])
        first=item('深圳独立甲科技有限公司')
        second=item('杭州独立乙科技有限公司')
        third=item('南京独立丙科技有限公司')
        with patch.object(fb,'database',wraps=fb.database) as create:
            batch=fb.choose_batch([first,second,third],[self.x],[],4)
            self.assertEqual(create.call_count,1)
        self.assertEqual([r['event_id'] for r in batch],
                         [first[1]['result'],second[1]['result'],self.x['eid'],third[1]['result']])
        conflict=item(self.x['company'],self.x['stage'])
        with patch.object(q,'choose',side_effect=AssertionError('must remain read-only')):
            self.assertEqual(fb.independently_writable([], [self.x], [], 4), [])
            eligible=fb.independently_writable([conflict,first,second],[self.x],[],4)
            self.assertEqual([r['event_id'] for r in eligible],[first[1]['result'],second[1]['result']])
        for cap in [1,2,4]:
            batch=fb.choose_batch([conflict,first],[self.x],[],cap)
            self.assertEqual([r['event_id'] for r in batch],[first[1]['result']])
        self.assertEqual(fb.choose_batch([first],[self.x],[],0),[])

    def test_held_or_linked_probes_cannot_mutate_an_existing_row(self):
        db=fb.database([q.record(self.x)])
        self.addCleanup(db.close)
        def link(db, rows):
            db.execute("UPDATE financing_events SET amount='edited'")
            return 0,1,0
        with patch.object(q.sync,'sync_rows',side_effect=link):
            self.assertFalse(q.trial_insert(db,q.record(self.x)))
        self.assertEqual(db.execute('SELECT amount FROM financing_events').fetchone()[0],'')
        self.assertTrue(db.in_transaction)

    def test_plan_invalidates_same_id_when_evidence_or_terms_change(self):
        import pipeline
        with TemporaryDirectory() as d, patch.object(pipeline,'pilot_accepted',return_value=True), \
                patch('main_scope.finance_key',return_value='same'):
            root=Path(d)
            folder=root/'preparation'
            path=folder/'qcc-candidates'/('a'*32+'.json')
            path.parent.mkdir(parents=True)
            for changes in ({},dict(amount='100万元'),dict(actors=['测试创投']),dict(page=2)):
                item=self.x|changes
                path.write_text(json.dumps([item]))
                self.assertTrue(pipeline.prepare(root,([],{})))
                plan=(folder/'preflight-plan.json').read_bytes()
                self.assertNotIn(item['source'].encode(),plan)
                (folder/'preflight-proof.json').write_bytes(plan)
                path.write_text(json.dumps([item],sort_keys=True,indent=2))
                self.assertFalse(pipeline.prepare(root,([],{})))


class TestCapture(unittest.TestCase):
    def table(self):
        headers=['序号','工商全称','投资日期','投资轮次','机构出资主体','合投方','品牌产品','投资金额']
        values=['1','核验示例有限公司','2020-01-02','A轮','甲投资','乙投资','','100万元']
        cells=[dict(text=v,links=[]) for v in values]
        cells[1]['links']=[dict(text=values[1],url='https://www.qcc.com/firm/'+'a'*32+'.html')]
        page=dict(page=1,url='https://www.qcc.com/investor/'+'c'*32+'.html',headers=headers,rows=[cells])
        return dict(complete=True,declaredRows=1,declaredPages=1,pages=[page])

    def test_snapshot_rejects_missing_pages_double_columns_and_false_completion(self):
        from qcc import read_table
        data=self.table()
        self.assertEqual(len(read_table(data,{})),1)
        for change in (dict(declaredPages=2),dict(declaredRows=2),dict(complete='false')):
            with self.assertRaises(ValueError):
                read_table(data|change,{})
        data['pages'][0]['headers'][-1]='工商全称'
        with self.assertRaisesRegex(ValueError,'Duplicate source column'):
            read_table(data,{})

    def test_queue_receipt_and_version_are_checked_before_reusing_ids(self):
        import history_queue as h
        from qcc import historical_index
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            payload='company_id,event_id,company_name,date,round\nc,e,Test,2020-01-01,A\n'.encode()
            digest=h.digest_bytes(payload)
            (root/'blobs').mkdir()
            blob=root/'blobs'/digest
            blob.write_bytes(payload)
            entry=root/'ready/000001.json'
            h.save(entry,dict(schema=1,replay=dict(sameInputWrites=0),checks=[1],web={'a':'b'},batches=[1],
                              files={'historical-financing/test.csv':[None,digest]}))
            def read():
                return historical_index(root,queue=root)
            self.assertEqual(read()[('Test','2020-01-01','A')],{('c','e')})
            blob.write_bytes(payload+b'changed')
            with self.assertRaisesRegex(ValueError,'Invalid queued payload'):
                read()
            version=h.digest_bytes(entry.read_bytes())
            receipt=root/'receipts'/('000001-'+version+'.json')
            ack=dict(entry='000001',version=version,batches=[1])
            h.save(receipt,ack|dict(status='pending'))
            with self.assertRaisesRegex(ValueError,'Invalid acknowledgment'):
                read()
            h.save(receipt,ack|dict(status='accepted'))
            self.assertFalse(read())

    def test_registry_and_report_use_one_snapshot_and_corrected_timeline(self):
        import route_sources as routing
        from datetime import date
        from types import SimpleNamespace
        from unittest.mock import Mock
        from hashlib import sha256
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'preparation/qcc/input.json'
            src.parent.mkdir(parents=True)
            payload=json.dumps(self.table()).encode()
            src.write_bytes(payload)
            old=dict(event_id='ev',date_key='2020-01-03',round='A轮',amount='100万元',investors_json='[]')
            history=SimpleNamespace(rows={'ev':old},names={'核验示例有限公司':{'cid'}},links={},
                                    timeline={'cid':[(date(2020,1,3),'A轮','ev')]})
            knowledge=Mock()
            knowledge.registry.observe.side_effect=lambda *args:src.write_text('in progress')
            knowledge.resolve.return_value=('review','cid','review')
            with patch.object(routing,'Decisions',return_value=history),patch.object(routing,'Knowledge',return_value=knowledge):
                routing.route(root,root/'unused')
            report=json.loads((root/'preparation/routed/input.json').read_bytes())
            self.assertEqual(report['sha256'],sha256(payload).hexdigest())
            row=report['rows'][0]['sourceRow']
            self.assertEqual(row['sourceBrand'],'')
            self.assertEqual(row['candidates'][0]['daysApart'],1)
