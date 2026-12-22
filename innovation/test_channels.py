import copy,json,unittest,tempfile
from datetime import date,datetime,timedelta
from pathlib import Path
from collect import CAT,SCHEDULE,LOCAL,URLS,run,update_row,feed,soup
import boards

class Channels(unittest.TestCase):
    def test_timing(self):
        tue=datetime(2026,12,22,6,10,tzinfo=LOCAL)
        today={'attempt':'2026-12-22','slot':'am'}
        def due(when,last={}):
            return {k for k,r in SCHEDULE.items() if boards.due(r,last,when)}
        self.assertEqual(due(tue),{'GitHub','Product Hunt','PH Rank','Indiegogo','CES','Red Dot'})
        self.assertEqual(due(tue,today),set())
        self.assertEqual(due(tue.replace(hour=18),today),{'Product Hunt','PH Rank'})
        self.assertIn('iF',due(tue+timedelta(days=2)))
        self.assertIn('GitHub Weekly',due(tue-timedelta(days=1)))
        self.assertIn('Kickstarter',due(tue+timedelta(days=1)))
        self.assertNotIn('CES',due(tue.replace(month=6,day=23)))
    def test_failed_is_not_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'catalog.json';out.write_bytes(CAT.read_bytes())
            before=json.loads(out.read_bytes())
            run(lambda url:'<html>challenge</html>',out,force=True,only=['GitHub','Indiegogo','Kickstarter','PH Rank'],now=datetime(2031,5,22,19,tzinfo=LOCAL))
            after=json.loads(out.read_bytes())
            self.assertEqual(after['boards'],before['boards'])
            self.assertEqual(after['products'],before['products'])
            for k in ['GitHub','Indiegogo','Kickstarter']:
                self.assertFalse(after['sources'][k]['ok'])
                self.assertEqual(after['sources'][k]['asOf'],before['sources'][k]['asOf'])
            self.assertFalse(after['jobs']['PH Rank']['ok'])
    def test_github_period(self):
        doc=soup('<title>GitHub this week</title><article class="Box-row"><h2><a href="/x/y">test</a></h2>1,001 stars this week</article>')
        self.assertEqual(list(boards.github(doc,True))[0]['score'],1001)
        with self.assertRaises(ValueError):list(boards.github(doc))
    def test_ph(self):
        day=date(2026,12,21)
        html='<h1>Best of Product Hunt December 21, 2026</h1><a href="/products/promoted">Ad</a>'
        html+=''.join(f'<section><a href="/products/x{i}">{i}. X</a><b>{100-i}</b></section>' for i in range(1,11))
        rows=boards.official(soup(html),day)
        self.assertEqual([r['score'] for r in rows],list(range(99,89,-1)))
        with self.assertRaises(ValueError):boards.official(soup(html),date(2026,12,20))
        with self.assertRaises(ValueError):boards.official(soup(html.replace('3. X','4. X')),day)
        data={}
        boards.store(data,'ph',day,'a',rows,'stamp')
        with self.assertRaises(ValueError):boards.store(data,'ph',day,'a',rows*2,'stamp')
        self.assertEqual(len(data['boards']['ph']),1)
    def test_backup_votes_separate(self):
        day=date(2026,12,21)
        text=''.join(f'## [{i}. X](https://www.producthunt.com/products/x{i}?ref=name)\n**票数**: 🔺{100-i}\n**发布时间**：2026年12月21日 PM04:01 (北京时间)\n' for i in range(1,11))
        self.assertEqual(boards.community(text,day)[0]['score'],99)
        self.assertEqual(boards.community(text,date(2026,12,20)),[])
        data={}
        kind,d=boards.hunt(data,lambda url:text,soup,datetime(2026,12,22,18,20,tzinfo=LOCAL))
        self.assertEqual((kind,d),('votes',str(day)))
        self.assertNotIn('ph',data['boards'])
    def test_crowd(self):
        sample=dict(projectName='Smart Camera',projectHomeUrl='https://www.indiegogo.com/projects/a/b',shortDescription='Camera',creatorName='A',currencyShortName='USD',fundsGathered=120,backerCount=12,campaignGoal=100)
        item,=feed('Indiegogo',json.dumps([sample]))
        self.assertEqual(item['url'],'https://www.indiegogo.com/en/projects/a/b')
        old=dict(seen='2026-12-18',metric='USD 100 · 9 人支持')
        result=update_row(item,old,'2026-12-22')
        self.assertEqual(result['history'],{'2026-12-18':9,'2026-12-22':12})
    def test_snapshots(self):
        d=json.loads(CAT.read_bytes())
        for k,sets in d['boards'].items():
            self.assertLessEqual(len(sets),14)
            self.assertEqual([s['date'] for s in sets],sorted({s['date'] for s in sets},reverse=True))
            for s in sets:
                self.assertGreaterEqual(len(s['rows']),5)
                self.assertEqual(len(set(r['url'] for r in s['rows'])),len(s['rows']))
                self.assertTrue(all(type(r['score']) is int and r['score']>=0 for r in s['rows']))
    def test_tracker_integrity(self):
        from collect import tracked_projects,TRACKER
        header=['','#','','Project','Creator','Status','Category','Agency','Goal','Pledged','Funded','Backers','Days','Closing','Country','Launched','']
        def line(i):
            t=['',str(i),'',f'<a><div>Sample {i}</div><div>Device</div></a>','Lab','Live','Technology','','','$1.2K','','1,504','','','','',f'<a href="https://www.kickstarter.com/projects/a/a-{i}"></a>']
            return '<tr>'+''.join('<td>'+v+'</td>' for v in t)+'</tr>'
        html='Updated Dec 22, 2026<table><thead><tr>'+''.join('<th>'+h+'</th>' for h in header)+'</tr></thead><tbody>'+''.join(line(i) for i in range(20))+'</tbody></table>'
        day=date(2026,12,22)
        rows=tracked_projects(html,day,{})
        self.assertEqual(len(rows),20)
        self.assertEqual(rows[0]['backers'],1504)
        self.assertNotIn('amount',rows[0])
        self.assertEqual(rows[0]['observedFrom'],TRACKER)
        for bad in [html.replace(line(1),''),html.replace('Dec 22','Dec 21'),html.replace('Backers','Followers'),html.replace('a-11"','a-10"')]:
            with self.assertRaises(ValueError):tracked_projects(bad,day,{})

    def test_ces_refresh_preserves_product_identity_and_cover(self):
        from collect import merge,row,CES
        ces=row('CES','Aina Ring',CES+'aina-ring/','Aina Computers, Inc.',image='https://www.ces.tech/x.webp')
        ph=row('Product Hunt','Aina Ring','https://www.producthunt.com/products/dune-4','Aina Computers, Inc.')
        before=merge([ces,ph],[])
        self.assertEqual(merge([ph,ces],before),before)
