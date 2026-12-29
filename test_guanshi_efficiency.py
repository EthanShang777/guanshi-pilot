import unittest
from guanshi_efficiency import delta, totals, capture, FIXED

A, B = FIXED


def snapshot(run, a, b):
    return dict(rows={A:a,B:b}, run=run, websites=[], products=[], productSources=[])


class Measurement(unittest.TestCase):
    def setUp(self):
        self.old = snapshot('70',[3,2,3],[3,3,3])
        self.new = snapshot('71',[3,3,3],[3,3,3])

    def test_net_and_gross_distinct(self):
        self.new['rows'][B] = [2,3,3]
        d = delta(self.old, self.new)
        self.assertEqual((d['net'], d['newComplete'], d['lossIds']), (0,1,[B]))
        self.assertEqual(d['gaps'], dict(industry=1,company=0,business=0))

    def test_join_deduplicates_across_fields(self):
        self.new.update(websites=[A], products=[[A,'p'],[A,'p']], productSources=[[A,'u']])
        d = delta(self.old, self.new)
        self.assertEqual(d['added'], dict(industry=0,company=1,business=0,products=1,productSources=1,websites=1))
        self.assertEqual((d['improved'], d['net']), (1,1))

    def test_no_stale_or_missing_rows(self):
        for old in (self.new, dict(self.old, rows={A:[3,2,3]})):
            with self.assertRaises(ValueError):
                delta(old,self.new)
        for grade in (True,4,None):
            with self.assertRaises(ValueError):
                totals({A:[3,3,grade]})

    def test_reject_inconsistent_shards_and_event_loss(self):
        def get(name, token):
            if name.startswith('website-') and name != 'website-progress.json':
                return dict(run='71',facts={})
            return fixtures[name]
        fixtures = {'publication-coverage.json':self.new,
                    'company-coverage.json':dict(run='71',publicationGuard=1,companies=2),
                    'website-progress.json':dict(run='71',verified=0),
                    'recent-financing-company-audit.json':dict(run='71',linkageErrors=0)}
        for k,e in FIXED.items():
            fixtures['company-'+k[:2]+'.json']={k:dict(events=[['deal.html?id='+e]])}
        def read():
            return capture({'companies':{}}, get, lambda *_: None)
        self.assertEqual(read()['run'],'71')
        fixtures['company-62.json'][A]['events']=[]
        with self.assertRaises(ValueError):
            read()
        fixtures['website-progress.json']['run']='70'
        with self.assertRaisesRegex(ValueError,'Inconsistent'):
            read()


class RetryPriority(unittest.TestCase):
    def test_only_an_unchanged_entirely_blocked_attempt_is_demoted(self):
        from datetime import datetime, timezone, timedelta
        from profile_batch import blocked_retry
        now = datetime.now(timezone.utc)
        url = 'https://example.org/issuer'
        error = dict(url=url, reason='source paused after rate limit')
        result = dict(status='fetch_error', sourceCount=0, checkedAt=now.isoformat(),
                      fetchErrors=[error, dict(url='https://www.qcc.com/', reason='Excluded registry')])
        self.assertTrue(blocked_retry(result, now, [url]))
        self.assertFalse(blocked_retry(result, now, [url, 'https://example.org/new']))
        self.assertFalse(blocked_retry(result, now+timedelta(days=7), [url]))
        self.assertFalse(blocked_retry(dict(result, sourceCount=1), now, [url]))
        self.assertFalse(blocked_retry(dict(result, status='identity_conflict'), now, [url]))
        result['fetchErrors'].append(dict(url=url, reason='timeout'))
        self.assertFalse(blocked_retry(result, now, [url]))

    def test_only_unique_completed_attempts_count(self):
        import json
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from guanshi_efficiency import activity
        before = snapshot('70',[3,3,1],[2,3,3])
        after = snapshot('71',[3,3,3],[2,3,3])
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def save(name, obj):
                (root/(name+'.json')).write_text(json.dumps(obj))
            save('report', dict(attempted=1,selected=12))
            save('coverage-sample', dict(run='70',attempted={A:['original',[3,3,1]]}))
            save('business-report',dict(readDecisions=[dict(id=A),dict(id=B)],reviewEvidenceIds=[B]))
            save('subsector-sample',dict(projects=[A],listed=[B]))
            stats = activity(root,before,after,{})
            self.assertEqual((stats['distinctCheckedLowerBound'],stats['productCheckedIds'],
                              stats['productCohortNewComplete']), (2,1,1))
            self.assertEqual(stats['productCheckedByGaps'], {'0':0,'1':1,'2':0,'3':0})
            save('coverage-sample', dict(run='70',attempted={A:['original',[3,3,1]],B:['reserved',[2,3,3]]}))
            self.assertEqual(activity(root,before,after,{})['productCheckedByGaps']['1'],2)
            save('coverage-sample', dict(run='69',attempted={A:['original',[3,3,1]]}))
            self.assertNotIn('distinctCheckedLowerBound',activity(root,before,after,{}))


class ProductFunnel(unittest.TestCase):
    def test_distinct_input_companies_and_live_product_growth(self):
        from guanshi_efficiency import product_outcomes
        old=snapshot('70',[3,2,3],[3,3,3])
        old['products']=[[A,'p1']]
        new=snapshot('71',[3,3,3],[3,3,3])
        new['products']=[[A,'p1'],[A,'p2'],[A,'p3'],[B,'p4']]
        self.assertEqual(product_outcomes(old,new,{A}),
                         dict(newProducts=2,improvedProductCompanies=1,firstProductCompanies=0))
