import unittest
import pages_recheck as p


class Recheck(unittest.TestCase):
    def setUp(self):
        self.proof = dict(source=1, recheck=2, revision='second', sourceHead='first', manifestSha256='a'*64)
        self.records = {}
        for rid, path, rev, result in [(1,'daily','first','failure'), (2,'pages-recheck','second','success')]:
            url = 'repos/x/actions/runs/'+str(rid)
            self.records[url] = dict(id=rid,repository={'full_name':'x'},event='workflow_dispatch',
                head_branch='main',path=f'.github/workflows/{path}.yml',run_attempt=1,
                status='completed',conclusion=result,head_sha=rev)
            names = ['Require classification-only snapshot boundary','Restore current public snapshot',
                     'Verify frozen historical records stayed unchanged','Check company and sector coverage before upload',
                     'Check and repair disposable directory shards','Deploy published pages',
                     'Verify company enrichment on Pages','Verify recent company financing receipt on Pages',
                     'Verify official sites on Pages','Retain directory and fixed record evidence'] if rid==1 else []
            steps = [dict(name=n,conclusion='success') for n in names]
            steps.append(dict(name=p.BROWSER,conclusion=result))
            steps.append(dict(name=p.CONFIRM,conclusion='skipped') if rid==1 else
                         dict(name='Confirm 1 '+'a'*64,conclusion='success'))
            self.records[url+'/jobs?filter=latest&per_page=100'] = dict(total_count=1,jobs=[dict(steps=steps,conclusion=result)])

    def test_receipt(self):
        self.assertEqual(p.recovered(self.records.__getitem__,'x',self.proof)['id'],1)
        for field in self.proof:
            with self.assertRaises((KeyError,ValueError)):
                p.recovered(self.records.__getitem__,'x',dict(self.proof,**{field:'other'}))
        for key,row in self.records.items():
            if 'jobs' in row:
                for step in row['jobs'][0]['steps']:
                    previous=step['conclusion']
                    step['conclusion']='cancelled'
                    with self.assertRaises(ValueError):
                        p.recovered(self.records.__getitem__,'x',self.proof)
                    step['conclusion']=previous
            else:
                for field in row:
                    previous=row[field]
                    row[field]={'full_name':'y'} if field=='repository' else 'different'
                    with self.assertRaises(ValueError):
                        p.recovered(self.records.__getitem__,'x',self.proof)
                    row[field]=previous


class IsolatedRender(unittest.TestCase):
    def test_no_cross_attempt_files(self):
        from pathlib import Path
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        import classification_preflight as p
        prepared=[]
        attempts=[]
        def prepare(folder,archive,scope,marker):
            prepared.append(folder)
            root=folder/'public'/'records'
            root.mkdir(parents=True)
            p.save(root/p.guard.INDEX,{'run':'12'})
            (folder/'shared').write_text('clean')
        def execute(cmd,cwd,**kw):
            candidate=cwd/'company-classifications.json'
            if '--prepare-base' in cmd:
                self.assertFalse(candidate.exists())
            else:
                self.assertEqual((cwd/'shared').read_text(),'clean')
                (cwd/'shared').write_text('modified')
                attempts.append(p.load(candidate))
        with TemporaryDirectory() as tmp, patch.object(p,'prepare_template',prepare), patch.object(p.subprocess,'run',execute):
            root=Path(tmp)
            for v in (1,2):
                folder=root/str(v)
                folder.mkdir()
                p.preview(folder,root/'artifact.tar',root/'state',{'v':v},{},{},'13',root/'report')
        self.assertEqual(len(prepared),1)
        self.assertEqual(attempts,[{'v':1},{'v':2}])
