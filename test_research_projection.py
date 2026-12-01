import unittest
from research_projection import project_profiles


class ResearchProjectionTest(unittest.TestCase):
    def test_mapping_uses_confirmed_alias_and_preserves_ambiguity_and_no_financing(self):
        def company(name, *aliases):
            return {'name': name, 'events': [{'aliases': aliases}]}
        def profile(name):
            return {'name': name, 'asof': '2026-11', 'question': '是否已过验收？',
                    'claims': [{'text': '厂商称已交付。', 'sources': [{'url': 'https://example.org/report'}]}]}
        companies = {'one': company('法定名', '简称'), 'two': company('同名'), 'three': company('同名')}
        mapped, audit = project_profiles(companies, [profile('简称 / English'), profile('同名'), profile('独立档案')], {},
                                         lambda name: 'archive-'+name, lambda kind, name: 'new-id')
        self.assertEqual(mapped['one']['documents'][0]['name'], '简称 / English')
        self.assertEqual(mapped['new-id']['documents'][0]['name'], '独立档案')
        self.assertEqual(audit['items'][1]['mapping'], '待核')
        self.assertEqual(companies['new-id']['events'], [])
        self.assertNotIn('commercial', mapped['one']['fields'])


if __name__ == '__main__':
    unittest.main()
