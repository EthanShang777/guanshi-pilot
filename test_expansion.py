import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import sys

import history_queue
import update
from history_worker.expansion import capture
from record_identity import stable_id


class ExpansionTests(unittest.TestCase):
    def test_increment_and_replay(self):
        state = {"events":[]}
        rows = [("/flash/20261212-90001.html","2026-12-12","甲科技成功完成天使轮融资","由甲资本领投。")]
        update.apply(state,rows)
        snapshot = json.dumps(state)
        update.apply(state,rows)
        self.assertEqual(snapshot,json.dumps(state))
        self.assertEqual(state["events"][0]["company"],"甲科技")
        self.assertIsNone(update.issuer("甲科技计划成功完成天使轮融资"))
        state["events"].append(dict(state["events"][0],id="other"))
        review=[]
        update.apply(state,[(rows[0][0].replace("90001","90002"),*rows[0][1:])],review)
        self.assertEqual(len(review),1)
        self.assertEqual(len(state["events"]),2)

    def test_route(self):
        with TemporaryDirectory() as tmp:
            args = (Path(tmp),"pedaily:1","https://m.pedaily.cn/vc/vc/1.html","甲资本",
                    "company","甲科技",stable_id("company","x"),"2026-12-12","天使轮融资",
                    [("vc","1","甲资本","source")])
            self.assertEqual(capture(*args,{})["action"],"candidate")
            index={("甲","2026-12-12","天使轮"):{("x","event")}}
            self.assertEqual(capture(*args,index)["eventIds"],["event"])
            index[("甲","2026-12-11","A轮")]={("x","event2")}
            self.assertEqual(capture(*args,index)["action"],"review")
            self.assertEqual(len(list(Path(tmp).rglob("*.json"))),1)

    def test_predeploy_rejects_drift(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            snapshot=root/"snapshot.json"
            history_queue.save(snapshot,{"web":{"records/deal-aa.json:abc":history_queue.digest({"a":1})}})
            with patch.object(sys,"argv",["history_queue.py","build-check",tmp,tmp]):
                with patch.object(Path,"read_bytes",autospec=True,side_effect=lambda p: snapshot.read_text().encode() if p==snapshot else b'{"abc":{"a":2}}'):
                    with self.assertRaisesRegex(ValueError,"before deployment"):
                        history_queue.main()
            self.assertEqual(json.loads((root/"build-differences.json").read_text())[0]["id"],"abc")


class HistoricalReuseTest(unittest.TestCase):
    def test_old_files_and_conflicting_rounds(self):
        from history_worker.reuse import Decisions
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ['2026-11-26-portfolio-67.csv', '2026-12-07-test-809.csv']:
                (root/name).write_text('company_id,event_id,company_name,date_key,round,sources_json,date_kind\nc,e,甲公司,2020-01-01,A轮,[],列表\n')
            history = Decisions(root, before=754)
            self.assertEqual(history.files, 1)
            item = dict(company='甲公司',date='2021-01-01',round='A轮',companyIds=['c'],
                        companyLinks=[dict(text='甲公司',url='https://www.qcc.com/firm/'+'a'*32+'.html')],
                        amount='-',sourceActors=[dict(text='甲资本')])
            item['candidates'] = [dict(date='2021-01-01',daysApart=0,round='股权融资',companyId='c',
                                      eventId='e1',sourceOverlap=[]),
                                  dict(date='2021-01-20',daysApart=19,round='天使轮',companyId='c',
                                      eventId='e2',sourceOverlap=['甲资本','乙资本'])]
            self.assertEqual(history.decide(item)[0], 'cross_reference')

    def test_review_cannot_silently_rebind(self):
        from history_worker.review_memory import Reviews
        row = dict(source='https://example.org/a',company='甲公司',date='2020-03-01',
                   round='天使轮',amount='1亿元',rawActor='甲',rawCoInvestors='乙',
                   companyLinks=[{'url':'https://example.org/issuer'}],eventId='e')
        memory = Reviews()
        memory.learn(row,row['source'],12)
        active = {'e':{'company_id':'c'}}
        self.assertEqual(memory.resolve(row,active),('reuse','c','e'))
        self.assertIsNone(memory.resolve(row | {'amount':'2亿元'},active))
        self.assertEqual(memory.resolve(row | {'companyLinks':[]},active)[0],'review')
        self.assertEqual(memory.resolve(row,{})[0],'review')
        memory.learn(row | {'eventId':'other'},row['source'],13)
        self.assertEqual(memory.resolve(row,active)[0],'review')

    def test_cny_preserves_qualifiers(self):
        from history_worker.reuse import cny
        self.assertEqual(cny('2亿人民币'),cny('20000万元'))
        for value in ['近亿元','2亿美元','估值2亿元','约2亿元','-']:
            self.assertIsNone(cny(value))

    def test_previous_source_requires_two_shared_partners(self):
        from history_worker.reuse import Decisions
        with TemporaryDirectory() as tmp:
            history=Decisions(Path(tmp),before=800)
            history.rows['known']={'company_id':'c'}
            history.add_review(dict(rawCompany='甲公司',rawDate='2020-01-01',rawRound='A轮',
                                    rawCoInvestors='甲资本，乙资本',companyId='c',eventId='known',source='old'))
            row=dict(company='甲公司',date='2020-01-01',round='A轮',companyIds=['c'],
                     companyLinks=[dict(text='甲公司',url='https://www.qcc.com/firm/'+'a'*32+'.html')],
                     rawCoInvestors='甲资本，乙资本',source='new',sourceActors=[dict(text='丙')],amount='-')
            self.assertEqual(history.decide(row),('match','c','known'))
            self.assertNotEqual(history.decide(row | {'rawCoInvestors':'甲资本'})[2],'known')
            self.assertNotEqual(history.decide(row | {'source':'old'})[2],'known')

    def test_fail_closed_when_source_dates_or_roles_conflict(self):
        from history_worker.reuse import Decisions, flag_mixed
        with TemporaryDirectory() as tmp:
            history=Decisions(Path(tmp),before=800)
            item=dict(company='甲公司',date='2020-01-01',round='A轮',companyIds=['c'],
                      companyLinks=[dict(text='甲公司',url='https://www.qcc.com/firm/'+'a'*32+'.html')],
                      sourceActors=[dict(text='甲基金')],amount='-')
            self.assertEqual(history.decide(item)[0],'candidate')
            nearby=dict(round='B轮',companyId='c',daysApart=27,date='2020-01-28',
                        eventId='near',managerOverlap=True,sourceOverlap=[],amount='未披露')
            self.assertEqual(history.decide(item | {'candidates':[nearby]})[0],'review')
            history.master_through='2019-12-31'
            self.assertEqual(history.decide(item)[0],'review')
            history.master_through='2020-02-01'
            flag_mixed([item,item | {'round':'股权转让'}])
            self.assertEqual(history.decide(item)[0],'review')
