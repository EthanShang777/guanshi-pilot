import unittest
from datetime import date
from copy import deepcopy
from disclosure_merge import merge


class PublicPair(unittest.TestCase):
    def test_exact_review(self):
        row=dict(day='2026-12-30',url='https://m.pedaily.cn/first/203480.shtml',company='宇生月伴',
                 stage='PRE-A轮',amount='近亿元',investors=['云启资本','交大AI未来基金'],review=False,source='pedaily')
        def run(events,r,names=()):
            state=dict(events=events,pendingReports=[r])
            merge(state,[],[],date(2026,12,30),lambda day:names)
            return state
        result=run([],row)
        event,=result['events']
        self.assertEqual(len(event['investors']),5)
        self.assertEqual(len(event['sources']),3)
        self.assertEqual(result,run(deepcopy(result['events']),row))
        self.assertFalse(run([],row,['上海宇生月伴智能科技有限公司'])['events'])
        for field in row:
            self.assertFalse(run([],dict(row,**{field:True if field=='review' else 'other'}))['events'])
