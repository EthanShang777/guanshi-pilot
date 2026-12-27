"""End-to-end fault exercises with no production data or external actions."""
from contextlib import chdir
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import yaml

import history_queue as queue
import issuer_publication as publish
import issuer_snapshot as snap
import publication_guard as guard
import release_order
import synced_recovery as recovery
from test_issuer_publication import PublicationFixture
from test_safe_batch import A, B, C, TITLE, get


class Handoff(PublicationFixture):
    def failed_gate(self):
        # Exercise the actual daily preflight, including the report written on failure.
        with TemporaryDirectory() as root, chdir(root):
            shutil.copytree(self.new,'public')
            queue.save(Path('company-input.json'),self.state)
            def deployed(name,run):
                return queue.load(self.old/'records'/name)
            with patch.dict(os.environ,GITHUB_RUN_ID='100',RUNNER_TEMP=root,ASSETS_ONLY='false'), \
                 patch.object(guard,'live',side_effect=deployed), \
                 self.assertRaisesRegex(SystemExit,'Financing integrity errors'):
                guard.main()
            self.assertEqual(queue.load(Path('coverage-preflight.json')),self.report)
            self.assertFalse((Path('public/records')/guard.INDEX).exists())
        self.capture()
        return self.archives['issuer-inputs-1']

    def resume_snapshot(self, sealed):
        # Discard any local copies. Only the passed bytes may authorize the new job.
        self.archives = {'issuer-inputs-1':sealed}
        self.ready()
        self.post.assert_called_once_with(100)
        self.send.assert_not_called()
        rows = get(self.site,'company-overview-aa')
        for key in (A,B):
            self.assertEqual(rows[key],get(self.old,'company-overview-aa')[key])
        self.assertEqual(rows[C]['intro']['title'],TITLE)
        self.pages = self.site
        publish.verify(self.env)
        probe = queue.load(self.runner/'issuer-probe.json')
        self.assertEqual(probe['updated']['text'],TITLE)
        self.assertEqual(probe['held']['text'],'保留原文')
        # Stub only the browser receipt. The standalone Chromium test exercises rendering.
        queue.save(self.runner/'issuer-browser.json',dict(run='300',proof=probe['proof'],widths=[320,390,1280]))
        result = publish.finish(self.env,'success','success','success')
        self.assertEqual((result['status'],result['updated'],result['held']),('verified',1,2))
        review, = (self.coordinator/'issuer-recovery'/'reviews').glob('*.json')
        self.assertEqual(queue.load(review)['status'],'pending')
        self.assertFalse(release_order.deployment([dict(name='issuer-batch',conclusion='success')],True))

    def test_start_at_blocked_gate(self):
        self.resume_snapshot(self.failed_gate())

    def test_interrupted_between_reservation_and_dispatch(self):
        self.plan_batch()
        (self.coordinator/'synced-recovery.json').unlink()
        with TemporaryDirectory() as fresh:
            self.assertEqual(self.fresh(fresh,201),'already_reserved')
        self.post.assert_not_called()

    def test_expired_input_after_reservation(self):
        self.receive()
        self.inputs[0]['expired']=True
        with self.assertRaises(ValueError):
            publish.prepare(self.env)
        self.assertFalse(self.site.exists())
        self.assertEqual(publish.finish(self.env,'skipped','skipped','skipped')['status'],'not_verified')

    def test_missing_or_changed_archive_cannot_authorize_a_request(self):
        self.plan_batch()
        self.archives.clear()
        with self.assertRaises(ValueError):
            publish.send(self.env)
        self.post.assert_not_called()


class Contracts(TestCase):
    def test_real_queue_compiler_and_receipt(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            frozen=root/'frozen'
            key='a'*24
            ref='records/deal-aa.json:'+key
            filename='historical-financing/drill.csv'
            body=b'fixture'
            sha=queue.digest_bytes(body)
            version='e'*64
            scope=dict(records=[ref],eventKeys=[key],journalDigests=[],fundKeys=[],institutionKeys=[])
            obj=dict(schema=1,replay=dict(sameInputWrites=0),files={filename:[None,sha]},
                     batches=[1],perBatch={'1':scope},perBatchProof={'1':'fixture'},
                     checks=[dict(template='event_key',key=key,before={},after={key:version})],
                     browser=[dict(path='deal.html?id='+key,labels=[],links=[])],web={ref:version})
            queue.save(frozen/'ready/000001.json',obj)
            (frozen/'blobs').mkdir()
            (frozen/'blobs'/sha).write_bytes(body)
            entries=queue.pending(frozen)
            files,checks,web,_=queue.compile_plan(entries,root,frozen)
            receipt=dict(snapshot='e'*40,entries=entries,files=files,checks=checks,web=web,
                         d1Pre=[dict(template='event_key',key=key,writes=0)])
            recovery.verify_snapshot(receipt,frozen,frozen,root)
            (frozen/'blobs'/sha).write_bytes(b'corrupted')
            with self.assertRaises(ValueError):
                recovery.verify_snapshot(receipt,frozen,frozen,root)

    def test_synced_link_rebuild_checks_identity_before_moving_the_snapshot(self):
        import json
        import subprocess
        from record_identity import reviewed_rules, snapshot_revision
        daily=yaml.load(Path('.github/workflows/daily.yml').read_text(), Loader=yaml.BaseLoader)
        step=next(s for s in daily['jobs']['update']['steps'] if s.get('id')=='restored')
        block=step['run'].split('s.check_baseline()"',1)[1].split('mv public',1)[0]
        revision=snapshot_revision(reviewed_rules())
        with TemporaryDirectory() as folder:
            identity=Path(folder)/'public/records/identity.json'
            identity.parent.mkdir(parents=True)
            for data,ok in ((None,False),({},False),(revision,True),
                            (revision|{'reviewHash':'0'*64},False),(revision|{'version':-1},False)):
                if data is not None:
                    identity.write_text(json.dumps(data))
                env=dict(os.environ,GITHUB_ACTOR='github-actions[bot]',PYTHONPATH=str(Path.cwd()))
                result=subprocess.run(['bash','-e','-c',block],cwd=folder,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode==0,ok,result.stderr)
                if not ok:
                    self.assertIn('Automated refresh requires',result.stdout)

    def test_workflow_permissions_and_interlocks(self):
        def load(name):
            return yaml.load(Path('.github/workflows/'+name+'.yml').read_text(), Loader=yaml.BaseLoader)
        daily=load('daily')
        sync=load('synced-recovery')
        self.assertEqual(daily['concurrency'],sync['concurrency'])
        self.assertEqual(sync['permissions'],dict(contents='read',actions='write'))
        self.assertEqual(set(sync['on']),{'schedule'})
        for name,job in daily['jobs'].items():
            if name!='issuer-batch':
                self.assertIn("inputs.issuer_batch_run == ''",job['if'])
        issuer=daily['jobs']['issuer-batch']
        self.assertEqual(issuer['permissions'],{'contents':'read','actions':'read','pages':'write','id-token':'write'})
        self.assertEqual([s['run'] for s in issuer['steps'] if 'ISSUER_SNAPSHOT_KEY' in s.get('env',{})],
                         ['python3 issuer_publication.py prepare'])
        update={s.get('name'):s for s in daily['jobs']['update']['steps']}
        self.assertIn('steps.rollout.outputs.RECOVERY_ENABLED',update['Verify saved ledger and original pending history']['env']['RECOVERY_ENABLED'])
        restore=update['Check restored identity version and refresh compatible views']['run']
        self.assertLess(restore.index('Automated refresh requires'),restore.index('echo "rebuild=true"'))
        research=load('research-resume')
        self.assertEqual(set(research['on']),{'schedule'})
        self.assertEqual(research['jobs']['resume']['concurrency'],load('dots-research')['jobs']['accept']['concurrency'])
        self.assertIn("vars.GUANSHI_RESEARCH_QUEUE == 'true'",research['jobs']['resume']['if'])

    def test_drill_no_production_actions(self):
        spec=Path('.github/workflows/recovery-drill.yml').read_text()
        doc=yaml.load(spec,Loader=yaml.BaseLoader)
        self.assertEqual(doc['permissions'],{'contents':'read'})
        self.assertEqual(set(doc['jobs']),{'seal','resume'})
        self.assertEqual(doc['on']['push']['branches'],['codex/guanshi-recovery-drill'])
        self.assertEqual(doc['jobs']['resume']['needs'],'seal')
        self.assertEqual(spec.replace("secrets.GUANSHI_ISSUER_SNAPSHOT_KEY != ''",'').count('secrets.'),0)
        self.assertIn("secrets.GUANSHI_ISSUER_SNAPSHOT_KEY != ''",spec)
        self.assertNotRegex(spec,'(?i)deploy-pages|upload-pages|workflow_run|GH_TOKEN|CLOUDFLARE|CF_TOKEN|dispatches|schedule:')
        for job in doc['jobs'].values():
            self.assertNotIn('permissions',job)
            self.assertEqual(job['steps'][0]['with']['persist-credentials'],'false')


class Rollout(TestCase):
    def setUp(self):
        self.env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY=recovery.REPO,
                      GITHUB_REPOSITORY_ID='1469661406',GITHUB_REF='refs/heads/main')

    def test_activation_needs_matching_repository_and_explicit_profile(self):
        from recovery_rollout import resolve
        with TemporaryDirectory() as folder:
            self.assertFalse(any(resolve(self.env,Path(folder)/'absent').values()))
        for name in self.env:
            env=dict(self.env,KEY_PRESENT='true')
            env[name]='other'
            self.assertFalse(any(resolve(env).values()))

    def test_no_secret_only_independent_services(self):
        from recovery_rollout import resolve
        self.assertEqual(resolve(self.env),dict(RECOVERY_ENABLED=True,GUANSHI_RESEARCH_QUEUE=True,
                                               ISSUER_SNAPSHOTS=False,ISSUER_PUBLICATION=False))
        self.assertTrue(all(resolve(dict(self.env,KEY_PRESENT='true')).values()))

    def test_explicit_stops_have_priority(self):
        from recovery_rollout import resolve
        for value in ('false','0','invalid'):
            for name,disabled in [('SYNCED_RECOVERY',['RECOVERY_ENABLED','ISSUER_PUBLICATION']),
                                  ('RESEARCH_QUEUE',['GUANSHI_RESEARCH_QUEUE']),
                                  ('ISSUER_SNAPSHOTS',['ISSUER_SNAPSHOTS','ISSUER_PUBLICATION']),
                                  ('ISSUER_PUBLICATION',['ISSUER_PUBLICATION'])]:
                env=dict(self.env,KEY_PRESENT='true')
                env['GUANSHI_'+name]=value
                result=resolve(env)
                self.assertEqual({k for k,v in result.items() if not v},set(disabled))

    def test_only_booleans_cross_step_boundary(self):
        import recovery_rollout
        with TemporaryDirectory() as folder:
            output=Path(folder)/'output'
            env=Path(folder)/'env'
            with patch.dict(os.environ,self.env,clear=True,GITHUB_OUTPUT=str(output),GITHUB_ENV=str(env),
                            KEY_PRESENT='true',EXPORT_RECOVERY='true',GUANSHI_RESEARCH_QUEUE='invalid'):
                recovery_rollout.main()
            self.assertEqual(len(output.read_text().splitlines()),4)
            self.assertEqual(len(env.read_text().splitlines()),3)
            self.assertNotIn('GUANSHI_RESEARCH_QUEUE',env.read_text())
            for line in output.read_text().splitlines()+env.read_text().splitlines():
                self.assertRegex(line,r'^[A-Z_]+=(true|false)$')
