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

    def test_published_research_id_survives_new_financing_name_candidates(self):
        name = '松灵机器人 / AgileX'
        companies = {'generic': {'name': '机器人', 'events': []},
                     'exact': {'name': 'AgileX', 'events': []}}
        claim = {'text': '原档陈述', 'sources': [{'url': 'https://example.org/original'}]}
        profile = {'name': name, 'asof': '2026-11', 'question': '主体待核', 'claims': [claim]}
        review = {'independent': {name: 'published'}}
        for only in ('generic', 'exact'):
            with self.subTest(candidate=only):
                rows = {only: companies[only]}
                mapped, audit = project_profiles(rows, [profile], {}, lambda _: 'archive',
                                                 lambda *_: 'published', review=review)
                self.assertEqual(mapped['published']['documents'][0]['claims'], [claim])
                self.assertEqual(audit['items'][0]['candidates'], [only])
                self.assertTrue(rows['published']['researchOnly'])
                self.assertEqual(rows['published']['events'], [])
                self.assertEqual(audit['redirects'], {})
                self.assertNotIn(only, mapped)


if __name__ == '__main__':
    unittest.main()
