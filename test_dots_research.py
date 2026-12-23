"""Use a past edition as a fixture, independent of new writing dates and GitHub credentials."""
from copy import deepcopy
from datetime import date
import json
import unittest
from unittest.mock import patch

from dots_research import AUTHOR, ISSUE, REPO, SCHEMA, integrate
from publish_research import receive, publish
from research_cycle import read, missing, check_daily

MONDAY=date(2026,12,14)
TUESDAY=date(2026,12,15)


def post(day, rows=None, weekly=None, serial=13, **extras):
    packet=dict(schema=SCHEMA,date=str(day),daily=rows or [],weekly=weekly or [],**extras)
    stamp=f'{day}T01:20:00Z'
    return dict(id=serial,user={'id':AUTHOR},issue_url=f'https://api.github.com/repos/{REPO}/issues/{ISSUE}',
                created_at=stamp,updated_at=stamp,body='```json\n'+json.dumps(packet,ensure_ascii=False)+'\n```')


class Cloud(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=read('research-index.json')
        cls.older={k:v for k,v in r.items() if v['week']<'2026-12-14'}
        cls.prior={'date':'2026-12-13','items':[],'notice':'已复核公开范围，未发现足以改变判断的新证据。'}
        cls.week=[]
        for row in r.values():
            if row['week']!='2026-12-14':
                continue
            cls.week.append(dict(week=row['week'],topic=row['topic'],question=row['question'],
                lead=row['reading_lead'],check=row['check'],events=[dict(title=e['title'],summary=e['summary'],
                date=e['date'],source=e['sources'][0]['title'],url=e['sources'][0]['url'],attribute=e['attribute'])
                for e in row['events']]))
        cls.data,cls.before=integrate(cls.older,cls.prior,post(MONDAY,weekly=cls.week),MONDAY)

    def story(self):
        return dict(topic='ai4s',prior='2026-12-14',question='药企实际付费了吗？',
            read='本次披露明确了首期研发付款义务，但尚未披露履约日期与付款回单，不能据此提高回款能力的判断。需要从客户一方获得确认。',
            check='查合同、交付时间和首次银行到账凭证。',terms=['付款','验收'],
            lens='先分开计算许可对价和后续药企验收收入。',sources=[
                dict(url='https://example.org/public',date='2026-12-15',title='测试公告')])

    def test_six_real_reports_survive_monday_order_and_retry(self):
        self.assertEqual(len(self.data)-len(self.older),6)
        self.assertFalse(missing(self.data,MONDAY))
        self.assertEqual(self.before,self.prior)
        for k,v in self.older.items():
            self.assertEqual(self.data[k],v)
        self.assertEqual(integrate(self.data,self.prior,post(MONDAY,weekly=self.week,serial=43),MONDAY),
                         (self.data,self.prior))
        result=integrate(self.data,self.prior,post(TUESDAY,[self.story()]),TUESDAY)
        check_daily(result[1],result[0])
        self.assertEqual(integrate(*result,post(TUESDAY,[self.story()],serial=99),TUESDAY),result)

    def test_incomplete_batch_and_cross_week_material_not_published(self):
        bad=deepcopy(self.week)
        bad[-1]['events'][0]['date']='2026-12-14'
        for group in (bad,self.week[:-1],self.week[:5]+self.week[:1]):
            with self.assertRaises(ValueError):
                integrate(self.older,self.prior,post(MONDAY,weekly=group),MONDAY)

    def test_late_publication_keeps_original_issue(self):
        result,_=integrate(self.older,self.prior,post(TUESDAY,weekly=self.week),TUESDAY)
        row=result['2026-12-14-rsi']
        self.assertEqual((row['week'],row['backfilled'],row['end']),('2026-12-14','2026-12-15','2026-12-13'))

    def test_cannot_rewrite_prior_week(self):
        changed=deepcopy(self.week)
        changed[1]['question']='不允许覆盖存量研究'
        with self.assertRaises(ValueError):
            integrate(self.data,self.prior,post(MONDAY,weekly=changed),MONDAY)

    def test_unauthorized_edited_or_cross_channel_comment_rejected(self):
        c=post(TUESDAY,[self.story()])
        for x in [dict(user={'id':1}),dict(updated_at='2026-12-15T02:00:00Z'),
                  dict(issue_url=f'https://api.github.com/repos/{REPO}/issues/1'),
                  dict(body=c['body']+' extra'),dict(body=c['body'].replace('{','{"date":"2026-12-15",',1))]:
            with self.assertRaises(ValueError):
                integrate(self.data,self.prior,c|x,TUESDAY)
        with self.assertRaises(ValueError):
            integrate(self.data,self.prior,c,MONDAY)

    def test_bad_source_and_unrelated_anchor_are_rejected(self):
        story=self.story()
        for change in [dict(prior='2026-12-28'),dict(anchor='其他证据'),dict(topic='unknown'),
                       dict(terms=[]),dict(private_note='private'),
                       dict(sources=[story['sources'][0]|{'url':'javascript:alert(1)'}]),
                       dict(sources=[story['sources'][0]|{'date':'2026-12-10'}])]:
            with self.assertRaises(ValueError):
                integrate(self.data,self.prior,post(TUESDAY,[story|change]),TUESDAY)

    def test_existing_edition_augmented_once_and_does_not_accept_subsequent_overwrite(self):
        original=dict(date=str(TUESDAY),items=[dict(topic='rsi',question='另一条',read='旧研判',
            check='复核依据',report='2026-12-14-rsi',evidence=self.data['2026-12-14-rsi']['lead_evidence'],
            sources=self.story()['sources'],lenses=[dict(terms=['迁移'],text='核对')])])
        received=integrate(self.data,original,post(TUESDAY,[self.story()]),TUESDAY)
        self.assertEqual(received[1]['items'][1:],original['items'])
        with self.assertRaises(ValueError):
            integrate(*received,post(TUESDAY,[self.story()|{'read':'不同的判断。'*10}]),TUESDAY)

    def test_audit_can_recover_after_bad_comment_and_only_accept_explicit_no_change(self):
        bad=post(TUESDAY,serial=4)
        good=post(TUESDAY,notice='六项方向均已复核，公开材料未见可改变原有判断的进展。')
        result=receive(self.data,self.prior,[good,bad],TUESDAY)
        self.assertEqual(result[1]['dotsComment'],13)
        self.assertEqual(result[1]['items'],[])
        with self.assertRaises(ValueError):
            receive(self.data,self.prior,[bad],TUESDAY,True)

    def test_live_delivery_does_not_trigger_another_workflow(self):
        with patch('publish_research.live',return_value=True),patch('publish_research.api') as send:
            publish(self.data,self.prior,MONDAY)
            send.assert_not_called()

    def test_concurrent_recovery_suppresses_dispatch(self):
        with (patch('publish_research.today',return_value=MONDAY),
              patch('publish_research.live',side_effect=[False,True]),
              patch('publish_research.publication_base',return_value='123'),
              patch('publish_research.command') as git,patch('publish_research.api') as send):
            git.return_value.stdout='abc'
            publish(self.data,self.prior,MONDAY)
            send.assert_not_called()

    def test_restore_uses_only_checked_pages_artifact(self):
        with patch('publish_research.today',return_value=MONDAY),patch('publish_research.time.sleep'), \
                patch('publish_research.live',side_effect=[False,False,True]), \
                patch('publish_research.publication_base',return_value='123'), \
                patch('publish_research.command') as git,patch('publish_research.api') as send:
            git.return_value.stdout='abc'
            publish(self.data,self.prior,MONDAY)
            send.assert_called_once_with('repos/'+REPO+'/actions/workflows/daily.yml/dispatches',
                                         {'ref':'main','inputs':{'published_run':'123'}})

class AuditBoundary(unittest.TestCase):
    def test_last_due_and_manual_check(self):
        from datetime import datetime, timedelta
        from publish_research import audit_day, SHANGHAI
        early=datetime(2026,12,14,0,54,tzinfo=SHANGHAI)
        for stamp in (early,early.replace(hour=11,minute=4)):
            self.assertEqual(audit_day('schedule',stamp),MONDAY-timedelta(days=1))
            self.assertEqual(audit_day('workflow_dispatch',stamp),MONDAY)
        self.assertEqual(audit_day('schedule',early.replace(hour=11,minute=5)),MONDAY)

    def test_early_saved_only_and_strict_recheck(self):
        from datetime import datetime
        from publish_research import WAIT_IDENTITY, SHANGHAI
        with patch('publish_research.datetime') as now, patch('publish_research.api') as send, \
                patch('publish_research.live',return_value=False), \
                patch('publish_research.publication_base',side_effect=ValueError(WAIT_IDENTITY)):
            now.now.return_value=datetime(2026,12,14,9,24,tzinfo=SHANGHAI)
            self.assertEqual(publish({}, {}, MONDAY,saved_comment=True),'saved_pending_snapshot')
            with self.assertRaises(ValueError):
                publish({}, {}, MONDAY)
            now.now.return_value=datetime(2026,12,14,11,5,tzinfo=SHANGHAI)
            with self.assertRaises(ValueError):
                publish({}, {}, MONDAY,saved_comment=True)
            send.assert_not_called()

    def test_unrelated_error_stays_a_failure(self):
        with patch('publish_research.live',return_value=False),patch('publish_research.api') as send, \
                patch('publish_research.publication_base',side_effect=ValueError('unknown')):
            with self.assertRaisesRegex(ValueError,'unknown'):
                publish({}, {}, MONDAY,saved_comment=True)
            send.assert_not_called()
