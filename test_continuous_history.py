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
