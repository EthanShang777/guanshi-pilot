"""Only synthetic editions. No repository, network, git or database access."""
import base64
from datetime import date, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_research as pub
import research_delivery as queue


class Memory:
    def __init__(self):
        self.record = None
        self.events = []

    def save(self, record):
        queue.validate(record)
        self.record = record
        self.events.append(record['status'])


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026,12,25)
        self.issue = dict(date=str(self.day), items=[], notice='synthetic')
        self.reports = {}
        self.store = Memory()
        self.enterContext(patch.dict(os.environ, GITHUB_RUN_ID='55'))
        self.enterContext(patch('builtins.print'))
        self.enterContext(patch.object(pub,'today',return_value=self.day))
        self.read = self.enterContext(patch.object(pub,'read',return_value=[]))
        self.check = self.enterContext(patch.object(pub,'check_inputs'))
        self.base = self.enterContext(patch.object(pub,'publication_base',return_value='101'))
        self.send = self.enterContext(patch.object(pub,'api'))
        self.enterContext(patch.object(pub,'live_reader',return_value=None))
        self.verify = self.enterContext(patch.object(pub,'verify',side_effect=ValueError('public daily mismatch')))
        self.clock = self.enterContext(patch.object(pub,'time'))
        self.clock.monotonic.side_effect = [0,721]*3

    def deliver(self, resume=False):
        return pub.queued_delivery(self.reports,self.issue,self.day,self.store,resume=resume)

    def test_snapshot_wait_then_resume(self):
        self.base.side_effect = ValueError(pub.WAIT_IDENTITY)
        self.assertEqual(self.deliver(), 'waiting_snapshot')
        self.send.assert_not_called()
        self.base.side_effect = None
        self.clock.monotonic.side_effect = [0,60]
        self.verify.side_effect = [ValueError('public daily mismatch')]*2+[None]
        self.assertEqual(self.deliver(True),'verified')
        self.assertEqual(self.store.events,['saved','waiting_snapshot','reserved','requested','verified'])
        self.send.assert_called_once_with('repos/'+pub.REPO+'/actions/workflows/daily.yml/dispatches',
                                         {'ref':'main','inputs':{'published_run':'101'}})
        self.assertEqual(self.deliver(True),'idle')
        self.assertNotIn('synthetic',json.dumps(self.store.record))

    def test_same_base_after_timeout_only_checks_pages(self):
        self.assertEqual(self.deliver(),'readback_pending')
        self.assertEqual(self.deliver(True),'readback_pending')
        self.verify.side_effect = None
        self.assertEqual(self.deliver(True),'verified')
        self.send.assert_called_once()

    def test_bounded_attempts_and_new_base(self):
        self.deliver()
        self.base.return_value = '102'
        self.assertEqual(self.deliver(True),'readback_pending')
        self.base.return_value = '103'
        self.assertEqual(self.deliver(True),'review')
        self.assertEqual(self.store.record['bases'],['101','102'])
        self.assertEqual(self.send.call_count,2)

    def test_lost_dispatch_response(self):
        self.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.deliver()
        self.base.return_value = '102'
        self.assertEqual(self.deliver(True),'uncertain')
        self.verify.side_effect = None
        self.assertEqual(self.deliver(True),'verified')
        self.send.assert_called_once()

    def test_interrupted_reservation_never_replays(self):
        self.send.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.deliver()
        self.assertEqual(self.deliver(True),'reserved')
        self.send.assert_called_once()

    def test_busy_and_concurrent_publication(self):
        self.base.side_effect = ValueError('daily publication in progress')
        self.assertEqual(self.deliver(),'waiting_daily')
        self.base.side_effect = None
        self.verify.side_effect = [ValueError('stale homepage'),None]
        self.assertEqual(self.deliver(True),'verified')
        self.send.assert_not_called()

    def test_read_error_does_not_authorize_refresh(self):
        for error in (OSError(),ValueError('unrecognized'),json.JSONDecodeError('bad','',0)):
            self.verify.side_effect=error
            self.assertEqual(self.deliver(),'unavailable')
        self.send.assert_not_called()

    def test_archive_change_supersedes_old_version(self):
        self.deliver()
        self.read.return_value = [{'edition':str(self.day)}]
        self.assertEqual(self.deliver(True),'superseded')
        self.assertEqual(self.deliver(),'readback_pending')
        self.assertEqual(self.send.call_count,2)
        self.assertEqual(self.store.record['bases'], ['101'])

    def test_yesterday_is_verify_only(self):
        self.issue['date'] = str(self.day-timedelta(days=1))
        self.assertEqual(self.deliver(),'expired')
        self.verify.side_effect = None
        self.assertEqual(self.deliver(True),'verified')
        self.send.assert_not_called()

    def test_weekly_before_daily(self):
        self.issue['date'] = str(self.day-timedelta(days=1))
        self.reports = {'weekly':{'published':str(self.day)}}
        self.assertEqual(self.deliver(),'readback_pending')
        self.send.assert_called_once()

    def test_main_change_or_midnight_blocks_dispatch(self):
        self.check.side_effect = [None,None,ValueError('changed')]
        with self.assertRaises(ValueError):
            self.deliver()
        self.assertEqual(self.store.record['reason'],'inputs_changed')
        self.check.side_effect = None
        self.store = Memory()
        pub.today.side_effect = [self.day,self.day,self.day+timedelta(days=1)]
        with self.assertRaises(ValueError):
            self.deliver()
        self.send.assert_not_called()

    def test_failed_checkpoint_blocks_dispatch(self):
        with patch.object(self.store,'save',side_effect=RuntimeError('write rejected')):
            with self.assertRaises(RuntimeError):
                self.deliver()
        self.send.assert_not_called()

    def test_resume_never_collects_or_persists(self):
        self.base.side_effect = ValueError(pub.WAIT_IDENTITY)
        self.assertEqual(self.deliver(), 'waiting_snapshot')
        self.verify.side_effect = None
        with TemporaryDirectory() as tmp, patch.dict(os.environ,
                GITHUB_REPOSITORY=pub.REPO,GITHUB_REF='refs/heads/main',GITHUB_ACTIONS='true',
                GITHUB_EVENT_NAME='schedule',GUANSHI_RESEARCH_QUEUE='true',COMMENT_ID='',
                GITHUB_STEP_SUMMARY=str(Path(tmp)/'summary'),RESEARCH_RESUME_ONLY='true'), \
                patch.object(pub,'datetime') as clock, \
                patch.object(queue,'Store',return_value=self.store), \
                patch.object(pub,'collect') as collect, patch.object(pub,'persist') as persist:
            clock.now.return_value = self.stamp()
            self.read.side_effect = [self.reports,self.issue,[]]
            pub.main()
            self.assertEqual(self.store.record['status'],'verified')
            collect.assert_not_called()
            persist.assert_not_called()
            self.send.assert_not_called()

    def stamp(self):
        from datetime import datetime, time
        return datetime.combine(self.day,time(14,5),pub.SHANGHAI)

    def test_audit_repairs_gap_between_save_and_queue(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ,
                GITHUB_REPOSITORY=pub.REPO,GITHUB_REF='refs/heads/main',GITHUB_ACTIONS='true',
                GITHUB_EVENT_NAME='schedule',GUANSHI_RESEARCH_QUEUE='true',COMMENT_ID='',
                GITHUB_STEP_SUMMARY=str(Path(tmp)/'summary'),RESEARCH_RESUME_ONLY=''), \
                patch.object(pub,'datetime') as clock, patch.object(pub,'missing',return_value={}), \
                patch.object(queue,'Store',return_value=self.store), \
                patch.object(pub,'collect',return_value=[]), patch('aihot_candidates.attach_discovery'), \
                patch.object(pub,'persist',return_value=False):
            clock.now.return_value = self.stamp()
            self.read.side_effect = [self.reports,self.issue,[],[]]
            self.verify.side_effect = None
            pub.main()
            self.assertEqual(self.store.events,['saved','verified'])
            self.send.assert_not_called()

    def test_empty_resume_cannot_create_delivery(self):
        self.assertEqual(self.deliver(True),'idle')
        self.assertIsNone(self.store.record)
        self.send.assert_not_called()


class CheckpointTests(unittest.TestCase):
    def test_persistence_and_ref_conflict(self):
        ref = 'refs/'+queue.REF
        record = dict(edition='2026-12-25',version='a'*64,status='saved',origin='55',reason='',bases=[])
        first = dict(ref=ref,object={'sha':'b'*40})
        contents = dict(content=base64.b64encode(json.dumps(record).encode()).decode())
        with patch.object(queue,'api',side_effect=[[],{'sha':'e'*40},{'sha':'b'*40},first,
                [first],contents,{'sha':'d'*40},{'sha':'c'*40}]) as api, \
                patch.object(queue,'command',side_effect=RuntimeError('stale checkpoint')) as change:
            queue.Store().save(record)
            store = queue.Store()
            self.assertEqual(store.record,record)
            with self.assertRaises(RuntimeError):
                store.save(dict(record,status='verified'))
            self.assertEqual(store.record,record)
            self.assertFalse(json.loads(change.call_args.kwargs['input'])['force'])
            self.assertEqual(api.call_args.args[1]['parents'],['b'*40])
            self.assertTrue(change.call_args.args[2].endswith('/git/refs/'+queue.REF))

    def test_reject_invalid_state(self):
        record = dict(edition='2026-12-25',version='a'*64,status='saved',origin='55',reason='',bases=[])
        for changes in (dict(status='uncertain'),dict(status='invented'),dict(bases=['1','1']),
                        dict(raw='article'),dict(version='unknown')):
            with self.assertRaises(ValueError):
                queue.validate(dict(record,**changes))
