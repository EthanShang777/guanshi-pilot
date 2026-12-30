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
    def tracker_html(self,count=20):
        header=['','#','','Project','Creator','Status','Category','Agency','Goal','Pledged','Funded','Backers','Days','Closing','Country','Launched','']
        def line(i):
            t=['',str(i),'',f'<a><div>Sample {i}</div><div>Device</div></a>','Lab','Live','Technology','','','$1.2K','','1,504','','','','',f'<a href="https://www.kickstarter.com/projects/a/a-{i}"></a>']
            return '<tr>'+''.join('<td>'+v+'</td>' for v in t)+'</tr>'
        return 'Updated Dec 22, 2026<table><thead><tr>'+''.join('<th>'+h+'</th>' for h in header)+'</tr></thead><tbody>'+''.join(line(i) for i in range(count))+'</tbody></table>'

    def test_tracker_integrity(self):
        from collect import tracked_projects,TRACKER
        html=self.tracker_html()
        day=date(2026,12,22)
        observed,rows=tracked_projects(html,day,{})
        self.assertEqual(observed,"2026-12-22")
        self.assertEqual(len(rows),20)
        self.assertEqual(rows[0]['backers'],1504)
        self.assertNotIn('amount',rows[0])
        self.assertEqual(rows[0]['observedFrom'],TRACKER)
        for bad in [self.tracker_html(19),html.replace('Dec 22','Dec 14'),html.replace('Dec 22','Dec 23'),html.replace('Backers','Followers'),html.replace('a-11"','a-10"')]:
            with self.assertRaises(ValueError):tracked_projects(bad,day,{})

    def test_tracker_midnight_keeps_source_day_and_retries_after_utc_rollover(self):
        from collect import TRACKER
        now=datetime(2031,1,1,2,8,tzinfo=LOCAL)
        html=self.tracker_html().replace('Dec 22, 2026','Dec 31, 2030')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'catalog.json'
            out.write_bytes(CAT.read_bytes())
            def collect_at(hour,table):
                run(lambda url:table if url==TRACKER else '{}',out,only=['Kickstarter'],now=now.replace(hour=hour))
                return json.loads(out.read_bytes())
            def campaign(data):
                return next(s for p in data['products'] for s in p['signals']
                            if s['url']=='https://www.kickstarter.com/projects/a/a-0')
            early=collect_at(2,html)
            self.assertTrue(early['sources']['Kickstarter']['ok'])
            self.assertEqual(early['jobs']['Kickstarter']['attempt'],'2031-01-01')
            self.assertEqual(early['jobs']['Kickstarter']['asOf'],'2030-12-31')
            self.assertEqual(early['sources']['Kickstarter']['asOf'],'2030-12-31')
            self.assertEqual(campaign(early)['firstSeen'],'2030-12-31')
            self.assertEqual(campaign(early)['seen'],'2030-12-31')
            self.assertEqual(campaign(early)['history'],{'2030-12-31':1504})
            self.assertEqual(collect_at(6,''),early)
            later=collect_at(10,html.replace('Dec 31, 2030','Jan 1, 2031').replace('1,504','1,520'))
            self.assertEqual(later['sources']['Kickstarter']['asOf'],'2031-01-01')
            self.assertEqual(campaign(later)['history'],{'2030-12-31':1504,'2031-01-01':1520})
            self.assertEqual(collect_at(18,''),later)

    def test_kickstarter_retries_old_failed_morning_once(self):
        rule=SCHEDULE['Kickstarter']
        now=datetime(2026,12,30,10,37,tzinfo=LOCAL)
        previous=dict(attempt='2026-12-30',slot='am',ok=False,asOf='2026-12-22')
        self.assertTrue(boards.due(rule,previous,now))
        self.assertFalse(boards.due(rule,dict(previous,hour=10,retried=True),now.replace(hour=19)))
        self.assertFalse(boards.due(rule,dict(previous,ok=True,asOf='2026-12-30'),now))

    def test_delayed_tracker_recovers_once_without_rewriting_history(self):
        from collect import TRACKER
        now=datetime(2031,1,1,15,20,tzinfo=LOCAL)
        html=self.tracker_html().replace('Dec 22, 2026','Dec 30, 2030')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'catalog.json'
            data=json.loads(CAT.read_bytes())
            data['jobs']['Kickstarter']=dict(attempt='2031-01-01',hour=15,ok=False)
            out.write_text(json.dumps(data))
            def collect_table(table,force=False):
                run(lambda url:table if url==TRACKER else '{}',out,only=['Kickstarter'],now=now,force=force)
                return json.loads(out.read_bytes())
            recovered=collect_table(html)
            self.assertTrue(recovered['sources']['Kickstarter']['ok'])
            self.assertEqual(recovered['sources']['Kickstarter']['asOf'],'2030-12-30')
            self.assertEqual(collect_table(''),recovered)
            repeated=collect_table(html.replace('1,504','1,555'),force=True)
            self.assertTrue(repeated['sources']['Kickstarter']['ok'])
            self.assertEqual(repeated['products'],recovered['products'])
            for date in ['Dec 29, 2030','Dec 23, 2030','Jan 2, 2031']:
                after=collect_table(html.replace('Dec 30, 2030',date),force=True)
                self.assertFalse(after['sources']['Kickstarter']['ok'])
                self.assertEqual(after['sources']['Kickstarter']['asOf'],'2030-12-30')
                self.assertEqual(after['products'],recovered['products'])

    def test_ces_refresh_preserves_product_identity_and_cover(self):
        from collect import merge,row,CES
        ces=row('CES','Aina Ring',CES+'aina-ring/','Aina Computers, Inc.',image='https://www.ces.tech/x.webp')
        ph=row('Product Hunt','Aina Ring','https://www.producthunt.com/products/dune-4','Aina Computers, Inc.')
        before=merge([ces,ph],[])
        self.assertEqual(merge([ph,ces],before),before)
