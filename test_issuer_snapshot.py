"""Simulate three ephemeral hosts with only opaque artifact bytes in common."""
from hashlib import sha256
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

import issuer_snapshot as snap
import history_queue as queue
import publication_guard
import safe_batch
import synced_recovery as sr
from test_issuer_recovery import LinkedFixture
from test_safe_batch import get, C


class HandoffFixture(LinkedFixture):
    def setUp(self):
        super().setUp()
        self.key='12'*32
        self.marker=get(self.old,'company-coverage')
        self.archives={}
        self.inputs=[dict(name='issuer-inputs-1',expired=False,
                          workflow_run=dict(id=100,head_sha=self.run['head_sha']))]
        self.owner=dict(id=200,path=sr.WORKFLOW,head_branch='main',event='schedule',
            head_repository=dict(full_name=sr.REPO),run_attempt=1,status='completed',conclusion='success')
        self.env.pop('ISSUER_BATCH_INPUTS')
        self.env.pop('ISSUER_BASELINE_PIN')
        self.env.update(ISSUER_SNAPSHOTS='true',ISSUER_SNAPSHOT_KEY=self.key)
        self.live=self.enterContext(patch.object(publication_guard,'live',return_value=self.marker))
        self.capture()

    def capture(self):
        with TemporaryDirectory() as daily:
            root=Path(daily)
            queue.save(root/'company-input.json',self.state)
            env=dict(self.env,GITHUB_RUN_ID='100',GITHUB_SHA=self.run['head_sha'],
                     GITHUB_OUTPUT=str(root/'out'),RUNNER_TEMP=daily)
            snap.capture(env,self.new,self.report,self.file,self.live)
            self.assertEqual((root/'out').read_text(),'sealed=true\n')
            self.archives['issuer-inputs-1']=(root/snap.FILE).read_bytes()

    def file(self,source,name,filename,tmp):
        if name=='github-pages':
            self.assertEqual(source,1)
            with tarfile.open(tmp/filename,'w') as tar:
                tar.add(self.old,arcname='.')
            return tmp/filename
        if name.startswith('issuer-'):
            self.assertEqual(source,100 if name=='issuer-inputs-1' else 200)
            target=tmp/name/filename
            target.parent.mkdir()
            target.write_bytes(self.archives[name])
            return target
        return super().file(source,name,filename,tmp)

    def api(self,path):
        if path=='actions/runs/100/artifacts?name=issuer-inputs-1':
            return dict(total_count=len(self.inputs),artifacts=self.inputs)
        if path=='actions/artifacts?name=issuer-batch-100':
            items=[dict(name='issuer-batch-100',expired=False,workflow_run=dict(id=200))
                   ] if 'issuer-batch-100' in self.archives else []
            return dict(total_count=len(items),artifacts=items)
        if path=='actions/runs/200':
            return self.owner
        return super().api(path)

    def fresh(self,folder,rid):
        self.env.update(GITHUB_RUN_ID=str(rid),RUNNER_TEMP=folder,GITHUB_OUTPUT=str(Path(folder)/'out'))
        self.store=Path(folder)/'issuer-recovery'
        self.bundle=self.store/'batches'/'100'
        return self.phase()

    def first(self):
        with TemporaryDirectory() as runner:
            self.assertEqual(self.fresh(runner,200),'batch_staged')
            self.assertEqual((Path(runner)/'out').read_text(),'batch=100\n')
            self.archives['issuer-batch-100']=(Path(runner)/snap.FILE).read_bytes()
            receipt=queue.load(self.bundle/'receipt.json')
            self.assertEqual(receipt['updated'],[C])
        self.assertFalse(Path(runner).exists())
        return receipt


class Handoff(HandoffFixture):
    def test_three_runners(self):
        # Hide both original site trees, including the original evidence file.
        with TemporaryDirectory() as gone:
            self.old.rename(Path(gone)/'old')
            self.new.rename(Path(gone)/'new')
            (self.inputs_dir/'company-input.json').rename(Path(gone)/'state')
        self.assertFalse(self.old.exists() or self.new.exists())
        receipt=self.first()
        with TemporaryDirectory() as runner, patch.object(safe_batch,'stage',side_effect=AssertionError):
            self.assertEqual(self.fresh(runner,201),'batch_already_staged')
            self.assertEqual(queue.load(self.bundle/'receipt.json'),receipt)
            self.assertEqual(safe_batch.fingerprint(self.bundle/'site'),receipt['output'])
            self.assertFalse((Path(runner)/'out').exists())
            self.assert_pending()
        self.send.assert_not_called()

    def rejected(self):
        with TemporaryDirectory() as runner:
            with self.assertRaises(ValueError):
                self.fresh(runner,201)
            self.assertFalse(self.bundle.exists())
            self.assertFalse((Path(runner)/snap.FILE).exists())
            self.assert_pending()

    def test_tamper(self):
        name='issuer-inputs-1'
        raw=self.archives[name]
        for value in (raw[:10],raw[:-1],raw[:80]+bytes([raw[80]^1])+raw[81:]):
            self.archives[name]=value
            self.rejected()

    def test_wrong_key(self):
        self.env[snap.KEY]='23'*32
        self.rejected()

    def test_other_source_commit(self):
        self.run['head_sha']='1'*40
        self.rejected()

    def test_baseline_advanced(self):
        self.live.return_value=dict(self.marker,run='90')
        self.rejected()

    def test_advanced_after_build(self):
        self.live.side_effect=[self.marker,dict(self.marker,run='90')]
        self.rejected()

    def test_wrong_batch_artifact(self):
        self.first()
        self.archives['issuer-batch-100']=self.archives['issuer-inputs-1']
        self.rejected()

    def test_wrong_owner(self):
        self.first()
        for change in [dict(path=sr.DAILY),dict(head_branch='dev'),dict(event='push'),
                       dict(run_attempt=2),dict(conclusion='failure')]:
            with patch.dict(self.owner,change):
                self.rejected()

    def test_missing_key(self):
        self.env[snap.KEY]=''
        with TemporaryDirectory() as runner:
            self.assertEqual(self.fresh(runner,201),'batch_waiting_inputs')
            self.assert_pending()

    def test_expired_or_ambiguous(self):
        item=dict(name='issuer-batch-100',expired=True,workflow_run=dict(id=200))
        for items in ([item],[item,item]):
            with self.assertRaises(ValueError):
                snap.previous(100,lambda _:dict(total_count=len(items),artifacts=items),sr.WORKFLOW,sr.REPO)

    def test_unsafe_archive(self):
        for name,kind in (('../escape',tarfile.REGTYPE),('/absolute',tarfile.REGTYPE),
                          ('alias',tarfile.SYMTYPE),('link',tarfile.LNKTYPE)):
            data=io.BytesIO()
            with tarfile.open(fileobj=data,mode='w') as tar:
                member=tarfile.TarInfo(name)
                member.type=kind
                tar.addfile(member)
            data.seek(0)
            with TemporaryDirectory() as tmp,self.assertRaises(ValueError):
                snap.unpack(data,Path(tmp)/'new')

    def test_workflow_scope(self):
        daily=Path(sr.DAILY)
        self.assertIn(sha256(daily.read_bytes()).hexdigest(),Path('cloud-watch/watch.py').read_text())
        for path in (daily,Path(sr.WORKFLOW)):
            text=path.read_text()
            self.assertIn("steps.rollout.outputs.ISSUER_SNAPSHOTS == 'true'",text)
            key = 'secrets.GUANSHI_ISSUER_SNAPSHOT_KEY'
            # Rollout checks presence only. Keep the previous limits on steps receiving the key.
            self.assertEqual(text.count(key+" != ''"),2 if path==daily else 1)
            self.assertEqual(text.replace(key+" != ''",'').count(key),2 if path==daily else 1)
            if path==daily:
                issuer_job=text.split('  issuer-batch:\n')[1].split('  history-queue-check:')[0]
                self.assertEqual(issuer_job.replace(key+" != ''",'').count('secrets.'),1)
                self.assertNotIn('secrets.',issuer_job.split('issuer_publication.py prepare')[1])
            self.assertEqual(text.count('path: ${{ runner.temp }}/snapshot.bin'),1)
        self.assertIn("steps.plan.outputs.batch != '' && steps.plan.outputs.source == ''",
                      Path(sr.WORKFLOW).read_text())

    def test_absent_or_expired_inputs(self):
        self.inputs[0]['expired']=True
        for expected in ('batch_expired','batch_waiting_inputs'):
            with TemporaryDirectory() as runner:
                self.assertEqual(self.fresh(runner,201),expected)
                self.assertFalse(self.bundle.exists())
                self.assert_pending()
            self.inputs.clear()

    def test_ambiguous_inputs(self):
        self.inputs*=2
        self.rejected()

    def test_wrong_preflight_report(self):
        self.report['financing']['issuerAudit']['quarantine'][0]['revision']='f'*64
        self.rejected()

    def test_untrusted_baseline_at_capture(self):
        self.live.return_value=dict(self.marker,run='45')
        with self.assertRaises(ValueError):
            self.capture()

    def test_oversized_input(self):
        with patch.object(snap,'LIMIT',50):
            self.rejected()

    def test_switch_off(self):
        self.env['ISSUER_SNAPSHOTS']='false'
        with TemporaryDirectory() as runner:
            self.assertEqual(self.fresh(runner,200),'batch_waiting_inputs')
            self.assert_pending()
