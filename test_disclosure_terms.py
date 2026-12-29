"""Generic disclosures with no dependency on the manual December corrections."""
from copy import deepcopy
from datetime import date
import unittest
from unittest.mock import patch

from disclosure_feeds import observation
from disclosure_merge import merge
from disclosure_terms import check_intake, financing_amount, investors
from update import apply

DAY = '2026-12-23'
PATH = '/flash/20261223-1234567.html'
URL = 'https://m.pedaily.cn/first/1234567.shtml'
TITLE = '样本科技完成数千万元Pre-A++轮融资'
BODY = TITLE + '。本轮由甲方创投领投，乙方投资、丙方集团跟投。'


class Terms(unittest.TestCase):
    def test_one_round_total(self):
        for title, body, amount in (
            ('示例完成C轮2亿元战略融资','示例完成C轮合计2亿元战略融资。','2亿元'),
            ('示例完成亿元级A+轮融资','','亿元级'),
            ('示例完成近5亿元股权融资','','近5亿元'),
            ('示例完成超1亿美元Pre-IPO轮融资','','超1亿美元'),
            ('示例宣布获得数亿元级种子轮融资','','数亿元级'),
            ('示例完成数千万元B3轮融资','','数千万元'),
            ('示例获得C2轮融资','本轮融资金额为5,500万美元。','5,500万美元'),
            ('示例完成超亿元战略轮融资','本轮由甲资本和乙基金共同投资。','超亿元'),
            ('示例完成2亿元B轮融资','完成B轮合计2亿元融资。此前完成1亿元A轮融资。','2亿元'),
        ):
            with self.subTest(title=title):
                self.assertEqual(financing_amount(title,body),amount)

    def test_never_fall_back_to_headline_on_scope_risk(self):
        for title, body in (
            ('完成近3亿元新一轮融资','本次合计近3亿元的新一轮融资及股权交易。'),
            ('获得1亿元投资','股权转让与增资共计1亿元。'),
            ('完成亿元级A轮融资','本轮融资包括部分老股转让。'),
            ('完成2亿元A轮融资','本轮领投方出资2亿元。'),
            ('完成2亿元A轮融资','甲资本出资2亿元。'),
            ('完成2亿元A轮融资','本轮融资金额为3亿元。'),
            ('完成2亿元A轮融资','公司完成A3轮融资。'),
            ('完成A轮融资','公司完成A轮和B轮合计2亿元融资。'),
            ('完成亿元级融资','完成两轮融资，合计1亿元。'),
            ('预计完成2亿元B轮融资',''),
            ('完成亿元级融资','融资首次交割。'),
            ('完成A轮融资','本次融资金额为2亿元，本轮融资金额为3亿元。'),
            ('完成C轮融资','上轮融资金额为1亿元。估值为2亿元。'),
        ):
            with self.subTest(body=body):
                self.assertEqual(financing_amount(title,body),'')

    def test_roles(self):
        self.assertEqual(investors('本轮投资方包括（排名不分先后）：山河创投、青山投资。'),['山河创投','青山投资'])
        self.assertEqual(investors('本轮融资高山创投、清水基金作为领投方，夏山资本参与投资。'),
                         ['高山创投','清水基金','夏山资本'])
        self.assertEqual(investors('本轮融资由甲创投和乙产融参与投资。'),['甲创投','乙产融'])
        self.assertEqual(investors('本轮由甲公司、乙公司共同注资。'),['甲公司','乙公司'])
        self.assertEqual(investors('本轮由甲基金、老股东乙基金联合领投，丙创投等机构跟投，老股东丁资本、戊资本持续追加，己财务顾问。'),
                         ['甲基金','乙基金','丙创投','丁资本','戊资本'])
        self.assertEqual(investors('由甲投资旗下乙产业基金领投，老股东春风资本第三次加注。此前由历史基金领投。'),
                         ['乙产业基金','春风资本'])
        self.assertEqual(investors('本轮融资由和合基金、国科嘉和、林洋与君共同投资。'),['和合基金','国科嘉和','林洋与君'])
        self.assertEqual(investors('本轮由某头部基金领投。甲资本担任财务顾问，乙方拟出资。'),[])
        self.assertEqual(investors('此前由甲资本领投。上轮由乙资本领投。丙资本未参与投资。'),[])
        self.assertEqual(investors('连续完成两轮融资。甲基金领投，乙基金跟投。'),[])
        self.assertEqual(investors('老股东天河创投未追加投资，清江基金不再跟投。'),[])

    def primary(self):
        state={'events':[]}
        apply(state,[(PATH,DAY,TITLE,BODY)])
        return state

    def feed(self):
        return observation('pedaily',DAY,URL,TITLE,BODY[:-1]+'，老股东星光投资第三次加注。')

    def join(self,state,rows,fresh=True):
        feed={'pedaily':{'rows':rows}}
        merge(state,[],[feed],date.fromisoformat(DAY),lambda _:set(),fresh={'1234567'} if fresh else set())

    def test_new_link_replay_and_provenance(self):
        state=self.primary()
        self.join(state,[self.feed()])
        e,=state['events']
        self.assertEqual(e['investors'],['甲方创投','乙方投资','丙方集团','星光投资'])
        self.assertEqual(e['investorSources'],{'星光投资':URL})
        before=deepcopy(state)
        apply(state,[(PATH,DAY,TITLE,BODY)])
        self.join(state,[self.feed()])
        self.assertEqual(before,state)
        check_intake(state['events'],[(PATH,DAY,TITLE,BODY)],{'1234567'})

    def test_supplement_does_not_use_a_previous_addition_as_an_anchor(self):
        state=self.primary()
        other=dict(self.feed(),url='https://m.pedaily.cn/first/2222.shtml')
        other['investors']=other['currentInvestors']=['甲方创投','星光投资','误入投资']
        self.join(state,[self.feed(),other])
        self.assertNotIn('误入投资',state['events'][0]['investors'])

    def test_insufficient_or_conflicting_supplements(self):
        for change in [dict(amount='2亿元'),dict(stage='PRE-A轮'),dict(day='2026-12-22'),dict(company='另一公司'),
                       dict(review=True),dict(currentInvestors=[]),dict(currentInvestors=['甲方创投','星光投资']),
                       dict(url='https://example.org/'),dict(currentInvestors=['甲方创投','乙方投资','不存在'])]:
            state=self.primary()
            self.join(state,[dict(self.feed(),**change)])
            self.assertEqual(len(state['events'][0]['investors']),3,change)
        state=self.primary()
        self.join(state,[self.feed()],False)
        self.assertEqual(len(state['events'][0]['investors']),3)

    def test_published_review_survives_retry(self):
        state=self.primary()
        e=state['events'][0]
        e['investors']=[]
        del e['amount_display']
        with patch('update.pinned',return_value=True):
            apply(state,[(PATH,DAY,TITLE,BODY)])
        self.assertEqual(e['investors'],[])
        self.assertNotIn('amount_display',e)

    def test_retry_fills_blanks_without_duplicating_old_spellings(self):
        state=self.primary()
        e=state['events'][0]
        e['investors']=['甲方创投领投','乙方投资、丙方集团跟投']
        del e['amount_display']
        apply(state,[(PATH,DAY,TITLE,BODY)])
        self.assertEqual(e['amount_display'],'数千万元')
        self.assertEqual(len(e['investors']),2)

    def test_no_second_pass_links_based_on_supplement_alone(self):
        state=self.primary()
        other=dict(self.feed(),url='https://m.pedaily.cn/first/7654.shtml')
        other['investors']=other['currentInvestors']=['星光投资','其他基金']
        self.join(state,[self.feed(),other])
        before=deepcopy(state)
        self.join(state,[self.feed(),other])
        self.assertEqual(before,state)
        self.assertNotIn(other['url'],state['events'][0]['sources'])

    def test_price_after_investors(self):
        self.assertEqual(investors('本次完成由山海资本、云朵创投等机构共同投资的数亿元A轮融资。'),
                         ['山海资本','云朵创投'])
        self.assertEqual(financing_amount('完成千万级美元A轮融资',''),'千万级美元')

    def test_pre_sync_checks(self):
        for change in [dict(amount_display='10亿元'),dict(investors=['误拼的机构']),dict(investorSources={'虚构':'https://example.org'})]:
            state=self.primary()
            state['events'][0].update(change)
            with self.assertRaises(ValueError):
                check_intake(state['events'],[(PATH,DAY,TITLE,BODY)],{'1234567'})

class NamedLists(unittest.TestCase):
    def test_counted_group_is_not_a_party(self):
        text='近日，甲公司宣布完成60亿元A轮融资，20余家产业和财务投资机构参投，包括：甲基金、西子联合等产业资本，以及乙投资、丙资本等财务投资者，丁集团持续参投。'
        self.assertEqual(investors(text),['甲基金','西子联合','乙投资','丙资本','丁集团'])
        self.assertEqual(investors('本轮融资由甲乙集团及下属杭州科创公司领投，老股东天地创投连续三轮追加投资。'),
                         ['甲乙集团','杭州科创公司','天地创投'])
