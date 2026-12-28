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


class CompleteIssue(unittest.TestCase):
    day=date(2026,12,28)

    def setUp(self):
        from reader import TOPICS
        self.issue=dict(date=str(self.day),items=[],notice='测试')
        self.body=[dict(heading=f'数据 & 对照{i}',paragraphs=['模拟数据。'*60],refs=[i])
                   for i in (1,2)]
        events=[dict(title=f'测试{i}',date=f'2026-12-2{i}',summary='合成证据。'*5,
                     source='来源',url=f'https://example.org/{i}',attribute='样例') for i in (1,2)]
        self.short=[dict(week=str(self.day),topic=t,question=t,lead='测试导语。'*8,
                         check='待复核。'*3,events=events) for t in TOPICS]
        self.full=[dict(r,body=self.body) for r in self.short]
        self.upgrade=[dict(week=r['week'],topic=r['topic'],body=self.body)
                      for r in self.short[:-1]]+[self.full[-1]]
        self.old=self.submit({},self.short[:-1])

    def submit(self, data, rows, serial=33):
        return integrate(data,self.issue,post(self.day,weekly=rows,serial=serial),self.day)[0]

    def test_upgrade_preserves_old_fields_and_retry(self):
        from dots_research import preserves
        from reader import body_sections,event_url
        saved=self.submit(self.old,self.upgrade,44)
        self.assertEqual(len(saved),7)
        self.assertEqual(saved,self.submit(saved,self.upgrade,55))
        self.assertEqual(saved,self.submit(saved,self.short[:-1]))
        self.assertEqual(saved,self.submit(saved,self.full))
        for rid,r in self.old.items():
            self.assertTrue(preserves(r,saved[rid]))
            self.assertFalse(preserves(r,dict(saved[rid],events=[])))
            self.assertEqual(saved[rid]['bodyComment'],44)
            self.assertEqual(saved[rid]['dotsComment'],33)
            html=''.join(x[2] for x in body_sections(rid,saved[rid]))
            self.assertIn('数据 &amp; 对照1',html)
            self.assertIn(event_url(rid,r['events'][0]).split('#')[1],html)
        hardware=saved['2026-12-28-ai-hardware']
        self.assertEqual((hardware['start'],hardware['end']),('2026-12-21','2026-12-27'))
        self.assertEqual(len(self.submit({},self.full)),7)
        self.assertNotIn('ai-hardware',missing({},self.day)['2026-12-21'])

    def test_no_partial_overwrite_or_bad_reference(self):
        saved=self.submit(self.old,self.upgrade)
        for patch_body in [dict(refs=[True]),dict(refs=[0]),dict(refs=[3]),dict(note='禁止'),
                           dict(paragraphs=['<script>']),dict(paragraphs=['短']),dict(refs=[1,1])]:
            rows=deepcopy(self.upgrade)
            rows[0]['body'][0].update(patch_body)
            with self.assertRaises(ValueError):
                self.submit(self.old,rows)
        for rows in [self.upgrade[:-1],self.upgrade[:-1]+[self.upgrade[0]],
                     [dict(self.upgrade[0],week='2026-12-21')]+self.upgrade[1:],
                     [dict(self.full[0],question='替换')]+self.upgrade[1:]]:
            with self.assertRaises(ValueError):
                self.submit(self.old,rows)
        other=deepcopy(self.upgrade)
        other[0]['body'][0]['heading']='换标题'
        with self.assertRaises(ValueError):
            self.submit(saved,other)

    def test_hardware_prior_exact_anchor_and_late_retry(self):
        from datetime import timedelta
        saved=self.submit(self.old,self.upgrade)
        tomorrow=self.day+timedelta(days=1)
        rows=[dict(topic='ai-hardware',prior=str(self.day),anchor='测试2',
                   question='新问题',read='新的独立证据。'*8,check='再次核查。'*3,
                   terms=['测试'],lens='二次核实。'*3,
                   sources=[dict(title='复核',date=str(tomorrow),url='https://example.org/3')])]
        after,daily=integrate(saved,self.issue,post(tomorrow,rows,self.upgrade),tomorrow)
        self.assertEqual(after,saved)
        self.assertEqual(daily['items'][0]['evidence'],'测试2')
        self.assertEqual(daily['items'][0]['report'],'2026-12-28-ai-hardware')

    def test_long_form_and_comment_limit(self):
        rows=deepcopy(self.full)
        rows[0]['body'][0]['paragraphs']=['正文'*700]*4
        self.assertEqual(len(self.submit({},rows)),7)
        rows[0]['body'][0]['paragraphs']=['正文'*750]*7
        with self.assertRaises(ValueError):
            self.submit({},rows)
