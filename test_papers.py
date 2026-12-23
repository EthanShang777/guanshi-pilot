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

    def test_limits_and_priority(self):
        from papers.edition import extend,ROOT,PRIORITY
        from copy import deepcopy
        from tempfile import TemporaryDirectory
        from pathlib import Path
        packet=json.loads((ROOT/'editions/2026-12-23-51268304398.json').read_bytes())
        packet['items'][0]['article'].update(json.loads((ROOT/'revisions/paper-6f16340ca6b081b4.json').read_bytes()))
        def add(company,host,track='AI'):
            item=deepcopy(packet['items'][0])
            i=len(packet['items'])
            item['article'].update(id='paper-'+str(i).zfill(16),title='Study '+str(i),company=company,
                                   source='https://'+host+'/research/'+str(i),track=track)
            item['people']=[]
            packet['items'].append(item)
        self.assertEqual(PRIORITY,{'DeepSeek','OpenAI','Anthropic'})
        for _ in range(3):
            add('OpenAI','openai.com')
            add('Anthropic','www.anthropic.com')
            add('DeepSeek','github.com/deepseek-ai')
        add('Figure','www.figure.ai','具身')
        with TemporaryDirectory() as tmp:
            f=Path(tmp)/'packet.json'
            f.write_text(json.dumps(packet))
            self.assertEqual(len(extend([],[],[f])),2)
            add('NVIDIA','research.nvidia.com')
            f.write_text(json.dumps(packet))
            with self.assertRaisesRegex(ValueError,'weekly limit'):
                extend([],[],[f])

    def test_stale_and_untrusted(self):
        from datetime import date
        from papers.sources import recent
        from papers.edition import valid_source
        with self.assertRaisesRegex(ValueError,'stale'):
            list(recent({'day':'2026-12-20'},[],date(2026,12,23)))
        self.assertFalse(valid_source('OpenAI','https://openai.com.evil.invalid/x'))
        self.assertFalse(valid_source('DeepSeek','https://github.com/unrelated/x'))
        self.assertFalse(valid_source('Anthropic','https://www.anthropic.com/x?access=secret'))

    def test_evidence_and_expiry(self):
        from papers.professional import validate,apply
        from datetime import date
        record=dict(work='example',name='Example Person',status='intent',org='Example',
                    fact='本人宣布正在筹备成立一家新公司。',title='公开原帖',
                    url='https://www.linkedin.com/posts/example-123',checked='2026-12-23',announced='2026-12-01')
        validate(record)
        for change in [dict(announced='2025-12-23'),dict(fact='关注创业信息'),dict(status='background',announced=''),
                       dict(url='https://www.linkedin.com/messaging/123'),
                       dict(url='https://x.com/abc/status/123?token=123'),dict(url='javascript:alert(1)')]:
            with self.assertRaises(ValueError):
                validate(dict(record,**change))
        with patch('papers.professional.FILE') as mock:
            mock.read_text.return_value=json.dumps([record])
            p=dict(work='example',name='Example Person')
            apply([p],date(2027,3,10))
            self.assertNotIn('profile',p)
            apply([p],date(2026,12,23))
            self.assertEqual(p['profile'],record)

    def test_lookup_requires_identical_source(self):
        from papers.lookup import lookup
        evidence=dict(url='https://example.edu/researcher',status='background',org='Example',fact='从事机器人研究。',announced='')
        check=dict(verified=True,status='background',announced='',url='https://other.edu/researcher')
        with patch('papers.lookup.search',side_effect=[evidence,check]):
            with self.assertRaisesRegex(ValueError,'cross-check'):
                lookup(dict(name='Example Person',work='example'),dict(title='Example',company='Example'))

    def test_contribution_scope(self):
        from papers.practice import validate
        from datetime import date
        people=catalog()['people']
        p=next(p for p in people if p['name']=='Chenggang Zhao')
        evidence=next(r for r in p['practice'] if r['kind']=='代码贡献')
        today=date(2026,12,23)
        validate(evidence,today,True)
        for change in [dict(url='https://github.com.evil.invalid/a/b'),
                       dict(url='https://github.com/a/b?token=abc'),dict(date=''),
                       dict(date='2026-12-24'),dict(kind='公开动态'),
                       dict(fact='近期可能出来创业'),dict(email='example')]:
            with self.assertRaises(ValueError):
                validate(dict(evidence,**change),today,True)
        self.assertFalse(any(r['kind']=='代码贡献' for p in people if p['name']=='Damai Dai'
                             for r in p.get('practice',[]) if 'knowledge-neurons' in r['url'] and '/pull/' not in r['url']))

    def test_project_tracking(self):
        from papers.practice_scan import merged
        from datetime import date
        data=[dict(author=dict(login='Example'),createdAt='2026-12-02',url='https://github.com/dev/project/pull/1'),
              dict(author=dict(login='Unknown'),createdAt='2026-12-02',url='https://github.com/dev/project/pull/2'),
              dict(author=dict(login='Example'),createdAt='2024-11-02',url='https://github.com/dev/project/pull/3')]
        with patch('papers.practice_scan.TODAY',date(2026,12,23)),patch.dict('os.environ',GH_TOKEN='example'),patch('subprocess.check_output',return_value=json.dumps(data)):
            rows=list(merged(dict(work='w',name='name'),'dev/project','Example'))
            self.assertEqual([r['url'] for r in rows],[data[0]['url']])

    def test_report_archive(self):
        from papers.archive import read_archive,validate
        rows=read_archive()
        self.assertGreaterEqual(sum(r['company']=='Anthropic' for r in rows),270)
        self.assertGreaterEqual(sum(bool(r['pdf']) for r in rows),52)
        self.assertTrue(any(r['company']=='DeepSeek' and r['kind']=='研究报告' for r in rows))
        for change in [dict(url='file:///x'),dict(pdf='https://unknown.invalid/example.pdf'),
                       dict(zh='only English'),dict(guide='<script>'),dict(body='not an index')]:
            with self.assertRaises(ValueError):
                validate(dict(rows[0],**change))

    def test_openai_report_feed(self):
        from papers.report_sources import openai_feed
        xml='<rss><channel>'+''.join('<item><title>'+title+'</title><link>https://openai.com/index/test</link><pubDate>Thu, 23 Apr 2026 00:00:00 GMT</pubDate></item>' for title in ('Model System Card','Report from the hackathon','General news'))+'</channel></rss>'
        self.assertEqual([r['title'] for r in openai_feed(xml)],['Model System Card'])


class DeepReading(unittest.TestCase):
    def test_all_studies_have_evidence_and_interventions(self):
        from papers.depth import canonical
        rows=catalog()['works']
        self.assertTrue({'j-space','oversight','helix','claude-rct','rt2','diffusion-policy','moe',
                         'transformer','paper-6f16340ca6b081b4'}<={w['id'] for w in rows})
        for w in rows:
            self.assertGreaterEqual(len(w['sections']),12)
            self.assertGreaterEqual(sum(len(canonical(t)) for s in w['sections'] for t in s[1:]),4650)
            self.assertEqual(len(w['references']),len(w['sections']))
            self.assertTrue(all(item and all(url.startswith('https://') for _,url in item) for item in w['references']))
            self.assertGreaterEqual(len(w['tables']),2)
            if w['id']!='j-space':
                self.assertTrue(w['lab'] and w['comparison'])

    def test_workflow_contract(self):
        from papers.edition import ROOT
        from papers.depth import validate,publishable
        from copy import deepcopy
        d=json.loads((ROOT/'revisions/transformer.json').read_bytes())
        validate(d)
        for patch in [dict(kind='eval'),dict(step=0),dict(kind='inverse',min=0),dict(a=0),dict(kind='linear',a=float('nan'))]:
            change=deepcopy(d)
            change['lab'].update(patch)
            with self.assertRaises(ValueError):
                validate(change)
        change=deepcopy(d)
        change['tables'][0]['after']=d['lab']['after']
        with self.assertRaises(ValueError): validate(change)
        change=deepcopy(d)
        change['sections'][0][1]=change['sections'][1][1]
        with self.assertRaises(ValueError): validate(change)
        d['pointers']=[dict(label='第 '+str(i)+' 组实验',quote='Independent original evidence number '+str(i)+' for this section.') for i in range(len(d['sections']))]
        pages=[p['quote'] for p in d['pointers']]
        pub=publishable(d,' '.join(pages),pages)
        self.assertEqual([p['page'] for p in pub['pointers']],list(range(1,len(pages)+1)))
        self.assertNotIn('quote',pub['pointers'][0])
        with self.assertRaisesRegex(ValueError,'unmatched'):
            publishable(d,' '.join(pages[1:]),pages)
        with self.assertRaisesRegex(ValueError,'eight distinct'):
            publishable(dict(d,pointers=[d['pointers'][0]]*len(pages)),' '.join(pages),pages)

    def test_review_binds_evidence_and_final_article(self):
        import tempfile
        from pathlib import Path
        from papers.promote import stage
        from papers.weekly import TODAY
        from papers.depth import CHECKS,VERSION,digest
        row={'article':{'source':'https://openai.com/index/sample/','sections':[[]]*13}}
        r={'source':row['article']['source'],'status':'passed','version':VERSION,
           'evidence':['evidence '+str(i) for i in range(13)],'source_sha256':'a'*64,
           'sha256':digest(row),'reviews':[dict.fromkeys(CHECKS,True)|dict(issues=[])]}
        packet=dict(inbox='1',model='test',published=str(TODAY),items=[row])
        review=dict(inbox='1',model='test',date=str(TODAY),decisions=[r],passed=1)
        row['article']['question']='changed'
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)
            (f/'edition.json').write_text(json.dumps(packet))
            (f/'review.json').write_text(json.dumps(review))
            with self.assertRaisesRegex(ValueError,'review incomplete'):
                stage(f,'123')

    def test_editor_retries_one_overload_within_budget(self):
        from papers import weekly
        import urllib.error
        busy=urllib.error.HTTPError('https://example.org/',503,'busy',{},None)
        with patch.dict('os.environ',EDITOR_API_KEY='test-only'), patch.dict(weekly.LOG,usage=[]), \
             patch('papers.weekly.time.sleep'), patch('papers.weekly.urllib.request.urlopen',side_effect=busy) as send:
            with self.assertRaisesRegex(RuntimeError,'503'):
                weekly.ask('test',{},100)
            self.assertEqual(send.call_count,2)
            self.assertEqual(len(weekly.LOG['usage']),2)
            with patch.object(weekly,'MAX_REQUESTS',2), self.assertRaisesRegex(ValueError,'budget'):
                weekly.ask('test',{},100)
            self.assertEqual(send.call_count,2)
