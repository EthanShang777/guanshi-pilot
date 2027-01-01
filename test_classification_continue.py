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
