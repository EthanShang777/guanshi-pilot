from unittest import TestCase
from unittest.mock import patch
from primary_review import audit
from industry_v2 import classify_population


class DuplicatePath(TestCase):
    def test_path_multiplicity_does_not_change_primary_review(self):
        item = dict(name='示例芯片', rootId='chips-computing', originalDirection='芯片半导体')
        path = dict(pathVerified=True, rootId=item['rootId'], group='芯片设计', direction='功率半导体')
        def run(products, subject=item):
            company = {'k': {'products': products}}
            with patch('primary_review.public_index', return_value=company):
                return audit({'k': subject}, {}, {}, {})[0]['k']
        a,b = [dict(path, productName=n) for n in ('二极管','MOSFET')]
        published = classify_population({'k': ('chips-computing','芯片半导体','示例芯片')},
                                        {'companyClassifications': {'k': {'products': [a,b]}}})
        self.assertEqual(run([a,b])[:3], list(published['k'][:3]))
        self.assertEqual(run([a])[:3], run([a,b])[:3])
        self.assertEqual(run([a,b], dict(item, identityCandidates=['x']))[3], 'hold')
        self.assertEqual(run([a,dict(b,direction='芯片封装')])[3], 'needs_evidence')
        self.assertEqual(run([a,dict(b,rootId='industrial')])[3], 'needs_evidence')
