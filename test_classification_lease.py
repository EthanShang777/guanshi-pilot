import unittest
from unittest.mock import patch,Mock
import classification_lease as lease
from profile_batch import flexible_placeholder

class LeaseTest(unittest.TestCase):
    def test_stale_or_active_lock_fails_closed(self):
        with patch.object(lease,'git',side_effect=['','base','Guanshi classification acquired 1']),patch.object(lease,'move') as move:
            with self.assertRaises(RuntimeError):
                lease.acquire('2',Mock())
            move.assert_not_called()

    def test_competing_writer(self):
        with patch.object(lease,'git',side_effect=['','base',lease.FREE+' 1']),patch.object(lease,'tip',return_value='advanced'),patch.object(lease,'move') as move:
            with self.assertRaises(RuntimeError):
                lease.acquire('2',Mock())
            move.assert_not_called()

    def test_only_release_my_lease(self):
        path=Mock()
        path.read_text.return_value='held'
        with patch.object(lease,'tip',return_value='held'),patch.object(lease,'git',return_value=lease.BUSY+' 2 [skip ci]'),patch.object(lease,'move') as move:
            with self.assertRaises(RuntimeError):
                lease.release('3',path)
            move.assert_not_called()
            lease.release('2',path)
            move.assert_called_once_with('held',lease.FREE+' 2')

    def test_must_read_back_push(self):
        with patch('classification_checkpoint.push_lease'),patch.object(lease,'git',side_effect=['candidate','']),patch.object(lease,'tip',return_value='different'):
            with self.assertRaises(RuntimeError):
                lease.move('base','claim')

    def test_exact_empty_resets_only(self):
        c=dict(companyId='x',id='x',name='企业',rootId='ai')
        r=dict(c,status='queued',reason='资料或分类规则更新，等待核查')
        t=dict(company=c,result=r,status='queued')
        self.assertTrue(flexible_placeholder('x',t,r))
        for key in ('verifiedAt','usingLastVerified','diagnostics','evidence','products','sourceAssessments','verifiedRuleVersion','name','rootId','companyId','status','reason'):
            changed=dict(r,**{key:'different'})
            self.assertFalse(flexible_placeholder('x',t,changed))
            self.assertFalse(flexible_placeholder('x',dict(t,result=changed),r))
        for key in ('identityCandidates','namesakes','redirect','legalCandidates','identityWarning'):
            self.assertFalse(flexible_placeholder('x',dict(t,company=dict(c,**{key:True})),r))
