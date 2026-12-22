import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publication_guard as guard


def report(run, rows, recent=()):
    return dict(run=run, rows=rows, recent=list(recent), window=list(rows),introduced=1,cohort=1)


class PublicationGuardTests(unittest.TestCase):
    def test_net_growth_does_not_hide_a_loss(self):
        before = report('1', {'laser':[3,3,3], 'new':[0,0,0]})
        after = report('2', {'laser':[2,2,3], 'new':[3,3,3]})
        loss, = guard.compare(before, after, {})['losses']
        self.assertEqual((loss['id'],loss['fields']), ('laser',['industry','company']))

    def test_missing_ids_require_a_valid_redirect(self):
        a = report('1', {'old':[1,2,3]})
        b = report('2', {'new':[1,2,3]})
        self.assertTrue(guard.compare(a,b,{})['losses'])
        self.assertFalse(guard.compare(a,b,{'old':'new'})['losses'])
        with self.assertRaises(ValueError):
            guard.compare(a,b,{'old':'old'})

    def test_old_business_source_can_be_replaced_without_losing_coverage(self):
        old = guard.business_level({}, {'intro':{'title':'原文','url':'a'}}, {})
        new = guard.business_level({}, {}, {'business':'独立来源'})
        self.assertEqual(old,new)
        self.assertLess(guard.business_level({}, {'intro':{'terms':['设备'],'url':'b'}}, {}),old)
        self.assertEqual(guard.business_level({}, {'recentBusiness':{'declaredName':'甲'}}, {}),0)
        self.assertLess(guard.business_level({}, {'recentBusiness':{'text':'摘要','url':'c','eventOnly':True}}, {}),old)

    def test_recent_window_and_persistent_business_are_independent(self):
        a = report('1', {'a':[2,3,3]}, ['a'])
        b = report('2', {'a':[2,3,0]})
        self.assertEqual(guard.compare(a,b,{})['losses'][0]['fields'],['business','recent'])
        b['window'] = []
        self.assertEqual(guard.compare(a,b,{})['losses'][0]['fields'],['business'])

    def test_receipt_is_saved_before_blocking_upload(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, GITHUB_RUN_ID='2', RUNNER_TEMP=tmp), \
                patch.object(guard,'live',return_value={'run':'1'}), \
                patch.object(guard,'baseline',return_value=report('1',{'a':[3,3,3]})), \
                patch.object(guard,'snapshot',return_value=report('2',{'a':[3,3,0]})), \
                patch.object(guard,'read',return_value={'company':{}}):
            with patch('builtins.print'), self.assertRaises(SystemExit):
                guard.main()
            data = json.loads((Path(tmp)/'coverage-preflight.json').read_text())
            self.assertEqual(data['losses'][0]['fields'],['business'])

    def test_index_must_be_from_live_run(self):
        with patch.object(guard,'live',return_value=report('1',{'a':[2,2,2]})):
            with self.assertRaises(ValueError):
                guard.baseline({'run':'2','companies':1,'publicationGuard':1},Path('.'))

    def test_workflow_checks_final_files_and_protects_history_ack(self):
        workflow = Path('.github/workflows/daily.yml').read_text()
        steps = ['python3 recent_company.py','python classification_scope.py after',
                 'python3 page_delivery.py build','python3 publication_guard.py','actions/upload-pages-artifact@','actions/deploy-pages@']
        self.assertEqual(sorted(steps,key=workflow.index),steps)
        self.assertEqual(workflow.count("success() && steps.coverage_gate.outcome == 'success'"),2)
        self.assertIn("steps.deploy.outcome == 'success'",workflow.split('id: history_readback')[1].split('env:')[0])
