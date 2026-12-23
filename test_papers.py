import json
import unittest
from unittest.mock import patch
from papers.collect import parse, merge, item, enrich
from papers.publish import catalog


class Papers(unittest.TestCase):
    def test_byline(self):
        row = item('Anthropic','Test','https://www.anthropic.com/research/test')
        doc = dict(author=[{'@type':'Person','name':'A'}, {'@type':'Person','name':'B'}])
        with patch('papers.collect.fetch',return_value='<script type="application/ld+json">'+json.dumps(doc)+'</script>'):
            enrich(row)
        self.assertEqual(row['byline'],[dict(position=1,name='A'),dict(position=2,name='B')])
        self.assertNotIn('corresponding',row['byline'][0])

    def test_publication_dates(self):
        rows = list(parse('Figure','<a href="/news/helix"><time>September 17, 2026</time>Helix evaluation</a>'))
        self.assertEqual(rows[0]['published'],'2026-09-17')
        cards = list(parse('DeepSeek','[{"id":"deepseek-ai/x","lastModified":"2026-01-01","tags":["arxiv:2401.06066"]}]'))
        self.assertIsNone(cards[0]['published'])
        self.assertEqual(cards[0]['references'],['2401.06066'])

    def test_rollover_and_missing_sources(self):
        row = item('OpenAI','Test','https://openai.com/index/test/')
        first = merge([],{'OpenAI':([row,row],None)},'2026-10-01')
        self.assertEqual(len(first['candidates']),1)
        second = merge(first['candidates'],{'OpenAI':([],'down')},'2026-10-02')
        self.assertEqual(first['candidates'],second['candidates'])
        self.assertEqual(merge(second['candidates'],{},'2026-12-01')['candidates'],[])

    def test_public_content(self):
        data = catalog()
        self.assertTrue({'OpenAI','Anthropic','DeepSeek'} <= {w['company'] for w in data['works']})
        self.assertEqual({'AI','具身'}, {w['track'] for w in data['works']})
        self.assertEqual(len(data['works']), len({w['source'] for w in data['works']}))
        for w in data['works']:
            self.assertTrue(all(len(s)>=3 for s in w['sections']))
        self.assertTrue(all(p['links'] and p['bio'] for p in data['people']))
