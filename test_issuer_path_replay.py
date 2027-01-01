from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import profile_projection as projection
import company_enrichment as enrichment


class IssuerPathTest(unittest.TestCase):
    def test_four_pinned_sources_in_a_clean_projection(self):
        reviews=projection.load(Path('reviewed-company-sectors.json'))
        self.assertEqual(len(reviews),4)
        with TemporaryDirectory() as folder:
            root=Path(folder)
            doc={'subsectorDecisions':{}}
            for k,r in reviews.items():
                d=r['decision']
                doc['subsectorDecisions'][k]=d
                row=dict(name=r['name'],registeredName=d['legal'],primaryId='unknown',
                         events=[e+[['dated financing data']] for e in r['events']])
                projection.store(root/f'company-{k[:2]}.json',{k:row})
                for bad in (dict(identityWarning=True),dict(registeredName='其他有限公司'),
                            dict(events=[]),dict(events=row['events']*2),dict(redirect='elsewhere')):
                    self.assertIsNone(projection.business_sector(k,dict(row,**bad),r,d,{}))
                self.assertIsNone(projection.business_sector(k,row,r,dict(d,hash='b'*64),{}))
                self.assertIsNone(projection.business_sector(k,row,r,d,dict(root='other')))
            projection.store(root/'doc.json',doc)
            projection.store(root/'company-lookup.json',[])
            projection.store(root/'company-directions.json',{})
            for _ in range(2):
                self.assertEqual(projection.apply(root,root/'doc.json'),(0,4))
                for k,r in reviews.items():
                    row=projection.load(root/f'company-{k[:2]}.json')[k]
                    self.assertEqual((row['primaryId'],row['sub']),(r['decision']['root'],r['decision']['raw']))
                    self.assertEqual(row['events'],[e+[['dated financing data']] for e in r['events']])
                    self.assertNotIn('profileEvidence',row)

    def test_original_remains_held_when_dependency_or_candidate_changes(self):
        key='a75628bc9d6d12bf6e6e3a0e'
        state={'deferredPublication':{key:{'dependencies':[{'batches':[2237]}],'changes':{'companies':{}}}}}
        before=deepcopy(state)
        self.assertTrue(enrichment.original_hold(key,state))
        self.assertEqual(state,before)
        self.assertFalse(enrichment.original_hold(key,{}))
