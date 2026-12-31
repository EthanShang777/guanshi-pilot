"""Public homepage proof must not itself count as a business claim."""
from concurrent.futures import Future
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from site_probe import statement_reviews

KEY = '3' * 24
NAME = '星河通信'
LEGAL = '北京星河通信科技有限公司'
URL = 'https://star-example.com/'
SENTENCE = LEGAL + '主要从事卫星通信设备的研发和生产'


class OfficialStatementTest(TestCase):
    def setUp(self):
        self.data = {KEY: [NAME, LEGAL, []]}
        self.future = Future()
        self.reader = SimpleNamespace(pending={URL: self.future})

    def capture(self, line=SENTENCE, final=URL, owner=LEGAL):
        text = NAME + '官网\n企业简介\n' + line + '。\n产品中心\n技术支持\n版权所有 © 2026 ' + owner
        self.future.set_result(dict(finalUrl=final, text=text))
        return {KEY: dict(name=NAME, url=URL, source=URL, basis='legal_owner',
                          digest=sha256(text.encode()).hexdigest())}

    def test_same_page_only(self):
        facts = self.capture()
        result = statement_reviews(self.data, facts, self.reader)
        self.assertEqual(result[KEY]['title'], SENTENCE)
        self.assertEqual(result[KEY]['hash'], facts[KEY]['digest'])
        for field, value in [('digest', '1' * 64), ('source', URL+'other'), ('name', '同名'),
                             ('basis', 'brand_owner')]:
            self.assertFalse(statement_reviews(self.data, {KEY:dict(facts[KEY], **{field:value})}, self.reader))
        self.assertFalse(statement_reviews(self.data, {**facts,'4'*24:facts[KEY]}, self.reader))
        self.reader.pending.clear()
        self.assertFalse(statement_reviews(self.data, facts, self.reader))

    def test_customer_is_not_publisher(self):
        self.assertFalse(statement_reviews(self.data, self.capture(owner='杭州其他企业有限公司'), self.reader))

    def test_brand_or_affiliate_not_enough(self):
        self.assertFalse(statement_reviews(self.data, self.capture(SENTENCE.replace(LEGAL, NAME)), self.reader))

    def test_related_company_not_enough(self):
        self.assertFalse(statement_reviews(self.data, self.capture(SENTENCE+'，由子公司经营'), self.reader))

    def test_redirect_is_not_same_document(self):
        self.assertFalse(statement_reviews(self.data, self.capture(final=URL+'about'), self.reader))


class PrivateQueueTest(TestCase):
    def setUp(self):
        from unittest.mock import Mock
        from website_index import keyhash
        self.row = dict(name=NAME, registeredName=LEGAL)
        text = NAME + '官网\n企业简介\n' + SENTENCE + '。\n产品中心\n技术支持\n版权所有 © 2026 ' + LEGAL
        self.page = dict(finalUrl=URL, text=text)
        self.fact = dict(url=URL, source=URL, digest=sha256(text.encode()).hexdigest(), name=NAME,
                         identity=keyhash(self.row), basis='legal_owner')
        self.fetch = SimpleNamespace(pending={}, paused=set(), json=Mock(return_value={KEY:self.row}),
                                     page=Mock(return_value=self.page))
        co = dict(name=NAME, id=KEY, companyId=KEY)
        self.task = dict(company=co, status='queued', active=True)
        self.state = dict(companies={KEY:self.task}, businessQueue={})
        self.coverage = dict(rows={KEY:[3,3,0]})
        self.inventory = {KEY:co}

    def check(self, frozen=()):
        from business_queue import review_homepages
        return review_homepages(self.state, self.coverage, self.inventory, self.fetch, None, frozen,
                                {KEY:self.fact})

    def test_separate_review_cache(self):
        value = self.check()
        self.assertEqual(value[KEY]['title'], SENTENCE)
        self.assertEqual(self.check(), value)
        self.assertEqual(self.fetch.page.call_count, 1)
        self.assertEqual(set(self.state['businessQueue']), {'officialStatementReviews'})
        self.assertEqual(self.task['status'], 'queued')
        self.assertEqual(self.check([KEY]), {})
        self.fact['digest'] = '0' * 64
        self.assertEqual(self.check()[KEY]['reason'], 'no_bound_statement')

    def test_no_read_for_conflict_or_wrong_company(self):
        self.row['registeredName'] = '上海星河通信科技有限公司'
        self.assertEqual(self.check(), {})
        self.row.update(registeredName=LEGAL, classification=dict(companyId='0' * 24))
        self.assertEqual(self.check(), {})
        self.row.update(classification=dict(companyId=KEY, status='source_conflict'))
        self.assertEqual(self.check(), {})
        self.fetch.page.assert_not_called()

    def test_no_retry_for_prior_product_failure(self):
        self.task['result'] = dict(fetchErrors=[dict(url=URL)])
        self.assertEqual(self.check(), {})
        self.fetch.page.assert_not_called()
