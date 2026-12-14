"""Offline acceptance examples transcribed from public first-party documents.

Each source contributes a short excerpt (at most 25 English words). These are
test fixtures, not company overrides or production source/domain assignments.
Live retrieval, ownership binding, and queue behavior have separate tests.
"""
import hashlib
import unittest
from urllib.parse import urlsplit

from classification_rules import propose
from company_classification import validate_proposal


CHECKED_AT = '2026-12-13T14:00:00Z'
CASES = (
    {
        'name': 'Figure AI', 'aliases': ['Figure'], 'root': 'robotics-automation',
        'url': 'https://www.figure.ai/news/introducing-figure-03',
        'quote': 'Today we’re introducing Figure 03, our 3rd generation humanoid robot.',
        'productName': 'Figure 03', 'directions': {'人形机器人'},
        'facets': {'forms': {'人形'}},
    },
    {
        'name': 'Figure AI', 'aliases': ['Figure'], 'root': 'robotics-automation',
        'url': 'https://www.figure.ai/news/helix',
        'quote': "We're introducing Helix, a generalist Vision-Language-Action (VLA) model that unifies perception, language understanding, and learned control",
        'productName': 'Helix', 'directions': {'具身基础模型', '具身智能模型', '机器人控制基础模型'},
        'facets': {'technology': {'视觉语言动作模型'}},
    },
    {
        'name': '灵巧智能DexRobot', 'aliases': ['灵巧智能', 'DexRobot'], 'root': 'robotics-automation',
        'url': 'https://www.dex-robot.com/newsInfo/detail/eae8474900190f8b',
        'quote': '灵巧智能DexRobot正式发布新一代高灵巧度灵巧手DexHand021 Pro',
        'productName': 'DexHand021 Pro', 'directions': {'灵巧手'}, 'facets': {},
    },
    {
        'name': 'Exa Labs, Inc.', 'aliases': ['Exa'], 'root': 'ai',
        'url': 'https://exa.ai/enterprise',
        'quote': 'Exa is a web search API built for that use.',
        'directions': {'搜索与检索API'}, 'facets': {},
    },
    {
        'name': 'Skild AI', 'aliases': [], 'root': 'robotics-automation',
        'url': 'https://skild.ai/blogs/s1',
        'quote': 'Today we are sharing manipulation results from our flagship robotic foundation model S1, built from the ground up as an in-context learner.',
        'productName': 'S1', 'directions': {'具身基础模型', '具身智能模型', '机器人控制基础模型'},
        'facets': {},
    },
    {
        'name': 'Relevance AI', 'aliases': [], 'root': 'ai',
        'url': 'https://relevanceai.com/docs/get-started/introduction',
        'quote': 'Relevance AI is a low/no-code platform where you can build AI agents and multi-agent teams that autonomously complete tasks, much like human employees.',
        'directions': {'智能体开发工具'}, 'facets': {},
    },
)


def replay(case):
    key = hashlib.sha256(case['name'].encode()).hexdigest()[:24]
    company = {'companyId': key, 'name': case['name'], 'aliases': case['aliases'],
               'rootId': case['root'], 'inEmbodiedTopic': case['root'] == 'robotics-automation',
               'officialDomains': [urlsplit(case['url']).hostname], 'sourceUrls': [case['url']]}
    pages = {case['url']: {'text': case['quote'], 'finalUrl': case['url'],
                          'retrievedAt': CHECKED_AT, 'links': []}}
    proposal = propose(company, pages)
    result = validate_proposal(company, proposal, pages, CHECKED_AT)
    return company, pages, result


class PublicSourceAcceptance(unittest.TestCase):
    def test_first_party_product_descriptions_have_grounded_names_and_paths(self):
        for case in CASES:
            with self.subTest(source=case['url']):
                company, pages, result = replay(case)
                self.assertIn(result['status'], {'verified', 'multi_business'}, result)
                self.assertEqual(result['rootId'], company['rootId'])
                self.assertEqual(result['companyId'], company['companyId'])
                matching = [p for p in result['products'] if p['direction'] in case['directions']]
                self.assertTrue(matching, result)
                self.assertEqual(len(result['products']), 1, result)
                product = matching[0]
                if 'productName' in case:
                    self.assertEqual(product['productName'], case['productName'], result)
                for facet, values in case['facets'].items():
                    self.assertTrue(values <= set(product[facet]), result)
                evidence = {e['id']: e for e in result['evidence']}
                self.assertTrue(product['evidenceRefs'])
                for ref in product['evidenceRefs']:
                    row = evidence[ref]
                    self.assertEqual(row['url'], case['url'])
                    self.assertIn(row['quote'], pages[case['url']]['text'])
                    self.assertEqual(row['sourceKind'], 'official_product')

    def test_missing_sources_cannot_reuse_acceptance_answers(self):
        for case in CASES:
            company, _, _ = replay(case)
            with self.subTest(company=company['name']):
                result = validate_proposal(company, propose(company, {}), {}, CHECKED_AT)
                self.assertNotIn(result['status'], {'verified', 'multi_business'})
                self.assertEqual(result['products'], [])


if __name__ == '__main__':
    unittest.main()
