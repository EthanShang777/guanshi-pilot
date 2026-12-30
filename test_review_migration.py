from copy import deepcopy
from datetime import datetime, timezone
import unittest
import classification_worker as w
from classification_compat import FIXED_REVIEW_TRANSITION
from industry_v2 import resolve


class FixedReviewMigration(unittest.TestCase):
    def test_exact_scope(self):
        prev, nxt = FIXED_REVIEW_TRANSITION
        now = datetime.now(timezone.utc)
        k='a'*24
        co=dict(companyId=k,id=k,name='示例企业',rootId='industrial',seedSourceUrls=[])
        state={}
        w.reconcile_inventory(state,{k:co},prev,now)
        item=state['companies'][k]
        item.update(status='rule_unmatched',result=dict(status='rule_unmatched',reason='保留',validatedRuleVersion=prev))
        def check(v=nxt, company=co, **changes):
            copy=deepcopy(state)
            copy['companies'][k].update(changes)
            w.reconcile_inventory(copy,{k:company},v,now)
            return copy['companies'][k]
        self.assertEqual(check()['result'],item['result'])
        self.assertEqual(check()['nextCheckAt'],item['nextCheckAt'])
        self.assertEqual(check(company=co|dict(name='新企业'))['status'],'queued')
        self.assertEqual(check(v='future')['status'],'queued')
        self.assertEqual(check(inputHash='wrong')['status'],'queued')
        self.assertEqual(check(active=False)['status'],'queued')
        self.assertEqual(check(ruleVersion='unexpected')['status'],'queued')

    def test_fact_compatibility(self):
        prev,nxt=FIXED_REVIEW_TRANSITION
        co=dict(id='x',companyId='x',name='样本')
        result=dict(companyId='x',name='样本',validatedRuleVersion=prev,status='verified')
        t=dict(active=True,company=co,ruleVersion=nxt,status='verified',lastVerified=result,
               inputHash=w.digest(dict(company=co,version=nxt)),result=result)
        self.assertTrue(w._compatible_fixed_fact(t,result,nxt))
        for change in [dict(active=False),dict(inputHash='wrong'),dict(result={}),
                       dict(company=co|dict(name='other')),dict(ruleVersion='unexpected')]:
            self.assertFalse(w._compatible_fixed_fact(t|change,result,nxt))
        self.assertFalse(w._compatible_fixed_fact(t,result|dict(companyId='another'),nxt))
        self.assertFalse(w._compatible_fixed_fact(t,result,'future'))

    def test_preserve_software_root(self):
        k='158eb1dee154ba6eb0957123'
        rows=[('数据与云服务','数据库'),('数据与云服务','数据治理')]
        for pairs in (rows,rows[::-1]):
            self.assertEqual(resolve(k,'宝兰德','software-enterprise','行业信息化',pairs)[:3],
                             ('software-enterprise','待细分',''))
        for key,name,raw,paths in [('different','宝兰德','行业信息化',rows),
                                   (k,'异名','行业信息化',rows),
                                   (k,'宝兰德','待核',rows),
                                   (k,'宝兰德','行业信息化',rows+[('其他','芯片')])]:
            self.assertEqual(resolve(key,name,'software-enterprise',raw,paths)[0],'unknown')
