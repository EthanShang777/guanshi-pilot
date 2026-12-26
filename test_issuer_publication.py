"""Synthetic daily, coordinator, Pages and browser boundaries. No remote calls."""
import json
from pathlib import Path
import tarfile
from unittest import TestCase
from unittest.mock import patch

import history_queue as queue
import issuer_publication as publish
import issuer_acceptance as accept
import issuer_snapshot as snap
import synced_recovery as sr
import release_order
from test_issuer_snapshot import HandoffFixture
from test_safe_batch import A, B, C, TITLE, get, put


class PublicationFixture(HandoffFixture):
    def setUp(self):
        super().setUp()
        self.env['ISSUER_PUBLICATION']='true'
        self.env['ISSUER_SNAPSHOTS']='true'
        self.owner.update(head_sha=self.head)
        self.coordinator=self.tmp/'coordinator'
        self.coordinator.mkdir()
        self.runner=self.tmp/'receiver'
        self.runner.mkdir()
        self.site=self.runner/'site'
        self.reserved=None
        self.post=self.enterContext(patch.object(publish,'dispatch_batch'))
        for name in ('company','deal','answer-work'):
            (self.old/(name+'.html')).write_text('<meta name="guanshi-release" content="1">'
                "<script>record(key+'.json?v=1')</script>")
        for name in ('papers','talent','briefings'):
            (self.old/(name+'.html')).write_text(name)
        self.change(self.old,'company-coverage',lambda v:v.update(websiteIndex=1))
        self.marker=get(self.old,'company-coverage')
        self.live.return_value=self.marker
        files=[]
        for prefix in '0123456789abcdef':
            name='website-'+prefix
            files.append(name+'.json')
            facts={C:dict(url='https://example.org/')} if prefix=='a' else {}
            put(self.old,name,dict(run='1',facts=facts))
        put(self.old,'website-progress',dict(run='1',verified=1,shards=files,checks={'x':'original'}))
        self.seal()
        self.capture()
        self.pages=self.old
        self.fetch=self.enterContext(patch.object(accept,'fetch',side_effect=self.read_page))

    def read_page(self,name,tag):
        return (self.pages/name).read_bytes()

    def file(self,source,name,filename,tmp):
        if name=='synced-recovery-100-1':
            self.assertEqual(source,int(self.reserved['owner']))
            queue.save(tmp/filename,self.reserved)
            return tmp/filename
        if name=='github-pages' and source==300:
            with tarfile.open(tmp/filename,'w') as tar:
                tar.add(self.site,arcname='.')
            return tmp/filename
        return super().file(source,name,filename,tmp)

    def plan_batch(self):
        self.assertEqual(self.fresh(str(self.coordinator),200),'batch_staged')
        self.archives['issuer-batch-100']=(self.coordinator/snap.FILE).read_bytes()
        self.reserved=queue.load(self.coordinator/'synced-recovery.json')
        self.artifacts.append(dict(name='synced-recovery-100-1',expired=False,workflow_run=dict(id=200)))
        self.assertEqual((self.coordinator/'out').read_text().splitlines(),['batch=100','issuer=100'])

    def receive(self):
        self.plan_batch()
        publish.send(self.env)
        self.post.assert_called_once_with(100)
        self.send.assert_not_called()
        self.runs.append(dict(self.run,id=300,run_number=8,status='in_progress',conclusion=None,
                              display_title='Guanshi issuer batch',head_sha=self.head))
        self.env.update(GITHUB_RUN_ID='300',GITHUB_EVENT_NAME='workflow_dispatch',
                        GITHUB_WORKFLOW_REF=f'{sr.REPO}/{sr.DAILY}@refs/heads/main',
                        GITHUB_ACTOR='github-actions[bot]',RUNNER_TEMP=str(self.runner),
                        INPUTS=json.dumps(dict(issuer_batch_run='100',reconcile_all=False)))

    def ready(self):
        self.receive()
        publish.prepare(self.env)
        publish.predeploy(self.env)


class Publication(PublicationFixture):
    def test_automatic_publication_and_readback(self):
        self.ready()
        self.assertEqual(get(self.site,'company-coverage')['run'],'300')
        for name in ['website-progress','website-a','classification-levels','recent-financing-company-audit']:
            self.assertEqual(get(self.site,name),dict(get(self.old,name),run='300'))
        self.assertIn("json?v=300'",(self.site/'company.html').read_text())
        from website_index import previous
        with patch.dict('os.environ',GITHUB_ACTIONS='true'),patch.object(
                publish.guard,'live',side_effect=lambda name,_:queue.load(self.site/'records'/name)):
            facts,checks=previous(self.site/'records','400')
        self.assertEqual(checks,{'x':'original'})
        self.assertEqual(set(facts),{C})
        self.assertEqual(get(self.site,'company-overview-aa')[C]['intro']['title'],TITLE)
        for k in (A,B):
            self.assertEqual(get(self.site,'company-overview-aa')[k],get(self.old,'company-overview-aa')[k])
        self.pages=self.site
        publish.verify(self.env)
        self.assertEqual(queue.load(self.runner/'issuer-result.json')['status'],'awaiting_browser')
        probe=queue.load(self.runner/'issuer-probe.json')
        self.assertEqual(probe['updated']['text'],TITLE)
        self.assertEqual(probe['held']['text'],'保留原文')
        queue.save(self.runner/'issuer-browser.json',dict(run='300',proof=probe['proof'],widths=[320,390,1280]))
        publish.finish(self.env,'success','success','success')
        result=queue.load(self.runner/'issuer-result.json')
        self.assertEqual(result['status'],'verified')
        self.assertEqual((result['held'],result['updated']),(2,1))
        self.assertNotIn(A,json.dumps(result))
        self.assertNotIn(TITLE,json.dumps(result))
        self.assertTrue(list((self.coordinator/'issuer-recovery'/'reviews').glob('*.json')))
        self.assertFalse(release_order.deployment([dict(name='issuer-batch',conclusion='success')],True))

    def test_lost_response_cannot_retry(self):
        self.plan_batch()
        self.post.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            publish.send(self.env)
        with self.assertRaises(FileNotFoundError):
            publish.send(self.env)
        self.post.assert_called_once()
        self.assertEqual(self.phase(),'already_reserved')

    def test_sender_checks_reservation(self):
        self.plan_batch()
        self.reserved['receipt']='0'*64
        with self.assertRaises(ValueError):
            publish.send(self.env)
        self.post.assert_not_called()

    def test_sender_checks_tip(self):
        self.plan_batch()
        self.head='d'*40
        with self.assertRaises(ValueError):
            publish.send(self.env)
        self.post.assert_not_called()

    def test_receiver_rejects_unsafe_launch(self):
        self.receive()
        for change in [dict(ISSUER_PUBLICATION='false'),dict(ISSUER_SNAPSHOTS='false'),
                       dict(GITHUB_ACTOR='user'),dict(GITHUB_RUN_ATTEMPT='2'),
                       dict(GITHUB_WORKFLOW_REF='other'),dict(GITHUB_EVENT_NAME='schedule'),
                       dict(INPUTS='{"issuer_batch_run":100}'),
                       dict(INPUTS='{"issuer_batch_run":"100","paper_views_only":true}'),
                       dict(INPUTS='{"issuer_batch_run":"100","published_run":"1"}'),
                       dict(INPUTS='{"issuer_batch_run":"100","history_queue_check":true}')]:
            with self.subTest(change=change),patch.dict(self.env,change),self.assertRaises(ValueError):
                publish.prepare(self.env)
        self.assertFalse(self.site.exists())

    def test_receiver_rejects_foreign_owner(self):
        self.receive()
        self.owner.update(head_sha='7'*40)
        with self.assertRaises(ValueError):
            publish.prepare(self.env)

    def test_receiver_rejects_changed_proof(self):
        self.receive()
        self.reserved['receipt']='a'*64
        with self.assertRaises(ValueError):
            publish.prepare(self.env)

    def test_frozen_queue_changed(self):
        self.receive()
        self.pending.side_effect=[self.entries,[]]
        with self.assertRaises(ValueError):
            publish.prepare(self.env)

    def empty_history(self):
        self.plan.update(entries=[], files={}, checks=[], web={}, d1Pre=[])
        self.pending.return_value=[]
        queue.compile_plan.return_value=({},[],{},[])
        queue.git.side_effect=lambda *args: self.sha if args==('rev-parse','FETCH_HEAD') else self.git(*args)

    def test_genuinely_empty_history_allows_issuer_only(self):
        self.empty_history()
        self.ready()
        self.post.assert_called_once_with(100)
        self.send.assert_not_called()
        with self.assertRaises(ValueError):
            sr.verify_snapshot(self.plan,self.tmp,self.tmp,self.tmp)

    def test_malformed_or_newly_nonempty_history_blocks_empty_handoff(self):
        self.empty_history()
        with patch.dict(self.plan,entries=[{'entry':'unexpected'}]),self.assertRaises(ValueError):
            self.phase()
        with patch.object(queue,'pending',side_effect=[[],self.entries]),self.assertRaises(ValueError):
            self.phase()
        with patch.object(queue.git,'side_effect',self.git),self.assertRaises(ValueError):
            self.phase()
        self.post.assert_not_called()
        self.send.assert_not_called()

    def test_removed_or_overwritten_archive(self):
        self.receive()
        original=self.archives.pop('issuer-batch-100')
        with self.assertRaises(ValueError):
            publish.prepare(self.env)
        self.archives['issuer-batch-100']=original[:-1]
        with self.assertRaises(ValueError):
            publish.prepare(self.env)
        self.assertFalse(self.site.exists())

    def test_newer_daily_after_upload(self):
        self.receive()
        publish.prepare(self.env)
        self.runs.append(dict(self.run,id=301,run_number=9,status='queued'))
        with self.assertRaises(ValueError):
            publish.predeploy(self.env)

    def test_new_paper_view_same_finance_marker(self):
        self.receive()
        publish.prepare(self.env)
        (self.old/'papers.html').write_text('new edition')
        with self.assertRaises(ValueError):
            publish.predeploy(self.env)

    def test_modified_upload(self):
        self.receive()
        publish.prepare(self.env)
        (self.site/'index.html').write_text('tampered')
        with self.assertRaises(ValueError):
            publish.predeploy(self.env)

    @patch('issuer_acceptance.time.sleep')
    def test_cache_delay_only_retries_readback(self,sleep):
        self.ready()
        sleep.side_effect=lambda _:setattr(self,'pages',self.site)
        publish.verify(self.env)
        sleep.assert_called_once()
        self.post.assert_called_once()
        publish.finish(self.env,'success','success','failure')
        self.assertNotEqual(queue.load(self.runner/'issuer-result.json')['status'],'verified')

    @patch('issuer_acceptance.time.sleep')
    def test_stale_held_row_even_with_correct_marker(self,sleep):
        self.ready()
        self.pages=self.site
        def stale(name,tag):
            if name=='records/company-overview-aa.json':
                obj=get(self.site,'company-overview-aa')
                obj[A]['intro']['title']='changed'
                return json.dumps(obj).encode()
            return self.read_page(name,tag)
        self.fetch.side_effect=stale
        with self.assertRaises(ValueError):
            publish.verify(self.env)
        publish.finish(self.env,'success','failure','skipped')
        self.assertNotEqual(queue.load(self.runner/'issuer-result.json')['status'],'verified')
        self.post.assert_called_once()

    def test_unknown_deployment_cannot_pass(self):
        self.ready()
        publish.finish(self.env,'failure','skipped','skipped')
        self.assertNotEqual(queue.load(self.runner/'issuer-result.json')['status'],'verified')
        self.post.assert_called_once()

    def test_opt_in_for_already_staged_batch(self):
        with patch.dict(self.env,ISSUER_PUBLICATION='false'):
            self.first()
        # There was no dispatch reservation while the switch was off.
        self.assertEqual(self.fresh(str(self.coordinator),201),'batch_already_staged')
        self.assertEqual((self.coordinator/'out').read_text(),'issuer=100\n')
        saved=queue.load(self.coordinator/'synced-recovery.json')
        self.assertEqual((saved['owner'],saved['batch']),(201,200))

    def test_cached_decision_cannot_replace_replay(self):
        self.receive()
        with patch('safe_batch.stage',return_value={'output':'f'*64}):
            with self.assertRaisesRegex(ValueError,'reproducible'):
                publish.prepare(self.env)
        self.assertFalse(self.site.exists())

    def test_protected_historical_shards_are_read_back(self):
        event,inst='b'*24,'c'*24
        row=['deal.html?id='+event,'','A轮','',[['投资方','institution.html?id='+inst]]]
        self.change(self.old,'company-aa',lambda rows:rows[A].update(events=[row]))
        put(self.old,'deal-bb',{event:dict(key=event,company='公司',day='',stage='A轮',
            amount='',investors=['投资方'],companyHref='company.html?id='+A,parties=row[4])})
        put(self.old,'institution-cc',{inst:dict(name='投资方')})
        put(self.old,'search-2025',[[event,'公司',[],'','','A轮','',['投资方'],'','','','company.html?id='+A]])
        self.change(self.old,'manifest',lambda obj:obj.update(years=['2025']))
        self.capture()
        self.ready()
        proof=queue.load(self.runner/'issuer-proof.json')
        for path in ('records/deal-bb.json','records/institution-cc.json'):
            self.assertEqual(proof['after'][path],proof['before'][path])
        self.pages=self.site
        self.change(self.site,'institution-cc',lambda obj:obj[inst].update(name='变更'))
        with self.assertRaisesRegex(ValueError,'content mismatch'):
            accept.match(proof,'after',1)

    def test_website_shard_version_cannot_be_mixed(self):
        self.change(self.old,'website-f',lambda obj:obj.update(run='11'))
        self.capture()
        self.receive()
        with self.assertRaisesRegex(ValueError,'website shard'):
            publish.prepare(self.env)
        self.assertFalse(self.site.exists())

    def test_probe_prefers_a_held_company_with_visible_text(self):
        self.change(self.new,'company-overview-aa',lambda obj:obj[B].update(intro={'title':'旧版简介'}))
        receipt=dict(held=[A,B],updated=[C])
        probe=accept.browser_probe(self.new,receipt)
        self.assertEqual((probe['held']['id'],probe['held']['text']),(B,'旧版简介'))
        self.change(self.new,'company-overview-aa',lambda obj:obj[B].pop('intro'))
        self.assertEqual(accept.browser_probe(self.new,receipt)['held']['text'],'')
        self.change(self.new,'company-overview-aa',lambda obj:obj[C].pop('intro'))
        with self.assertRaisesRegex(ValueError,'Missing updated'):
            accept.browser_probe(self.new,receipt)

    def test_stale_deployment_after_browser_checks(self):
        self.ready()
        self.pages=self.site
        publish.verify(self.env)
        probe=queue.load(self.runner/'issuer-probe.json')
        queue.save(self.runner/'issuer-browser.json',dict(run='300',proof=probe['proof'],widths=[320,390,1280]))
        self.pages=self.old
        with self.assertRaisesRegex(ValueError,'marker changed'):
            publish.finish(self.env,'success','success','success')
        self.assertEqual(queue.load(self.runner/'issuer-result.json')['status'],'not_verified')

    def test_browser_proof_is_bound_to_every_width_and_run(self):
        self.ready()
        self.pages=self.site
        publish.verify(self.env)
        probe=queue.load(self.runner/'issuer-probe.json')
        browser=dict(run='300',proof=probe['proof'],widths=[320,390,1280])
        for change in (dict(widths=[320,1280]),dict(run='301'),dict(proof='0'*64)):
            queue.save(self.runner/'issuer-browser.json',dict(browser,**change))
            with self.assertRaisesRegex(ValueError,'browser checks'):
                publish.finish(self.env,'success','success','success')
            self.assertEqual(queue.load(self.runner/'issuer-result.json')['status'],'not_verified')


class WorkflowContract(TestCase):
    def test_only_dispatch_input_is_source(self):
        with patch.object(publish.subprocess,'run') as request:
            for source in (True,'100',0,-1,dict(automatic_day='invalid')):
                with self.assertRaises(ValueError):
                    publish.dispatch_batch(source)
            request.assert_not_called()
            publish.dispatch_batch(100)
            request.assert_called_once()
            self.assertEqual(json.loads(request.call_args.kwargs['input']),
                             dict(ref='main',inputs=dict(issuer_batch_run='100')))
            self.assertIn('repos/'+sr.REPO+'/actions/workflows/daily.yml/dispatches',
                          request.call_args.args[0])

    def test_isolated_serial_job_and_recovery(self):
        workflow=Path(sr.DAILY).read_text()
        self.assertIn('group: daily-financing',workflow)
        self.assertIn("inputs.issuer_batch_run != '' && 'Guanshi issuer batch'",workflow)
        for job in ('automatic','update','history-queue-check','paper-views'):
            condition=workflow.split('\n  '+job+':\n')[1].split('runs-on:')[0]
            self.assertIn("inputs.issuer_batch_run == ''",condition)
        job=workflow.split('\n  issuer-batch:\n')[1].split('\n  history-queue-check:')[0]
        for flag in ('GUANSHI_ISSUER_PUBLICATION','GUANSHI_ISSUER_SNAPSHOTS','GUANSHI_SYNCED_RECOVERY'):
            self.assertIn(f"vars.{flag} == 'true'",job)
        self.assertNotRegex(job,'contents: write|actions: write|CF_TOKEN|CLOUDFLARE|sync_financing|history_queue|main_publish|continue-on-error')
        self.assertEqual(job.count('actions/deploy-pages@'),1)
        self.assertIn('path: ${{ runner.temp }}/site\n',job)
        steps=['issuer_publication.py prepare','actions/upload-pages-artifact@',
               'issuer_publication.py predeploy','actions/deploy-pages@',
               'issuer_publication.py verify','node site_acceptance.cjs','issuer_publication.py finish',
               'path: ${{ runner.temp }}/issuer-result.json']
        self.assertEqual(sorted(steps,key=job.index),steps)
        coordinator=Path(sr.WORKFLOW).read_text()
        self.assertIn("steps.plan.outputs.issuer != '' && steps.plan.outputs.source == ''",coordinator)
        self.assertIn("steps.plan.outputs.source != '' && steps.plan.outputs.issuer == ''",coordinator)
        self.assertLess(coordinator.index('synced-recovery-${{'),coordinator.index('issuer_publication.py send'))
