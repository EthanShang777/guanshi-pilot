"""Synthetic release projections. No live baseline or business database."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from business_queue import identity
from company_enrichment import ISSUER, accepted_intros, evidence, project
from publication_guard import business_level


class BusinessRetention(TestCase):
    def setUp(self):
        self.key = 'a' * 24
        self.legal = '测试光电科技有限公司'
        self.url = 'https://example.org/products'
        self.title = '官网展示光通信芯片产品和系统平台'
        self.prior = dict(title=self.title, url=self.url)
        self.claim = dict(text=self.title, sources=[self.url])
        self.row = dict(name='测试光电', registeredName=self.legal, events=[],
                        research=dict(documents=[dict(claims=[self.claim])]))
        self.fact = dict(id=self.key, identity=identity(self.legal), text=self.title,
                         url=self.url, method='research', hash='b'*64)
        self.directory = 'https://m.pedaily.cn/vc/company/123.html'
        self.profile = dict(url=self.directory, objects=['通信模块'], row='c'*64)
        check = dict(id=self.key, legal=self.legal, fact=self.profile)
        self.state = dict(companies={}, primaryReviewPending=[], issuerChecks={},
                          profileChecks={self.directory:check}, subsectorChecks={},
                          businessQueue=dict(facts={self.key:self.fact}))

    def proposal(self, **changes):
        prior = {self.key:dict(self.prior, **changes)}
        return list(evidence(self.state, {self.key:self.row}, prior))[0][1:]

    def test_terms_cannot_displace_exact_current_statement(self):
        self.assertEqual(self.proposal(), ('retained', dict(self.prior, hash='b'*64)))
        self.profile['objects'] = ['制造']
        self.assertEqual(self.proposal()[0], 'retained')

    def pending_profile(self, status='fetch_error'):
        self.profile.update(headline='精密光学芯片制造商', objects=[])
        self.prior = dict(title=self.profile['headline'], url=self.directory)
        self.state['primaryReviewPending'] = [self.key]
        self.state['businessQueue']['facts'] = {}
        result = dict(companyId=self.key, name=self.row['name'], status=status, products=[],
                      inputFingerprint='d'*64, diagnostics=dict(counts=dict(ambiguousMatches=0)))
        self.row['classification'] = deepcopy(result)
        company = dict(id=self.key, companyId=self.key, name=self.row['name'])
        task = dict(active=True, status=status, company=company, result=result)
        self.state['companies'][self.key] = task
        return task

    def test_pending_taxonomy_preserves_only_the_accepted_directory_text(self):
        for status in ('fetch_error', 'rule_unmatched'):
            self.pending_profile(status)
            recheck = set()
            self.assertEqual(next(evidence(self.state, {self.key:self.row}, recheck=recheck))[1], 'pending')
            self.assertEqual(recheck, {self.key})
            self.assertEqual(self.proposal(), ('retained', dict(self.prior, hash='c'*64)))
            self.assertEqual(self.proposal(title='其他业务简介')[0], 'pending')
            self.assertEqual(self.proposal(url=self.directory+'?other')[0], 'pending')
            self.assertEqual(self.state['primaryReviewPending'], [self.key])
        self.row.update(name=self.legal, registeredName='')
        self.pending_profile()
        self.assertEqual(self.proposal()[0], 'retained')

    def test_pending_taxonomy_blocks_stale_or_ambiguous_bindings(self):
        task = self.pending_profile()
        current = self.row['classification']
        for obj, field, value in (
            (self.row, 'identityCandidates', ['other']), (task, 'active', False),
            (task['company'], 'id', 'other'), (task['company'], 'namesakes', ['other']),
            (task['company'], 'registeredName', '其他科技有限公司'),
            (task['result'], 'inputFingerprint', 'b'*64), (task['result'], 'products', [{}]),
            (current, 'status', 'evidence_gap'), (current, 'name', '其他'),
            (current, 'companyId', 'other'), (current, 'usingLastVerified', True),
            (current['diagnostics']['counts'], 'ambiguousMatches', 1),
            (task['result'], 'diagnostics', {}),
        ):
            with self.subTest(field=field), patch.dict(obj, {field:value}):
                self.assertIsNone(self.proposal()[1])
        other = 'https://m.pedaily.cn/vc/company/459.html'
        self.state['subsectorChecks'][other] = dict(id=self.key, legal=self.legal,
            fact=dict(self.profile, url=other, headline='另一家公司资料'))
        self.assertIsNone(self.proposal()[1])

    def test_new_directory_lead_keeps_an_independently_bound_accepted_official_statement(self):
        task = self.pending_profile('rule_unmatched')
        self.fact['method'] = 'original'
        self.state['businessQueue']['facts'][self.key] = self.fact
        self.prior = dict(title=self.title, url=self.url)
        owner = dict(companyId=self.key, kind='official', method='copyright',
                     ownerQuote='© 2026 ' + self.legal + ' 版权所有', url=self.url, sourceUrl=self.url)
        task['result']['sourceAssessments'] = [owner]
        self.assertEqual(self.proposal(), ('retained', dict(self.prior, hash=self.fact['hash'])))
        self.assertIsNone(self.proposal(title='已更换的介绍')[1])
        self.assertIsNone(self.proposal(url=self.url+'/other')[1])
        for field, value in (('companyId', 'other'), ('kind', 'third_party'), ('method', 'unknown'),
                             ('url', self.url+'/other'), ('sourceUrl', self.url+'/other'),
                             ('ownerQuote', '其他企业 版权所有'), ('ownerQuote', '© 2026 上海' + self.legal)):
            with self.subTest(field=field), patch.dict(owner, {field:value}):
                self.assertIsNone(self.proposal()[1])
        for field, value in (('identity', identity('其他科技有限公司')), ('hash', ''), ('method', 'other')):
            with self.subTest(field=field), patch.dict(self.fact, {field:value}):
                self.assertIsNone(self.proposal()[1])
        task['result']['sourceAssessments'].append(dict(owner, companyId='other'))
        self.assertIsNone(self.proposal()[1])

    def test_source_and_text_must_still_match(self):
        for changes in (dict(title='不同的业务介绍'), dict(url=self.url+'/other')):
            self.assertEqual(self.proposal(**changes)[0], 'terms')
        self.claim['sources'] = [self.url+'/changed']
        self.assertEqual(self.proposal()[0], 'terms')
        self.claim['sources'] = [self.url]
        self.fact['identity'] = identity('另一个主体有限公司')
        self.assertEqual(self.proposal()[0], 'terms')

    def test_conflict_pending_and_inactive_are_respected(self):
        self.state['primaryReviewPending'] = [self.key]
        self.assertEqual(self.proposal(), ('pending', None))
        self.state['primaryReviewPending'] = []
        self.row['namesakes'] = ['another']
        self.assertEqual(self.proposal(), ('identity', None))
        del self.row['namesakes']
        self.state['companies'][self.key] = dict(active=False)
        self.assertEqual(self.proposal(), ('identity', None))

    def test_new_headline_keeps_precedence(self):
        self.profile['headline'] = '精密光学芯片制造商'
        reason, proposed = self.proposal()
        self.assertEqual((reason, proposed['url']), ('headline', self.directory))

    def test_issuer_hash_change_cannot_restore_stale_text(self):
        url = ISSUER.format('600001')
        self.fact.update(method='original', url=url)
        self.assertEqual(self.proposal(url=url)[0], 'terms')
        source = dict(url=url, terms=['光学组件'], hash='b'*64)
        self.state['issuerChecks'][self.key] = dict(code='600001', fact=source,
                                                    identity=identity(self.legal))
        self.assertEqual(self.proposal(url=url)[0], 'retained')
        source['hash'] = 'c'*64
        self.assertEqual(self.proposal(url=url)[0], 'terms')

    def test_task_ambiguity_prevents_reuse(self):
        for task in (dict(company=dict(registeredName='其他公司')),
                     dict(company=dict(companyId='another')),
                     dict(company=dict(identityCandidates=['another'])),
                     dict(result=dict(diagnostics=dict(counts=dict(ambiguousMatches=1))))):
            with self.subTest(task=task):
                self.state['companies'][self.key] = task
                self.assertEqual(self.proposal()[0], 'terms')

    def test_baseline_changed_after_shard_read(self):
        marker = dict(publicationGuard=1, run='11', companies=1)
        responses = iter([marker, dict(run='11', rows={self.key:[2,2,3]}),
                          {self.key:dict(intro=self.prior)}, dict(marker,run='12')])
        with self.assertRaisesRegex(ValueError, 'baseline changed'):
            accepted_intros([self.key], lambda name:next(responses))

    def test_reviewed_record_requires_current_proof(self):
        self.fact['method'] = 'reviewed'
        proof = (self.title, self.url, self.fact['hash'])
        with patch('business_queue.reviewed_source', return_value=proof) as reviewed:
            self.assertEqual(self.proposal()[0], 'retained')
            reviewed.return_value = None
            self.assertEqual(self.proposal()[0], 'terms')

    def build(self):
        k = self.key
        marker = dict(publicationGuard=1, run='11', companies=1)
        data = {'company-coverage.json':marker,
                'publication-coverage.json':dict(run='11', rows={k:[2,2,3]}),
                'company-overview-aa.json':{k:dict(intro=self.prior)}}
        records = {'company-aa':{k:self.row}, 'manifest':dict(companies=1),
                   'answer-briefs':{}, 'company-overview-aa':{k:dict(events=[])}}
        with TemporaryDirectory() as folder, patch('business_queue.cohort',return_value={k}), \
                patch('company_enrichment.relations',return_value=({'x':['x','y','z']},set())):
            root = Path(folder)
            for name, obj in records.items():
                (root/(name+'.json')).write_text(json.dumps(obj))
            summary = project(root,self.state,prior=lambda keys:accepted_intros(keys,data.get))
            overview = json.loads((root/'company-overview-aa.json').read_text())[k]
            return summary, overview

    def test_guarded_projection_and_no_input_mutation(self):
        before = deepcopy((self.row,self.state))
        summary, overview = self.build()
        self.assertEqual(summary['headlineReview']['retained'], [self.key])
        self.assertEqual(overview['intro'], self.prior)
        self.assertEqual(business_level(self.row,overview,{}), 3)
        self.assertEqual(before, (self.row,self.state))

    def test_empty_claim_is_not_a_description(self):
        self.row['research']['fields'] = dict(business=[{'text':''}])
        self.state['profileChecks'] = {}
        summary, overview = self.build()
        self.assertEqual(business_level(self.row,overview,{}), 3)
        self.assertEqual(summary['introduced'], 1)

    def test_present_claim_wins(self):
        self.row['research']['fields'] = dict(business=[{'text':'已有业务介绍'}])
        summary, overview = self.build()
        self.assertNotIn('intro',overview)
        self.assertEqual(summary['status'], {'existing':1})
        self.assertEqual(summary['headlineReview']['retained'], [])
