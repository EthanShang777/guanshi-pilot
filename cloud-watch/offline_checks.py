"""Exercise the release guards offline, including their final request boundary."""
import sys,os,tempfile,json,datetime as dt,hashlib,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent))
import watch,support,guard_pause,routine,thread_alert

def deny(event,args):
    if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn'):
        raise RuntimeError('operation blocked during offline test')
sys.addaudithook(deny)

class Offline(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.calls=[]
        self.rows=[]
        self.responses=[]
        self.lost=False
        self.enterContext(patch.object(guard_pause,'permit',return_value=True))
        self.enterContext(patch.object(watch,'gh',self.github))
        self.enterContext(patch.object(watch,'api',self.get))
        self.enterContext(patch.object(routine,'A',self.root))
        self.enterContext(patch.object(watch,'daily_contract',return_value=[('fake',hashlib.sha256(b'fixture').hexdigest())]))
        self.enterContext(patch.dict(support.PINS,{k:hashlib.sha256(b'fixture').hexdigest() for k in support.PINS}))
        self.at(8,22)
        thread_alert.outbox.clear()
    def at(self,h,m):
        self.now=now=dt.datetime(2026,12,26,h,m,tzinfo=watch.ZONE)
        class Clock(dt.datetime):
            @classmethod
            def now(cls,tz=None):return now
        self.enterContext(patch.object(dt,'datetime',Clock))
    def github(self,*args):
        if args[0]=='api':return b'fixture'
        self.calls.append(args)
        if self.lost:raise TimeoutError()
    def get(self,path):
        if '/runs?' in path:
            rows=self.responses.pop(0) if self.responses else self.rows
            if isinstance(rows,Exception):raise rows
            return dict(total_count=len(rows),workflow_runs=rows)
        if path.startswith('commits/'):return dict(commit=dict(committer=dict(date='2026-12-23T03:00:00Z')))
        return dict(state='active')
    def daily(self):return watch.check(self.now,True,self.root)
    def row(self,status='queued',conclusion=None):
        return dict(id=42,event='schedule',status=status,created_at='2026-12-26T00:01:00Z',conclusion=conclusion)
    def test_offline_then_missing(self):
        self.responses=[TimeoutError()]
        with self.assertRaises(TimeoutError):self.daily()
        self.assertFalse(self.calls)
        self.assertEqual(self.daily(),'requested')
        self.assertEqual(self.daily(),'reserved')
        self.assertEqual(self.calls,[('workflow','run','daily.yml','-R',watch.REPO,'--ref','main','-f','automatic_day=2026-12-26')])
    def test_race(self):
        self.responses=[[],[],[self.row()]]
        self.assertEqual(self.daily(),'busy')
        self.assertFalse(self.calls)
    def test_written_failed_or_complete(self):
        for outcome in ('failure','success','timed_out'):
            self.rows=[self.row('completed',outcome)]
            self.assertEqual(self.daily(),'already_attempted')
        self.assertFalse(self.calls)
    def test_response_lost(self):
        self.lost=True
        self.assertEqual(self.daily(),'dispatch_uncertain')
        self.assertEqual(self.daily(),'reserved')
        self.assertEqual(len(self.calls),1)
    def test_support_slots(self):
        for h,name in [(5,support.PRE),(16,support.SOURCE),(17,support.CLASS)]:
            self.at(h,12)
            for expected in ['requested','reserved']:
                self.assertEqual(support.run(self.now,True,self.root,self.get,self.github,watch.REPO),expected)
            self.assertEqual(self.calls[-1][2],name)
        self.assertEqual(len(self.calls),3)
    def test_repeat_recovery(self):
        state={'alertAttempts':{'42':1}}
        for k in ['页面刷新失败','运行失败或超时 daily.yml','页面刷新失败']:
            routine.notify(state,{k:42})
            state=json.loads(json.dumps(state))
        self.assertEqual(len(thread_alert.outbox),1)
        state['alertAttempts']['42']=2
        routine.notify(state,{'页面刷新失败':42})
        self.assertEqual(len(thread_alert.outbox),2)
    def test_deferred_cold_or_interrupted(self):
        run=dict(id=9,path='/company-classification.yml',conclusion='failure')
        stats=dict(status='published',hash='sample',heldCompanies=[],heldDependencies={},
                   publishedProfiles=3,publishedSubsectors=2,companies=4,productRecords=7)
        jobs=lambda _:dict(release_deferred=['success',{'Publish released deferred classifications':'success'}])
        with patch.object(routine,'artifact',return_value={'publication-report':stats}), patch.object(routine,'classify',return_value=(stats,{})):
            for state in [{},{'lastPublishedClassification':{'run':9}},{'classification':{'profiles':1}}]:
                routine.track_deferred_delivery(state,[run],jobs,{})
                self.assertEqual(state['classification']['hash'],'sample')
                self.assertEqual(state['lastPublishedClassification']['run'],9)
                self.assertNotIn('sample',state)
                if 'profiles' in state['classification']:self.assertEqual(state['classification']['profiles'],1)
            state={'lastPublishedClassification':{'run':10}}
            routine.track_deferred_delivery(state,[run],jobs,{})
            self.assertNotIn('classification',state)
            self.assertEqual(state['lastPublishedClassification']['run'],10)
    def test_heartbeat_isolation(self):
        shadow,active={'live':False},{'live':True}
        self.assertEqual(routine.guard_events([shadow,active],'shadow'),[shadow])
        self.assertEqual(routine.guard_events([shadow,active],'active'),[active])
        self.assertFalse(routine.guard_events([shadow],None))
    def test_delivery_recheck(self):
        issue={'页面刷新失败':42}
        state={'health':issue.copy(),'alertAttempts':{'42':1},'alertBasis':routine.run_basis([])}
        with patch.object(routine,'monitor_runs',side_effect=TimeoutError):
            routine.notify(state,issue)
        self.assertFalse(thread_alert.outbox)
        with patch.object(routine,'monitor_runs',return_value=[]):
            routine.notify(state,{})
        self.assertFalse(thread_alert.outbox)
if __name__=='__main__':unittest.main(verbosity=2)
