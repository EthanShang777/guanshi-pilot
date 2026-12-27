import subprocess,tempfile,unittest
from pathlib import Path
from history_worker.push_checkpoint import publish,REF,PREFIX

class Race(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.source=self.root/'source'
        self.client=self.root/'client'
        self.git(self.root,'init','-b',REF[11:],'source')
        self.commit(self.source,'preparation/base','start')
        self.git(self.root,'clone','--depth=1',self.source.as_uri(),'client')
        self.git(self.source,'config','receive.denyCurrentBranch','updateInstead')
        self.key=PREFIX+'a'*32+'.json'

    def git(self,root,*args):
        return subprocess.check_output(['git','-c','user.name=test','-c','user.email=test@example.com',*args],cwd=root,text=True).strip()

    def commit(self,root,name,body):
        path=root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(body)
        self.git(root,'add',name)
        self.git(root,'commit','-m','checkpoint')
        self.git(root,'config','user.name','test')
        self.git(root,'config','user.email','test@example.com')

    def test_cloud(self):
        self.commit(self.client,'preparation/current','cloud')
        self.commit(self.source,self.key,'local')
        publish(self.client)
        self.assertEqual((self.source/self.key).read_text(),'local')
        self.assertEqual((self.source/'preparation/current').read_text(),'cloud')

    def test_local(self):
        self.commit(self.client,self.key,'local')
        self.commit(self.source,'ready/001.json','cloud')
        publish(self.client,self.key)
        self.assertEqual((self.source/self.key).read_text(),'local')
        self.assertEqual((self.source/'ready/001.json').read_text(),'cloud')

    def test_conflict(self):
        self.commit(self.client,self.key,'local')
        self.commit(self.source,self.key,'other')
        with self.assertRaises(ValueError):publish(self.client,self.key)
        self.assertEqual((self.source/self.key).read_text(),'other')

    def test_snapshot_changed(self):
        self.commit(self.client,'ready/001.json','cloud')
        self.commit(self.source,'receipts/old','existing')
        with self.assertRaises(ValueError):publish(self.client)
        self.assertFalse((self.source/'ready/001.json').exists())

    def test_candidate_change_invalidates_derived_checkpoint(self):
        self.commit(self.client,'preparation/preflight-plan.json','stale')
        self.commit(self.source,self.key,'fresh')
        with self.assertRaisesRegex(ValueError,'recompute'):
            publish(self.client)
        self.assertEqual((self.source/self.key).read_text(),'fresh')
        self.assertFalse((self.source/'preparation/preflight-plan.json').exists())
