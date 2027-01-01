from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import tempfile
import json

import classification_continue as c
from industry_v2 import documented_product


class Followup(TestCase):
    def test_release_requires_measured_gain_and_no_loss(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            def put(f, **obj):
                (path/(f+'.json')).write_text(json.dumps(obj))
            self.assertFalse(c.progress(path))
            put('publication-report',status='published',snapshotRun='1',expectedSourceHash='a',confirmedSourceHash='a')
            data=dict(sourceHash='a',websites=[],products=[],productSources=[])
            put('efficiency-before',run='1',rows={'1'*24:[3,3,1],'2'*24:[1,1,1]},**data)
            for b,d,want in [(3,1,'2'),(2,1,''),(3,0,'')]:
                put('efficiency-after',run='2',rows={'1'*24:[3,3,b],'2'*24:[1,1,d]},**data)
                self.assertEqual(c.progress(path),want)

    def test_dispatch_once_and_resume_only_current_accepted_version(self):
        pages=dict(id=12345678,status='completed',head_branch='main',conclusion='success',
                   path='.github/workflows/daily.yml',head_sha='abc',created_at='a')
        parent=dict(pages,event='schedule',run_attempt=1,path='.github/workflows/'+c.FLOW)
        posted=[]
        pending=[]
        check=dict(pages)
        lease=dict(message=c.FREE+' 12345679/1/classify [skip ci]')
        def api(url,body=None):
            if body:
                posted.append(body)
                return
            if url.endswith('12345679'):return parent
            if url.endswith('12345678'):return pages
            if url.endswith('publish-lock'):return dict(commit=lease)
            if url.endswith('/main'):return dict(sha='abc')
            return dict(workflow_runs=[check] if 'rsi-acceptance' in url else pending)
        with patch.object(c,'api',api),patch.object(c,'live',return_value=dict(run='12345678')), \
                patch.object(c,'blocked',return_value=''),patch.object(c,'gate',return_value=True):
            def run(resume=False):
                return c.advance('a/b','12345679','12345678',resume)
            pending.append(dict(id=4,status='pending',event='workflow_run'))
            self.assertTrue(run())
            self.assertTrue(run(True))
            pending.append(dict(id=5,status='queued'))
            self.assertFalse(run())
            with patch.dict(check,conclusion='failure'),self.assertRaises(ValueError):
                run(True)
            lease['message']='released by someone else'
            self.assertFalse(run(True))
            self.assertEqual(posted,[dict(ref='main',inputs=dict(continuous='true',parent_run='12345679',parent_pages='12345678'))])

    def test_specific_products_only(self):
        self.assertEqual(documented_product('industrial','生产装备','激光干涉仪')[:2],('industrial','仪器与检测'))
        self.assertEqual(documented_product('communications-electronics','消费与智能终端','手机产品')[0],'devices')
        self.assertIsNone(documented_product('industrial','生产装备','用于激光干涉仪'))
        self.assertIsNone(documented_product('communications-electronics','通信设备','手机产品'))

    def test_busy_candidate_replayed_once_only_on_identical_baseline(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            def put(f, **obj):
                (path/(f+'.json')).write_text(json.dumps(obj))
            put('company-classifications')
            put('efficiency-before',run='123',sourceHash=c.source_hash(c.read(Path('company-classifications.json'))))
            def report(reason):
                put('publication-report',status='checkpointed',reason=reason,expectedSourceHash=c.source_hash({}))
            with patch.object(c,'blocked',return_value='') as busy,patch.object(c,'subprocess') as sub, \
                    patch.object(c,'live',return_value=dict(run='123')) as live:
                report('Not an approved status')
                self.assertFalse(c.retry_busy('a/b',path,1))
                report('daily.yml is busy')
                self.assertTrue(c.retry_busy('a/b',path,1))
                busy.return_value='daily.yml is busy'
                self.assertFalse(c.retry_busy('a/b',path,1))
                busy.return_value=''
                live.return_value=dict(run='124')
                self.assertFalse(c.retry_busy('a/b',path,1))
                live.return_value=dict(run='123')
                put('company-classifications',changed=True)
                self.assertFalse(c.retry_busy('a/b',path,1))
                sub.run.assert_called_once()

    def test_skipped_callbacks_never_take_the_writer_queue(self):
        workflow=Path('.github/workflows/company-classification.yml').read_text()
        group=workflow.split('concurrency:',1)[1].split('jobs:',1)[0]
        self.assertIn("github.event_name == 'workflow_run' && github.event.workflow_run.conclusion != 'success'",group)
        self.assertIn("|| 'company-classification-auto'",group)
        self.assertIn("github.event.workflow_run.conclusion == 'success'",workflow.split('jobs:',1)[1])
        self.assertIn('cancel-in-progress: false',group)
        self.assertIn('queue: max',group)

    def test_queue_pin_reuses_only_the_exact_live_intro(self):
        import company_enrichment as ce
        from history_queue import digest
        key='1'*24
        legal='测试体育服务有限公司'
        url='https://m.pedaily.cn/vc/company/123456.html'
        title='攀岩馆连锁培训服务商'
        fact=dict(brand='测试体育',url=url,source=url,row='1'*64,headline=title,objects=[],provider='direct')
        pool={url:(title,[],fact['row'])}
        base=dict(name='测试体育',rootId='unknown',companyId=key)
        previous=dict(base,status='queued')
        evidence=dict(name=base['name'],proof=[dict(url=url)])
        row=dict(name=base['name'],registeredName=legal,primaryId='unknown',classification=previous,
                 profileEvidence=evidence,nameSources=[url])
        state=dict(profileChecks={url:dict(legal=legal,id=key,fact=fact)},
                   profileDecisions={key:dict(evidence,legal=legal)})
        counts=dict(ambiguousMatches=0,readablePages=0,boundPages=0)
        result=dict(base,status='evidence_gap',checkedAt='2027-01-01',inputFingerprint='a'*64,
                    diagnostics=dict(counts=counts))
        task=dict(active=True,status=result['status'],company=dict(base,id=key),result=result)
        prior={key:dict(title=title,url=url)}
        with patch.dict(ce.QUEUED_INTROS,{key:digest([key,legal,evidence,previous,fact])}):
            def get(accepted):
                return ce.retained_queued_intro(key,row,task,pool,state,accepted,set())
            self.assertIsNone(get(None))
            self.assertEqual(get(prior)['title'],title)
            for obj,changes in [(result,dict(products=[{}])),(counts,dict(ambiguousMatches=1)),
                                (previous,dict(name='旧称')),(prior[key],dict(title='其他介绍')),
                                (fact,dict(row='2'*64)),(task,dict(lastVerified={'status':'verified'}))]:
                with patch.dict(obj,changes):
                    self.assertIsNone(get(prior))
