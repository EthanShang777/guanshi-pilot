import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from bs4 import BeautifulSoup
from drain import drain
from intake import Intake
from event_bridge import price


class Continuous(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.queue=Path(temp.name)
        self.state=self.queue/'preparation/investor-profiles.json'
        self.state.parent.mkdir()
        self.state.write_text(json.dumps({k:dict(name=k) for k in 'abcd'}))

    def advance(self,queue,sources,prepare,live,cohort,intake):
        data=json.loads(self.state.read_bytes())
        key=min(cohort)
        data[key].update(status='queued',next='2099-01-01')
        self.state.write_text(json.dumps(data))
        return dict(profile=key,fixedId='x',fact={},batch=ord(key))

    def test_resume_and_idle(self):
        replay=Mock(return_value=dict(queueWrites=0,fixedId='x'))
        def run():
            return drain(self.queue,limit=2,advance_fn=self.advance,prepare_fn=replay)
        self.assertTrue(run()['more'])
        self.assertEqual(run()['batches'],[99,100])
        self.assertFalse(run()['more'])
        self.assertEqual(replay.call_count,4)

    def test_block_failed_replay(self):
        for writes,identity in [(1,'x'),(0,'y')]:
            with self.assertRaises(RuntimeError):
                drain(self.queue,advance_fn=self.advance,prepare_fn=Mock(return_value=dict(queueWrites=writes,fixedId=identity)))

    def test_stalled(self):
        self.assertFalse(drain(self.queue,advance_fn=Mock(return_value=None))['more'])

    def test_observation_is_not_a_release(self):
        html=BeautifulSoup('<dl data-id="101"><a class="txt" href="/vc/company/123.html">品牌<span class="block">杭州样例技术有限公司</span></a><div class="info-list"><i>2024-01-01</i><i>A轮</i><i>未披露</i></div><div class="vc"><b>示范投资</b><b>另一家基金</b></div></dl>','html.parser')
        intake=Intake(self.queue)
        for _ in range(2):
            intake.capture('pedaily:101','示范投资','https://m.pedaily.cn/vc/invest/v101',html)
        self.assertEqual(intake.count,1)
        path,=(self.state.parent/'observations').glob('*.json')
        r=json.loads(path.read_bytes())['rows'][0]
        self.assertEqual(len(r['sourceActors']),2)
        self.assertTrue(r['needsFullPreflight'])
        self.assertFalse((self.queue/'ready').exists())
        self.assertNotEqual(price('2亿美元'),price('2亿元'))

    def test_profile_conflict(self):
        from frontier import profile_label
        url='https://m.pedaily.cn/vc/vc/321.html'
        def label(names):
            links=''.join(f'<a href="{url}">{n}</a>' for n in names)
            html=BeautifulSoup('<title>测试资本_投资界</title><dl data-id="1"><div class="vc">'+links+'</div></dl>','html.parser')
            return profile_label(html,url,'321')
        self.assertIsNone(label(['甲资本','测试资本']))
        self.assertIsNone(label(['甲资本']))
        self.assertEqual(label(['测试资本','测试资本']),'测试资本')

    def test_listed_portfolio_next_page_is_observation_only(self):
        from unittest.mock import patch
        import frontier
        name='某某资本'
        base='https://m.pedaily.cn/vc/invest/v123'
        intro='https://m.pedaily.cn/vc/vc/123.html'
        def html(links,owner=name):
            return BeautifulSoup(f'<title>{name}_投资界</title><dl data-id="9"><div class="vc"><a href="{intro}">{owner}</a></div></dl>'+
                    ''.join(f'<a href="{u}">next</a>' for u in links),'html.parser')
        self.assertIsNone(frontier.next_observation('123',name,base,html([base+'-p2'],'其他基金')))
        self.assertIsNone(frontier.next_observation('123',name,base,html([base+'-p3',base+'4-p2',base+'-p2?x',base+'-p2.fake','https://www.qcc.com/investor/123.html'])))
        pages={intro:html([base]),base:html([base+'-p2']),base+'-p2':html([base,base+'-p2'])}
        self.state.write_text(json.dumps({'pedaily:123':dict(name=name)}))
        prepare=Mock(side_effect=AssertionError('no queue writes'))
        intake=Mock()
        with patch.multiple(frontier,page=pages.__getitem__,existing=lambda *a:True,discover=lambda *a:{},
                            legal_names=lambda *a:{name},historical_index=lambda *a:{},pending=lambda *a:[]):
            def run():
                frontier.advance(self.queue,self.queue,prepare,lambda *a:{'rows':[]},intake=intake)
                return json.loads(self.state.read_bytes())['pedaily:123']
            self.assertEqual(run()['pageUrl'],base+'-p2')
            self.assertNotIn('pageUrl',run())
        self.assertEqual([x.args[2] for x in intake.capture.call_args_list],[intro,base,base+'-p2'])
        prepare.assert_not_called()

class CoInvestorsTest(unittest.TestCase):
    def observe(self,network,number='12',name='合投基金',event='78',day='2026-10-05',src='https://m.pedaily.cn/vc/invest/v11',owner='示例资本',bad=False):
        from hashlib import sha256
        path=Path(sha256(('pedaily:11|'+src).encode()).hexdigest()+'.json')
        if bad:
            path=Path('unbound.json')
        actors=[dict(text='示例资本',url='https://m.pedaily.cn/vc/vc/11.html'),
                dict(text=name,url=f'https://m.pedaily.cn/vc/vc/{number}.html')]
        row=dict(company='某某技术有限公司',date=day,round='A轮',amount='1亿元',provider='投资界',
                 raw=dict(sourceRow=event,text=f'某某技术有限公司 {day} A轮 1亿元 示例资本 {name}'),
                 sourceActors=actors,source=src)
        network.observe(path,dict(source=src,profile='pedaily:11',institution=owner,rows=[row]))

    def test_co_investor_replay_not_an_event(self):
        from coinvestors import CoInvestors
        network=CoInvestors()
        for _ in range(2):self.observe(network)
        self.observe(network,event='99')
        self.observe(network,number='33',name='另一资本',event='77')
        state={'pedaily:11':dict(name='示例资本',next='2100-01-01')}
        self.assertEqual(network.seed(state,limit=1),(2,['pedaily:12']))
        self.assertEqual(state['pedaily:12']['coInvestment']['events'],2)
        self.assertEqual(state['pedaily:11']['next'],'2100-01-01')
        self.assertEqual(network.seed(state,limit=1),(1,[]))
        state['pedaily:12']['status']='identity-review'
        self.assertEqual(network.seed(state,limit=1),(1,['pedaily:33']))

    def test_directory_prioritizes_gaps_and_keeps_top_existing_portfolio(self):
        from coinvestors import CoInvestors
        net=CoInvestors()
        for i in range(6):
            self.observe(net,number=str(i+20),name='机构'+str(i),event=str(300+i))
        state={}
        directory=[['机构0',None,None,None,['机构 1']]]
        self.assertEqual(net.seed(state,limit=4,directory=directory),
                         (6,['pedaily:22','pedaily:23','pedaily:24','pedaily:20']))
        self.assertEqual(net.seed(state,limit=4,directory=directory),(2,[]))
        for row in state.values():
            row.update(status='already-listed',next='2100-01-01')
        self.assertEqual(net.seed(state,limit=4,directory=directory),(2,['pedaily:25','pedaily:21']))

    def test_co_investor_collisions_and_untrusted_sources(self):
        from coinvestors import CoInvestors
        for edits in (dict(name='不同机构'),dict(number='13'),dict(day='2025-10-08')):
            net=CoInvestors()
            self.observe(net)
            self.observe(net,**edits)
            self.assertFalse(net.ranked({}))
        for edits in (dict(owner='不匹配'),dict(bad=True),dict(src='https://www.qcc.com/investor/1.html'),
                      dict(number='12?x=1'),dict(name='未披露')):
            net=CoInvestors()
            self.observe(net,**edits)
            self.assertFalse(net.ranked({}))
        net=CoInvestors()
        self.observe(net)
        self.assertFalse(net.ranked({'pedaily:22':dict(name='合投基金')}))

    def test_pipeline_rank_seeds_only_missing_profiles(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ,{'ACCOUNT':'offline'}):
            import pipeline
        with TemporaryDirectory() as tmp:
            base=Path(tmp)/'preparation'
            base.mkdir()
            f=base/'investor-profiles.json'
            old={'pedaily:11':dict(name='示例资本',next='2100-01-01')}
            f.write_text(json.dumps(old))
            def candidates(queue,visit,scan_state):
                from types import SimpleNamespace
                def emit(path,page):
                    page['rows'][0]['action']='match'
                    visit(path,page)
                self.observe(SimpleNamespace(observe=emit))
                return []
            with patch.object(pipeline,'candidates',candidates):
                pipeline.rank(Path(tmp))
                seeded=json.loads(f.read_bytes())
                self.assertEqual(seeded['pedaily:11'],old['pedaily:11'])
                self.assertEqual(seeded['pedaily:12']['name'],'合投基金')
                pipeline.rank(Path(tmp))
                self.assertEqual(json.loads(f.read_bytes()),seeded)
            self.assertFalse((Path(tmp)/'ready').exists())

    def test_refill_only_verified_unseen_targets_and_stop_at_exhaustion(self):
        from drain import refill
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp:
            queue=Path(tmp)
            folder=queue/'preparation'
            obs=folder/'observations'
            obs.mkdir(parents=True)
            state=folder/'investor-profiles.json'
            state.write_text(json.dumps({'pedaily:11':dict(name='示例资本',next='2100-01-01')}))
            def emit(path,page):
                (obs/path.name).write_text(json.dumps(page))
            self.observe(SimpleNamespace(observe=emit))
            def run(targets,processed=1):
                report=dict(more=False,due=0,processed=processed)
                refill(queue,report,targets)
                return report
            targets={'pedaily:12':'合投基金','pedaily:13':'无来源'}
            self.assertFalse(run(targets,0)['more'])
            self.assertFalse(run({'pedaily:12':'错误名称'})['more'])
            self.assertEqual(run(targets)['coInvestorRefill'],1)
            self.assertFalse(run(targets)['more'])
            result=json.loads(state.read_bytes())
            self.assertNotIn('pedaily:13',result)
            self.assertEqual(result['pedaily:11']['next'],'2100-01-01')
            result['pedaily:12'].update(status='deferred',next='2100-01-01')
            state.write_text(json.dumps(result))
            self.assertFalse(run(targets)['more'])
            self.assertFalse((queue/'ready').exists())
